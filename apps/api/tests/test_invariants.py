"""Executable tests replacing prose architectural/ADR invariants."""

from __future__ import annotations

from fastapi.testclient import TestClient

from api import errors, schemas


def test_no_login_or_consent_routes_mounted(app):
    paths = {route.path for route in app.routes}
    assert not any(p.startswith("/auth/") for p in paths)
    assert not any(p.startswith("/api/consents") for p in paths)


def test_anonymous_me_never_401_and_issues_cookie_and_header(app):
    with TestClient(app) as c:
        resp = c.get("/api/me")
        assert resp.status_code == 200
        set_cookie = resp.headers.get("set-cookie", "")
        assert "beosabasi_session=" in set_cookie
        assert "HttpOnly" in set_cookie
        assert "SameSite=lax" in set_cookie or "SameSite=Lax" in set_cookie
        token = resp.headers.get("x-session-token")
        assert token and len(token) >= 20


def test_session_token_header_preserves_identity_without_cookies(app):
    with TestClient(app) as c1:
        r1 = c1.get("/api/me")
        assert r1.status_code == 200
        user_id = r1.json()["user_id"]
        token = r1.headers["x-session-token"]

    with TestClient(app) as c2:
        r2 = c2.get("/api/me", headers={"X-Session-Token": token})
        assert r2.status_code == 200
        assert r2.json()["user_id"] == user_id


def test_every_contract_kode_galat_has_indonesian_message():
    missing = [code.value for code in schemas.KodeGalat if code.value not in errors.PESAN]
    assert missing == []
    for code in schemas.KodeGalat:
        assert errors.PESAN[code.value].strip()
