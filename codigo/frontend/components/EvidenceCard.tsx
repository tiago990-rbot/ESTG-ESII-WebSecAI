import EvidenceReviewForm from "./EvidenceReviewForm";
import { Investigation, Evidence, dateLabel, externalLink, statusLabel } from "@/lib/investigations";
import { categoryNames, evidenceDate, isExternalObservation, providerNames, relationNames, relationOf } from "@/lib/evidence-view";

export default function EvidenceCard({ entry, number, investigationId, onReviewed }: { entry: Evidence; number: number; investigationId?: string; onReviewed?: (data: Investigation) => void }) {
  const source = externalLink(entry.source_url);
  const relation = relationOf(entry);
  return <article className="evidenceItem wb-evidence" id={"evidence-" + entry.id} tabIndex={-1}>
    <div className="evidenceHeading"><span className="evidenceNumber">E{number}</span><div><span className="eyebrow">{providerNames[entry.provider] || entry.provider} · {categoryNames[entry.category] || entry.category}</span><h3>{entry.title}</h3></div></div>
    <div className="wb-tags"><span className={"wb-tag relation-" + relation}>{relationNames[relation]}</span><span className="wb-tag">{statusLabel(entry.confirmation)}</span></div>
    <p>{entry.description}</p>
    {entry.provider === "osint" && typeof entry.meta.publisher_host === "string" && <p className="muted smallNote">
      {entry.meta.publisher_group === "first_party" ? "Publicado no domínio consultado" : entry.meta.publisher_group === "public_authority" ? "Publicado por organismo oficial" : "Referência de terceiro"} · {entry.meta.publisher_host}
    </p>}
    {entry.meta.not_returned_in_latest_success ? <p className="notice">Recolha anterior: não voltou a ser devolvida na última consulta concluída. Não integra os resultados atuais nem comprova que a ameaça desapareceu.</p> : entry.meta.retained_from_earlier_attempt ? <p className="notice">Resultado anterior conservado: a última tentativa desta fonte falhou ou ficou incompleta. Verifica a data de consulta e a cobertura.</p> : null}
    {relation === "general" ? <p className="notice">Alerta geral: não foi associado ao alvo investigado.</p> : null}
    {relation === "product" ? <p className="notice">A versão e as condições da vulnerabilidade não foram confirmadas neste website.</p> : null}
    {relation === "review" && !isExternalObservation(entry) ? <p className="notice">Relação com a organização por verificar. {entry.meta.matched_by === "organization_name" ? "Coincidência apenas pelo nome; pode ser outra organização. O domínio do alvo não foi identificado nesta referência." : "Esta referência pode ser irrelevante."}</p> : null}
    <dl className="evidenceDates"><div><dt>Publicação</dt><dd>{dateLabel(entry.published_at)}</dd></div><div><dt>Incidente</dt><dd>{dateLabel(entry.event_at)}</dd></div><div><dt>Consulta</dt><dd>{dateLabel(evidenceDate(entry, "observed_at"))}</dd></div>
      {evidenceDate(entry, "scan_at") && <div><dt>{entry.category === "owner_observation" ? "Data do relatório" : "Data da observação na fonte"}</dt><dd>{dateLabel(evidenceDate(entry, "scan_at"))}</dd></div>}</dl>
    {typeof entry.meta.provider_queried_at === "string" ? <p className="muted smallNote">Consulta original ao fornecedor: {dateLabel(entry.meta.provider_queried_at)}. O resultado pode ter sido reutilizado da cache.</p> : null}
    {typeof entry.meta.catalog_added_at === "string" ? <p className="muted smallNote">Entrada no catálogo KEV: {entry.meta.catalog_added_at}. Esta data não é a do último ataque.</p> : null}
    {source ? <a className="sourceLink" href={source} target="_blank" rel="noopener noreferrer">Consultar fonte original ↗</a> : <span className="muted smallNote">Sem ligação externa associada.</span>}
    {investigationId && onReviewed ? <EvidenceReviewForm entry={entry} investigationId={investigationId} onReviewed={onReviewed} /> : null}
  </article>;
}
