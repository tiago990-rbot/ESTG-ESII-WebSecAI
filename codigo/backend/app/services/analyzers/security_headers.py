"""Bounded checks of security headers in the observed HTTP response."""

import re

SECURITY_HEADERS = {
    "strict-transport-security": "hsts",
    "content-security-policy": "csp",
    "x-content-type-options": "x_content_type_options",
    "referrer-policy": "referrer_policy",
    "permissions-policy": "permissions_policy",
    "x-frame-options": "x_frame_options",
}
DISPLAY_NAMES = {
    "hsts": "Strict-Transport-Security",
    "csp": "Content-Security-Policy",
    "x_content_type_options": "X-Content-Type-Options",
    "referrer_policy": "Referrer-Policy",
    "permissions_policy": "Permissions-Policy",
    "x_frame_options": "X-Frame-Options",
}
STATUS_LABELS = {
    "present": "Presente",
    "missing": "Ausente",
    "misconfigured": "Mal configurado",
    "review": "Por verificar",
}
REFERRER_POLICIES = {
    "no-referrer", "no-referrer-when-downgrade", "origin", "origin-when-cross-origin",
    "same-origin", "strict-origin", "strict-origin-when-cross-origin", "unsafe-url",
}
CSP_CONTROLS = {
    "default-src", "script-src", "script-src-elem", "script-src-attr", "style-src",
    "style-src-elem", "style-src-attr", "img-src", "connect-src", "font-src", "object-src",
    "media-src", "frame-src", "child-src", "worker-src", "manifest-src", "prefetch-src",
    "base-uri", "form-action", "frame-ancestors", "sandbox", "upgrade-insecure-requests",
    "block-all-mixed-content", "require-trusted-types-for", "trusted-types",
}
DIRECTIVE = re.compile(r"[A-Za-z0-9-]+")
PERMISSION_ORIGIN = r'(?:self|\*|"[^"\r\n]*")'
PERMISSION_ENTRY = re.compile(
    rf"[a-z][a-z0-9-]*=(?:\*|\((?:{PERMISSION_ORIGIN}(?:[ \t]+{PERMISSION_ORIGIN})*)?\))"
)
MAX_STORAGE = 2500
MAX_VALIDATION = 16_384


def _evidence_value(values: list[str]) -> tuple[str, bool]:
    # Do not retain single-response CSP nonces or URL credentials/query strings.
    text = "\n".join(values)
    text = re.sub(r"(?i)'nonce-[^'\s]+'", "'nonce-[omitido]'", text)
    # CSP report destinations can be absolute, scheme-relative or relative.
    # A query may itself contain commas and semicolons.
    text = re.sub(r'//[^/\s"<>?#]*@', '//[omitido]@', text)
    text = re.sub(r'[?#][^\s"]*', lambda m: "[omitido];" if m[0].endswith(";") else "[omitido]", text)
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text)
    truncated = len(text) > MAX_STORAGE
    return text[:MAX_STORAGE], truncated


def _hsts(value: str, https: bool) -> tuple[str, str]:
    if not https:
        return "misconfigured", "O navegador só aplica HSTS numa resposta HTTPS."
    ages = []
    seen = set()
    for part in value.split(";"):
        name, _, argument = part.strip().partition("=")
        name = name.strip().lower()
        if not name:
            continue
        if name in seen:
            return "misconfigured", "A política repete uma diretiva HSTS."
        seen.add(name)
        if name == "max-age":
            ages.append(argument.strip())
    if not ages or not re.fullmatch(r'\d+|"\d+"', ages[0], re.ASCII):
        return "misconfigured", "O HSTS precisa de uma diretiva max-age com segundos válidos."
    if not ages[0].strip('"0'):
        return "misconfigured", "max-age=0 desativa a política HSTS."
    return "present", "O max-age observado ativa HSTS nesta resposta HTTPS."


def _csp(values: list[str]) -> tuple[str, str]:
    names = []
    for directive in ",".join(values).replace(",", ";").split(";"):
        tokens = directive.split()
        if tokens:
            names.append(tokens[0].lower())
    if any(DIRECTIVE.fullmatch(name) and name in CSP_CONTROLS for name in names):
        return "present", "Há diretivas de proteção reconhecidas. A adequação das origens depende da aplicação."
    if not names or not any(DIRECTIVE.fullmatch(name) for name in names) or set(names) <= {"report-uri", "report-to"}:
        return "misconfigured", "O cabeçalho não contém uma diretiva de proteção aplicável."
    return "review", "As diretivas observadas requerem revisão da política CSP."


def _evaluate(key: str, values: list[str], https: bool) -> tuple[str, str]:
    value = ",".join(values)
    if not value.strip():
        return "misconfigured", "O cabeçalho foi enviado sem valor."
    if key == "hsts":
        return _hsts(values[0], https)
    if key == "csp":
        return _csp(values)
    tokens = [part.strip().lower() for part in value.split(",")]
    if key == "x_content_type_options":
        if tokens[0] == "nosniff":
            return "present", "O primeiro valor observado é nosniff."
        return "misconfigured", "O primeiro valor deve ser nosniff."
    if key == "x_frame_options":
        if len(set(tokens)) == 1 and tokens[0] in {"deny", "sameorigin"}:
            return "present", "O valor é reconhecido pelos navegadores atuais."
        return "misconfigured", "Usa DENY ou SAMEORIGIN de forma consistente. Confirma também a política CSP de incorporação."
    if key == "referrer_policy":
        policy = next((token for token in reversed(tokens) if token in REFERRER_POLICIES), "")
        if not policy:
            return "misconfigured", "Nenhuma política de Referer no cabeçalho é reconhecida."
        if policy == "unsafe-url":
            return "review", "O valor efetivo unsafe-url pode partilhar o caminho e a query com outros sites."
        return "present", f"A última política reconhecida é {policy}."
    # Permissions-Policy uses a structured dictionary. Check common concrete forms.
    if all(PERMISSION_ENTRY.fullmatch(part.strip()) for part in value.split(",")):
        return "present", "Foi observado o formato de allowlist. As permissões devem ser revistas no contexto da aplicação."
    if "=" not in value:
        return "misconfigured", "Falta a atribuição de uma lista de permissões a uma funcionalidade."
    return "review", "A política está fora das formas verificadas. Confirma a sintaxe e as permissões."


def assess_security_headers(headers: dict, fields: dict[str, list[str]], https: bool) -> dict:
    result = {}
    for name, key in SECURITY_HEADERS.items():
        if name not in headers:
            result[key] = {"status": "missing", "value": None, "reason": "Ausente na resposta analisada."}
            continue
        values = fields.get(name) or [headers[name]]
        if sum(map(len, values)) > MAX_VALIDATION or len(values) > 24:
            status, reason = "review", "O cabeçalho excede o limite de validação."
        else:
            status, reason = _evaluate(key, values, https)
        value, truncated = _evidence_value(values)
        if truncated:
            reason += " O valor apresentado foi abreviado."
        result[key] = {"status": status, "value": value, "reason": reason}
    return result
