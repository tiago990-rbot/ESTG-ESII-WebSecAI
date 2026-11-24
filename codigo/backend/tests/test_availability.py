"""Known blocks must be explained without changing a dossier or spending a reservation."""
from types import SimpleNamespace
import importlib
import pytest
from sqlalchemy import select
from app.db.session import SessionLocal
from app.models.investigation import Usage
from app.services import quotas, providers


def test_disabled_is_distinct_from_exhausted_and_configuration(monkeypatch):
    monkeypatch.setenv("PHISHTANK_API_KEY", "offline-placeholder")
    row = quotas.availability(SimpleNamespace(id=1))["phishtank"]
    assert row["configured"] and not row["ready"]
    assert row["availability_state"] == "disabled"
    assert {b["code"] for b in row["blocks"]} == {"disabled"}
    monkeypatch.setenv("PHISHTANK_DAILY_LIMIT", "1")
    providers.reserve("phishtank", 1, daily=True)
    row = quotas.availability(SimpleNamespace(id=1))["phishtank"]
    assert row["availability_state"] == "blocked"
    assert row["blocks"][0]["code"] == "internal_limit"
    assert row["blocks"][0]["reset_at"]


@pytest.mark.parametrize("reason,expected", [("missing",409),("disabled",409),("acceptance",429),("internal",429),("external",429),("work_window",429)])
def test_retry_preflight_is_read_only(client, accounts, monkeypatch, reason, expected):
    response = client.post("/api/v1/investigations", json={"target":"example.com"}, headers=accounts[0])
    path = "/api/v1/investigations/" + response.json()["id"]
    monkeypatch.setenv("TAVILY_API_KEY", "offline-placeholder" if reason != "missing" else "")
    if reason == "disabled": monkeypatch.setenv("SEARCH_MONTHLY_LIMIT", "0")
    if reason == "acceptance":
        monkeypatch.setenv("TI_ACCEPTANCE_ENABLED", "true")
        providers.reserve_acceptance("tavily"); providers.reserve_acceptance("tavily")
    if reason == "internal":
        monkeypatch.setenv("SEARCH_MONTHLY_LIMIT", "1")
        providers.reserve("tavily", 1)
    if reason == "external": quotas.observe("tavily", "account", {"Retry-After":"3600"}, 429)
    if reason == "work_window": monkeypatch.setenv("WEBSECAI_REQUEST_WINDOW_FILE", "missing-offline-window.json")
    routes = importlib.import_module("app.api.routes.investigations")
    calls = []
    monkeypatch.setattr(routes, "run_retry", lambda *args: calls.append(args))
    before = client.get(path, headers=accounts[0]).json()
    with SessionLocal() as db: counters = [(r.provider,r.period,r.count) for r in db.scalars(select(Usage)).all()]
    result = client.post(path + "/retry", json={"provider":"osint"}, headers=accounts[0])
    assert result.status_code == expected, result.text
    after = client.get(path, headers=accounts[0]).json()
    for key in ("runs", "evidence", "status", "finished_at", "reports"): assert after[key] == before[key]
    assert not calls
    assert not after["provider_availability"]["osint"]["ready"]
    assert client.post(path + "/retry", json={"provider":"osint"}, headers=accounts[1]).status_code == 404
    with SessionLocal() as db: assert [(r.provider,r.period,r.count) for r in db.scalars(select(Usage)).all()] == counters


def test_provider_status_separates_configured_and_ready_without_external_requests(client, accounts, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "offline-placeholder")
    monkeypatch.setenv("TI_ACCEPTANCE_ENABLED", "true")
    providers.reserve_acceptance("groq"); providers.reserve_acceptance("groq")
    rows = client.get("/api/v1/investigations/providers", headers=accounts[0]).json()["providers"]
    ai = next(row for row in rows if row["id"] == "ai")
    assert ai["configured"] and not ai["ready"]
    assert ai["availability_state"] == "blocked" and ai["blocks"][0]["code"] == "acceptance"


def test_demo_stays_current_and_does_not_inherit_live_quota_warnings(client, accounts):
    result = client.post("/api/v1/investigations", json={"demo":True,"technical":True}, headers=accounts[0])
    path = "/api/v1/investigations/" + result.json()["id"]
    data = client.get(path, headers=accounts[0]).json()
    assert data["status"] == "completed" and data["is_demo"]
    assert data["reports"][-1]["is_current"]
    assert data["provider_availability"] == {}
    assert data["retryable_providers"] == []
    assert client.get(path+"/report", headers=accounts[0]).content.startswith(b"%PDF")


@pytest.mark.parametrize("blocked_by,status", [("missing",409),("acceptance",429)])
def test_question_block_is_checked_before_calling_ai(client, accounts, monkeypatch, blocked_by, status):
    from app.services import ai_service
    calls = []
    monkeypatch.setattr(providers, "osint", lambda *a: providers.Result("success", "Fixture", [providers.item("incident_report", "Relato fictício", "Teste controlado", "https://news.example.com/teste")]))
    def fake_ai(evidence, *args):
        calls.append(True)
        return {"summary":"Teste controlado, sem modelo real.","observations":[],"recommendations":[],"limitations":["Fixture"]}, "offline-fixture"
    monkeypatch.setattr(ai_service, "generate", fake_ai)
    result = client.post("/api/v1/investigations", json={"target":"example.com"}, headers=accounts[0])
    path = "/api/v1/investigations/" + result.json()["id"]
    if blocked_by == "acceptance":
        monkeypatch.setenv("GROQ_API_KEY", "offline-placeholder")
        monkeypatch.setenv("TI_ACCEPTANCE_ENABLED", "true")
        providers.reserve_acceptance("groq"); providers.reserve_acceptance("groq")
    before = client.get(path, headers=accounts[0]).json()
    assert before["reports"][-1]["is_current"]
    assert client.post(path+"/questions", json={"text":"Que devo confirmar primeiro?"}, headers=accounts[0]).status_code == status
    assert len(calls) == 1
    assert client.get(path, headers=accounts[0]).json()["reports"] == before["reports"]
