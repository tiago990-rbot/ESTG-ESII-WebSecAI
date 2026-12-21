from app.services.analyzers.security_headers import DISPLAY_NAMES, STATUS_LABELS


def header_report_lines(details: dict) -> list[str]:
    http = details.get("http")
    if not isinstance(http, dict):
        return []
    assessments = http.get("header_assessments")
    if not isinstance(assessments, dict) or not assessments:
        return ["Sem valores de cabeçalhos recolhidos nesta análise."]
    lines = []
    for key, name in DISPLAY_NAMES.items():
        result = assessments.get(key)
        if not result:
            continue
        status = STATUS_LABELS.get(result.get("status"), "Por verificar")
        line = f"{name} · {status}. {result['reason']}"
        if result.get("value") is not None:
            line += "\nValor observado: " + (result["value"].replace("\n", " / ") or "(vazio)")
        lines.append(line)
    return lines
