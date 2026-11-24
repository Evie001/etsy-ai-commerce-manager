import io
import logging
import struct
import zlib

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.core.config import Config
from app.core.errors import AppError
from app.core.logging import JsonFormatter, redact
from app.main import app
from app.models import AuditLog, Credential
from app.services import platform
from app.services.listings import _csv_safe

from .conftest import png


def test_everything_needs_auth(anon):
    open_paths = {"/api/health", "/api/auth/status", "/api/auth/setup", "/api/auth/login"}
    spec = anon.get("/api/openapi.json").json()["paths"]
    assert len(spec) > 80
    checked = 0
    for path, methods in spec.items():
        if path in open_paths:
            continue
        for m in methods:
            r = anon.request(m.upper(), path.replace("{", "x").replace("}", "x"), json={} if m in ("post", "put", "patch") else None)
            assert r.status_code in (401, 422), (m, path, r.status_code)
            if r.status_code == 422:  # body validation may run first, but must not expose data
                assert r.json()["error"]["code"] == "validation"
            checked += 1
    assert checked > 100


def test_setup_only_once(client):
    with TestClient(app) as c:
        assert c.post("/api/auth/setup", json={"email": "evil@example.com", "password": "another long password"}).status_code == 409


def test_cookie_flags(anon):
    r = anon.post("/api/auth/setup", json={"email": "o@example.com", "password": "correct horse battery"})
    c = next(v for k, v in r.headers.multi_items() if k == "set-cookie" and v.startswith("acm_session"))
    assert "HttpOnly" in c and "SameSite=strict" in c


def test_csrf_required(client):
    good = client.headers.pop("x-csrf-token")
    assert client.post("/api/automation/stop").status_code == 403
    assert client.post("/api/automation/stop", headers={"x-csrf-token": "wrong"}).status_code == 403
    assert client.post("/api/automation/stop", headers={"x-csrf-token": good}).status_code == 200


def test_login_rate_limit_and_audit(client, db):
    with TestClient(app) as c:
        codes = [c.post("/api/auth/login", json={"email": "owner@example.com", "password": "nope"}).status_code for _ in range(10)]
    assert codes[:8] == [401] * 8 and codes[8:] == [429] * 2
    assert db.query(AuditLog).filter_by(action="login", outcome="blocked").count() == 8


def test_weak_password_rejected(anon):
    assert anon.post("/api/auth/setup", json={"email": "o@example.com", "password": "short"}).status_code == 422


def _login(email, pw):
    c = TestClient(app)
    c.__enter__()
    assert c.post("/api/auth/login", json={"email": email, "password": pw}).status_code == 200
    c.headers["x-csrf-token"] = c.cookies["acm_csrf"]
    return c


def test_roles(client):
    for role in ("viewer", "operator"):
        client.post("/api/users", json={"email": f"{role}@example.com", "password": "correct horse battery", "role": role})
    v, o = _login("viewer@example.com", "correct horse battery"), _login("operator@example.com", "correct horse battery")
    assert v.get("/api/dashboard").status_code == 200
    assert v.post("/api/products", json={"name": "abc", "product_type": "mug"}).status_code == 403
    assert o.post("/api/products", json={"name": "abc", "product_type": "mug"}).status_code == 200
    assert o.put("/api/credentials/openai", json={"api_key": "sk-xxxxxxxxxx"}).status_code == 403
    assert o.put("/api/settings/automation", json={"mode": "autonomous"}).status_code == 403
    assert o.post("/api/automation/live", json={"enabled": True, "confirm": "ENABLE LIVE"}).status_code == 403
    v.__exit__(None, None, None)
    o.__exit__(None, None, None)


def test_deactivated_user_loses_session(client):
    u = client.post("/api/users", json={"email": "op@example.com", "password": "correct horse battery", "role": "operator"}).json()
    c = _login("op@example.com", "correct horse battery")
    client.post(f"/api/users/{u['id']}/active?active=false")
    assert c.get("/api/auth/me").status_code == 401
    c.__exit__(None, None, None)


def test_secrets_encrypted_and_never_returned(client, db):
    key = "sk-live-SUPERSECRET-abcdef123456"
    assert client.put("/api/credentials/openai", json={"api_key": key}).status_code == 200
    stored = db.query(Credential).one().secret
    assert "SUPERSECRET" not in stored and platform.get_credential(db, "openai")["api_key"] == key
    for path in ("/api/credentials", "/api/settings", "/api/audit", "/api/ai", "/api/jobs"):
        assert "SUPERSECRET" not in client.get(path).text
    assert client.get("/api/credentials").json()[0]["hint"] == "•••• 3456"


