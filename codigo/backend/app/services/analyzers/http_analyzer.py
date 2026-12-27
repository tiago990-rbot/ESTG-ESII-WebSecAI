from http.client import HTTPException
from urllib.parse import urlsplit

from app.core.targets import public_get
from app.services.analyzers.cookie_attributes import observe_cookie_attributes
from app.services.analyzers.security_headers import SECURITY_HEADERS, assess_security_headers


def analyze_http(domain: str) -> dict:
    authority = f"[{domain}]" if ":" in domain else domain
    attempts = {}
    responses = {}
    for scheme in ("http", "https"):
        try:
            measured = public_get(f"{scheme}://{authority}/")
        except HTTPException:
            attempts[scheme] = {"error": "Resposta HTTP inválida."}
            continue
        except (OSError, ValueError) as exc:
            attempts[scheme] = {"error": str(exc)[:200] or "Pedido indisponível."}
            continue
        responses[scheme] = measured
        attempts[scheme] = {
            "status_code": measured.status_code,
            "scheme": urlsplit(measured.url).scheme,
            "redirects": list(measured.redirect_statuses),
        }
    result = {
        "http_ok": "http" in responses,
        "https_ok": attempts["https"].get("scheme") == "https",
        "status_code": None,
        "final_url": None,
        "http_to_https_redirect": attempts["http"]["scheme"] == "https" if "http" in responses else None,
        "headers": {},
        "cookies": {"has_cookies": None, "total": None, "all_secure": None, "all_httponly": None, "all_samesite": None},
        "error": attempts["https"].get("error") or attempts["http"].get("error"),
        "attempts": attempts,
    }
    if not responses:
        return result
    # Prefer an HTTPS response for cookies and headers, even if reached from HTTP.
    response = responses.get("https") if result["https_ok"] else next(
        (responses[scheme] for scheme in ("http", "https") if attempts[scheme].get("scheme") == "https"),
        responses.get("https") or responses.get("http"),
    )
    result.update({"status_code": response.status_code, "final_url": response.url, "headers": {short: name in response.headers for name, short in SECURITY_HEADERS.items()}})
    result["header_assessments"] = assess_security_headers(
        response.headers, response.header_fields or {}, https=response.url.startswith("https://"),
    )
    result["headers"].update({"server_header": response.headers.get("server"), "x_powered_by": response.headers.get("x-powered-by")})
    result["cookies"] = observe_cookie_attributes(response.cookie_headers)
    return result
