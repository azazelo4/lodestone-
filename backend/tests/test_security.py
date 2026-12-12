"""Sessions that can be ended on the server, cross-site write protection, security headers, login throttling,
webhook address pinning."""
import datetime as dt
import ipaddress
import os
import socket
import ssl
import tempfile
import threading
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import jwt
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from app import delivery
from app.config import get_settings
from app.security import COOKIE

from .conftest import make_client


def _token(client) -> str:
    return client.cookies.get(COOKIE)


def _bearer(token: str) -> httpx.Client:
    c = make_client()
    c.headers["Authorization"] = f"Bearer {token}"
    return c


def test_logout_ends_the_session_on_the_server(akzhol):
    token = _token(akzhol)
    assert _bearer(token).get("/api/auth/me").status_code == 200
    assert akzhol.post("/api/auth/logout").status_code == 204
    # a copied cookie or token stops working after sign-out
    assert _bearer(token).get("/api/auth/me").status_code == 401


def test_logout_everywhere(akzhol):
    other = make_client("akzhol", "ak-pass")
    assert akzhol.post("/api/auth/logout-all").status_code == 204
    assert other.get("/api/auth/me").status_code == 401
    assert akzhol.get("/api/auth/me").status_code == 401
    assert make_client("akzhol", "ak-pass").get("/api/auth/me").status_code == 200  # a new sign-in works


def test_admin_ends_someones_sessions_and_deactivation_does_too(admin, nurlan):
    uid = nurlan.get("/api/auth/me").json()["id"]
    assert admin.post(f"/api/users/{uid}/sign-out").status_code == 204
    assert nurlan.get("/api/auth/me").status_code == 401
    assert nurlan.post(f"/api/users/{uid}/sign-out").status_code in (401, 403)

    again = make_client("nurlan", "nu-pass")
    token = _token(again)
    assert admin.patch(f"/api/users/{uid}", json={"is_active": False}).status_code == 200
    assert admin.patch(f"/api/users/{uid}", json={"is_active": True}).status_code == 200
    assert _bearer(token).get("/api/auth/me").status_code == 401  # reactivation does not revive old sessions


def test_forged_and_old_tokens_refused(akzhol):
    s = get_settings()
    me = akzhol.get("/api/auth/me").json()["id"]
    exp = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)
    old_style = jwt.encode({"sub": me, "exp": exp}, s.secret_key, algorithm="HS256")  # before sessions: no jti
    assert _bearer(old_style).get("/api/auth/me").status_code == 401
    made_up = jwt.encode({"sub": me, "jti": str(uuid.uuid4()), "exp": exp}, s.secret_key, algorithm="HS256")
    assert _bearer(made_up).get("/api/auth/me").status_code == 401
    # someone else's session id under my name
    nurlan = make_client("nurlan", "nu-pass")
    jti = jwt.decode(_token(nurlan), s.secret_key, algorithms=["HS256"])["jti"]
    swapped = jwt.encode({"sub": me, "jti": jti, "exp": exp}, s.secret_key, algorithm="HS256")
    assert _bearer(swapped).get("/api/auth/me").status_code == 401


def test_password_spraying_is_throttled_per_address(monkeypatch):
    monkeypatch.setattr(get_settings(), "login_max_failures_ip", 4)
    c = make_client()
    for i in range(4):  # four different names, one wrong password each: no single name gets locked
        assert c.post("/api/auth/login", json={"username": f"user{i}", "password": "Winter2026!"}).status_code == 401
    r = c.post("/api/auth/login", json={"username": "akzhol", "password": "ak-pass"})
    assert r.status_code == 429


