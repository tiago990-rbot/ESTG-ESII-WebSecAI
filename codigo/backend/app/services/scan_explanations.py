import json
from datetime import datetime, timezone

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import value
from app.schemas.scan import ScanExplanation, ScanExplanations
from app.services import ai_service, providers
from app.services.analyzers.security_headers import STATUS_LABELS


CHECKS = (
    ("dns", "dns_ok", "Resolução DNS"),
    ("dns", "has_ipv6", "IPv6 presente"),
    ("tls", "tls_ok", "Validação TLS concluída"),
    ("tls", "hostname_match", "Nome do domínio no certificado"),
    ("tls", "expired", "Certificado expirado"),
    ("tls", "days_remaining", "Dias de validade restantes"),
    ("tls", "protocol", "Protocolo negociado"),
    ("tls", "verified_chain_sha256", "Total de certificados na cadeia validada"),
    ("http", "http_ok", "Resposta por HTTP"),
    ("http", "https_ok", "Resposta por HTTPS"),
    ("http", "http_to_https_redirect", "Redirecionamento de HTTP para HTTPS"),
    ("headers", "hsts", "Strict-Transport-Security"),
    ("headers", "csp", "Content-Security-Policy"),
    ("headers", "x_content_type_options", "X-Content-Type-Options"),
    ("headers", "referrer_policy", "Referrer-Policy"),
    ("headers", "permissions_policy", "Permissions-Policy"),
    ("headers", "x_frame_options", "X-Frame-Options"),
    ("cookies", "has_cookies", "Cookies reconhecidos na resposta"),
    ("cookies", "all_secure", "Todos os cookies reconhecidos com Secure"),
    ("cookies", "all_httponly", "Todos os cookies reconhecidos com HttpOnly"),
    ("cookies", "all_samesite", "Todos os cookies reconhecidos com SameSite indicado"),
    ("cookies", "all_samesite_valid", "Todos os cookies reconhecidos com SameSite válido e compatível com Secure"),
    ("public_files", "robots_txt_found", "robots.txt devolveu HTTP 200"),
    ("public_files", "sitemap_xml_found", "sitemap.xml devolveu HTTP 200"),
)

SYSTEM = """Explica verificações de configuração defensiva em português de Portugal.
Usa apenas a observação associada ao ID. Para cada ID devolve a explicação da relevância
e, se fizer sentido, um próximo passo defensivo. Escreve uma frase curta em cada campo.
Se a observação for 'Por confirmar', explica o limite antes de sugerir qualquer ação.
'Não observado' descreve esta recolha. A presença de cabeçalhos e atributos não valida os seus valores.
Não infiras incidentes, exploração, versões suportadas ou ausência de vulnerabilidades.
Não executes ações. Devolve apenas JSON no formato indicado, uma entrada por ID."""


class ModelExplanation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    check_id: str = Field(min_length=1, max_length=64)
    explanation: str = Field(min_length=1, max_length=350)
    next_step: str = Field(max_length=220)


class ModelExplanations(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ModelExplanation] = Field(min_length=1, max_length=len(CHECKS))


def _mapping(value) -> dict:
    return value if isinstance(value, dict) else {}


def scan_checks(details: dict) -> list[dict[str, str]]:
    http = _mapping(details.get("http"))
    groups = {**details, "headers": http.get("headers"), "cookies": http.get("cookies")}
    checks = []
    for group, key, label in CHECKS:
        values = _mapping(groups.get(group))
        if key not in values:
            continue
        measurement = values[key]
        observation = "Por confirmar"
        unknown = (
            (key == "has_cookies" and http.get("http_ok") is False and http.get("https_ok") is False)
            or (key == "has_ipv6" and values.get("dns_ok") is False)
            or (key == "robots_txt_found" and values.get("robots_error"))
            or (key == "sitemap_xml_found" and values.get("sitemap_error"))
        )
        header_assessment = _mapping(_mapping(http.get("header_assessments")).get(key)) if group == "headers" else {}
        if header_assessment.get("status") in STATUS_LABELS:
            observation = STATUS_LABELS[header_assessment["status"]]
        elif isinstance(measurement, bool) and not unknown:
            observation = "Sim" if measurement else "Não observado"
        elif key == "days_remaining" and type(measurement) is int:
            observation = str(measurement)
        elif key == "protocol" and measurement in ("TLSv1.3", "TLSv1.2", "TLSv1.1", "TLSv1", "SSLv3"):
            observation = measurement
        elif key == "verified_chain_sha256" and isinstance(measurement, list) and measurement:
            observation = str(len(measurement))
        checks.append({"check_id": f"{group}.{key}", "label": label, "observation": observation})
    return checks


def generate_explanations(checks: list[dict[str, str]]) -> ScanExplanations:
    # Only known check names and typed measurements leave the application.
    model = value("GROQ_MODEL", "qwen/qwen3.8-27b")
    payload = {
        "model": model,
        "temperature": 0.1,
        "max_completion_tokens": 4000,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM + "\nFormato JSON: " + json.dumps(ModelExplanations.model_json_schema())},
            {"role": "user", "content": json.dumps(checks, ensure_ascii=False)},
        ],
    }
    if model == "qwen/qwen3.8-27b":
        payload.update(reasoning_format="hidden", reasoning_effort="none")
    if ai_service.estimated_tokens(payload) > 7600:
        raise providers.SourceError("rate_limited", "As verificações excedem o orçamento local de geração.")
    try:
        response = ai_service.request_groq(payload)
        choice = response["choices"][0]
        message = choice["message"]
        if choice.get("finish_reason") in {"length", "content_filter"} or message.get("refusal"):
            raise ValueError("Incomplete completion")
        generated = ModelExplanations.model_validate_json(message["content"])
        by_id = {item.check_id: item for item in generated.items}
        if len(by_id) != len(generated.items) or set(by_id) != {item["check_id"] for item in checks}:
            raise ValueError("Evidence references do not match")
    except (httpx.HTTPError, OSError):
        raise providers.SourceError("error", "Não foi possível concluir o pedido ao fornecedor de IA.") from None
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        raise providers.SourceError("error", "A resposta de IA não passou a validação das verificações.") from None
    return ScanExplanations(
        model=model,
        created_at=datetime.now(timezone.utc),
        items=[
            ScanExplanation(
                **check,
                explanation=by_id[check["check_id"]].explanation,
                next_step=by_id[check["check_id"]].next_step,
            )
            for check in checks
        ],
    )
