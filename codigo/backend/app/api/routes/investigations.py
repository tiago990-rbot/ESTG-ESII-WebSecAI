import uuid
from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from sqlalchemy.orm import Session
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from urllib.parse import quote
from app.core.config import value
from app.core.security import get_current_user
from app.core.targets import parse_target
from app.db.session import get_db
from app.models.user import User
from app.models.investigation import Investigation, ProviderRun, AIReport, Evidence, EvidenceReview
from app.models.lab import LabProject
from app.schemas.investigation import InvestigationCreate, Question, RetryRequest, EvidenceReviewCreate, LabLink, ExternalObservation
from app.services import providers, ai_service, lab_service
from app.services.domain_posture import compare_posture
from app.services.investigation_service import detail, iso, run_investigation, run_retry
from app.services.posture_priorities import exploitation_snapshot, linked_revision, requested_cves
from app.services.privacy import redact
from app.services.investigation_pdf import investigation_pdf

router = APIRouter(prefix="/api/v1/investigations", tags=["investigations"])
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}

def owned(db, user, investigation_id, *, lock=False):
    query = db.query(Investigation).filter(Investigation.id == investigation_id, Investigation.user_id == user.id)
    inv = (query.with_for_update() if lock else query).first()
    if inv is None:
        raise HTTPException(404, "Investigação não encontrada")
    return inv

