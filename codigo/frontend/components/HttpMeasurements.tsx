type Attempt = {
  status_code?: number;
  scheme?: "http" | "https";
  redirects?: number[];
  error?: string;
};

type CookieObservation =
  | { position: number; status: "unreadable" }
  | {
      position: number;
      status: "observed";
      secure: boolean;
      httponly: boolean;
      same_site: "strict" | "lax" | "none" | "missing" | "invalid";
    };

type HttpResult = {
  attempts?: Partial<Record<"http" | "https", Attempt>>;
  http_ok?: boolean | null;
  https_ok?: boolean | null;
  http_to_https_redirect?: boolean | null;
  status_code?: number | null;
  final_url?: string | null;
  error?: string | null;
  cookies?: {
    total?: number | null;
    all_secure?: boolean | null;
    all_httponly?: boolean | null;
    all_samesite?: boolean | null;
    observations?: CookieObservation[];
  };
};

function observed(value: boolean | null | undefined) {
  if (value == null) return "Por confirmar";
  return value ? "Sim" : "Não";
}

function measured(value: unknown): HttpResult {
  return value && typeof value === "object" ? value as HttpResult : {};
}

export function HttpMeasurements({ http: input }: { http?: unknown }) {
  const http = measured(input);
  if (!http.attempts) {
    if (http.status_code == null && http.http_ok == null && http.https_ok == null) {
      return <p className="muted">Sem medição de HTTP ou HTTPS nesta recolha.</p>;
    }
    return <>
      <p className="muted smallNote">A recolha anterior guardou apenas o resultado agregado dos pedidos.</p>
      <p>HTTP respondeu · {observed(http.http_ok)}. HTTPS respondeu · {observed(http.https_ok)}.</p>
      <p>HTTP → HTTPS · {observed(http.http_to_https_redirect)}.</p>
      {http.status_code != null && <p>Código da resposta analisada · {http.status_code}</p>}
      {http.error && <p className="miniError">{http.error}</p>}
    </>;
  }
  return <>
    <dl className="headerAssessments">
      {(["http", "https"] as const).map(scheme => {
        const attempt = http.attempts?.[scheme];
        const status = attempt?.status_code == null ? "Por confirmar" : `Resposta final em ${attempt.scheme?.toUpperCase()}`;
        return <div className="headerAssessment" key={scheme}>
          <dt><strong>Pedido por {scheme.toUpperCase()}</strong><span className="status neutral">{status}</span></dt>
          <dd>{attempt?.status_code != null
            ? <p>Códigos HTTP · {[...(attempt.redirects ?? []), attempt.status_code].join(" → ")}</p>
            : <p className="muted">{attempt?.error || "Sem resposta registada."}</p>}</dd>
        </div>;
      })}
    </dl>
    <p>HTTP → HTTPS · {observed(http.http_to_https_redirect)}</p>
  </>;
}

const SAME_SITE_LABELS = {
  strict: "Strict",
  lax: "Lax",
  none: "None",
  missing: "Ausente",
  invalid: "Valor não reconhecido",
};

export function CookieMeasurements({ http: input }: { http?: unknown }) {
  const http = measured(input);
  const cookies = http.cookies;
  const rows = cookies?.observations;
  if (!rows) {
    if (cookies?.total == null || (http.status_code == null && cookies.total === 0)) {
      return <p className="muted">Sem medição de cookies nesta recolha.</p>;
    }
    return <>
      <p>Total registado · {cookies.total}</p>
      <p>Todos com Secure · {observed(cookies.all_secure)}. Todos com HttpOnly · {observed(cookies.all_httponly)}.</p>
      <p>Todos com SameSite indicado · {observed(cookies.all_samesite)}.</p>
      <p className="muted smallNote">A recolha anterior guardou apenas os totais por atributo.</p>
    </>;
  }
  if (rows.length === 0) return <p>A resposta analisada não enviou cabeçalhos Set-Cookie.</p>;
  return <>
    <p className="muted smallNote">
      A numeração segue a ordem dos campos Set-Cookie na resposta analisada. Os nomes e valores foram omitidos.
    </p>
    <dl className="headerAssessments">
      {rows.map(row => <div className="headerAssessment" key={row.position}>
        <dt><strong>Cookie {row.position}</strong></dt>
        <dd>{row.status === "unreadable"
          ? <p>Campo Set-Cookie por interpretar.</p>
          : <p>
            Secure · {row.secure ? "Presente" : "Ausente"}.
            {" "}HttpOnly · {row.httponly ? "Presente" : "Ausente"}.
            {" "}SameSite · {SAME_SITE_LABELS[row.same_site]}
            {row.same_site === "none" && !row.secure ? " sem Secure · rever." : "."}
          </p>}</dd>
      </div>)}
    </dl>
  </>;
}
