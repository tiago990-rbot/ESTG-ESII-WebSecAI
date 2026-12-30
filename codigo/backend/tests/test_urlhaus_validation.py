import importlib.util
import json
from pathlib import Path

import httpx
import pytest

from app.services import providers


@pytest.mark.parametrize("reply,category", [
    (httpx.ConnectTimeout("private-marker"), "tempo de espera"),
    (httpx.ReadTimeout("private-marker"), "tempo de espera"),
    (httpx.ConnectError("private-marker"), "ligação"),
    (httpx.RemoteProtocolError("private-marker"), "transporte"),
    (json.JSONDecodeError("private-marker", "", 0), "JSON"),
    ([], "Estado"),
    ({"query_status": ["private-marker"]}, "Estado"),
    ({"query_status": "ok"}, "Formato"),
    ({"query_status": "ok", "urls": []}, "Formato"),
    ({"query_status": "ok", "urls": [{"unexpected": "private-marker"}]}, "Formato"),
    ({"query_status": "ok", "urls": "private-marker"}, "Formato"),
])
def test_urlhaus_reports_safe_failure_once(monkeypatch, reply, category):
    monkeypatch.setenv("URLHAUS_AUTH_KEY", "synthetic-only")
    calls = []

    def fake(*args, **kwargs):
        calls.append(args[0])
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(providers, "json_request", fake)
    result = providers.guarded(providers.urlhaus, "https://example.com/")
    assert calls == ["POST"]
    assert result.status == "error" and not result.evidence
    assert category in result.message and "URLhaus" in result.message
    assert "private-marker" not in repr(result) and "synthetic-only" not in repr(result)


@pytest.mark.parametrize("status", ["access_denied", "rate_limited"])
def test_urlhaus_preserves_access_and_quota_rejections(monkeypatch, status):
    monkeypatch.setenv("URLHAUS_AUTH_KEY", "synthetic-only")

    def reject(*args, **kwargs):
        raise providers.SourceError(status, "Acesso condicionado.")

    monkeypatch.setattr(providers, "json_request", reject)
    result = providers.guarded(providers.urlhaus, "https://example.com/")
    assert result.status == status and result.message == "Acesso condicionado."


def load_script():
    path = Path(__file__).resolve().parents[1] / "scripts" / "validar_urlhaus.py"
    spec = importlib.util.spec_from_file_location("urlhaus_validation", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_isolated_validation_limits_and_authentication(tmp_path, monkeypatch):
    script = load_script()
    monkeypatch.setattr(script, "ROOT", tmp_path)
    monkeypatch.setenv("URLHAUS_AUTH_KEY", "synthetic-test-key")
    calls = []
    def official(*args, **kwargs):
        calls.append(args)
        return {"query_status": "no_results"}
    monkeypatch.setattr(providers, "json_request", official)
    for attempt in (1, 2):
        result = script.validate()
        assert result["authenticated"] and result["status"] == "no_results"
        assert result["requests_this_run"] == 1 and result["attempt"] == attempt
        assert "synthetic-test-key" not in str(result)
    assert script.validate()["status"] == "limit_reached"
    assert len(calls) == 2


def test_404_does_not_prove_authenticated_no_results(tmp_path, monkeypatch):
    script = load_script()
    monkeypatch.setattr(script, "ROOT", tmp_path)
    monkeypatch.setenv("URLHAUS_AUTH_KEY", "synthetic-test-key")
    def missing(*args, **kwargs):
        raise providers.SourceError("no_results", "HTTP 404 controlado")
    monkeypatch.setattr(providers, "json_request", missing)
    result = script.validate()
    assert result["status"] == "unvalidated_response" and not result["authenticated"]
