from app.services import investigation_service, providers


def create_dossier(client, headers, **options):
    response = client.post("/api/v1/investigations", headers=headers, json={
        "target": "example.com", "profile": "posture", **options,
    })
    assert response.status_code == 202, response.text
    return "/api/v1/investigations/" + response.json()["id"]


def test_focused_collection_filters_search_and_skips_unrelated_sources(client, accounts, monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "offline-fixture")
    monkeypatch.setenv("GROQ_API_KEY", "offline-fixture")
    calls = []

    def public_fixture(method, url, **kwargs):
        assert url == "https://api.tavily.com/search"
        calls.append(url)
        return {"results": [
            {"url": "https://publisher.example/launch", "title": "Product launch at example.com", "content": "Company news."},
            {"url": "https://publisher.example/other", "title": "Data breach notice", "content": "other-example.com notified affected accounts."},
            {"url": "https://publisher.example/notice", "title": "Data breach notice", "content": "example.com notified affected accounts. EXCERPT_FIXTURE_ONLY", "published_date": "2026-10-12"},
        ]}

    monkeypatch.setattr(providers, "json_request", public_fixture)
    path = create_dossier(client, accounts[0], optional_sources=["phishtank", "urlscan"])
    snapshot = client.get(path, headers=accounts[0]).json()
    assert calls == ["https://api.tavily.com/search"]
    assert {run["provider"] for run in snapshot["runs"]} == {"technical", "osint", "urlhaus", "ai"}
    assert next(run["status"] for run in snapshot["runs"] if run["provider"] == "ai") == "not_requested"
    assert snapshot["threat_evidence_ids"] == [snapshot["evidence"][0]["id"]]
    signal = snapshot["evidence"][0]
    assert signal["source_url"] == "https://publisher.example/notice"
    assert signal["event_at"] is None and signal["confirmation"] == "unverified"
    assert "EXCERPT_FIXTURE_ONLY" not in snapshot["evidence"][0]["description"]
    assert "ai" in snapshot["retryable_providers"]


def test_comparison_and_code_link_are_owned_and_keep_original_measurements(client, accounts, monkeypatch):
    def checks(_):
        return {
            "score": 86, "summary": "Controlo local", "findings": [],
            "details": {"tls": {"protocol": protocol[0]}},
        }

    protocol = ["TLSv1.2"]
    monkeypatch.setattr(investigation_service, "run_website_analysis", checks)
    before = create_dossier(client, accounts[0], technical=True, authorized=True)
    protocol[0] = "TLSv1.3"
    after = create_dossier(client, accounts[0], technical=True, authorized=True)
    earlier = client.get(before, headers=accounts[0]).json()
    current = client.get(after, headers=accounts[0]).json()
    assert earlier["technical"]["details"]["tls"]["protocol"] == "TLSv1.2"
    assert current["evidence"] == []
    comparison = client.get(after + "/comparison", headers=accounts[0]).json()
    assert comparison["previous_id"] == earlier["id"]
    assert comparison["changes"] == [{
        "id": "tls.protocol", "group": "Análise técnica", "label": "Protocolo negociado",
        "before": "TLSv1.2", "after": "TLSv1.3",
    }]
    assert {row["id"] for row in current["domain_history"]} == {earlier["id"], current["id"]}

    monkeypatch.setenv("SECURITY_LAB_ENABLED", "true")
    revision = client.post("/api/v1/lab", headers=accounts[0], json={
        "name": "Teste local", "revision": "v1", "authorized": True,
        "files": [{"path": "app.py", "content": "print('teste')\n"}],
    })
    assert revision.status_code == 201
    link = {"project_id": revision.json()["id"]}
    assert client.post(after + "/lab", headers=accounts[1], json=link).status_code == 404
    another_dossier = create_dossier(client, accounts[1])
    assert client.post(another_dossier + "/lab", headers=accounts[1], json=link).status_code == 404
    assert client.post(after + "/lab", headers=accounts[0], json=link).status_code == 200
    panel = client.get(after + "/lab", headers=accounts[0]).json()
    assert panel["project"]["id"] == link["project_id"]
    assert "files" not in panel["project"] and panel["relations"] == []
    next_dossier = create_dossier(client, accounts[0])
    assert client.get(next_dossier + "/lab", headers=accounts[0]).json()["project"]["id"] == link["project_id"]
