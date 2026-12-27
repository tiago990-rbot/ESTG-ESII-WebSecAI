const names = {
  hsts: "Strict-Transport-Security",
  csp: "Content-Security-Policy",
  x_content_type_options: "X-Content-Type-Options",
  referrer_policy: "Referrer-Policy",
  permissions_policy: "Permissions-Policy",
  x_frame_options: "X-Frame-Options",
};
const states: Record<string, { label: string; tone: string }> = {
  present: { label: "Presente", tone: "ok" },
  missing: { label: "Ausente", tone: "neutral" },
  misconfigured: { label: "Mal configurado", tone: "bad" },
  review: { label: "Por verificar", tone: "neutral" },
};

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

export default function HeaderAssessments({ http }: { http: unknown }) {
  const measured = record(http);
  const assessments = record(measured.header_assessments);
  const presence = record(measured.headers);
  return (
    <>
      <p className="muted smallNote">
        {typeof measured.final_url === "string" && <>Resposta analisada <strong>{measured.final_url}</strong>. </>}
        As regras verificam configurações comuns para esta recolha.
      </p>
      <dl className="headerAssessments">
        {Object.entries(names).map(([key, name]) => {
          const result = record(assessments[key]);
          const state = states[String(result.status)]
            ?? (presence[key] === true ? { label: "Presente · por avaliar", tone: "neutral" }
              : presence[key] === false ? states.missing : { label: "Não recolhido", tone: "neutral" });
          const value = typeof result.value === "string" ? result.value : null;
          return (
            <div key={key} className="headerAssessment">
              <dt><strong>{name}</strong><span className={"status " + state.tone}>{state.label}</span></dt>
              <dd>
                {value !== null && <code>{value || "(vazio)"}</code>}
                <p className="muted smallNote">
                  {typeof result.reason === "string" ? result.reason
                    : typeof presence[key] === "boolean" ? "A recolha anterior guardou apenas a presença."
                    : "Sem medição deste cabeçalho nesta recolha."}
                </p>
              </dd>
            </div>
          );
        })}
      </dl>
    </>
  );
}
