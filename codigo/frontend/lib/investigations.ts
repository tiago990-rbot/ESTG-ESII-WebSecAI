import { downloadPdf, request } from "./api";

export type ProviderAvailability = { configured: boolean; ready: boolean; availability_state: "future" | "disabled" | "not_configured" | "blocked" | "ready"; blocked_reasons: string[]; blocks: { code: string; message: string; reset_at: string | null }[] };
export type Provider = Partial<ProviderAvailability> & { id: string; name: string; configured: boolean; purpose: string; implemented: boolean; access_requirement: string; setup_note: string; documentation_url: string; group?: string; ready?: boolean };
export function availabilityLabel(provider: Partial<ProviderAvailability>) {
  return ({ future: "Extensão futura", disabled: "Desativada por opção", not_configured: "Acesso por configurar", blocked: "Configurada · consulta bloqueada", ready: "Pronta · sem bloqueio conhecido" })[provider.availability_state || (provider.ready ? "ready" : provider.configured ? "blocked" : "not_configured")];
}
export type ProviderRun = { provider: string; status: string; message: string; results_count: number; observed_at: string };
export type EvidenceReview = { id: number; author_id: number; author: string; status: string; identity_status: string; note: string; created_at: string; is_current: boolean };
export type Evidence = { id: string; provider: string; category: string; title: string; description: string; source_url: string; confirmation: string; published_at: string | null; event_at: string | null; observed_at: string; meta: Record<string, unknown>; review?: EvidenceReview; reviews?: EvidenceReview[] };
export type Claim = { text: string; evidence_ids: string[] };
export type Confidence = "low" | "medium" | "high";
export type IntelligenceAnalysis = {
  conclusions: (Claim & { kind: "observation" | "inference" | "hypothesis"; confidence: Confidence; caveat: string })[];
  correlations: (Claim & { kind: "contextual_link" | "possible_link" | "contradiction"; confidence: Confidence; caveat: string })[];
  questions: { key: "history" | "identity" | "current_signals" | "technical" | "correlation" | "priorities"; answer: string; assessment: "supported" | "hypothesis" | "insufficient"; confidence: Confidence; evidence_ids: string[]; caveat: string }[];
  actions: { priority: "P1" | "P2" | "P3"; action: string; reason: string; validation: string; evidence_ids: string[] }[];
  gaps: string[];
};
export type AnalystReport = { summary: string; observations: Claim[]; recommendations: Claim[]; limitations: string[]; intelligence?: IntelligenceAnalysis | null };
export type AIReport = { id: number; model: string; prompt_version: string; created_at: string; report: AnalystReport; is_current: boolean };
export type InvestigationListItem = { id: string; target: string; domain: string; kind: string; status: string; is_demo: boolean; created_at: string };
export type DomainPriority = { priority: "P1" | "P2" | "P3"; title: string; reason: string; validation: string; evidence_ids: string[]; finding_id: string | null };
export type DomainBrief = {
  project: { id: string; revision: string } | null;
  priorities: DomainPriority[];
  cve_count: number;
  exploitation: { source: string; status: string; message: string }[];
  exploitation_checked_at: string | null;
  retained_sources: string[];
};
export type Investigation = InvestigationListItem & {
  organization: string; finished_at: string | null;
  technical: { score: number; risk_level: string; summary: string; details: Record<string, unknown>; findings: { title: string; description: string; recommendation: string; severity: string; category: string }[] } | null;
  message_analysis: { signals: { code: string; description: string }[]; links: string[]; assessment: string; limitation: string } | null;
  runs: ProviderRun[]; evidence: Evidence[]; previous_evidence: Evidence[]; reports: AIReport[]; retryable_providers: string[];
  threat_evidence_ids?: string[];
  posture_focused?: boolean;
  brief?: DomainBrief | null;
  domain_history?: { id: string; created_at: string; status: string }[];
  provider_availability?: Record<string, ProviderAvailability>;
  coverage_summary: { origin: "local_rules"; has_target_evidence: boolean; target_evidence_count: number; notes: string[] };
  incident_grouping: { origin: "local_rules"; groups: { id: string; reason: string; status: string; event_at: string | null; kind: string; evidence_ids: string[]; source_urls: string[]; note: string }[]; ungrouped_evidence_ids: string[]; limitation: string };
};
export type NewInvestigation = { kind: "domain" | "message"; target: string; profile?: "posture" | "posture_core"; organization?: string; product?: string; message?: string; technical: boolean; authorized: boolean; demo?: boolean; optional_sources?: string[]; google_reputation?: boolean; sec_cik?: string };
export type ObservationInput = {
  provider: "search_console" | "shadowserver" | "virustotal";
  date: string;
  finding: "malware" | "suspicious_content" | "exposed_service" | "security_issue" | "no_findings";
  confirmed_scope: true;
};
export type Comparison = { previous_id: string | null; added: string[]; removed: string[]; message: string; previous_at?: string; current_at?: string; changes?: { id: string; group: string; label: string; before: string | null; after: string | null }[] };
export type LinkedLab = { available: boolean; relations: { title: string; text: string; evidence_id: string; finding_id: string }[];
  project: { id: string; name: string; revision: string; created_at: string; finding_count: number;
    findings: { id: string; title: string; tool: string; severity: string; origin: string; retained_from_earlier_attempt: boolean }[] } | null };

