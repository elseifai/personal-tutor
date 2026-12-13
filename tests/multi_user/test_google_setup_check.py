"""Google sign-in setup check: port-derived URLs, findings, console steps."""

from __future__ import annotations

import json

import pytest


@pytest.fixture
def write_school(mu_isolated_root, monkeypatch):
    from deeptutor.multi_user import paths

    monkeypatch.delenv("GOOGLE_OAUTH_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_OAUTH_CLIENT_SECRET", raising=False)
    paths.SYSTEM_ROOT.mkdir(parents=True, exist_ok=True)

    def write(google: dict) -> dict:
        from deeptutor.multi_user.school_config import load_school_settings

        (paths.SYSTEM_ROOT / "school.json").write_text(
            json.dumps({"enabled": True, "google": google}), encoding="utf-8"
        )
        return load_school_settings()

    return write


def test_redirect_follows_backend_port(write_school, monkeypatch):
    monkeypatch.setenv("BACKEND_PORT", "8011")
    monkeypatch.setenv("FRONTEND_PORT", "3782")
    settings = write_school({"client_id": "x"})
    assert settings["google"]["redirect_uri"] == "http://127.0.0.1:8011/api/auth/google/callback"
    assert settings["google"]["frontend_url"] == "http://127.0.0.1:3782/"


def test_explicit_redirect_wins(write_school, monkeypatch):
    monkeypatch.setenv("BACKEND_PORT", "8011")
    settings = write_school({"redirect_uri": "https://tutor.school.in/api/auth/google/callback"})
    assert settings["google"]["redirect_uri"] == "https://tutor.school.in/api/auth/google/callback"


def test_findings_flag_missing_and_bad_values(write_school):
    from deeptutor.multi_user.google_setup_check import check_settings

    settings = write_school(
        {
            "client_id": "not-a-client-id",
            "redirect_uri": "http://tutor.school.in/api/auth/google/callback",
        }
    )
    todo = [
        f.message
        for f in check_settings(settings, auth_enabled=True, admin_exists=False)
        if not f.ok
    ]
    assert any("admin" in m for m in todo)
    assert any("looks like" in m for m in todo)
    assert any("secret" in m for m in todo)
    assert any("https" in m for m in todo)


def test_findings_all_ok(write_school):
    from deeptutor.multi_user.google_setup_check import check_settings

    settings = write_school(
        {
            "client_id": "1234567890-abcdef123.apps.googleusercontent.com",
            "client_secret": "secret",
            "redirect_uri": "http://127.0.0.1:8011/api/auth/google/callback",
        }
    )
    assert all(f.ok for f in check_settings(settings, auth_enabled=True, admin_exists=True))


def test_console_steps_list_uri_scopes_and_apis(write_school):
    from deeptutor.multi_user.google_setup_check import console_steps

    settings = write_school(
        {
            "redirect_uri": "http://127.0.0.1:8011/api/auth/google/callback",
            "workspace_scopes": ["classroom", "gmail"],
        }
    )
    text = "\n".join(console_steps(settings))
    assert "http://127.0.0.1:8011/api/auth/google/callback" in text
    assert "classroom.googleapis.com" in text
    assert "gmail.readonly" in text
    assert "security review" in text
    assert "calendar" in text.split("Not requested")[1]


@pytest.mark.parametrize(
    ("error", "ok"),
    [
        ("invalid_grant", True),
        ("invalid_client", False),
        ("redirect_uri_mismatch", False),
        (None, False),
    ],
)
def test_token_probe(error, ok):
    from deeptutor.multi_user.google_setup_check import interpret_token_probe

    payload = {"error": error} if error else {}
    assert interpret_token_probe(400, payload).ok is ok
