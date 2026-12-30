"""Recolha limitada por pedido, com fornecedores simulados e quotas reais da base de teste."""
from io import BytesIO

import httpx
import pytest
from pypdf import PdfReader

from app.services import investigation_service, providers

ROOT = "/api/v1/investigations"


def configure(monkeypatch):
    for key in ("TAVILY_API_KEY", "URLHAUS_AUTH_KEY", "GROQ_API_KEY", "URLSCAN_API_KEY",
                "THREATFOX_AUTH_KEY", "HIBP_API_KEY"):
        monkeypatch.setenv(key, "fixture")
    for key in ("HIBP_CATALOG_DAILY_LIMIT", "THREATFOX_DAILY_LIMIT", "URLSCAN_DAILY_LIMIT"):
        monkeypatch.setenv(key, "1")
    monkeypatch.setenv("HIBP_VERIFIED_DOMAINS", "example.com")
    monkeypatch.setenv("TI_ACCEPTANCE_ENABLED", "true")
    monkeypatch.setenv("TI_ACCEPTANCE_ID", "20990101")
    monkeypatch.setenv("SEARCH_MONTHLY_LIMIT", "200")
    monkeypatch.setenv("URLHAUS_DAILY_LIMIT", "20")
    monkeypatch.setenv("AI_DAILY_LIMIT", "10")


@pytest.mark.parametrize("technical", [True, False])
def test_core_limits_automatic_sources_and_retries(client, accounts, monkeypatch, technical):
    configure(monkeypatch)
    owner, other = accounts
    calls = []

    def fixture(method, url, **kwargs):
        calls.append(url)
        assert method == "POST"
        if url == "https://api.tavily.com/search":
            assert kwargs["json"]["search_depth"] == "basic"
            return {"results": []}
        assert url == "https://urlhaus-api.abuse.ch/v1/host/"
        return {"query_status": "no_results"}

    def local_measurement(target):
        calls.append("technical")
        return {"url": target, "domain": "example.com", "score": 80, "details": {}, "findings": []}

    monkeypatch.setattr(providers, "json_request", fixture)
    monkeypatch.setattr(investigation_service, "run_website_analysis", local_measurement)
    response = client.post(ROOT, headers=owner, json={
        "profile": "posture_core", "target": "example.com", "technical": technical, "authorized": technical,
    })
    assert response.status_code == 202
    path = ROOT + "/" + response.json()["id"]
    dossier = client.get(path, headers=owner).json()
    assert dossier["posture_focused"]
    states = {run["provider"]: run["status"] for run in dossier["runs"]}
    assert set(states) == {"osint", "urlhaus", "ai", "technical"}
    assert states["technical"] == ("success" if technical else "not_requested")
    assert states["ai"] == "not_requested"
    assert set(dossier["coverage_summary"]["no_match_providers"]) >= {"osint", "urlhaus"}
    if technical:
        assert dossier["technical"]["score"] == 80
    for name in ("hibp_catalog", "urlscan", "threatfox", "exposure"):
        assert name not in dossier["retryable_providers"]
        assert client.post(path + "/retry", headers=owner, json={"provider": name}).status_code == 409
    assert client.get(path + "/report", headers=owner).content.startswith(b"%PDF")
    assert client.get(path + "/report", headers=other).status_code == 404
    quotas = {item["provider"]: item for item in client.get("/api/v1/usage", headers=owner).json()["providers"]}
    assert [quotas[p]["acceptance"]["reserved"] for p in ("tavily", "urlhaus", "groq")] == [1, 1, 0]
    assert sorted(calls) == sorted([
        "https://api.tavily.com/search", "https://urlhaus-api.abuse.ch/v1/host/",
    ] + (["technical"] if technical else []))


def test_urlhaus_timeout_keeps_report_and_reservations(client, accounts, monkeypatch):
    configure(monkeypatch)
    owner, other = accounts
    calls = []

    def timed_out(method, url, **kwargs):
        calls.append(url)
        if url == "https://api.tavily.com/search":
            return {"results": []}
        assert url == "https://urlhaus-api.abuse.ch/v1/host/"
        raise httpx.ReadTimeout("private-marker")

    monkeypatch.setattr(providers, "json_request", timed_out)
    response = client.post(ROOT, headers=owner, json={"profile": "posture_core", "target": "example.com"})
    assert response.status_code == 202
    path = ROOT + "/" + response.json()["id"]
    dossier = client.get(path, headers=owner).json()
    runs = {run["provider"]: run for run in dossier["runs"]}
    assert runs["urlhaus"]["status"] == "error"
    assert "tempo de espera" in runs["urlhaus"]["message"]
    assert "urlhaus" not in dossier["coverage_summary"]["no_match_providers"]
    assert runs["ai"]["status"] == "not_requested"
    report = client.get(path + "/report", headers=owner)
    assert report.status_code == 200
    text = " ".join(page.extract_text() for page in PdfReader(BytesIO(report.content)).pages)
    assert "tempo de espera" in text
    assert "private-marker" not in text and "private-marker" not in str(dossier)
    assert client.get(path + "/report", headers=other).status_code == 404
    quotas = {q["provider"]: q for q in client.get("/api/v1/usage", headers=owner).json()["providers"]}
    assert [quotas[p]["acceptance"]["reserved"] for p in ("tavily", "urlhaus", "groq")] == [1, 1, 0]
    assert len(calls) == 2


def test_core_rejects_mixed_scope_before_collection(client, accounts):
    for option in ({"google_reputation": True}, {"optional_sources": ["hibp_catalog"]},
                   {"sec_cik": "12345"}, {"technical": True}, {"demo": True},
                   {"kind": "message", "message": "Mensagem de exemplo"}):
        result = client.post(ROOT, headers=accounts[0], json={
            "profile": "posture_core", "target": "example.com", **option,
        })
        assert result.status_code == 422
    assert not client.get(ROOT, headers=accounts[0]).json()


def test_core_preserves_exhausted_acceptance(client, accounts, monkeypatch):
    configure(monkeypatch)
    for name in ("urlhaus", "tavily", "groq"):
        for _ in range(2):
            providers.reserve_acceptance(name)
    response = client.post(ROOT, headers=accounts[0], json={"profile": "posture_core", "target": "example.com"})
    assert response.status_code == 202
    data = client.get(ROOT + "/" + response.json()["id"], headers=accounts[0]).json()
    states = {item["provider"]: item["status"] for item in data["runs"]}
    assert states == {"urlhaus": "rate_limited", "osint": "rate_limited", "ai": "not_requested", "technical": "not_requested"}
