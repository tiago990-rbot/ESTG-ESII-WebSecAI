"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { dateLabel, errorMessage, investigations, LinkedLab } from "@/lib/investigations";
import { lab, LabListItem } from "@/lib/lab";

export default function DomainLabPanel({ id, onEvidence, onChanged }: { id: string; onEvidence: (id: string) => void; onChanged: () => void }) {
  const [linked, setLinked] = useState<LinkedLab | null>(null);
  const [choices, setChoices] = useState<LabListItem[] | null>(null);
  const [selection, setSelection] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    investigations.linkedLab(id, controller.signal).then(setLinked)
      .catch(reason => { if (!controller.signal.aborted) setError(errorMessage(reason)); });
    return () => controller.abort();
  }, [id]);

  async function choose() {
    setError("");
    setBusy(true);
    try {
      setChoices(await lab.list());
      setSelection(linked?.project?.id || "");
    } catch (reason) { setError(errorMessage(reason)); }
    finally { setBusy(false); }
  }

  async function save() {
    setError("");
    setBusy(true);
    try {
      await investigations.linkLab(id, selection || null);
      onChanged();
      setLinked(await investigations.linkedLab(id));
      setChoices(null);
    } catch (reason) { setError(errorMessage(reason)); }
    finally { setBusy(false); }
  }

  const project = linked?.project;
  const link = project ? "/security-lab/" + project.id : "/security-lab";
  return (
    <section className="card">
      <h2>Security Lab</h2>
      {error && <p className="error" role="alert">{error}</p>}
      {project ? (
        <>
          <p><strong>{project.name}</strong> · {project.revision}</p>
          <p className="muted">{dateLabel(project.created_at)} · {project.finding_count} resultado(s) sem resolução registada</p>
          <ul className="wb-readableList">
            {project.findings.map(finding => (
              <li key={finding.id}>
                <Link href={link + "#finding-" + finding.id}>{finding.title}</Link>
                <span className="muted"> · {finding.tool}{finding.origin === "ai_hypothesis" ? " · hipótese por validar" : ""}{finding.retained_from_earlier_attempt ? " · recolha anterior" : ""}</span>
              </li>
            ))}
          </ul>
          {linked?.relations.map(relation => (
            <div className="notice" key={relation.evidence_id}>
              <strong>{relation.title}</strong><p>{relation.text}</p>
              <div className="actions">
                <button className="linkButton" type="button" onClick={() => onEvidence(relation.evidence_id)}>Ver registo de exposição</button>
                <Link href={link + "#finding-" + relation.finding_id}>Ver resultado de código</Link>
              </div>
            </div>
          ))}
          {linked?.relations.length === 0 && <p className="muted">Ainda não há uma relação sustentada entre a revisão de código e os sinais externos.</p>}
        </>
      ) : <p className="muted">{linked?.available === false ? "O Security Lab está indisponível neste dossiê." : "Associa uma revisão do código que corresponde à aplicação deste domínio."}</p>}
      <div className="actions">
        <Link className="sourceLink" href={link}>{project ? "Abrir revisão completa →" : "Como rever código no Security Lab →"}</Link>
        {linked?.available && choices === null && <button className="btn" type="button" disabled={busy} onClick={() => void choose()}>{project ? "Alterar associação" : "Associar revisão"}</button>}
      </div>
      {choices !== null && (
        <div className="form">
          <label>Revisão do código desta aplicação
            <select className="input" value={selection} onChange={event => setSelection(event.target.value)} disabled={busy}>
              <option value="">Sem revisão associada</option>
              {choices.map(item => <option value={item.id} key={item.id}>{item.name} · {item.revision}</option>)}
            </select>
          </label>
          <div className="actions">
            <button type="button" className="btn primary" disabled={busy} onClick={() => void save()}>Guardar associação</button>
            <button type="button" className="btn" disabled={busy} onClick={() => setChoices(null)}>Cancelar</button>
          </div>
        </div>
      )}
    </section>
  );
}
