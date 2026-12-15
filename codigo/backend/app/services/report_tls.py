def tls_report_lines(details: dict) -> list[str]:
    tls = details.get("tls")
    if not isinstance(tls, dict):
        return []
    lines = ["Protocolo negociado: " + (tls.get("protocol") or "não recolhido")]
    if tls.get("issuer"):
        lines.append("Emissor: " + tls["issuer"])
    if tls.get("valid_to"):
        lines.append("Certificado válido até: " + tls["valid_to"])
    chain = tls.get("verified_chain_sha256")
    if chain:
        lines.append("Cadeia validada (SHA-256, do certificado do site à âncora de confiança)")
        lines.extend(f"{index}. {fingerprint}" for index, fingerprint in enumerate(chain, 1))
    else:
        lines.append("Cadeia de certificados não recolhida nesta análise.")
    return lines
