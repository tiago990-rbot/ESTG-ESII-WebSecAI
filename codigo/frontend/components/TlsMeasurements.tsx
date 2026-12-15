export default function TlsMeasurements({ value }: { value: unknown }) {
  const tls = value !== null && typeof value === "object"
    ? value as Record<string, unknown>
    : {};
  const protocol = typeof tls.protocol === "string" ? tls.protocol : "Não recolhido";
  const chain = Array.isArray(tls.verified_chain_sha256)
    ? tls.verified_chain_sha256.filter((item): item is string => typeof item === "string")
    : [];

  return (
    <div>
      <div className="infoRow">
        <span>Protocolo negociado</span>
        <strong>{protocol}</strong>
      </div>
      <details className="wb-disclosure">
        <summary>Cadeia de certificados{chain.length ? ` · ${chain.length}` : ""}</summary>
        {chain.length ? (
          <>
            <p className="muted smallNote">Identificadores SHA-256, do certificado do site à âncora de confiança.</p>
            <ol>
              {chain.map((fingerprint, index) => (
                <li key={index}><code style={{ overflowWrap: "anywhere" }}>{fingerprint}</code></li>
              ))}
            </ol>
          </>
        ) : <p className="muted">Cadeia não recolhida nesta análise.</p>}
      </details>
    </div>
  );
}
