"use client";

import { FormEvent, useState } from "react";
import { errorMessage, Investigation, investigations, ObservationInput } from "@/lib/investigations";

export default function ExternalObservationForm({ id, onSaved }: { id: string; onSaved: (data: Investigation) => void }) {
  const [provider, setProvider] = useState<ObservationInput["provider"]>("search_console");
  const [finding, setFinding] = useState<ObservationInput["finding"]>("security_issue");
  const [date, setDate] = useState("");
  const [scope, setScope] = useState(false);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!scope || busy) return;
    setBusy(true);
    setStatus("");
    try {
      const data = await investigations.recordObservation(id, { provider, finding, date, confirmed_scope: true });
      onSaved(data);
      setScope(false);
      setStatus("Observação guardada no dossiê.");
    } catch (error) {
      setStatus(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  return <details className="card wb-disclosure">
    <summary>Registar uma observação de outro relatório</summary>
    <p className="muted">Indica a fonte, a data e o resultado que leste. O dossiê guarda uma referência ao relatório.</p>
    <form className="form" onSubmit={submit}>
      <label>Fonte
        <select className="input" value={provider} onChange={event => { setProvider(event.target.value as ObservationInput["provider"]); setScope(false); }}>
          <option value="search_console">Google Search Console</option>
          <option value="shadowserver">Shadowserver</option>
          <option value="virustotal">VirusTotal</option>
        </select>
      </label>
      <label>Data do relatório
        <input className="input" type="date" value={date} max={new Date().toISOString().slice(0, 10)} onChange={event => setDate(event.target.value)} required />
      </label>
      <label>Resultado observado
        <select className="input" value={finding} onChange={event => setFinding(event.target.value as ObservationInput["finding"])}>
          <option value="security_issue">Problema de segurança</option>
          <option value="malware">Sinal de malware</option>
          <option value="suspicious_content">Conteúdo suspeito</option>
          <option value="exposed_service">Serviço exposto</option>
          <option value="no_findings">Consulta sem alertas</option>
        </select>
      </label>
      <label className="checkLabel">
        <input type="checkbox" checked={scope} onChange={event => setScope(event.target.checked)} required />
        Consultei o relatório e confirmei que diz respeito a este domínio.
      </label>
      <div className="actions"><button type="submit" className="btn" disabled={busy}>{busy ? "A guardar…" : "Guardar observação"}</button></div>
      {status && <p role="status">{status}</p>}
    </form>
  </details>;
}
