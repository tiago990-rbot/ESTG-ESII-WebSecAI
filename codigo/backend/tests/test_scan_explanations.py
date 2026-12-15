import json

import pytest
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.investigation import Usage
from app.services import providers, scan_service


@pytest.fixture
def scan_path(client, accounts, monkeypatch):
    monkeypatch.setattr(scan_service, "run_website_analysis", lambda url: {
        "url": "https://example.com/",
        "domain": "example.com",
        "score": 80,
        "risk_level": "low",
        "summary": "Medições controladas",
        "details": {
            "dns": {"dns_ok": True, "resolved_ip": "192.0.2.34"},
            "tls": {"protocol": "TLSv1.3", "verified_chain_sha256": ["b" * 64]},
            "http": {
                "http_to_https_redirect": True,
                "headers": {"hsts": True, "server_header": "synthetic-private-header"},
            },
            "public_files": {"robots_txt_found": False, "robots_error": "timeout"},
        },
        "findings": [],
    })
    result = client.post("/api/v1/scans", json={"url": "example.com", "authorized": True}, headers=accounts[0])
    assert result.status_code == 200
    return f"/api/v1/scans/{result.json()['scan_id']}"


def _completion(items):
    return {"choices": [{"message": {"content": json.dumps({"items": items})}, "finish_reason": "stop"}]}


def test_explains_each_stored_check_once_preserves_details_and_blocks_other_account(client, accounts, scan_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "offline-placeholder")
    calls = []

    def fake_request(method, url, **kwargs):
        calls.append(url)
        assert method == "POST"
        request = kwargs["json"]["messages"][1]["content"]
        assert "192.0.2.34" not in request
        assert "example.com" not in request
        assert "synthetic-private-header" not in request
        assert "b" * 64 not in request
        checks = json.loads(request)
        return _completion([
            {"check_id": item["check_id"], "explanation": "Texto de ensaio", "next_step": "Rever a medição"}
            for item in reversed(checks)
        ])

    monkeypatch.setattr(providers, "json_request", fake_request)
    original = client.get(scan_path, headers=accounts[0]).json()
    assert original["ai_explanations"] is None
    assert client.post(scan_path + "/explanations").status_code == 401
    assert client.post(scan_path + "/explanations", headers=accounts[1]).status_code == 404
    assert client.get(scan_path + "/report", headers=accounts[1]).status_code == 404
    result = client.post(scan_path + "/explanations", headers=accounts[0])
    assert result.status_code == 200, result.text
    report = result.json()["ai_explanations"]
    checks = {item["check_id"]: item["observation"] for item in report["items"]}
    assert checks == {
        "dns.dns_ok": "Sim",
        "tls.protocol": "TLSv1.3",
        "tls.verified_chain_sha256": "1",
        "http.http_to_https_redirect": "Sim",
        "headers.hsts": "Sim",
        "public_files.robots_txt_found": "Por confirmar",
    }
    assert result.json()["details"] == original["details"]
    assert result.json()["score"] == original["score"]
    assert client.get(scan_path, headers=accounts[0]).json()["ai_explanations"] == report
    monkeypatch.setenv("GROQ_API_KEY", "")
    assert client.post(scan_path + "/explanations", headers=accounts[0]).json()["ai_explanations"] == report
    pdf = client.get(scan_path + "/report", headers=accounts[0])
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert pdf.headers["content-type"] == "application/pdf"
    assert len(calls) == 1


def test_exhausted_quota_leaves_report_and_evidence_available(client, accounts, scan_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "offline-placeholder")
    monkeypatch.setenv("TI_ACCEPTANCE_ENABLED", "true")
    providers.reserve_acceptance("groq")
    providers.reserve_acceptance("groq")
    before = client.get(scan_path, headers=accounts[0]).json()
    attempt = client.post(scan_path + "/explanations", headers=accounts[0])
    assert attempt.status_code == 429
    assert "Janela de aceitação esgotada" in attempt.json()["detail"]
    assert client.get(scan_path, headers=accounts[0]).json() == before
    assert client.get(scan_path + "/report", headers=accounts[0]).content.startswith(b"%PDF")
    with SessionLocal() as db:
        rows = db.scalars(select(Usage)).all()
        assert [(row.provider, row.count) for row in rows] == [("acceptance_groq", 2)]


@pytest.mark.parametrize("kind", ["unknown", "duplicate", "omitted", "truncated"])
def test_malformed_model_output_is_not_saved(client, accounts, scan_path, monkeypatch, kind):
    monkeypatch.setenv("GROQ_API_KEY", "offline-placeholder")

    def fake_request(method, url, **kwargs):
        checks = json.loads(kwargs["json"]["messages"][1]["content"])
        items = [{"check_id": item["check_id"], "explanation": "Texto de ensaio", "next_step": ""} for item in checks]
        if kind == "unknown":
            items[-1]["check_id"] = "unknown"
        elif kind == "duplicate":
            items[-1]["check_id"] = items[0]["check_id"]
        elif kind == "omitted":
            items.pop()
        result = _completion(items)
        if kind == "truncated":
            result["choices"][0]["finish_reason"] = "length"
        return result

    monkeypatch.setattr(providers, "json_request", fake_request)
    attempt = client.post(scan_path + "/explanations", headers=accounts[0])
    assert attempt.status_code == 503
    assert client.get(scan_path, headers=accounts[0]).json()["ai_explanations"] is None
