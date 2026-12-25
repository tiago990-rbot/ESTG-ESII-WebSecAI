"use client";
import { useState } from "react";
import { Evidence, dateLabel } from "@/lib/investigations";
import { evidenceDate, TimelineField, providerNames, timelineEvidence, timelineNames } from "@/lib/evidence-view";

const otherDates: TimelineField[] = ["event_at", "published_at", "observed_at"];

export default function EvidenceTimeline({ entries, numberOf, onEvidence }: { entries: Evidence[]; numberOf: (id: string) => number; onEvidence: (id: string) => void }) {
  const [field, setField] = useState<TimelineField>("observed_at");
  const { dated, undated } = timelineEvidence(entries, field);
  return <section aria-labelledby="timeline-heading">
    <div className="sectionHeading"><h2 id="timeline-heading">Cronologia dos sinais</h2><label className="wb-selectLabel">Data a mostrar<select aria-label="Data a mostrar" className="input" value={field} onChange={(e) => setField(e.target.value as TimelineField)}>{Object.entries(timelineNames).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label></div>
    <p className="muted">Mais recentes primeiro. Escolhe a data do incidente, da publicação, da observação pública ou da consulta.</p>
    <div className="wb-timeline">{dated.map(({ entry }) => <article className="wb-timeEntry" key={entry.id}><div className="wb-timeDate"><span>{timelineNames[field]}</span><strong>{dateLabel(evidenceDate(entry, field))}</strong></div><button type="button" className="wb-timeCard" onClick={() => onEvidence(entry.id)}><span className="eyebrow">E{numberOf(entry.id)} · {providerNames[entry.provider] || entry.provider}</span><strong>{entry.title}</strong>{otherDates.filter(key => key !== field).map(key => <span className="muted smallNote" key={key}>{timelineNames[key]} · {evidenceDate(entry, key) ? dateLabel(evidenceDate(entry, key)) : "Por determinar"}</span>)}<span className="sourceLink">Abrir evidência →</span></button></article>)}</div>
    {!dated.length ? <div className="emptyState"><h3>Sem datas válidas neste eixo.</h3><p className="muted">As referências mantêm-se disponíveis abaixo. Não inferimos datas a partir de notícias ou de entradas num catálogo.</p></div> : null}
    {undated.length ? <details className="wb-disclosure" open><summary>{undated.length} referência(s) sem data de {timelineNames[field].toLocaleLowerCase("pt-PT")}</summary><div className="wb-undated">{undated.map((entry) => <button type="button" key={entry.id} onClick={() => onEvidence(entry.id)}><span className="evidenceNumber">E{numberOf(entry.id)}</span><span>{entry.title}</span><span aria-hidden="true">↗</span></button>)}</div></details> : null}
    {!entries.length ? <p className="muted">A cronologia de sinais aparece quando houver evidências relevantes para o domínio.</p> : null}
  </section>;
}
