import json

import pytest

from app.services import ai_service, investigation_service, passive_sources, providers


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
        assert kwargs["json"]["include_domains_mode"] == "prefer"
        assert kwargs["json"]["search_depth"] == "basic"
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


def test_integrated_priorities_saved_and_owner_scoped(client, accounts, monkeypatch):
    monkeypatch.setenv("SECURITY_LAB_ENABLED", "true")
    headers, other = accounts
    path = create_dossier(client, headers)
    response = client.post("/api/v1/lab", headers=headers, json={
        "name": "Projeto fictício", "revision": "fixture-v1", "authorized": True,
        "files": [{"path": "requirements.txt", "content": "fixture-dep==1.2.3\n"}],
    })
    assert response.status_code == 201
    project = response.json()
    lab_path = "/api/v1/lab/" + project["id"]
    report = {"results": [{"source": {"path": "requirements.txt"}, "packages": [{
        "package": {"name": "fixture-dep", "version": "1.2.3"},
        "vulnerabilities": [{"id": "GHSA-mock", "aliases": ["CVE-2024-0001", "https://invalid.example/"]}],
    }]}]}
    response = client.post(lab_path + "/imports", headers=headers, json={
        "tool": "osv", "version": "fixture", "source_digest": project["source_digest"],
        "report_json": json.dumps(report),
    })
    assert response.status_code == 201
    finding = response.json()["findings"][0]
    assert client.post(path + "/lab", headers=headers, json={"project_id": project["id"]}).status_code == 200
    initial = client.get(path, headers=headers).json()
    assert initial["brief"]["priorities"][0]["title"].startswith("Rever a dependência")
    assert initial["brief"]["exploitation"] == []

    calls = []

    def fixtures(method, url, **kwargs):
        assert method == "GET"
        if url == "https://cert.europa.eu/publications/security-advisories-rss":
            assert kwargs["raw"] is True
            calls.append(url)
            return b"""<rss><channel><title>Fixture</title>
              <item><title>Advisory fixture</title><link>https://cert.europa.eu/publications/security-advisories/2026-001/</link>
              <description>Advisory for CVE-2024-0001</description><pubDate>Tue, 15 Dec 2026 10:00:00 CET</pubDate></item>
              <item><title>External fixture</title><link>https://unrelated.example/publications/security-advisories/2026-002/</link>
              <description>CVE-2024-0001</description></item></channel></rss>"""
        assert method == "GET" and url == "https://api.first.org/data/v1/epss"
        assert kwargs["params"] == {"cve": "CVE-2024-0001"}
        calls.append(url)
        return {"data": [
            {"cve": "CVE-2024-0001", "epss": "0.42", "date": "2026-12-15"},
            {"cve": "CVE-2024-9999", "epss": "0.99", "date": "2026-12-15"},
        ]}

    monkeypatch.setattr(providers, "json_request", fixtures)
    monkeypatch.setattr(passive_sources, "cached", lambda name, query, call, ttl: call())
    refresh = path + "/priorities/refresh"
    assert client.post(refresh, headers=other).status_code == 404
    result = client.post(refresh, headers=headers)
    assert result.status_code == 200, result.text
    enriched = client.get(path, headers=headers).json()
    summary = enriched["brief"]["priorities"][0]
    assert summary["priority"] == "P1"
    assert summary["finding_id"] == finding["id"]
    assert summary["title"].startswith("Priorizar a atualização")
    assert "1.2.3" in summary["reason"] and "42,00%" in summary["reason"]
    assert "CVE-2024-9999" not in result.text
    assert {e["provider"] for e in enriched["evidence"]} == {"lab", "kev", "epss", "cert_eu"}
    advisory = next(e for e in enriched["evidence"] if e["provider"] == "cert_eu")
    assert advisory["source_url"] == "https://cert.europa.eu/publications/security-advisories/2026-001/"
    assert advisory["published_at"] == "2026-12-15T09:00:00+00:00" and advisory["event_at"] is None
    assert not enriched["threat_evidence_ids"]
    pdf = client.get(path + "/report", headers=headers)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert len(calls) == 2

    monkeypatch.setenv("GROQ_API_KEY", "fake")
    monkeypatch.setattr(ai_service, "request_groq", lambda payload: {
        "choices": [{"message": {"content": '{"topic":"correlation","summary":"Compromisso alegado"}'}}],
    })
    with pytest.raises(providers.SourceError, match="resposta válida"):
        ai_service.generate_for_dossier(enriched)

    def select_topic(payload):
        context = json.loads(payload["messages"][1]["content"])
        assert "requirements.txt" not in str(context)
        return {"choices": [{"message": {"content": '{"topic":"correlation"}'}}]}

    monkeypatch.setattr(ai_service, "request_groq", select_topic)
    assert client.post(path + "/retry", headers=headers, json={"provider": "ai"}).status_code == 202
    generated = client.get(path, headers=headers).json()["reports"][-1]
    assert generated["is_current"] and generated["prompt_version"] == ai_service.POSTURE_VERSION
    assert len(generated["report"]["intelligence"]["questions"]) == 6
    assert "CISA KEV" in generated["report"]["summary"]
    assert "Compromisso alegado" not in generated["report"]["summary"]

    assert client.post(lab_path + "/findings/" + finding["id"] + "/reviews", headers=headers, json={
        "status": "fixed", "note": "Correção fictícia aplicada", "previous_sequence": 0,
    }).status_code == 201
    updated = client.get(path, headers=headers).json()
    assert not updated["reports"][-1]["is_current"]
    assert updated["brief"]["priorities"] == []
    assert client.post(refresh, headers=headers).status_code == 409


