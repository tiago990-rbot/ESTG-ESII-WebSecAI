"""Build an owner-scoped brief from saved observations and a linked Lab revision."""
from datetime import datetime, timezone
import re

from sqlalchemy.orm import object_session

from app.core.config import number
from app.models.lab import LabProject
from app.services import lab_service, passive_sources, providers, public_advisories
from app.services.intelligence import uncertain
from app.services.lab_input import scrub
from app.services.lab_scanners import cve_id

SEVERITY = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
KEV_URL = "https://www.cisa.gov/known-exploited-vulnerabilities-catalog"
EPSS_URL = "https://www.first.org/epss/"
CVE_LIMIT = 12


def linked_revision(inv):
    project_id = inv.options.get("lab_project_id")
    db = object_session(inv)
    if not project_id or db is None or inv.is_demo or inv.kind != "domain" or not lab_service.enabled():
        return None, []
    project = db.query(LabProject).filter_by(id=project_id, user_id=inv.user_id).first()
    if project is None:
        return None, []
    snapshot = lab_service.snapshot(db, project)
    findings = [
        finding for finding in snapshot["findings"]
        if finding["review"]["status"] not in {"fixed", "false_positive"}
    ]
    return project, sorted(findings, key=lambda finding: SEVERITY.get(finding["severity"], 99))


def finding_cves(finding):
    if finding["tool"] != "osv" or finding["origin"] != "scanner_import" or finding["retained_from_earlier_attempt"]:
        return []
    return sorted({cve for item in [finding["rule"], *finding.get("cves", [])] if (cve := cve_id(item))})


def requested_cves(findings):
    return sorted({cve for finding in findings for cve in finding_cves(finding)})[:CVE_LIMIT]


def lookup_epss(cves):
    limit = min(number("POSTURE_EPSS_DAILY_LIMIT", 10), 50)
    if not limit:
        return providers.Result("not_configured", "FIRST EPSS está desativado nesta instalação.")

    def request():
        providers.reserve("epss", limit, daily=True)
        providers.reserve("epss_minute", 1, minute=True)
        payload = providers.json_request(
            "GET", "https://api.first.org/data/v1/epss", params={"cve": ",".join(cves)},
        )
        rows = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise providers.SourceError("error", "A FIRST não devolveu os dados EPSS esperados.")
        results = []
        for row in rows[:CVE_LIMIT]:
            if not isinstance(row, dict) or row.get("cve") not in cves:
                continue
            date = providers.publication_date(row.get("date"))
            try:
                score = float(row["epss"])
            except (KeyError, TypeError, ValueError):
                continue
            if date and 0 <= score <= 1:
                results.append({"cve": row["cve"], "score": score, "date": date[:10]})
        return providers.Result("success" if results else "no_results", "Consulta ao FIRST EPSS concluída.", [
            {"meta": row} for row in results
        ])

    return passive_sources.cached("posture_epss", ",".join(cves), request, ttl=3600)


def lookup_kev(cves):
    data, _, checked_at = providers.kev_catalog()
    matches = [
        {"cve": row["cveID"], "date": (providers.publication_date(row.get("dateAdded")) or "")[:10]}
        for row in data["vulnerabilities"] if isinstance(row, dict) and row.get("cveID") in cves
    ]
    return providers.Result(
        "success" if matches else "no_results", "CISA KEV · catálogo obtido em " + checked_at[:10] + ".",
        [{"meta": row} for row in matches],
    )


