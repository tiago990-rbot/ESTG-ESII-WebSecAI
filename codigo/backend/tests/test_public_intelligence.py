import json

from app.services import passive_sources, providers


def test_public_sources_in_posture_keep_incident_provenance(client, accounts, monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "fixture")
    monkeypatch.setenv("THREATFOX_AUTH_KEY", "fixture")
    monkeypatch.setenv("THREATFOX_DAILY_LIMIT", "10")
    monkeypatch.setenv("SEC_EDGAR_USER_AGENT", "Academic fixture preview@example.com")
    monkeypatch.setattr(passive_sources, "cached", lambda name, query, call, ttl=3600: call())
    calls = []

    def fixture(method, url, **kwargs):
        calls.append(url)
        if url == "https://api.tavily.com/search":
            return {"results": [
                {"url": "https://press.example/notice", "title": "Data breach notice about online service",
                 "content": "example.com notified affected accounts.", "published_date": "2026-10-12"},
                {"url": "https://example.com/security", "title": "Data breach notice about online service",
                 "content": "example.com notified affected accounts.", "published_date": "2026-10-12"},
            ]}
        if url == "https://threatfox-api.abuse.ch/api/v1/":
            assert method == "POST" and kwargs["json"] == {
                "query": "search_ioc", "search_term": "example.com", "exact_match": True,
            }
            return {"query_status": "ok", "data": [
                {"id": 123, "ioc_type": "domain", "ioc": "example.com", "first_seen": "2026-10-12 12:00:00"},
                {"id": 124, "ioc_type": "domain", "ioc": "different.example"},
            ]}
        assert url == "https://data.sec.gov/submissions/CIK0000000321.json"
        assert method == "GET"
        return {"cik": "321", "name": "Emitente fictício", "filings": {"recent": {
            "form": ["8-K", "8-K"], "items": ["1.01", "1.05,9.01"],
            "accessionNumber": ["0000000321-26-000001", "0000000321-26-000002"],
            "filingDate": ["2026-10-10", "2026-10-15"],
        }}}

    monkeypatch.setattr(providers, "json_request", fixture)
    response = client.post("/api/v1/investigations", headers=accounts[0], json={
        "target": "https://example.com/path?token=ignored", "profile": "posture", "sec_cik": "321",
    })
    assert response.status_code == 202, response.text
    dossier = client.get(f"/api/v1/investigations/{response.json()['id']}", headers=accounts[0]).json()
    records = {entry["provider"]: entry for entry in dossier["evidence"]}
    assert len(calls) == 3 and len(dossier["evidence"]) == 3
    assert records["osint"]["meta"]["publisher_group"] == "first_party"
    assert records["osint"]["source_url"] == "https://example.com/security"
    assert records["threatfox"]["meta"]["scan_at"] == "2026-10-12T12:00:00+00:00"
    assert records["threatfox"]["id"] in dossier["threat_evidence_ids"]
    assert records["sec_edgar"]["published_at"] == "2026-10-15" and records["sec_edgar"]["event_at"] is None
    assert records["sec_edgar"]["id"] not in dossier["threat_evidence_ids"]


def test_record_reports_and_detect_malicious_package_in_owned_dossier(client, accounts, monkeypatch):
    monkeypatch.setenv("SECURITY_LAB_ENABLED", "true")
    owner, other = accounts
    response = client.post("/api/v1/investigations", headers=owner, json={
        "target": "example.com", "profile": "posture",
    })
    assert response.status_code == 202
    path = f"/api/v1/investigations/{response.json()['id']}"
    observed = {"provider": "search_console", "date": "2026-01-15", "finding": "malware", "confirmed_scope": True}
    assert client.post(path + "/observations", headers=other, json=observed).status_code == 404
    assert client.post(path + "/observations", headers=owner, json={**observed, "confirmed_scope": False}).status_code == 422
    assert client.post(path + "/observations", headers=owner, json={**observed, "raw": "fixture ignored"}).status_code == 422
    for provider in ("search_console", "shadowserver", "virustotal", "virustotal"):
        result = client.post(path + "/observations", headers=owner, json={**observed, "provider": provider})
        assert result.status_code == 201, result.text
    saved = result.json()
    assert len(saved["evidence"]) == 3 and not saved["threat_evidence_ids"]
    assert all(e["category"] == "owner_observation" and e["event_at"] is None for e in saved["evidence"])

    created = client.post("/api/v1/lab", headers=owner, json={
        "name": "Amostra", "revision": "fixture", "authorized": True,
        "files": [{"path": "requirements.txt", "content": "sample-package==1.0.0\n"}],
    })
    assert created.status_code == 201
    project = created.json()
    scanner_report = {"results": [{"source": {"path": "requirements.txt"}, "packages": [{
        "package": {"name": "sample-package", "version": "1.0.0"},
        "vulnerabilities": [{"id": "MAL-2099-0001", "summary": "Aviso sintético de teste."}],
    }]}]}
    imported = client.post("/api/v1/lab/" + project["id"] + "/imports", headers=owner, json={
        "tool": "osv", "version": "fixture", "source_digest": project["source_digest"], "report_json": json.dumps(scanner_report),
    })
    assert imported.status_code == 201, imported.text
    assert client.post(path + "/lab", headers=owner, json={"project_id": project["id"]}).status_code == 200
    dossier = client.get(path, headers=owner).json()
    assert "pacote malicioso" in dossier["brief"]["priorities"][0]["title"]
    assert any(entry["source_url"] == "https://osv.dev/vulnerability/MAL-2099-0001" for entry in dossier["evidence"])
    assert client.get(path + "/report", headers=owner).content.startswith(b"%PDF")
