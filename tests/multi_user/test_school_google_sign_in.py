"""Google sign-in for school deployments: roles, profiles, parent links, HTTP flow."""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

SCHOOL = {
    "enabled": True,
    "school_name": "Example School",
    "default_language": "English",
    "google": {
        "client_id": "client-id",
        "client_secret": "client-secret",
        "student_domains": ["students.example.in"],
        "teacher_domains": ["example.in"],
        "default_role": "student",
        "role_overrides": {"head@other.in": "teacher"},
        "parent_links": {"mum@gmail.com": ["asha@students.example.in"]},
        "workspace_scopes": ["calendar", "classroom", "not-a-scope"],
    },
    "student_profiles": {
        "asha@students.example.in": {"grade_level": "7", "curriculum": "CBSE"},
    },
}


@pytest.fixture
def school(mu_isolated_root, seed_user, monkeypatch):
    from deeptutor.multi_user import paths

    monkeypatch.delenv("GOOGLE_OAUTH_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_OAUTH_CLIENT_SECRET", raising=False)
    paths.SYSTEM_ROOT.mkdir(parents=True, exist_ok=True)
    (paths.SYSTEM_ROOT / "school.json").write_text(json.dumps(SCHOOL), encoding="utf-8")
    seed_user("admin", role="admin")
    from deeptutor.multi_user.school_config import load_school_settings

    return load_school_settings()


def test_settings_default_off_without_file(mu_isolated_root):
    from deeptutor.multi_user.school_config import (
        google_sign_in_configured,
        load_school_settings,
    )

    settings = load_school_settings()
    assert settings["enabled"] is False
    assert settings["default_language"] == "English (UK)"
    assert not google_sign_in_configured(settings)


def test_settings_drop_unknown_scopes_and_keep_redirect_on_8001(school):
    from deeptutor.multi_user.school_config import requested_scopes

    assert school["google"]["workspace_scopes"] == ["calendar", "classroom"]
    assert school["google"]["redirect_uri"] == "http://127.0.0.1:8001/api/auth/google/callback"
    scopes = requested_scopes(school)
    assert scopes[:3] == ["openid", "email", "profile"]
    assert all("readonly" in scope for scope in scopes[3:])


@pytest.mark.parametrize(
    ("email", "expected"),
    [
        ("asha@students.example.in", ("student", "learner")),
        ("ms.rao@example.in", ("teacher", "standard")),
        ("head@other.in", ("teacher", "standard")),
        ("mum@gmail.com", ("parent", "standard")),
        ("anyone@gmail.com", ("student", "learner")),
    ],
)
def test_resolve_role(school, email, expected):
    from deeptutor.multi_user.google_identity import resolve_role

    assert resolve_role(email, school) == expected


def test_unknown_accounts_rejected_when_default_role_is_none(school):
    from deeptutor.multi_user.google_identity import GoogleSignInError, resolve_role

    school["google"]["default_role"] = "none"
    with pytest.raises(GoogleSignInError) as exc:
        resolve_role("someone@gmail.com", school)
    assert exc.value.status_code == 403


def test_unverified_email_rejected():
    from deeptutor.multi_user.google_identity import GoogleSignInError, verified_email

    with pytest.raises(GoogleSignInError):
        verified_email({"email": "a@b.in", "email_verified": False})
    assert verified_email({"email": "A@B.in", "email_verified": True}) == "a@b.in"


def test_student_gets_learner_profile_and_parent_link(school):
    from deeptutor.multi_user.google_identity import provision_account
    from deeptutor.multi_user.guardians import list_relationships
    from deeptutor.multi_user.identity import get_learner_profile

    _, parent = provision_account("mum@gmail.com", school)
    assert parent["role"] == "parent"
    _, student = provision_account("asha@students.example.in", school)
    assert student["role"] == "student"
    assert student["preset"] == "learner"

    profile = get_learner_profile("asha@students.example.in")
    assert profile["grade_level"] == "7"
    assert profile["curriculum"] == "CBSE"
    assert profile["language"] == "English"

    links = [
        r
        for r in list_relationships()
        if r["guardian_user_id"] == parent["id"] and r["learner_user_id"] == student["id"]
    ]
    assert len(links) == 1
    assert links[0]["permissions"] == ["view_reports"]

    # Signing in again is idempotent and re-applies the school's record.
    school["student_profiles"]["asha@students.example.in"]["language"] = "Hindi"
    provision_account("asha@students.example.in", school)
    assert get_learner_profile("asha@students.example.in")["language"] == "Hindi"


