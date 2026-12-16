"""Exercise verification over loopback with a temporary CA, with no external lookups."""
import hashlib
import shutil
import socket
import ssl
import subprocess
from threading import Thread

import pytest

from app.services.analyzers import tls_analyzer


@pytest.mark.skipif(shutil.which("openssl") is None, reason="OpenSSL CLI is required for the local certificates")
def test_negotiated_protocol_and_verified_chain(tmp_path, monkeypatch):
    config = tmp_path / "test.cnf"
    config.write_text(
        "[req]\ndistinguished_name = dn\n[dn]\n"
        "[ca_ext]\nbasicConstraints = critical,CA:TRUE\nkeyUsage = critical,keyCertSign\n"
        "[site]\nsubjectAltName = DNS:fixture.invalid\nbasicConstraints = critical,CA:FALSE\n"
        "extendedKeyUsage = serverAuth\n",
        encoding="ascii",
    )

    def openssl(*args):
        subprocess.run(["openssl", *args], cwd=tmp_path, check=True, capture_output=True, timeout=15)

    openssl(
        "req", "-new", "-x509", "-nodes", "-newkey", "rsa:2048",
        "-subj", "/CN=WebSecAI Fixture CA", "-keyout", "ca.key", "-out", "ca.pem",
        "-days", "2", "-config", "test.cnf", "-extensions", "ca_ext",
    )
    openssl(
        "req", "-new", "-nodes", "-newkey", "rsa:2048",
        "-subj", "/CN=fixture.invalid", "-keyout", "site.key",
        "-out", "site.csr", "-config", "test.cnf",
    )
    openssl(
        "x509", "-req", "-in", "site.csr", "-CA", "ca.pem", "-CAkey", "ca.key",
        "-set_serial", "1", "-out", "site.pem", "-days", "2",
        "-extfile", "test.cnf", "-extensions", "site",
    )

    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.maximum_version = ssl.TLSVersion.TLSv1_2
    server_context.load_cert_chain(tmp_path / "site.pem", tmp_path / "site.key")
    client_context = ssl.create_default_context(cafile=str(tmp_path / "ca.pem"))

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(4)
        address = listener.getsockname()
        failures = []

        def serve():
            try:
                # The second handshake is expected to abort on hostname verification.
                for attempt in range(2):
                    conn, _ = listener.accept()
                    with conn:
                        conn.settimeout(4)
                        try:
                            with server_context.wrap_socket(conn, server_side=True):
                                pass
                        except (ssl.SSLError, ConnectionResetError) as exc:
                            failures.append((attempt, exc))
            except OSError as exc:
                failures.append((-1, exc))

        monkeypatch.setattr(ssl, "create_default_context", lambda: client_context)
        monkeypatch.setattr(tls_analyzer, "connect_public", lambda domain, port: socket.create_connection(address, timeout=4))
        server = Thread(target=serve)
        server.start()
        try:
            result = tls_analyzer.analyze_tls("fixture.invalid")
            invalid = tls_analyzer.analyze_tls("other.invalid")
        finally:
            server.join(timeout=9)

    expected_chain = [
        hashlib.sha256(ssl.PEM_cert_to_DER_cert((tmp_path / name).read_text(encoding="ascii"))).hexdigest()
        for name in ("site.pem", "ca.pem")
    ]
    assert not server.is_alive()
    # Windows can surface the client's rejection as a TCP reset instead of a TLS alert.
    assert len(failures) == 1 and failures[0][0] == 1
    assert result["tls_ok"] is True and result["hostname_match"] is True
    assert result["protocol"] == "TLSv1.2"
    assert "WebSecAI Fixture CA" in result["issuer"]
    assert result["verified_chain_sha256"] == expected_chain
    assert invalid["tls_ok"] is False
    assert invalid["hostname_match"] is False
    assert invalid["verified_chain_sha256"] is None
