import hashlib
import ssl
from datetime import datetime, timezone
from app.core.targets import connect_public


def _verified_chain(ssock: ssl.SSLSocket) -> list[str] | None:
    """Identify the verified certificates in order from leaf to trust anchor."""
    try:
        get_chain = getattr(ssock, "get_verified_chain", None)
        if get_chain is not None:
            chain = get_chain()
        else:
            # CPython 3.12 exposes the same verified OpenSSL chain internally.
            legacy = getattr(getattr(ssock, "_sslobj", None), "get_verified_chain", None)
            if legacy is None:
                return None
            chain = [ssl.PEM_cert_to_DER_cert(cert.public_bytes()) for cert in legacy()]
        return [hashlib.sha256(cert).hexdigest() for cert in chain] or None
    except (AttributeError, OSError, TypeError, ValueError):
        # Chain collection is optional metadata; it cannot change the handshake verdict.
        return None


def _certificate_time(value: str | None) -> datetime | None:
    return datetime.fromtimestamp(ssl.cert_time_to_seconds(value), tz=timezone.utc) if value else None


def analyze_tls(domain: str) -> dict:
    result = {
        "https_supported": False,
        "tls_ok": False,
        "issuer": None,
        "subject": None,
        "valid_from": None,
        "valid_to": None,
        "days_remaining": None,
        "expired": None,
        "hostname_match": None,
        "protocol": None,
        "verified_chain_sha256": None,
        "error": None,
    }
    try:
        context = ssl.create_default_context()
        with connect_public(domain, 443) as sock:
            with context.wrap_socket(sock, server_hostname=domain) as ssock:
                cert = ssock.getpeercert()
                result["protocol"] = ssock.version()
                result["verified_chain_sha256"] = _verified_chain(ssock)
        result["https_supported"] = True
        result["tls_ok"] = True
        issuer_parts = cert.get("issuer", [])
        subject_parts = cert.get("subject", [])
        issuer = ", ".join("=".join(item) for part in issuer_parts for item in part)
        subject = ", ".join("=".join(item) for part in subject_parts for item in part)
        not_before = cert.get("notBefore")
        not_after = cert.get("notAfter")
        valid_from = _certificate_time(not_before)
        valid_to = _certificate_time(not_after)
        days_remaining = (valid_to - datetime.now(timezone.utc)).days if valid_to else None
        result.update({
            "issuer": issuer or None,
            "subject": subject or None,
            "valid_from": valid_from.isoformat() if valid_from else None,
            "valid_to": valid_to.isoformat() if valid_to else None,
            "days_remaining": days_remaining,
            "expired": days_remaining is not None and days_remaining < 0,
            "hostname_match": True,
        })
    except ssl.SSLCertVerificationError as exc:
        result.update({"https_supported": True, "tls_ok": False, "hostname_match": False if exc.verify_code == 62 else None, "expired": True if exc.verify_code == 10 else None, "error": str(exc)[:200]})
    except Exception as exc:
        result["error"] = str(exc)
    return result