@router.get("/providers")
def provider_status(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    from app.services.quotas import dashboard
    return {"providers": dashboard(current_user, session=db)["providers"], "demo_enabled": value("ALLOW_DEMO", "true").lower() == "true"}

@router.post("", status_code=202)
def create(data: InvestigationCreate, tasks: BackgroundTasks, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    active = db.query(Investigation).filter(Investigation.user_id == user.id, Investigation.status.in_(["queued", "running"])).count()
    recent = db.query(Investigation).filter(Investigation.user_id == user.id, Investigation.created_at > datetime.now(timezone.utc) - timedelta(minutes=1)).count()
    if active >= 2 or recent >= 6:
        raise HTTPException(429, "Limite de investigações em curso ou frequência atingido. Aguarde.")
    if data.demo and value("ALLOW_DEMO", "true").lower() != "true":
        raise HTTPException(403, "Demonstrações desativadas nesta instalação.")
    if data.demo:
        target, domain = "https://loja-exemplo.example/", "loja-exemplo.example"
    elif data.kind == "domain":
        try:
            parsed = parse_target(data.target)
            target, domain = parsed.url, parsed.host
        except (ValueError, UnicodeError) as exc:
            raise HTTPException(422, str(exc)) from exc
    else:
        target, domain = "Mensagem suspeita", ""
    options = {"technical": data.technical, "product": data.product.strip(), "optional_sources": sorted(set(data.optional_sources))}
    if data.profile in {"posture", "posture_core"}:
        configured = {row["id"] for row in providers.configuration() if row["configured"]}
        verified = {host.strip().lower() for host in value("HIBP_VERIFIED_DOMAINS").split(",")}
        choices = {"hibp_catalog", "urlscan", "threatfox"}
        if data.google_reputation:
            choices.add("google_safe_browsing")
        if domain in verified and data.authorized:
            choices.add("exposure")
        if data.sec_cik:
            choices.add("sec_edgar")
        # Apply the restriction after all automatic choices, including verified domains.
        # Persist an explicit empty list so retries keep the original collection scope.
        if data.profile == "posture_core":
            choices.clear()
        previous_options = db.query(Investigation.options).filter_by(
            user_id=user.id, domain=domain, kind="domain", is_demo=False,
        ).order_by(Investigation.created_at.desc(), Investigation.id.desc()).first()
        options = {
            "profile": "posture", "technical": data.technical,
            "optional_sources": sorted(configured & choices),
            "sec_cik": data.sec_cik,
            "lab_project_id": (previous_options[0] or {}).get("lab_project_id") if previous_options else None,
        }
    inv = Investigation(id=str(uuid.uuid4()), user_id=user.id, target=target, domain=domain, kind=data.kind, organization=redact(data.organization), options=options, is_demo=data.demo, status="queued")
    db.add(inv)
    db.commit()
    tasks.add_task(run_investigation, inv.id, redact(data.message))
    return {"id": inv.id, "status": inv.status}

@router.get("")
def list_all(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.query(Investigation).filter(Investigation.user_id == user.id).order_by(Investigation.created_at.desc()).limit(100).all()
    return [{**{k: getattr(row, k) for k in ("id", "target", "domain", "kind", "status", "is_demo")},
             "created_at": iso(row.created_at)} for row in rows]

@router.get("/{investigation_id}")
def get_one(investigation_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    from app.services.quotas import availability
    inv = owned(db, user, investigation_id)
    history = db.query(Investigation.id, Investigation.created_at, Investigation.status).filter_by(
        domain=inv.domain, user_id=user.id, is_demo=inv.is_demo, kind="domain",
    ).order_by(Investigation.created_at.desc(), Investigation.id.desc()).limit(12).all() if inv.kind == "domain" else []
    return {**detail(inv), "provider_availability": {} if inv.is_demo else availability(user, session=db),
            "domain_history": [{"id": row.id, "created_at": row.created_at.isoformat(), "status": row.status} for row in history]}


@router.get("/{investigation_id}/lab")
def linked_lab(investigation_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    inv = owned(db, user, investigation_id)
    if not lab_service.enabled() or inv.is_demo or inv.kind != "domain":
        return {"available": False, "project": None, "relations": []}
    project_id = inv.options.get("lab_project_id")
    project = db.query(LabProject).filter_by(id=project_id, user_id=user.id).first() if project_id else None
    if project is None:
        return {"available": True, "project": None, "relations": []}

    snapshot = lab_service.snapshot(db, project)
    findings = sorted(
        (finding for finding in snapshot["findings"]
         if finding["review"]["status"] not in {"fixed", "false_positive"}),
        key=lambda finding: SEVERITY_ORDER.get(finding["severity"], 99),
    )
    dossier = detail(inv)
    ids = set(dossier["threat_evidence_ids"])
    exposure = next((entry for entry in dossier["evidence"]
                     if entry["id"] in ids and entry["provider"] == "exposure"), None)
    secret = next((finding for finding in findings
                   if finding["tool"] == "gitleaks" and not finding["retained_from_earlier_attempt"]), None)
    relations = []
    if exposure and secret:
        relations.append({
            "title": "Rever credenciais em duas frentes",
            "text": "Há um registo de contas do domínio numa fuga e um alerta de segredo na revisão associada. Confirma cada sinal com o responsável. A ligação entre os dois acontecimentos continua por demonstrar.",
            "evidence_id": exposure["id"], "finding_id": secret["id"],
        })
    return {
        "available": True, "relations": relations,
        "project": {"id": project.id, "name": project.name, "revision": project.revision,
                    "created_at": snapshot["created_at"], "finding_count": len(findings),
                    "findings": [{key: finding[key] for key in ("id", "title", "tool", "severity", "origin", "retained_from_earlier_attempt")}
                                 for finding in findings[:3]]},
    }


@router.post("/{investigation_id}/observations", status_code=201)
def record_observation(investigation_id: str, data: ExternalObservation, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    inv = owned(db, user, investigation_id, lock=True)
    if inv.kind != "domain" or inv.is_demo or inv.status in {"queued", "running"}:
        raise HTTPException(409, "Abra uma recolha concluída de um domínio para registar a observação.")
    sources = {
        "search_console": ("Google Search Console", "https://search.google.com/search-console/security-issues"),
        "shadowserver": ("Shadowserver", "https://www.shadowserver.org/what-we-do/network-reporting/"),
        "virustotal": ("VirusTotal", "https://www.virustotal.com/gui/domain/" + quote(inv.domain, safe=".")),
    }
    findings = {
        "malware": "Sinal de malware",
        "suspicious_content": "Conteúdo suspeito",
        "exposed_service": "Serviço exposto",
        "security_issue": "Problema de segurança",
        "no_findings": "Consulta sem alertas",
    }
    name, link = sources[data.provider]
    observed = data.date.isoformat()
    entry_id = str(uuid.uuid5(uuid.UUID(inv.id), f"observation|{data.provider}|{data.finding}|{observed}"))
    if any(entry.id == entry_id for entry in inv.evidence):
        return detail(inv)
    if sum(entry.category == "owner_observation" for entry in inv.evidence) >= 36:
        raise HTTPException(409, "Este dossiê já contém 36 observações registadas.")
    entry = providers.item(
        "owner_observation", findings[data.finding] + " · " + name,
        "O utilizador registou a leitura de um relatório para " + inv.domain + ". Confirma a informação no relatório de origem.",
        link, "user_recorded", scope="user_declared_domain_report", scan_at=observed,
        relevance="needs_review",
    )
    db.add(Evidence(id=entry_id, investigation_id=inv.id, provider=data.provider, **entry))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.get(Evidence, entry_id) is None:
            raise
    db.expire_all()
    return detail(owned(db, user, investigation_id))


@router.post("/{investigation_id}/lab")
def link_lab(investigation_id: str, data: LabLink, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    inv = owned(db, user, investigation_id, lock=True)
    if not lab_service.enabled() or inv.is_demo or inv.kind != "domain":
        raise HTTPException(409, "A associação ao Security Lab está indisponível neste dossiê.")
    if data.project_id and db.query(LabProject.id).filter_by(id=data.project_id, user_id=user.id).first() is None:
        raise HTTPException(404, "Revisão de código não encontrada.")
    if inv.status in {"queued", "running"}:
        raise HTTPException(409, "Aguarde pela conclusão da recolha antes de associar uma revisão.")
    if inv.options.get("lab_project_id") != data.project_id:
        inv.options = {k: v for k, v in inv.options.items() if k != "exploitation_context"} | {"lab_project_id": data.project_id}
    db.commit()
    return {"project_id": data.project_id}


@router.post("/{investigation_id}/priorities/refresh")
def refresh_priorities(investigation_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    inv = owned(db, user, investigation_id)
    if inv.options.get("profile") != "posture" or inv.status in {"queued", "running"}:
        raise HTTPException(409, "A atualização está disponível num dossiê concluído de uma aplicação.")
    project, findings = linked_revision(inv)
    cves = requested_cves(findings)
    if not project or not cves:
        raise HTTPException(409, "Associa uma revisão com resultados OSV que incluam um identificador CVE.")
    project_id = project.id
    saved = inv.options.get("exploitation_context")
    db.rollback()
    result = exploitation_snapshot(project_id, cves)
    inv = owned(db, user, investigation_id, lock=True)
    project, findings = linked_revision(inv)
    if inv.status in {"queued", "running"} or not project or project.id != project_id or requested_cves(findings) != cves or inv.options.get("exploitation_context") != saved:
        raise HTTPException(409, "O dossiê mudou durante a consulta. Atualize a página.")
    # A temporary provider failure does not erase a saved source that was checked successfully.
    if saved and saved.get("project_id") == project_id and saved.get("cves") == cves:
        for source in result["sources"]:
            previous = saved.get("matches", {}).get(source["source"])
            if source["status"] not in {"success", "no_results"} and previous:
                result["matches"][source["source"]] = previous
                result.setdefault("retained", {})[source["source"]] = saved.get("retained", {}).get(source["source"], saved["checked_at"])
    inv.options = {**inv.options, "exploitation_context": result}
    db.commit()
    return detail(inv)


@router.post("/{investigation_id}/retry", status_code=202)
def retry(investigation_id: str, data: RetryRequest, tasks: BackgroundTasks, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    inv = owned(db, user, investigation_id)
    snapshot = detail(inv)
    if inv.is_demo or data.provider not in snapshot["retryable_providers"]:
        raise HTTPException(409, "Este módulo não pode ser repetido agora. Apenas falhas, interrupções e sínteses desatualizadas são elegíveis.")
    if data.provider == "technical" and not data.authorized:
        raise HTTPException(422, "Confirme novamente que este website é próprio ou autorizado.")
    from app.services.quotas import require_available
    require_available(user, data.provider, session=db)
    active = db.query(Investigation).filter(Investigation.user_id == user.id, Investigation.status.in_(["queued", "running"])).count()
    stamp = datetime.now(timezone.utc).timestamp()
    history = [t for t in inv.options.get("retry_history", []) if isinstance(t, (int, float)) and t > stamp - 60]
    if active >= 2 or len(history) >= 6:
        raise HTTPException(429, "Limite de novas tentativas atingido. Aguarde antes de repetir.")
    previous_status, previous_finish = inv.status, inv.finished_at
    db.rollback()
    # Compare-and-set rejects a second caller even if it read the same completed snapshot.
    changed = db.execute(update(Investigation).where(Investigation.id == investigation_id, Investigation.user_id == user.id, Investigation.status == previous_status, Investigation.finished_at == previous_finish).values(status="queued", finished_at=None).execution_options(synchronize_session=False)).rowcount
    if changed != 1:
        db.rollback()
        raise HTTPException(409, "A investigação mudou ou já está a ser repetida. Atualize o painel.")
    # Merge with the latest saved link and enrichment once this transaction owns the row.
    db.refresh(inv, attribute_names=["options"])
    inv.options = {**inv.options, "retry_history": history + [stamp]}
    run = db.query(ProviderRun).filter(ProviderRun.investigation_id == investigation_id, ProviderRun.provider == data.provider).first()
    if run is None:
        run = ProviderRun(investigation_id=investigation_id, provider=data.provider, status="queued")
        db.add(run)
    run.status, run.message, run.observed_at = "queued", "Nova tentativa em fila apenas para este módulo.", datetime.now(timezone.utc)
    if data.provider != "ai":
        ai_run = db.query(ProviderRun).filter(ProviderRun.investigation_id == investigation_id, ProviderRun.provider == "ai").first()
        if ai_run is not None and ai_run.status == "success":
            ai_run.status, ai_run.message = "stale", "As fontes estão a ser revistas. A síntese anterior requer atualização."
    db.commit()
    tasks.add_task(run_retry, investigation_id, data.provider)
    return {"id": investigation_id, "provider": data.provider, "status": "queued"}

@router.post("/{investigation_id}/evidence/{evidence_id}/reviews", status_code=201)
def review_evidence(investigation_id: str, evidence_id: str, data: EvidenceReviewCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    # Lock the parent to serialize annotations with retry admission on PostgreSQL.
    inv = db.query(Investigation).filter(Investigation.id == investigation_id, Investigation.user_id == user.id).with_for_update().first()
    if inv is None:
        raise HTTPException(404, "Investigação não encontrada")
    if inv.status in {"queued", "running"}:
        raise HTTPException(409, "Aguarde pelo fim da recolha antes de rever evidências.")
    entry = next((entry for entry in inv.evidence if entry.id == evidence_id), None)
    if entry is None:
        raise HTTPException(404, "Evidência não encontrada")
    previous = entry.reviews[-1].id if entry.reviews else None
    if previous != data.previous_review_id:
        raise HTTPException(409, "A revisão mudou. Atualize o dossiê antes de guardar.")
    from app.services.evidence_reviews import fingerprint
    from app.services.investigation_service import evidence_dict
    snapshot = evidence_dict(entry)
    db.add(EvidenceReview(evidence_id=entry.id, author_id=user.id, status=data.status, identity_status=data.identity_status, note=redact(data.note.strip()), evidence_hash=fingerprint(snapshot)))
    db.commit()
    db.expire_all()
    return detail(owned(db, user, investigation_id))


@router.delete("/{investigation_id}", status_code=204)
def remove(investigation_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    inv = owned(db, user, investigation_id)
    if inv.status in {"queued", "running"}:
        raise HTTPException(409, "Aguarde pela conclusão antes de remover.")
    db.delete(inv)
    db.commit()
    return Response(status_code=204)

@router.post("/{investigation_id}/questions")
def ask(investigation_id: str, data: Question, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    inv = owned(db, user, investigation_id)
    if inv.is_demo:
        raise HTTPException(409, "O exemplo demonstrativo não faz chamadas a IA. Use uma investigação real com a integração configurada.")
    if inv.status in {"queued", "running"}:
        raise HTTPException(409, "Aguarde pela conclusão da investigação.")
    snapshot = detail(inv)
    if not snapshot["reports"] or not snapshot["reports"][-1]["is_current"]:
        raise HTTPException(409, "Atualize primeiro a síntese para as evidências e cobertura atuais.")
    if len(inv.reports) >= 6:
        raise HTTPException(429, "Limite de perguntas desta investigação atingido.")
    from app.services.quotas import require_available
    require_available(user, "ai", session=db)
    db.rollback()
    try:
        report, model = ai_service.generate_for_dossier(snapshot, data.text)
    except providers.SourceError as exc:
        raise HTTPException(503, exc.message) from exc
    except Exception as exc:
        raise HTTPException(502, "A IA não devolveu uma resposta válida; as evidências continuam disponíveis.") from exc
    current = detail(owned(db, user, investigation_id))
    digest = ai_service.dossier_hash(snapshot)
    if current["status"] in {"queued", "running"} or ai_service.dossier_hash(current) != digest:
        raise HTTPException(409, "As fontes mudaram durante a resposta. A síntese não foi guardada; atualize o painel.")
    db.add(AIReport(investigation_id=investigation_id, model=model, prompt_version=ai_service.dossier_prompt_version(snapshot), evidence_hash=digest, report=report))
    db.commit()
    return {"model": model, "report": report}

@router.get("/{investigation_id}/report")
def report(investigation_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    inv = owned(db, user, investigation_id)
    return Response(content=investigation_pdf(detail(inv)), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="websecai-{inv.id}.pdf"'})

@router.get("/{investigation_id}/comparison")
def compare(investigation_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    inv = owned(db, user, investigation_id)
    previous = db.query(Investigation).filter(Investigation.user_id == user.id, Investigation.domain == inv.domain, Investigation.kind == inv.kind, Investigation.is_demo == inv.is_demo, Investigation.created_at < inv.created_at, Investigation.status.in_(["completed", "partial"])).order_by(Investigation.created_at.desc()).first() if inv.kind == "domain" else None
    if previous is None:
        return {"previous_id": None, "added": [], "removed": [], "changes": [], "message": "Sem investigação anterior comparável."}
    def key(e):
        return (e.provider, e.category, e.source_url, e.title, e.meta.get("cve", ""))
    a, b = {key(e): e for e in previous.evidence if e.category != "kev_general" and not e.meta.get("not_returned_in_latest_success")}, {key(e): e for e in inv.evidence if e.category != "kev_general" and not e.meta.get("not_returned_in_latest_success")}
    return {"previous_id": previous.id, "added": [b[k].title for k in b.keys() - a.keys()], "removed": [a[k].title for k in a.keys() - b.keys()],
            "previous_at": previous.created_at.isoformat(), "current_at": inv.created_at.isoformat(),
            "changes": compare_posture(detail(previous), detail(inv)),
            "message": "Uma diferença de cobertura pode explicar alterações entre recolhas."}
