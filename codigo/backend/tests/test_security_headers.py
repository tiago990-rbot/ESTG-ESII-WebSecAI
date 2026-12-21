from app.core.targets import PublicResponse
from app.services.analyzers.http_analyzer import analyze_http
from app.services.analyzers.score_service import calculate_score
from app.services.analyzers.security_headers import assess_security_headers
from app.services.report_headers import header_report_lines
from app.services.scan_explanations import scan_checks


def test_assessments_follow_the_observed_response_and_limit_saved_values(monkeypatch):
    csp = "default-src 'self'; script-src 'nonce-SYNTHETIC'; report-uri https://example.com/report?key=synthetic"
    fields = {
        "strict-transport-security": ["max-age=0", "max-age=31536000"],
        "content-security-policy": [csp],
        "x-content-type-options": ["invalid", "nosniff"],
        "referrer-policy": ["origin", "strict-origin-when-cross-origin"],
        "permissions-policy": ["camera=(), geolocation=(self \"https://example.com\")"],
        "content-security-policy-report-only": ["default-src 'none'"],
    }
    response = PublicResponse(
        "https://example.com/", 200, {name: values[-1] for name, values in fields.items()}, [], fields,
    )
    monkeypatch.setattr("app.services.analyzers.http_analyzer.public_get", lambda url: response)
    http = analyze_http("example.com")
    results = http["header_assessments"]

    assert results["hsts"]["status"] == "misconfigured"
    assert results["hsts"]["value"] == "max-age=0\nmax-age=31536000"
    assert results["x_content_type_options"]["status"] == "misconfigured"
    assert results["referrer_policy"]["status"] == "present"
    assert "strict-origin-when-cross-origin" in results["referrer_policy"]["reason"]
    assert results["permissions_policy"]["status"] == "present"
    assert results["x_frame_options"]["status"] == "missing"
    assert results["csp"]["status"] == "present"
    assert "SYNTHETIC" not in results["csp"]["value"] and "key=synthetic" not in results["csp"]["value"]
    assert http["headers"]["hsts"] is True

    checks = {item["check_id"]: item["observation"] for item in scan_checks({"http": http})}
    assert checks["headers.hsts"] == "Mal configurado"
    assert checks["headers.csp"] == "Presente"
    assert "nonce" not in str(checks)
    assert any("Strict-Transport-Security mal configurado" == item["title"]
               for item in calculate_score({"http": http})["findings"])
    assert any("max-age=0 / max-age=31536000" in line for line in header_report_lines({"http": http}))


def test_distinguishes_missing_headers_from_invalid_or_unverified_values():
    raw = {
        "strict-transport-security": 'max-age="31536000"; includeSubDomains',
        "content-security-policy": "report-uri /report",
        "x-content-type-options": "",
        "permissions-policy": "camera 'none'",
        "x-frame-options": "DENY, SAMEORIGIN",
    }
    assert assess_security_headers(raw, {}, https=True)["hsts"]["status"] == "present"
    results = assess_security_headers(raw, {}, https=False)
    assert {key: item["status"] for key, item in results.items()} == {
        "hsts": "misconfigured", "csp": "misconfigured", "x_content_type_options": "misconfigured",
        "referrer_policy": "missing", "permissions_policy": "misconfigured", "x_frame_options": "misconfigured",
    }
    assert results["x_content_type_options"]["value"] == ""
    assert results["referrer_policy"]["value"] is None
    assert header_report_lines({"http": {"headers": {"hsts": True}}}) == [
        "Sem valores de cabeçalhos recolhidos nesta análise.",
    ]