def exploitation_snapshot(project_id, cves):
    sources, matches = [], {}
    for name, lookup in (("kev", lookup_kev), ("epss", lookup_epss), ("cert_eu", public_advisories.lookup)):
        result = providers.guarded(lookup, cves)
        sources.append({"source": name, "status": result.status, "message": result.message})
        matches[name] = {entry["meta"]["cve"]: entry["meta"] for entry in result.evidence}
    return {
        "project_id": project_id, "cves": cves, "matches": matches, "sources": sources,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


def lab_brief(inv, evidence, runs):
    project, findings = linked_revision(inv)
    cves = requested_cves(findings)
    saved = inv.options.get("exploitation_context") or {}
    context = saved if project and saved.get("project_id") == project.id and saved.get("cves") == cves else {}
    matches = context.get("matches", {})
    kev = matches.get("kev", {})
    epss = matches.get("epss", {})
    advisories = matches.get("cert_eu", {})
    retained = context.get("retained", {})
    additional, actions = [], []

    def add_action(rank, title, reason, validation, refs, finding_id=None):
        actions.append((rank, {
            "title": title, "reason": reason, "validation": validation,
            "evidence_ids": refs, "finding_id": finding_id,
        }))

    for finding in findings:
        if finding["retained_from_earlier_attempt"] or finding["origin"] != "scanner_import":
            continue
        tool = finding["tool"]
        ref = "lab-" + project.id + "-" + finding["id"]
        title = scrub(finding["title"])[:115]
        description = "Resultado importado na revisão associada."
        related = finding_cves(finding)
        malicious_package = re.fullmatch(r"MAL-[0-9]{4}-[0-9]{1,12}", finding["rule"]) if tool == "osv" else None
        if malicious_package:
            advisory_id = malicious_package.group()
            advisory_ref = ref + "-malicious-package"
            description = "A revisão importada pelo Lab referencia " + advisory_id + ", um aviso de pacote malicioso no OSV. Confirma o pacote e a versão instalada."
            additional.append(lab_evidence(advisory_ref, "osv", "Pacote malicioso · " + advisory_id,
                                          "Conferir o pacote e as versões referenciadas no aviso original.",
                                          project.created_at.isoformat(), "https://osv.dev/vulnerability/" + advisory_id))
            additional.append(lab_evidence(ref, "lab", title, description, project.created_at.isoformat()))
            add_action((-1, 0, title), "Investigar pacote malicioso · " + title, description,
                       "Confirmar o pacote e a versão. Se estiver afetado, substituí-lo e repetir a análise de dependências.",
                       [ref, advisory_ref], finding["id"])
            continue
        if tool == "osv":
            package = finding.get("dependency") or {}
            name, version = package.get("name"), package.get("version")
            if name and version:
                description += " Dependência " + name + ", versão observada no relatório " + version + "."
            if related:
                description += " CVE associada: " + ", ".join(related) + "."
            found = [cve for cve in related if cve in kev]
            scored = max((epss[cve] for cve in related if cve in epss), key=lambda row: row["score"], default=None)
            refs = [ref]
            for cve in found:
                date = kev[cve].get("date")
                description += f" O CISA KEV regista exploração conhecida de {cve}" + (f" (entrada no catálogo em {date})" if date else "") + "."
            if found:
                kev_ref = ref + "-kev"
                refs.append(kev_ref)
                if "kev" in retained:
                    description += " O resultado KEV foi conservado de uma consulta anterior."
                additional.append(lab_evidence(kev_ref, "kev", "Exploração conhecida · " + ", ".join(found),
                                              "O catálogo regista exploração da CVE em sistemas reais. A data de entrada é a do catálogo.",
                                              retained.get("kev", context["checked_at"]), KEV_URL, confirmation="known_exploited"))
            if scored:
                epss_ref = ref + "-epss"
                refs.append(epss_ref)
                score = f'{scored["score"] * 100:.2f}'.replace(".", ",") + "%"
                description += f' FIRST EPSS para {scored["cve"]}: {score} em {scored["date"]} (estimativa a 30 dias).'
                if "epss" in retained:
                    description += " O resultado EPSS foi conservado de uma consulta anterior."
                additional.append(lab_evidence(epss_ref, "epss", f'FIRST EPSS · {scored["cve"]}',
                                              f"Probabilidade estimada de exploração nos próximos 30 dias: {score}. Data do score: {scored['date']}.",
                                              retained.get("epss", context["checked_at"]), EPSS_URL))
            advisory = next((advisories[cve] for cve in related if cve in advisories), None)
            if advisory:
                advisory_ref = ref + "-cert-eu"
                refs.append(advisory_ref)
                description += f' O CERT-EU publicou um aviso sobre {advisory["cve"]}.'
                if "cert_eu" in retained:
                    description += " O aviso foi conservado de uma consulta anterior."
                additional.append(lab_evidence(
                    advisory_ref, "cert_eu", "Aviso CERT-EU · " + advisory["cve"],
                    "Consultar as versões afetadas e a mitigação no aviso oficial.",
                    retained.get("cert_eu", context["checked_at"]), advisory["url"], published=advisory["date"],
                ))
            description += " Confirma que a revisão corresponde à aplicação publicada."
            add_action((0 if found else 2, -(scored["score"] if scored else 0), title),
                       ("Priorizar a atualização de " if found else "Rever a dependência ") + title,
                       description, "Confirmar a versão instalada, atualizar para uma versão corrigida e repetir a análise de dependências.",
                       refs, finding["id"])
        elif finding["severity"] in {"critical", "high", "medium"}:
            description += " A presença e o impacto no serviço publicado continuam por confirmar."
            add_action((1 if tool == "gitleaks" else 3, SEVERITY[finding["severity"]], title),
                       "Validar " + title, description,
                       "Rever com o responsável da aplicação, aplicar a correção adequada e repetir a análise estática.",
                       [ref], finding["id"])
        else:
            continue
        additional.append(lab_evidence(ref, "lab", title, description, project.created_at.isoformat()))

    current_technical = any(run["provider"] == "technical" and run["status"] == "success" for run in runs)
    for entry in evidence:
        severity = entry["meta"].get("severity")
        if entry["provider"] == "technical" and current_technical and severity in {"critical", "high", "medium", "low"}:
            description = entry["description"]
            reason, _, recommendation = description.partition(" Recomendação: ")
            add_action((1 if severity in {"critical", "high"} else 3, SEVERITY[severity], entry["title"]),
                       recommendation or ("Rever " + entry["title"]), reason,
                       "Repetir a medição e confirmar que o resultado já cumpre a configuração esperada.", [entry["id"]])
        elif entry["provider"] in {"urlhaus", "hibp_catalog", "exposure", "osint", "threatfox"} and not entry["meta"].get("retained_from_earlier_attempt"):
            review = entry.get("review") or {}
            if review.get("is_current") and (review.get("status") == "contested" or review.get("identity_status") == "does_not_match"):
                continue
            label = "Validar a referência na fonte original" if uncertain(entry) else "Rever o sinal com o responsável da aplicação"
            add_action((1 if entry["provider"] in {"urlhaus", "threatfox"} else 4, 0, entry["id"]), label,
                       entry["description"], "Conferir o domínio, a data e o âmbito na fonte e registar a confirmação ou a divergência.",
                       [entry["id"]])

    actions.sort(key=lambda action: action[0])
    priorities = [dict(action, priority=f"P{index}") for index, (_, action) in enumerate(actions[:3], 1)]
    # Only Lab evidence used in these priorities enters the dossier or the model.
    selected = {ref for action in priorities for ref in action["evidence_ids"]}
    lab_evidence_subset = [entry for entry in additional if entry["id"] in selected]
    return {
        "project": {"id": project.id, "revision": scrub(project.revision)} if project else None,
        "priorities": priorities, "cve_count": len(cves), "exploitation": context.get("sources", []),
        "exploitation_checked_at": context.get("checked_at"), "retained_sources": sorted(retained),
    }, lab_evidence_subset


def lab_evidence(identifier, provider, title, description, observed, url="", confirmation="reported", published=None):
    return {
        "id": identifier, "provider": provider, "category": "lab_vulnerability_context",
        "title": title, "description": description, "source_url": url, "confirmation": confirmation,
        "published_at": published, "event_at": None, "observed_at": observed,
        "meta": {"scope": "linked_lab_revision", "relevance": "product_candidate_version_unconfirmed"},
    }
