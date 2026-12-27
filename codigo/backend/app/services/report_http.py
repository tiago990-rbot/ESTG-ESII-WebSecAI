"""Readable HTTP and cookie evidence from a saved technical snapshot."""


def http_report_lines(http: dict) -> list[str]:
    lines = []
    for scheme, attempt in http.get("attempts", {}).items():
        if attempt.get("error"):
            lines.append(f"{scheme.upper()} · Resultado por confirmar. {attempt['error']}")
            continue
        statuses = [*attempt["redirects"], attempt["status_code"]]
        route = " → ".join(map(str, statuses))
        lines.append(f"{scheme.upper()} · {route} · Resposta final em {attempt['scheme'].upper()}.")
    return lines


def cookie_report_lines(http: dict) -> list[str]:
    cookies = http.get("cookies") or {}
    measurements = cookies.get("observations")
    if measurements is None:
        count = cookies.get("total")
        if count is None or http.get("status_code") is None and not count:
            return []
        return [f"Total registado: {count}. A recolha guardou apenas os totais por atributo."]
    if not measurements:
        return ["A resposta analisada não enviou cabeçalhos Set-Cookie."]
    same_site_labels = {"strict": "Strict", "lax": "Lax", "none": "None", "missing": "Ausente", "invalid": "Valor não reconhecido"}
    lines = ["Cada número segue a ordem dos cabeçalhos Set-Cookie na resposta analisada. Os nomes e valores foram omitidos."]
    for row in measurements:
        label = f"Cookie {row['position']}"
        if row["status"] != "observed":
            lines.append(f"{label} · Campo Set-Cookie por interpretar.")
            continue
        secure = "Presente" if row["secure"] else "Ausente"
        http_only = "Presente" if row["httponly"] else "Ausente"
        same_site = same_site_labels[row["same_site"]]
        if row["same_site"] == "none" and not row["secure"]:
            same_site += " sem Secure · rever"
        lines.append(f"{label} · Secure: {secure} · HttpOnly: {http_only} · SameSite: {same_site}")
    return lines
