import json
import pytest
from app.services import providers, ai_service


@pytest.mark.parametrize("title,content,url,expected", [
    ("Incidente em Atlas Labs", "Atlas Labs sofreu um ataque", "https://news.example/story", "needs_review"),
    ("Outro domínio", "Ataque em notatlas.example, não no alvo", "https://notatlas.example/", "needs_review"),
    ("Incidente", "Foi reportado um cyber-attack em atlas.example", "https://news.example/story", "candidate_match"),
])
def test_osint_identity_requires_domain_not_only_similar_name(monkeypatch, title, content, url, expected):
    monkeypatch.setenv("TAVILY_API_KEY", "synthetic")
    monkeypatch.setattr(providers, "json_request", lambda *a, **k: {"results": [{"title": title, "content": content, "url": url}]})
    result = providers.osint("https://atlas.example/", "Atlas Labs")
    assert result.evidence[0]["meta"]["relevance"] == expected
    if expected == "candidate_match":
        assert result.evidence[0]["category"] == "incident_report"


def test_no_evidence_blocks_generation_before_quota_or_network(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic")
    monkeypatch.setattr(providers, "reserve", lambda *a, **k: pytest.fail("Must not consume quota"))
    with pytest.raises(providers.SourceError) as error:
        ai_service.generate([], "https://atlas.example/", [])
    assert error.value.status == "no_results"


def test_missing_sources_are_explained_without_secrets(client, accounts):
    rows = client.get("/api/v1/investigations/providers", headers=accounts[0]).json()["providers"]
    index = {row["id"]: row for row in rows}
    assert index["intelx"]["implemented"] is False
    assert index["urlhaus"]["access_requirement"] == "account_key"
    assert index["exposure"]["access_requirement"] == "subscription_verified_domain"
    assert all(row["setup_note"] for row in rows)
    assert "synthetic" not in json.dumps(rows)


def test_format_error_never_causes_an_immediate_second_call(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic")
    from evaluations.cases import cases
    case = cases()[0]
    formats, reservations = [], []
    monkeypatch.setattr(providers, "reserve", lambda *a, **k: reservations.append(True))
    report = {"summary": "Alegação", "observations": [{"text": "Não confirmada", "evidence_ids": ["invented"]}], "recommendations": [], "limitations": ["Fonte limitada"]}
    def respond(*args, **kwargs):
        formats.append(kwargs["json"]["response_format"]["type"])
        if len(formats) == 1:
            raise providers.SourceError("error", "safe", {"reason": "json_validation"})
        return {"choices": [{"message": {"content": json.dumps(report)}}]}
    monkeypatch.setattr(providers, "json_request", respond)
    with pytest.raises(providers.SourceError) as caught:
        ai_service.generate(case["evidence"], case["target"], case["runs"])
    assert "segunda chamada automática" in caught.value.message
    assert formats == ["json_schema"]
    assert len(reservations) == 2


def test_quota_failure_never_triggers_format_fallback(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic")
    from evaluations.cases import cases
    case = cases()[0]
    calls = []
    monkeypatch.setattr(providers, "reserve", lambda *a, **k: None)
    def respond(*args, **kwargs):
        calls.append(True)
        raise providers.SourceError("rate_limited", "safe")
    monkeypatch.setattr(providers, "json_request", respond)
    with pytest.raises(providers.SourceError):
        ai_service.generate(case["evidence"], case["target"], case["runs"])
    assert len(calls) == 1


@pytest.mark.parametrize(
    "finish_reason,content,reason",
    [
        ("length", '{"marker": "private-sentinel"', "output_limit"),
        ("stop", "private-sentinel", "invalid_json"),
        ("stop", '{"summary":"private-sentinel","observations":[],"recommendations":[],"limitations":["Fixture"],"intelligence":null}', "invalid_schema"),
    ],
)
def test_invalid_completion_preserves_evidence_and_pdf(client, accounts, monkeypatch, caplog, finish_reason, content, reason):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic")
    item = providers.item("public_reference", "Referência fictícia", "Dados simulados para validar a exportação.")
    monkeypatch.setattr(providers, "osint", lambda *args: providers.Result("success", "Simulação", [item]))
    calls = []

    def respond(*args, **kwargs):
        calls.append(True)
        return {"choices": [{"finish_reason": finish_reason, "message": {"content": content}}]}

    monkeypatch.setattr(providers, "json_request", respond)
    owner, other = accounts
    response = client.post("/api/v1/investigations", json={"target": "example.com"}, headers=owner)
    assert response.status_code == 202
    path = "/api/v1/investigations/" + response.json()["id"]
    investigation = client.get(path, headers=owner).json()
    run = next(run for run in investigation["runs"] if run["provider"] == "ai")
    assert run["status"] == "error" and "As evidências foram preservadas." in run["message"]
    assert "private-sentinel" not in json.dumps(investigation)
    assert f"ti_synthesis_failed reason={reason}" in caplog.text
    assert "private-sentinel" not in caplog.text
    assert any(entry["title"] == item["title"] for entry in investigation["evidence"])
    assert not investigation["reports"]
    exported = client.get(path + "/report", headers=owner)
    assert exported.status_code == 200 and exported.content.startswith(b"%PDF-")
    assert client.get(path + "/report", headers=other).status_code == 404
    assert len(calls) == 1