export const investigations = {
  providers: () => request<{ providers: Provider[]; demo_enabled: boolean }>("/api/v1/investigations/providers"),
  list: () => request<InvestigationListItem[]>("/api/v1/investigations"),
  create: (data: NewInvestigation) => request<{ id: string; status: string }>("/api/v1/investigations", { method: "POST", body: JSON.stringify(data) }),
  get: (id: string, signal?: AbortSignal) => request<Investigation>("/api/v1/investigations/" + id, { signal }),
  compare: (id: string) => request<Comparison>("/api/v1/investigations/" + id + "/comparison"),
  recordObservation: (id: string, data: ObservationInput) => request<Investigation>("/api/v1/investigations/" + id + "/observations", { method: "POST", body: JSON.stringify(data) }),
  linkedLab: (id: string, signal?: AbortSignal) => request<LinkedLab>("/api/v1/investigations/" + id + "/lab", { signal, cache: "no-store" }),
  linkLab: (id: string, projectId: string | null) => request<{ project_id: string | null }>("/api/v1/investigations/" + id + "/lab", { method: "POST", body: JSON.stringify({ project_id: projectId }) }),
  refreshPriorities: (id: string) => request<Investigation>("/api/v1/investigations/" + id + "/priorities/refresh", { method: "POST" }),
  ask: (id: string, text: string) => request<{ model: string; report: AnalystReport }>("/api/v1/investigations/" + id + "/questions", { method: "POST", body: JSON.stringify({ text }) }),
  retry: (id: string, provider: string, authorized = false) => request<{ id: string; provider: string; status: string }>("/api/v1/investigations/" + id + "/retry", { method: "POST", body: JSON.stringify({ provider, authorized }) }),
  review: (id: string, evidenceId: string, data: { status: string; identity_status: string; note: string; previous_review_id: number | null }) => request<Investigation>("/api/v1/investigations/" + id + "/evidence/" + evidenceId + "/reviews", { method: "POST", body: JSON.stringify(data) }),
  remove: (id: string) => request<void>("/api/v1/investigations/" + id, { method: "DELETE" }),
};

export function downloadInvestigation(id: string) {
  return downloadPdf(`/api/v1/investigations/${id}/report`, `websecai-${id}.pdf`, "Não foi possível exportar o relatório.");
}

const labels: Record<string, string> = {
  user_recorded: "Registado pelo utilizador",
  queued: "Em fila", running: "Em curso", completed: "Concluída", partial: "Parcial", error: "Erro",
  interrupted: "Interrompida", success: "Consultada", no_results: "Sem correspondências",
  not_configured: "Sem acesso configurado", not_requested: "Não solicitada", rate_limited: "Quota atingida",
  access_denied: "Acesso recusado", demo: "Demonstração", unverified: "Por verificar",
  reported: "Reportado pela fonte", known_exploited: "Exploração conhecida",
  allegation: "Alegação por verificar",
  stale: "Síntese desatualizada", not_started: "Não executada",
};
export function statusLabel(status: string) { return labels[status] || status; }
export function errorMessage(error: unknown) { return error instanceof Error ? error.message : "Ocorreu um erro inesperado."; }
export function dateLabel(value: string | null) {
  if (!value) return "Desconhecida";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "Data por validar";
  return /^\d{4}-\d{2}-\d{2}$/.test(value)
    ? d.toLocaleDateString("pt-PT", { timeZone: "UTC" })
    : d.toLocaleString("pt-PT", { timeZone: "Europe/Lisbon" });
}
export function externalLink(url: string): string | undefined {
  try { const p = new URL(url); return ["https:", "http:"].includes(p.protocol) && !p.username && !p.password ? url : undefined; }
  catch { return undefined; }
}