def test_credential_fields_are_closed(client):
    r = client.put("/api/credentials/etsy", json={"keystring": "a", "shared_secret": "b", "redirect_uri": "https://x", "password": "p"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "unknown_field"


def test_log_redaction():
    for s in ("key sk-abcdefghijklmnop", "Authorization: Bearer abc.def.ghi123", "api_key=abcdefgh12345", "AIzaSyA1234567890abcdefghijk"):
        assert "REDACTED" in redact(s)
    rec = logging.LogRecord("x", 20, "f", 1, "token: abcdefghijkl", (), None)
    assert "abcdefghijkl" not in JsonFormatter().format(rec)


def test_production_refuses_weak_config():
    with pytest.raises(ValueError):
        Config(environment="production", _env_file=None)
    with pytest.raises(ValueError):
        Config(environment="production", secret_key="x" * 40, encryption_key="k", _env_file=None)


@pytest.mark.parametrize("key", ["../../etc/passwd", "/etc/passwd", "..\\..\\x", "a/../../b"])
def test_storage_traversal(key):
    with pytest.raises(AppError):
        platform.storage().get(key)


def test_safe_filename():
    assert platform.safe_filename("../../evil\\..\\x.png") == "x.png"
    assert "\r" not in platform.safe_filename("a\r\nSet-Cookie: x.png")


def _product(client, t="mug"):
    return client.post("/api/products", json={"name": "Test product", "product_type": t}).json()["id"]


@pytest.mark.parametrize("name,data", [("x.png", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>"),
                                       ("x.png", b"MZ\x90\x00"), ("x.gif", png(fmt="GIF", mode="RGB")), ("x.png", b"")])
def test_bad_image_uploads(client, name, data):
    r = client.post(f"/api/products/{_product(client)}/images", files={"file": (name, data, "image/png")},
                    data={"kind": "photo", "rights_confirmed": "true"})
    assert r.status_code == 400, r.text


def test_decompression_bomb_rejected(client):
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    bomb = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 60000, 60000, 8, 2, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(b"\0" * 1000)) + chunk(b"IEND", b"")
    r = client.post(f"/api/products/{_product(client)}/images", files={"file": ("b.png", bomb, "image/png")},
                    data={"kind": "photo", "rights_confirmed": "true"})
    assert r.status_code == 400


def test_file_extension_must_match_content(client):
    pid = _product(client, "planner")
    up = lambda n, d: client.post(f"/api/products/{pid}/files", files={"file": (n, d)}).status_code  # noqa: E731
    assert up("a.pdf", b"PK\x03\x04zip") == 400
    assert up("a.exe", b"MZ") == 400
    assert up("a.svg", b"<svg/>") == 400
    assert up("a.pdf", b"%PDF-1.7 hello") == 200


def test_assets_are_sandboxed(client):
    pid = _product(client)
    i = client.post(f"/api/products/{pid}/images", files={"file": ("p.png", png(1200, 1200), "image/png")},
                    data={"kind": "photo", "rights_confirmed": "true"}).json()
    r = client.get(f"/api/assets/{i['asset_id']}")
    assert "sandbox" in r.headers["content-security-policy"] and r.headers["x-content-type-options"] == "nosniff"
    t = client.get(f"/api/assets/{i['asset_id']}?w=100")
    assert Image.open(io.BytesIO(t.content)).width == 100


def test_csv_formula_injection():
    assert _csv_safe("=HYPERLINK(1)") == "'=HYPERLINK(1)" and _csv_safe("normal") == "normal"


def test_unexpected_errors_do_not_leak(client, monkeypatch):
    from app.services import analyst

    def boom(*a, **k):
        raise RuntimeError("postgres password is hunter2")
    monkeypatch.setattr(analyst, "dashboard", boom)
    with TestClient(app, raise_server_exceptions=False) as c:
        c.cookies.update(client.cookies)
        r = c.get("/api/dashboard")
    assert r.status_code == 500 and "hunter2" not in r.text


def test_sql_metacharacters_are_literals(client):
    assert client.get("/api/audit", params={"q": "'; drop table users; --%_"}).status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def test_default_key_cannot_protect_real_credentials(client):
    from app.core.config import get_config
    cfg = get_config()
    cfg.environment = "development"
    try:
        r = client.put("/api/credentials/openai", json={"api_key": "sk-abcdefghijkl"})
    finally:
        cfg.environment = "test"
    assert r.status_code == 409 and r.json()["error"]["code"] == "insecure_key"
