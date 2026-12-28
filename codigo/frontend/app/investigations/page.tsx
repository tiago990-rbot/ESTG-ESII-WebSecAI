"use client";

import AuthGuard from "@/components/AuthGuard";
import { dateLabel, errorMessage, investigations, InvestigationListItem, statusLabel } from "@/lib/investigations";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";

function Workspace() {
  const router = useRouter();
  const [rows, setRows] = useState<InvestigationListItem[]>([]);
  const [target, setTarget] = useState("");
  const [technical, setTechnical] = useState(true);
  const [authorized, setAuthorized] = useState(false);
  const [coreOnly, setCoreOnly] = useState(false);
  const [googleAvailable, setGoogleAvailable] = useState(false);
  const [googleReputation, setGoogleReputation] = useState(false);
  const [secAvailable, setSecAvailable] = useState(false);
  const [secCik, setSecCik] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");

  useEffect(() => {
    let active = true;
    const params = new URLSearchParams(window.location.search);
    setTarget((params.get("target") || "").slice(0, 2000));
    if (params.get("mode") === "public") setTechnical(false);
    investigations.list()
      .then(items => { if (active) setRows(items.filter(item => item.kind === "domain" && !item.is_demo)); })
      .catch(reason => { if (active) setLoadError(errorMessage(reason)); })
      .finally(() => { if (active) setLoading(false); });
    investigations.providers()
      .then(result => {
        if (!active) return;
        setGoogleAvailable(result.providers.some(provider => provider.id === "google_safe_browsing" && provider.ready));
        setSecAvailable(result.providers.some(provider => provider.id === "sec_edgar" && provider.ready));
      })
      .catch(() => {});
    return () => { active = false; };
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const result = await investigations.create({
        kind: "domain",
        profile: coreOnly ? "posture_core" : "posture",
        target: target.trim(),
        technical,
        authorized: technical && authorized,
        google_reputation: !coreOnly && googleAvailable && googleReputation,
        sec_cik: !coreOnly && secAvailable ? secCik.trim() : "",
      });
      router.push("/investigations/" + result.id);
    } catch (reason) {
      setError(errorMessage(reason));
      setBusy(false);
    }
  }

  const shown = rows.filter(row => row.domain.toLocaleLowerCase("pt-PT").includes(query.trim().toLocaleLowerCase("pt-PT")));
  return (
    <main className="container investigationsWorkspace wb-workspace">
      <header className="workspaceHeading">
        <h1>Postura de segurança</h1>
        <p className="muted">Vê o que está exposto, o que merece atenção e o que corrigir primeiro na tua aplicação.</p>
      </header>
      <div className="wb-startGrid">
        <section className="card investigationForm" aria-labelledby="new-investigation-heading">
          <h2 id="new-investigation-heading">Analisar aplicação</h2>
          <form onSubmit={submit} className="form">
            <label htmlFor="target">Domínio ou URL público</label>
            <input id="target" className="input" placeholder="app.exemplo.pt" value={target} onChange={event => setTarget(event.target.value)} maxLength={2000} required autoCapitalize="none" spellCheck={false} />
            <label className="checkLabel">
              <input type="checkbox" checked={technical} onChange={event => { setTechnical(event.target.checked); setAuthorized(false); }} />
              Incluir verificações técnicas ao website
            </label>
            {technical && (
              <label className="checkLabel">
                <input type="checkbox" checked={authorized} required onChange={event => setAuthorized(event.target.checked)} />
                O website é meu ou tenho autorização para o analisar
              </label>
            )}
            <label className="checkLabel">
              <input type="checkbox" checked={coreOnly} onChange={event => {
                setCoreOnly(event.target.checked);
                setGoogleReputation(false);
                setSecCik("");
              }} aria-describedby="source-scope" />
              Limitar as fontes externas a URLhaus e Tavily
            </label>
            <small className="muted" id="source-scope" aria-live="polite">
              {coreOnly
                ? "As outras fontes ficam de fora. As verificações técnicas seguem a escolha acima. A IA só é pedida depois, por tua iniciativa."
                : "A aplicação pode consultar automaticamente outras fontes configuradas, como o catálogo público HIBP."}
            </small>
            {!coreOnly && googleAvailable && (
              <label className="checkLabel">
                <input type="checkbox" checked={googleReputation} onChange={event => setGoogleReputation(event.target.checked)} />
                <span>Consultar Google Safe Browsing <small className="muted">O endereço público de base é enviado à Google. A cobertura pode ser incompleta e os resultados podem mudar.</small></span>
              </label>
            )}
            {!coreOnly && secAvailable && (
              <details className="wb-disclosure">
                <summary>Consultar declarações na SEC EDGAR</summary>
                <label htmlFor="sec-cik">CIK do emitente associado à aplicação</label>
                <input id="sec-cik" className="input" inputMode="numeric" pattern="[0-9]{1,10}" maxLength={10} value={secCik} onChange={event => setSecCik(event.target.value)} />
                <small className="muted">Opcional. O CIK é o identificador público do emitente na SEC.</small>
              </details>
            )}
            {error && <p className="error" role="alert">{error}</p>}
            <button type="submit" className="btn primary" disabled={busy}>
              {busy ? "A iniciar análise…" : "Analisar aplicação"}
            </button>
          </form>
        </section>
        <aside className="card">
          <h2>O que podes avaliar</h2>
          <ul className="wb-readableList">
            <li><strong>Análise técnica</strong> · HTTPS, certificados, DNS, cabeçalhos e cookies.</li>
            <li><strong>Threat Intelligence</strong> · Sinais de exposição ou abuso ligados ao domínio. O sistema usa as fontes disponíveis.</li>
            <li><strong>Security Lab</strong> · Revê código próprio ou autorizado e associa a revisão ao dossiê do domínio.</li>
          </ul>
          <Link className="sourceLink" href="/security-lab">Abrir Security Lab →</Link>
        </aside>
      </div>
      <section className="wb-history" aria-labelledby="history-heading">
        <div className="sectionHeading"><h2 id="history-heading">Histórico por domínio</h2></div>
        <div className="wb-historyFilters">
          <label>Pesquisar domínio<input className="input" type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder="app.exemplo.pt" /></label>
        </div>
        {loadError && <p className="error" role="alert">{loadError}</p>}
        {loading ? <p role="status">A carregar histórico…</p> : shown.length ? (
          <div className="investigationList">
            {shown.map(row => (
              <Link className="investigationRow" key={row.id} href={"/investigations/" + row.id}>
                <div><strong>{row.domain}</strong><p className="muted">{dateLabel(row.created_at)}</p></div>
                <span className={"status neutral state-" + row.status}>{statusLabel(row.status)}</span>
                <span className="wb-rowArrow" aria-hidden="true">↗</span>
              </Link>
            ))}
          </div>
        ) : !loadError && <p className="muted">{query ? "Sem análises para esse domínio." : "As análises concluídas ficam guardadas aqui."}</p>}
      </section>
    </main>
  );
}

export default function InvestigationsPage() {
  return <AuthGuard><Workspace /></AuthGuard>;
}
