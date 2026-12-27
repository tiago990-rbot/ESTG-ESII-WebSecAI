"use client";
import Link from "next/link";
import dynamic from "next/dynamic";
import { FormEvent, KeyboardEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { investigations, downloadInvestigation, Investigation, Evidence, Claim, Comparison, DomainPriority, dateLabel, statusLabel, errorMessage } from "@/lib/investigations";
import { isExternalObservation, providerNames } from "@/lib/evidence-view";
import EvidenceCard from "./EvidenceCard";
import ExternalObservationForm from "./ExternalObservationForm";
import EvidenceTimeline from "./EvidenceTimeline";
import IntelligenceBrief from "./IntelligenceBrief";
import DomainLabPanel from "./DomainLabPanel";
import TlsMeasurements from "./TlsMeasurements";
import HeaderAssessments from "./HeaderAssessments";
import { CookieMeasurements, HttpMeasurements } from "./HttpMeasurements";

const EvidenceGraph = dynamic(() => import("./EvidenceGraph"), { ssr: false, loading: () => <p role="status" className="muted">A construir o mapa de proveniência…</p> });
const sourceNames = new Set(["urlhaus", "osint", "exposure", "hibp_catalog", "urlscan", "google_safe_browsing", "threatfox", "sec_edgar"]);
const severityNames: Record<string, string> = { critical: "Crítica", high: "Elevada", medium: "Moderada", low: "Baixa" };
const severityOrder: Record<string, number> = { critical: 0, high: 1, medium: 2, low: 3, info: 4 };
const views = [
  ["overview", "Prioridades"], ["evidence", "Threat Intelligence"], ["timeline", "Cronologia"],
  ["changes", "Comparar"], ["ai", "Síntese IA"], ["sources", "Cobertura"],
] as const;
type View = typeof views[number][0];

function Citations({ ids, evidence, onEvidence }: { ids: string[]; evidence: Evidence[]; onEvidence: (id: string) => void }) {
  return <div className="citationLinks">{ids.map((id) => {
    const index = evidence.findIndex((entry) => entry.id === id);
    return index < 0 ? <span key={id} className="muted smallNote">Referência anterior indisponível</span> : <a key={id} href={"#evidence-" + id} onClick={(event) => { event.preventDefault(); onEvidence(id); }}>E{index + 1}</a>;
  })}</div>;
}
function Claims({ claims, evidence, onEvidence }: { claims: Claim[]; evidence: Evidence[]; onEvidence: (id: string) => void }) {
  return <ul className="claimList">{claims.map((claim, index) => <li key={index}><p>{claim.text}</p><Citations ids={claim.evidence_ids} evidence={evidence} onEvidence={onEvidence} /></li>)}</ul>;
}

export default function InvestigationDetail({ id }: { id: string }) {
  const router = useRouter();
  const [data, setData] = useState<Investigation | null>(null);
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [question, setQuestion] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const [view, setView] = useState<View>("overview");
  const [archiveOpen, setArchiveOpen] = useState(false);
  const [pendingEvidence, setPendingEvidence] = useState("");
  const [mapPriority, setMapPriority] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let active = true;
    async function refresh() {
      try {
        const result = await investigations.get(id, controller.signal);
        if (!active) return;
        setData(result);
        if (["queued", "running"].includes(result.status)) timer = setTimeout(refresh, 1500);
        else {
          const previous = await investigations.compare(id);
          if (active) setComparison(previous);
        }
      } catch (e) { if (active && !controller.signal.aborted) setError(errorMessage(e)); }
    }
    void refresh();
    return () => { active = false; controller.abort(); if (timer) clearTimeout(timer); };
  }, [id, refreshKey]);

  useEffect(() => {
    if (!data?.id || !window.location.hash.startsWith("#evidence-")) return;
    const entryId = window.location.hash.slice("#evidence-".length);
    const isThreat = data.threat_evidence_ids?.includes(entryId) || data.evidence.some(entry => entry.id === entryId && isExternalObservation(entry));
    setView(isThreat ? "evidence" : "sources");
    setArchiveOpen(!isThreat);
    setPendingEvidence(entryId);
  }, [data?.id]);

  useEffect(() => {
    if (!pendingEvidence || (view !== "evidence" && view !== "sources")) return;
    const frame = requestAnimationFrame(() => {
      const element = document.getElementById("evidence-" + pendingEvidence);
      if (element) {
        element.scrollIntoView({ block: "center" });
        element.focus({ preventScroll: true });
      }
      setPendingEvidence("");
    });
    return () => cancelAnimationFrame(frame);
  }, [pendingEvidence, view]);

  function revealEvidence(entryId: string) {
    const isThreat = data?.threat_evidence_ids?.includes(entryId) || data?.evidence.some(entry => entry.id === entryId && isExternalObservation(entry));
    setView(isThreat ? "evidence" : "sources");
    setArchiveOpen(!isThreat);
    setPendingEvidence(entryId);
    window.history.replaceState(null, "", "#evidence-" + encodeURIComponent(entryId));
  }
  function changeView(next: View) {
    setView(next);
    if (window.location.hash) window.history.replaceState(null, "", window.location.pathname + window.location.search);
  }
  function tabKey(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    let next = index;
    if (event.key === "ArrowRight") next = (index + 1) % views.length;
    else if (event.key === "ArrowLeft") next = (index + views.length - 1) % views.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = views.length - 1;
    else return;
    event.preventDefault(); changeView(views[next][0]);
    document.getElementById("tab-" + views[next][0])?.focus();
  }
  async function download() {
    setError(""); setDownloading(true);
    try { await downloadInvestigation(id); } catch (e) { setError(errorMessage(e)); } finally { setDownloading(false); }
  }
  async function ask(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError("");
    try { await investigations.ask(id, question); setQuestion(""); setData(await investigations.get(id)); }
    catch (e) { setError(errorMessage(e)); } finally { setBusy(false); }
  }
  async function retry(provider: string) {
    const authorized = provider === "technical" ? window.confirm("Confirmo que este website é meu ou tenho autorização para repetir os pedidos técnicos.") : false;
    if (provider === "technical" && !authorized) return;
    setBusy(true); setError("");
    try {
      await investigations.retry(id, provider, authorized); setComparison(null);
      setData((current) => current ? { ...current, status: "queued", retryable_providers: [] } : current);
    } catch (e) { setError(errorMessage(e)); }
    finally { setBusy(false); setRefreshKey((key) => key + 1); }
  }
  async function refreshPriorities() {
    setBusy(true); setError("");
    try {
      const snapshot = await investigations.refreshPriorities(id);
      setData(current => ({ ...snapshot, provider_availability: current?.provider_availability, domain_history: current?.domain_history }));
    } catch (e) { setError(errorMessage(e)); }
    finally { setBusy(false); }
  }
  async function remove() {
    if (!window.confirm("Remover esta investigação e os seus resultados?")) return;
    setBusy(true);
    try { await investigations.remove(id); router.push("/investigations"); }
    catch (e) { setError(errorMessage(e)); setBusy(false); }
  }
  if (!data) return <main className="container"><p role="status">{error || "A carregar análise…"}</p><Link href="/investigations">Voltar às análises</Link></main>;

  const running = ["queued", "running"].includes(data.status);
  const latest = data.reports.at(-1);
  const allEvidence = [...data.evidence, ...data.previous_evidence];
  const threatIds = new Set(data.threat_evidence_ids ?? []);
  const signals = data.evidence.filter(entry => threatIds.has(entry.id));
  const observations = data.evidence.filter(isExternalObservation);
  const observationIds = new Set(observations.map(entry => entry.id));
  const otherEvidence = allEvidence.filter(entry => !threatIds.has(entry.id) && !observationIds.has(entry.id));
  const chronology = [...signals, ...observations];
  const numberOf = (entryId: string) => allEvidence.findIndex(entry => entry.id === entryId) + 1;
  const sourceRuns = data.runs.filter(run => sourceNames.has(run.provider) && run.status !== "not_requested");
  const consulted = sourceRuns.filter(run => ["success", "no_results", "demo"].includes(run.status)).length;
  const partialSources = sourceRuns.filter(run => run.status === "partial").length;
  const aiAvailability = data.provider_availability?.ai;
  const aiRun = data.runs.find(run => run.provider === "ai");
  const canRetryAi = !running && !data.is_demo && data.retryable_providers.includes("ai");
  const canAsk = aiAvailability?.ready !== false && !running && !data.is_demo && latest?.is_current && aiRun?.status === "success";
  const findings = [...(data.technical?.findings ?? [])].sort((a, b) => (severityOrder[a.severity] ?? 9) - (severityOrder[b.severity] ?? 9));
  const technicalRun = data.runs.find(run => run.provider === "technical");
  const activeAlerts = findings.filter(finding => finding.severity !== "info");
  const changes = comparison?.changes ?? [];
  const brief = data.brief;
  const selectedPriority = brief?.priorities.find(priority => priority.priority === mapPriority);
  const mapEntries = selectedPriority
    ? data.evidence.filter(entry => selectedPriority.evidence_ids.includes(entry.id))
    : chronology;
  const labLink = (priority: DomainPriority) => brief?.project && priority.finding_id
    ? "/security-lab/" + brief.project.id + "#finding-" + priority.finding_id
    : null;
  function reviewed(updated: Investigation) {
    setData(current => ({ ...updated, provider_availability: current?.provider_availability, domain_history: current?.domain_history }));
  }

  return (
    <main className="container investigationDetail wb-dossier">
      <Link className="backLink muted" href="/investigations">← Análises de aplicações</Link>
      {data.is_demo && <p className="notice" role="note">Registo de demonstração com dados fictícios.</p>}
      <header className="workspaceHeading wb-dossierHeader">
        <div>
          <h1>{data.domain || "Investigação arquivada"}</h1>
          <p className="muted">{dateLabel(data.created_at)} · {statusLabel(data.status)}</p>
        </div>
        <div className="actions">
          <button type="button" className="btn" disabled={downloading} onClick={() => void download()}>{downloading ? "A exportar…" : "Exportar PDF"}</button>
          {!running && <button type="button" className="linkButton" disabled={busy} onClick={() => void remove()}>Remover</button>}
        </div>
      </header>
      {error && <p role="alert" className="error">{error}</p>}
      <div className="wb-tabbar" role="tablist" aria-label="Vistas do dossiê">
        {views.map(([key, label], index) => (
          <button type="button" role="tab" id={"tab-" + key} key={key} aria-controls={"panel-" + key} aria-selected={view === key} tabIndex={view === key ? 0 : -1} onClick={() => changeView(key)} onKeyDown={event => tabKey(event, index)}>{label}</button>
        ))}
      </div>
      <section className="wb-view" role="tabpanel" id={"panel-" + view} aria-labelledby={"tab-" + view} tabIndex={0}>
        {view === "overview" && (
          <div className="wb-stack">
            <section className="card">
              <h2>O que merece atenção</h2>
              {running && <p role="status">A recolher resultados. O dossiê atualiza à medida que chegam.</p>}
              {technicalRun && !["success", "demo", "not_requested"].includes(technicalRun.status) && <p className="notice">{technicalRun.message}</p>}
              {!running && data.retryable_providers.includes("technical") && <button className="btn" type="button" disabled={busy} onClick={() => void retry("technical")}>Repetir análise técnica</button>}
              {brief?.priorities.map(priority => (
                <div className="technicalFinding" key={priority.priority}>
                  <span className="wb-tag">{priority.priority}</span>
                  <h3>{priority.title}</h3>
                  <p>{priority.reason}</p>
                  <p className="muted"><strong>Como confirmar a correção</strong> · {priority.validation}</p>
                  <Citations ids={priority.evidence_ids} evidence={allEvidence} onEvidence={revealEvidence} />
                  <div className="actions">
                    <button type="button" className="linkButton" onClick={() => { setMapPriority(priority.priority); changeView("timeline"); }}>Seguir evidências no mapa →</button>
                    {labLink(priority) && <Link className="sourceLink" href={labLink(priority)!}>Abrir achado no Lab →</Link>}
                  </div>
                </div>
              ))}
              {!brief && activeAlerts.slice(0, 3).map((finding, index) => (
                <div className="technicalFinding" key={index}>
                  <span className={"badge " + finding.severity}>{severityNames[finding.severity] || finding.severity}</span>
                  <h3>{finding.title}</h3>
                  <p>{finding.recommendation}</p>
                </div>
              ))}
              {(brief ? brief.priorities.length === 0 : activeAlerts.length === 0) && !running && <p className="muted">Sem ações prioritárias sustentadas pelas evidências disponíveis.</p>}
              <p>{signals.length ? `${signals.length} sinal(is) externo(s) relevante(s).` : consulted + partialSources > 0 ? "Sem sinais relevantes nas consultas efetuadas." : "A cobertura das fontes externas está por confirmar."}</p>
              <button type="button" className="btn" onClick={() => changeView("evidence")}>Ver Threat Intelligence</button>
            </section>
            {data.technical && (
              <section className="card">
                <div className="sectionHeading"><h2>Análise técnica</h2><strong className="wb-score">{data.technical.score}<span>/100</span></strong></div>
                <p>{data.technical.summary}</p>
                <TlsMeasurements value={data.technical.details?.tls} />
                <details className="wb-disclosure">
                  <summary>HTTP / HTTPS</summary>
                  <HttpMeasurements http={data.technical.details?.http} />
                </details>
                <details className="wb-disclosure">
                  <summary>Cabeçalhos de segurança</summary>
                  <HeaderAssessments http={data.technical.details?.http} />
                </details>
                <details className="wb-disclosure">
                  <summary>Cookies</summary>
                  <CookieMeasurements http={data.technical.details?.http} />
                </details>
                <details className="wb-disclosure">
                  <summary>Ver resultados técnicos</summary>
                  {findings.map((finding, index) => <div className="technicalFinding" key={index}><h3>{finding.title}</h3><p>{finding.description}</p><p className="muted">{finding.recommendation}</p></div>)}
                </details>
              </section>
            )}
            {data.kind === "domain" && !data.is_demo && <DomainLabPanel key={id} id={id} onEvidence={revealEvidence} onChanged={() => setRefreshKey(key => key + 1)} />}
            {!!brief?.cve_count && <section className="card">
              <h2>Exploração e avisos das dependências</h2>
              <p>{brief.cve_count} CVE(s) da revisão {brief.project?.revision}. A consulta usa os identificadores públicos das falhas.</p>
              {brief.exploitation_checked_at && <p className="muted">Última consulta · {dateLabel(brief.exploitation_checked_at)}</p>}
              <ul className="wb-readableList">{brief.exploitation.map(source => (
                <li key={source.source}><strong>{providerNames[source.source] || source.source}</strong> · {statusLabel(source.status)}{brief.retained_sources.includes(source.source) ? " · Resultados anteriores preservados" : ""}<p className="muted">{source.message}</p></li>
              ))}</ul>
              <button type="button" className="btn" disabled={busy || running} onClick={() => void refreshPriorities()}>{busy ? "A consultar…" : "Consultar CISA KEV, FIRST EPSS e CERT-EU"}</button>
            </section>}
          </div>
        )}

        {view === "evidence" && (
          <div className="wb-stack">
            <section className="card">
              <h2>Threat Intelligence do domínio</h2>
              <p className="muted">{consulted} de {sourceRuns.length} fontes de ameaça consultadas{partialSources ? ` · ${partialSources} parcial(is)` : ""}.</p>
              {!signals.length && <p>{running ? "A procurar sinais ligados ao domínio…" : consulted + partialSources > 0 ? "A pesquisa não devolveu sinais relevantes para mostrar. Verifica os estados das fontes em Cobertura." : "Ainda não há consultas de fontes com resultados ou cobertura confirmada."}</p>}
              <button className="linkButton" type="button" onClick={() => changeView("sources")}>Ver consultas e cobertura</button>
            </section>
            <div className="wb-evidenceList">
              {signals.map(entry => <EvidenceCard key={entry.id} entry={entry} number={numberOf(entry.id)} investigationId={!running ? id : undefined} onReviewed={reviewed} />)}
            </div>
            {observations.length > 0 && <section className="wb-evidenceList">
              <h2>Relatórios e observações do domínio</h2>
              {observations.map(entry => <EvidenceCard key={entry.id} entry={entry} number={numberOf(entry.id)}
                investigationId={!running && entry.category === "owner_observation" ? id : undefined} onReviewed={reviewed} />)}
            </section>}
            {!data.is_demo && data.kind === "domain" && !running && <ExternalObservationForm id={id} onSaved={reviewed} />}
          </div>
        )}

        {view === "timeline" && (
          <div className="wb-stack">
            <section className="card">
              <h2>Recolhas deste domínio</h2>
              <ol className="wb-readableList">
                {(data.domain_history ?? [{ id, created_at: data.created_at, status: data.status }]).map(row => (
                  <li key={row.id}>{row.id === id ? <strong>{dateLabel(row.created_at)} · atual</strong> : <Link href={"/investigations/" + row.id}>{dateLabel(row.created_at)}</Link>} · {statusLabel(row.status)}</li>
                ))}
              </ol>
            </section>
            <EvidenceTimeline entries={chronology} numberOf={numberOf} onEvidence={revealEvidence} />
            {(chronology.length > 0 || !!brief?.priorities.length) && <details className="wb-disclosure" open={!!selectedPriority}>
              <summary>Mapa de proveniência dos sinais</summary>
              {!!brief?.priorities.length && <label className="wb-selectLabel">Evidências da prioridade<select className="input" value={selectedPriority?.priority || ""} onChange={event => setMapPriority(event.target.value)}>
                <option value="">Sinais e observações públicas</option>{brief.priorities.map(priority => <option value={priority.priority} key={priority.priority}>{priority.priority} · {priority.title}</option>)}
              </select></label>}
              {selectedPriority && labLink(selectedPriority) && <Link className="sourceLink" href={labLink(selectedPriority)!}>Abrir achado no Lab →</Link>}
              <EvidenceGraph target={data.domain} entries={mapEntries} numberOf={numberOf} onEvidence={revealEvidence} />
            </details>}
          </div>
        )}

        {view === "changes" && (
          <section className="card">
            <h2>O que mudou desde a última análise?</h2>
            <p className="muted">{comparison?.message || (running ? "A comparação estará disponível após a recolha." : "A carregar comparação…")}</p>
            {comparison?.previous_id && (
              <>
                <p><Link className="sourceLink" href={"/investigations/" + comparison.previous_id}>Abrir análise anterior →</Link></p>
                {changes.length ? (
                  <table className="posture-diff">
                    <thead><tr><th scope="col">Verificação</th><th scope="col">Antes<small>{dateLabel(comparison.previous_at || null)}</small></th><th scope="col">Agora<small>{dateLabel(comparison.current_at || null)}</small></th></tr></thead>
                    <tbody>{changes.map(change => (
                      <tr key={change.group + change.id}>
                        <th scope="row"><small>{change.group}</small>{providerNames[change.label] || change.label}</th>
                        <td>{change.before ? statusLabel(change.before) : "Sem dados comparáveis"}</td>
                        <td>{change.after ? statusLabel(change.after) : "Sem dados comparáveis"}</td>
                      </tr>
                    ))}</tbody>
                  </table>
                ) : <p className="muted">Sem diferenças nas verificações e fontes comparadas.</p>}
              </>
            )}
          </section>
        )}

        {view === "ai" && (
          <section className="card aiSection">
            <h2>Síntese com IA</h2>
            <p className="muted">{brief ? "A IA seleciona o tópico mais relevante. O WebSecAI fundamenta a resposta nas medições, sinais e prioridades guardadas." : "A IA interpreta as medições e os sinais guardados nesta recolha."}</p>
            {aiAvailability?.ready === false && (
              <div className="notice">
                <strong>Pedidos de IA bloqueados</strong>
                <ul className="wb-readableList">{aiAvailability.blocks.map(block => <li key={block.code + block.message}>{block.message}{block.reset_at && ` Renovação prevista em ${dateLabel(block.reset_at)}.`}</li>)}</ul>
                <Link className="sourceLink" href="/usage">Ver limites da instalação</Link>
              </div>
            )}
            {aiRun && <p className="muted">{aiRun.message}</p>}
            {canRetryAi && <button className="btn primary" type="button" disabled={busy || aiAvailability?.ready === false} onClick={() => void retry("ai")}>Gerar síntese</button>}
            {!latest && !running && !data.retryable_providers.includes("ai") && <p className="muted">A síntese precisa de medições ou sinais ligados ao domínio.</p>}
            {latest && (
              <details className="wb-disclosure" open={latest.is_current && !!data.posture_focused}>
                <summary>{latest.is_current ? "Síntese guardada" : "Síntese anterior à recolha atual"}</summary>
                <p className="summaryText">{latest.report.summary}</p>
                {latest.report.intelligence ? <IntelligenceBrief analysis={latest.report.intelligence} evidence={allEvidence} onEvidence={revealEvidence} /> : <>
                  <h3>Observações</h3><Claims claims={latest.report.observations} evidence={allEvidence} onEvidence={revealEvidence} />
                  <h3>Ações sugeridas</h3><Claims claims={latest.report.recommendations} evidence={allEvidence} onEvidence={revealEvidence} />
                </>}
                <h3>Limitações</h3>
                <ul className="muted wb-readableList">{latest.report.limitations.map((limit, index) => <li key={index}>{limit}</li>)}</ul>
              </details>
            )}
            {canAsk && (
              <form className="form questionForm" onSubmit={ask}>
                <label htmlFor="question">Pergunta sobre estas evidências</label>
                <input id="question" className="input" value={question} onChange={event => setQuestion(event.target.value)} minLength={5} maxLength={500} required placeholder="O que devo verificar primeiro?" />
                <button className="btn" disabled={busy} type="submit">Perguntar à IA</button>
              </form>
            )}
          </section>
        )}

        {view === "sources" && (
          <section className="card">
            <h2>Cobertura das fontes de ameaça</h2>
            <p>{consulted} de {sourceRuns.length} consultas completas{partialSources ? ` · ${partialSources} parcial(is)` : ""} · {signals.length} sinal(is) relevante(s) · {observations.length} relatório(s) ou observação(ões). Uma consulta sem correspondências também pode estar completa.</p>
            {sourceRuns.length === 0 && <p className="muted">Ainda não há consultas registadas para este domínio.</p>}
            <div className="runList">
              {sourceRuns.map(run => (
                <div className="runItem" key={run.provider}>
                  <div>
                    <strong>{providerNames[run.provider] || run.provider}</strong>
                    <p>{run.message}</p>
                    {data.provider_availability?.[run.provider]?.ready === false &&
                      data.provider_availability[run.provider].blocked_reasons.join(" ") !== run.message &&
                      <p className="muted smallNote">{data.provider_availability[run.provider].blocked_reasons.join(" ")}</p>}
                  </div>
                  <div className="runActions">
                    <span className="status neutral">{statusLabel(run.status)}</span>
                    {!running && data.retryable_providers.includes(run.provider) && <button type="button" className="btn" disabled={busy || data.provider_availability?.[run.provider]?.ready === false} onClick={() => void retry(run.provider)}>Repetir consulta</button>}
                  </div>
                </div>
              ))}
            </div>
            <details className="wb-disclosure"><summary>Para que serve o contexto global?</summary><p>O catálogo CISA KEV lista vulnerabilidades com exploração conhecida. Serve para priorizar correções quando há correspondência com uma dependência ou versão da aplicação. Essa correspondência exige evidência da versão afetada.</p></details>
            {otherEvidence.length > 0 && (
              <details className="wb-disclosure" open={archiveOpen} onToggle={event => setArchiveOpen(event.currentTarget.open)}>
                <summary>Registos técnicos e arquivo</summary>
                <p className="muted">Medições técnicas e referências guardadas para consulta de citações e análises anteriores.</p>
                {otherEvidence.map(entry => <EvidenceCard key={entry.id} entry={entry} number={numberOf(entry.id)} investigationId={!running ? id : undefined} onReviewed={reviewed} />)}
              </details>
            )}
            <Link className="sourceLink" href="/usage">Consultar configuração e limites →</Link>
          </section>
        )}
      </section>
    </main>
  );
}
