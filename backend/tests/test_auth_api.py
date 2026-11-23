"""Phase 1: auth flow through the real FastAPI app (SQLite-backed)."""
from datetime import timedelta
import uuid

from app.core import security


def test_register_login_me(client, make_user):
    headers, _, user_id = make_user("jay@example.com")
    me = client.get("/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "jay@example.com"
    assert me.json()["id"] == user_id
    assert me.json()["role"] == "researcher"


def test_duplicate_registration_rejected(client, make_user):
    make_user("dup@example.com")
    again = client.post("/auth/register", json={"email": "dup@example.com", "password": "another-password"})
    assert again.status_code == 409


def test_short_password_rejected(client):
    r = client.post("/auth/register", json={"email": "s@example.com", "password": "short"})
    assert r.status_code == 422


def test_wrong_password_rejected(client, make_user):
    make_user("wp@example.com", password="right-password-1")
    r = client.post("/auth/login", json={"email": "wp@example.com", "password": "wrong-password-1"})
    assert r.status_code == 401


def test_protected_route_requires_token(client):
    assert client.get("/auth/me").status_code in (401, 403)
    assert client.get("/papers").status_code in (401, 403)


def test_garbage_and_expired_tokens_rejected(client):
    assert client.get("/auth/me", headers={"Authorization": "Bearer not-a-jwt"}).status_code == 401
    expired = security._create_token(uuid.uuid4(), timedelta(seconds=-5), "access")
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


def test_token_types_are_not_interchangeable(client, make_user):
    _, tokens, _ = make_user()
    # a refresh token must not work as an access token...
    r = client.get("/auth/me", headers={"Authorization": f"Bearer {tokens['refresh_token']}"})
    assert r.status_code == 401
    # ...and an access token must not work as a refresh token
    r = client.post("/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert r.status_code == 401


def test_refresh_rotates_and_revokes_old_token(client, make_user):
    _, tokens, _ = make_user()

    first = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert first.status_code == 200, first.text
    new_tokens = first.json()
    assert new_tokens["refresh_token"] != tokens["refresh_token"]

    # the used refresh token is now dead (replay protection)
    replay = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert replay.status_code == 401

    # the new pair works, and can itself be rotated again
    second = client.post("/auth/refresh", json={"refresh_token": new_tokens["refresh_token"]})
    assert second.status_code == 200
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {second.json()['access_token']}"})
    assert me.status_code == 200


def test_logout_revokes_refresh_token(client, make_user):
    headers, tokens, _ = make_user()
    out = client.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]}, headers=headers)
    assert out.status_code == 204
    r = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 401


def test_audit_log_records_auth_events(client, make_user, db):
    from app.models.audit_log import AuditLog

    make_user("audit@example.com")
    actions = {row.action_type for row in db.query(AuditLog).all()}
    assert {"user_registered", "user_logged_in"} <= actions