def test_history_and_reputation_in_posture_are_bounded(client, accounts, monkeypatch):
    monkeypatch.setenv("URLSCAN_API_KEY", "fake")
    monkeypatch.setenv("URLSCAN_DAILY_LIMIT", "10")
    monkeypatch.setenv("GOOGLE_SAFE_BROWSING_API_KEY", "fake")
    monkeypatch.setenv("GOOGLE_SAFE_BROWSING_DAILY_LIMIT", "10")
    monkeypatch.setattr(providers, "reserve", lambda *args, **kwargs: None)
    google_calls = []

    def fixture(method, url, **kwargs):
        assert method == "GET"
        if url == "https://urlscan.io/api/v1/search":
            assert "task.visibility:public" in kwargs["params"]["q"]
            return {"results": [{
                "_id": "83a568f1-7590-4d02-a147-6363ff72b707",
                "page": {"domain": "example.com"},
                "task": {"visibility": "public", "time": "2026-12-03T11:00:00Z"},
            }]}
        assert url == "https://safebrowsing.googleapis.com/v5/urls:search"
        google_calls.append(kwargs)
        return {
            "threats": [
                {"url": "https://example.com/", "threatTypes": ["MALWARE", "SOCIAL_ENGINEERING"]},
                {"url": "https://another.example/", "threatTypes": ["UNWANTED_SOFTWARE"]},
            ],
            "cacheDuration": "120.5s",
        }

    def cache_fixture(name, query, call, ttl=3600):
        result = call()
        if name == "google_safe_browsing":
            assert result.cache_seconds == 120.5
        return result

    monkeypatch.setattr(providers, "json_request", fixture)
    monkeypatch.setattr(passive_sources, "cached", cache_fixture)
    headers = accounts[0]
    path = create_dossier(client, headers)
    saved = client.get(path, headers=headers).json()
    assert {entry["provider"] for entry in saved["evidence"]} == {"urlscan"}
    assert not google_calls
    assert saved["evidence"][0]["meta"]["scan_at"] == "2026-12-03T11:00:00+00:00"
    assert saved["evidence"][0]["event_at"] is None and not saved["threat_evidence_ids"]
    response = client.post("/api/v1/investigations", headers=headers, json={
        "target": "https://example.com/private?token=sample", "profile": "posture", "google_reputation": True,
    })
    dossier = client.get("/api/v1/investigations/" + response.json()["id"], headers=headers).json()
    assert google_calls[0]["params"] == {"urls": "https://example.com/", "alt": "json"}
    observation = next(entry for entry in dossier["evidence"] if entry["provider"] == "google_safe_browsing")
    assert "malware" in observation["description"] and "software indesejado" not in observation["description"]
    assert not dossier["threat_evidence_ids"] and not dossier["brief"]["priorities"]
