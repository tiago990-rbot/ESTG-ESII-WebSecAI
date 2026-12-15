"use client";

import AnalysisDashboard from "@/components/AnalysisDashboard";
import AuthGuard from "@/components/AuthGuard";
import ComparisonCard from "@/components/ComparisonCard";
import FindingsList from "@/components/FindingsList";
import ScorePanel from "@/components/ScorePanel";
import SectionCard from "@/components/SectionCard";
import { api, downloadReport } from "@/lib/api";
import { formatDate } from "@/lib/scan-helpers";
import type { ScanComparison, ScanDetail } from "@/lib/types";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

export default function ScanDetailPage() {
  const params = useParams();
  const id = String(params.id);
  const [scan, setScan] = useState<ScanDetail | null>(null);
  const [comparison, setComparison] = useState<ScanComparison | null>(null);
  const [error, setError] = useState("");
  const [showRaw, setShowRaw] = useState(false);
  const [explaining, setExplaining] = useState(false);
  const [explanationError, setExplanationError] = useState("");
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState("");

  useEffect(() => {
    Promise.all([api.getScan(id), api.comparison(id)])
      .then(([scanData, comparisonData]) => {
        setScan(scanData);
        setComparison(comparisonData);
      })
      .catch((err) => setError(err.message));
  }, [id]);

  async function explain() {
    if (!scan || explaining) return;
    setExplanationError("");
    setExplaining(true);
    try {
      const updated = await api.explainScan(scan.id);
      setScan(current => current?.id === updated.id ? updated : current);
    } catch (err) {
      setExplanationError(err instanceof Error ? err.message : "Não foi possível gerar as explicações.");
    } finally {
      setExplaining(false);
    }
  }

  async function exportPdf() {
    if (!scan || exporting) return;
    setExportError("");
    setExporting(true);
    try {
      await downloadReport(scan.id);
    } catch {
      setExportError("Não foi possível descarregar o relatório. Tenta novamente.");
    } finally {
      setExporting(false);
    }
  }

  return (
    <AuthGuard>
      <main className="container">
        {error && <p className="error">{error}</p>}
        {!scan ? <p>A carregar...</p> : (
          <div className="grid">
            <div className="detailHeader">
              <div>
                <Link className="muted backLink" href="/history">← Voltar ao histórico</Link>
                <h1>{scan.domain}</h1>
                <p className="muted">Análise criada em {formatDate(scan.created_at)}</p>
              </div>
              <button type="button" className="btn primary" disabled={exporting} onClick={exportPdf}>
                {exporting ? "A preparar PDF…" : "Exportar PDF"}
              </button>
            </div>
            {exportError && <p className="error" role="alert">{exportError}</p>}

            <SectionCard>
              <ScorePanel score={scan.score} riskLevel={scan.risk_level} />
              <p className="summaryText">{scan.summary}</p>
            </SectionCard>

            <AnalysisDashboard scan={scan} />

            <SectionCard title="Explicações por verificação">
              <p className="muted">A IA interpreta as medições guardadas. Considera o contexto do website antes de aplicar recomendações.</p>
              {scan.ai_explanations ? (
                <>
                  <p className="muted smallNote">Gerado por {scan.ai_explanations.model} em {formatDate(scan.ai_explanations.created_at)}</p>
                  {scan.ai_explanations.items.map(item => (
                    <details className="wb-disclosure" key={item.check_id}>
                      <summary>{item.label} · {item.observation}</summary>
                      <p>{item.explanation}</p>
                      {item.next_step && <p className="muted">{item.next_step}</p>}
                    </details>
                  ))}
                </>
              ) : (
                <button type="button" className="btn" disabled={explaining} onClick={explain}>
                  {explaining ? "A gerar explicações…" : "Pedir explicações à IA"}
                </button>
              )}
              {explanationError && <p className="notice" role="alert">{explanationError} Os resultados e o PDF continuam disponíveis.</p>}
            </SectionCard>

            {comparison && (
              <SectionCard title="Comparação com análise anterior">
                <ComparisonCard comparison={comparison} />
              </SectionCard>
            )}

            <SectionCard title="Findings e recomendações">
              <FindingsList findings={scan.findings} />
            </SectionCard>

            <SectionCard title="Detalhes técnicos completos">
              <p className="muted">Esta zona mostra o JSON técnico completo guardado na base de dados.</p>
              <button className="btn" onClick={() => setShowRaw((value) => !value)}>
                {showRaw ? "Esconder JSON" : "Mostrar JSON"}
              </button>
              {showRaw && <pre className="detailsBox">{JSON.stringify(scan.details, null, 2)}</pre>}
            </SectionCard>
          </div>
        )}
      </main>
    </AuthGuard>
  );
}