def test_cross_site_writes_refused(akzhol):
    body = {"key": "CSR", "name": "x"}
    for headers in ({"Origin": "https://evil.example"}, {"Origin": "null"},
                    {"Sec-Fetch-Site": "same-site", "Origin": "https://wiki.corp.local"},
                    {"Sec-Fetch-Site": "cross-site"}):
        r = akzhol.post("/api/projects", json=body, headers=headers)
        assert r.status_code == 403 and r.json()["detail"] == "Cross-site request refused", headers
    # the raw-body upload is the one endpoint a plain HTML form could reach
    r = akzhol.post("/api/issues/CSR-1/attachments", params={"name": "a.txt"}, content=b"x",
                    headers={"Content-Type": "text/plain", "Origin": "https://evil.example"})
    assert r.status_code == 403
    # own origin (base URL or the Host the browser used), and clients that send no Origin
    assert akzhol.post("/api/projects", json=body, headers={"Origin": "https://tracker.test",
                                                            "Sec-Fetch-Site": "same-origin"}).status_code == 201
    assert akzhol.post("/api/projects", json={"key": "CS2", "name": "y"},
                       headers={"Origin": "http://testserver"}).status_code == 201
    assert akzhol.post("/api/projects", json={"key": "CS3", "name": "z"}).status_code == 201
    assert akzhol.get("/api/projects", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 200  # reads pass


def test_security_headers(akzhol):
    api = akzhol.get("/api/auth/me").headers
    assert api["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert api["cache-control"] == "no-store" and api["x-frame-options"] == "DENY"
    assert "camera=()" in api["permissions-policy"]
    assert "strict-transport-security" not in api  # cookie_secure is off in tests
    page = make_client().get("/some/spa/route").headers
    assert "script-src 'self'" in page["content-security-policy"]
    assert "frame-ancestors 'none'" in page["content-security-policy"]


def test_hsts_when_cookies_are_secure(monkeypatch):
    monkeypatch.setattr(get_settings(), "cookie_secure", True)
    assert make_client().get("/api/auth/config").headers["strict-transport-security"] == "max-age=31536000"


def test_comment_owner_who_became_viewer_cannot_edit(akzhol, nurlan):
    akzhol.post("/api/projects", json={"key": "OPS", "name": "Ops", "is_private": True})
    uid = nurlan.get("/api/auth/me").json()["id"]
    akzhol.post("/api/projects/OPS/members", json={"user_id": uid, "role": "member"})
    key = akzhol.post("/api/projects/OPS/issues", json={"title": "t"}).json()["key"]
    c = nurlan.post(f"/api/issues/{key}/comments", json={"body": "mine"}).json()
    assert nurlan.patch(f"/api/comments/{c['id']}", json={"body": "edited"}).status_code == 200
    akzhol.patch(f"/api/projects/OPS/members/{uid}", json={"role": "viewer"})
    assert nurlan.patch(f"/api/comments/{c['id']}", json={"body": "again"}).status_code == 403


# ---------- webhooks connect to the address that was checked
def test_pinned_url():
    url, host, ext = delivery.pinned("https://hooks.slack.com:8443/services/T/B?x=1", "203.0.113.7")
    assert url == "https://203.0.113.7:8443/services/T/B?x=1"
    assert host == {"Host": "hooks.slack.com:8443"} and ext == {"sni_hostname": "hooks.slack.com"}
    assert delivery.pinned("https://h.example/x", "2001:db8::1")[0] == "https://[2001:db8::1]/x"
    assert delivery.pinned("https://h.example/x", None) == ("https://h.example/x", {}, {})


def test_check_url_returns_the_checked_address(monkeypatch):
    monkeypatch.setattr(get_settings(), "webhook_allow_private", False)
    answers = iter([[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.215.14", 443))]])
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: next(answers))
    assert delivery.check_url("https://hooks.example/x") == "93.184.215.14"


@pytest.fixture
def tls_server():
    """HTTPS on 127.0.0.1 with a certificate for hooks.test only."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "hooks.test")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("hooks.test")]), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    d = tempfile.mkdtemp()
    crt, pem = os.path.join(d, "c.pem"), os.path.join(d, "k.pem")
    open(crt, "wb").write(cert.public_bytes(serialization.Encoding.PEM))
    open(pem, "wb").write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                            serialization.NoEncryption()))
    seen = {}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["host"] = self.headers["Host"]
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(crt, pem)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1], crt, seen
    srv.shutdown()


def test_pinned_request_verifies_the_real_host_name(tls_server):
    port, ca, seen = tls_server
    assert ipaddress.ip_address("127.0.0.1")
    url, host, ext = delivery.pinned(f"https://hooks.test:{port}/x", "127.0.0.1")
    with httpx.Client(verify=ssl.create_default_context(cafile=ca)) as c:
        assert c.post(url, json={}, headers=host, extensions=ext).status_code == 200
    assert seen["host"] == f"hooks.test:{port}"
    # the certificate is checked against the original name: another name fails
    url, host, ext = delivery.pinned(f"https://other.test:{port}/x", "127.0.0.1")
    with httpx.Client(verify=ssl.create_default_context(cafile=ca)) as c, pytest.raises(httpx.ConnectError):
        c.post(url, json={}, headers=host, extensions=ext)
