from io import BytesIO
from types import SimpleNamespace

from pypdf import PdfReader

from app.core import targets
from app.services import investigation_service, scan_service
from app.services.analyzers import http_analyzer
from app.services.analyzers.cookie_attributes import observe_cookie_attributes
from app.services.analyzers.score_service import calculate_score
from app.services.scan_explanations import scan_checks


def test_cookie_attributes_distinguish_none_missing_invalid_and_unreadable():
    cookies = observe_cookie_attributes([
        'privateName="fixture_secret"; eXpIrEs=Tue, 01 Dec 2026 10:00:00 GMT; Secure; HTTPONLY; SameSite=lAx; Partitioned',
        "none_ok=fixture_secret; Secure; SameSite=None",
        "none_bad=fixture_secret; SameSite=None",
        "unknown=fixture_secret; SameSite=Sometimes",
        "old=; HttpOnly",
        "field-without-a-cookie-pair",
        "duplicate=fixture_secret; SameSite=Strict; SameSite=Lax",
    ])
    assert cookies["total"] == 6 and cookies["has_cookies"] is True
    assert [row.get("same_site") for row in cookies["observations"]] == [
        "lax", "none", "none", "invalid", "missing", None, "lax",
    ]
    assert cookies["observations"][0] == {
        "position": 1, "status": "observed", "secure": True, "httponly": True, "same_site": "lax",
    }
    assert cookies["observations"][5] == {"position": 6, "status": "unreadable"}
    assert cookies["all_samesite_valid"] is False
    assert "fixture_secret" not in str(cookies) and "privateName" not in str(cookies)
    assert observe_cookie_attributes(["unknown field"])["has_cookies"] is None
    assert observe_cookie_attributes(["ok=x; Secure", "unknown field"])["all_secure"] is None
    assert observe_cookie_attributes([])["has_cookies"] is False


def test_public_get_records_only_redirect_codes(monkeypatch):
    events = iter([
        SimpleNamespace(status=302, getheaders=lambda: [("Location", "/entry?ignored=fixture_secret")]),
        SimpleNamespace(status=301, getheaders=lambda: [("Location", "/end")]),
        SimpleNamespace(status=200, getheaders=lambda: [("X-Content-Type-Options", "nosniff")]),
    ])
    paths = []

    class Connection:
        def __init__(self, *args, **kwargs):
            self.sock = None

        def request(self, method, path, **kwargs):
            paths.append(path)

        def getresponse(self):
            response = next(events)
            response.headers = SimpleNamespace(get_all=lambda name: None)
            return response

        def close(self):
            pass

    monkeypatch.setattr(targets.http.client, "HTTPConnection", Connection)
    monkeypatch.setattr(targets, "connect_public", lambda *args: SimpleNamespace(close=lambda: None))
    response = targets.public_get("http://example.com/")
    assert paths == ["/", "/entry", "/end"]
    assert response.redirect_statuses == (302, 301)
    assert response.status_code == 200


def test_http_failure_is_unknown_an_explicit_downgrade_is_visible(monkeypatch):
    def origin_unavailable(url):
        if url.startswith("http:"):
            raise OSError("Tempo limite")
        return targets.PublicResponse(url, 200, {}, [])

    monkeypatch.setattr(http_analyzer, "public_get", origin_unavailable)
    measured = http_analyzer.analyze_http("example.com")
    assert measured["http_to_https_redirect"] is None
    assert measured["attempts"]["http"] == {"error": "Tempo limite"}
    assert not any(item["category"] == "http" for item in calculate_score({"http": measured})["findings"])

    def plain_response(url):
        return targets.PublicResponse("http://example.com/", 200, {}, [], redirect_statuses=(302,) if url.startswith("https:") else ())

    monkeypatch.setattr(http_analyzer, "public_get", plain_response)
    measured = http_analyzer.analyze_http("example.com")
    assert measured["https_ok"] is False and measured["http_to_https_redirect"] is False
    assert measured["attempts"]["https"] == {"status_code": 200, "scheme": "http", "redirects": [302]}
    assert any(item["title"] == "O pedido HTTPS terminou em HTTP" for item in calculate_score({"http": measured})["findings"])


def test_cookie_and_http_evidence_survive_both_saved_paths_and_pdfs(client, accounts, monkeypatch):
    def response(url):
        if url.startswith("http:"):
            return targets.PublicResponse(
                "https://example.com/", 200, {"strict-transport-security": "max-age=0"}, [],
                redirect_statuses=(301,),
            )
        return targets.PublicResponse(
            url, 200,
            {"strict-transport-security": "max-age=31536000", "x-content-type-options": "invalid"},
            ["privateName=fixture_secret; Secure; HttpOnly; SameSite=Strict", "other=fixture_secret; SameSite=None"],
        )

    monkeypatch.setattr(http_analyzer, "public_get", response)
    http = http_analyzer.analyze_http("example.com")
    assert http["attempts"]["http"] == {"status_code": 200, "scheme": "https", "redirects": [301]}
    assert http["header_assessments"]["hsts"]["value"] == "max-age=31536000"
    assert http["cookies"]["all_samesite"] is True and http["cookies"]["all_samesite_valid"] is False
    checks = {row["check_id"]: row["observation"] for row in scan_checks({"http": http})}
    assert checks["cookies.all_samesite_valid"] == "Não observado"
    assert "privateName" not in str(checks) and "fixture_secret" not in str(checks)
    measured = {"url": "https://example.com/", "domain": "example.com", "details": {"http": http}}
    measured.update(calculate_score(measured["details"]))
    monkeypatch.setattr(scan_service, "run_website_analysis", lambda url: measured)
    monkeypatch.setattr(investigation_service, "run_website_analysis", lambda url: measured)

    own = accounts[0]
    scan = client.post("/api/v1/scans", headers=own, json={"url": "example.com", "authorized": True})
    assert scan.status_code == 200, scan.text
    dossier = client.post("/api/v1/investigations", headers=own, json={
        "target": "example.com", "profile": "posture", "technical": True, "authorized": True,
    })
    assert dossier.status_code == 202, dossier.text
    for path in (f"/api/v1/scans/{scan.json()['scan_id']}", f"/api/v1/investigations/{dossier.json()['id']}"):
        result = client.get(path, headers=own)
        assert result.status_code == 200 and "fixture_secret" not in result.text and "privateName" not in result.text
        assert "observations" in result.text
        report = client.get(path + "/report", headers=own)
        assert report.status_code == 200
        text = " ".join(page.extract_text() for page in PdfReader(BytesIO(report.content)).pages)
        for marker in ("Cookies observados", "Cookie 2", "None sem Secure", "31536000"):
            assert marker in text
        assert "privateName" not in text and "fixture_secret" not in text