def test_google_never_creates_first_admin(mu_isolated_root):
    from deeptutor.multi_user.google_identity import GoogleSignInError, provision_account
    from deeptutor.multi_user.identity import load_users
    from deeptutor.multi_user.school_config import load_school_settings

    with pytest.raises(GoogleSignInError):
        provision_account("asha@students.example.in", load_school_settings())
    assert load_users() == {}


def test_workspace_tokens_are_encrypted_at_rest(school):
    from deeptutor.multi_user import paths
    from deeptutor.multi_user.google_identity import (
        load_workspace_tokens,
        save_workspace_tokens,
    )

    save_workspace_tokens("u_1", {"refresh_token": "secret-refresh", "scope": "openid"})
    stored = (paths.SYSTEM_ROOT / "google_tokens" / "u_1.jwe").read_text()
    assert "secret-refresh" not in stored
    assert load_workspace_tokens("u_1")["refresh_token"] == "secret-refresh"


@pytest.fixture
def client(school, monkeypatch):
    from deeptutor.api.routers import google_auth
    import deeptutor.api.routers.auth as auth_router
    from deeptutor.services import auth as auth_service

    monkeypatch.setattr(auth_router, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_service, "AUTH_SECRET", "test-secret")

    async def fake_exchange(settings, code, verifier):
        assert code == "good-code"
        assert verifier
        return {"access_token": "at", "refresh_token": "rt", "scope": "openid"}

    async def fake_userinfo(access_token):
        return {"email": "asha@students.example.in", "email_verified": True}

    monkeypatch.setattr(google_auth, "exchange_code", fake_exchange)
    monkeypatch.setattr(google_auth, "fetch_userinfo", fake_userinfo)
    app = FastAPI()
    app.include_router(google_auth.router, prefix="/api/auth/google")
    return TestClient(app, base_url="http://127.0.0.1:8001")


def test_config_endpoint(client):
    assert client.get("/api/auth/google/config").json() == {
        "enabled": True,
        "school_name": "Example School",
    }


def test_full_sign_in_flow_sets_session_cookie(client):
    from deeptutor.services.auth import decode_token

    start = client.get("/api/auth/google/start?next=/chat", follow_redirects=False)
    assert start.status_code == 302
    location = urlparse(start.headers["location"])
    assert location.netloc == "accounts.google.com"
    query = parse_qs(location.query)
    assert query["redirect_uri"] == ["http://127.0.0.1:8001/api/auth/google/callback"]
    assert query["code_challenge_method"] == ["S256"]
    state = query["state"][0]

    done = client.get(
        f"/api/auth/google/callback?code=good-code&state={state}", follow_redirects=False
    )
    assert done.status_code == 302
    assert done.headers["location"] == "http://127.0.0.1:3782/chat"
    payload = decode_token(client.cookies.get("dt_token"))
    assert payload.username == "asha@students.example.in"
    assert payload.role == "student"


def test_callback_rejects_mismatched_state(client):
    client.get("/api/auth/google/start", follow_redirects=False)
    done = client.get(
        "/api/auth/google/callback?code=good-code&state=forged", follow_redirects=False
    )
    assert done.status_code == 302
    assert "/login?error=" in done.headers["location"]
    assert client.cookies.get("dt_token") is None


def test_open_redirects_are_neutralised(client):
    start = client.get("/api/auth/google/start?next=//evil.example/x", follow_redirects=False)
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    done = client.get(
        f"/api/auth/google/callback?code=good-code&state={state}", follow_redirects=False
    )
    assert done.headers["location"] == "http://127.0.0.1:3782/today"
