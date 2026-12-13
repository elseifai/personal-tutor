"""Check a school's Google sign-in setup and print what to enter in Google Cloud.

Used by ``scripts/check_google_sign_in.py``. Every check is read-only. The only
network call asks Google's token endpoint to redeem a made-up code: Google
answers ``invalid_client`` when the client ID or secret is wrong and
``invalid_grant`` when they are right, so the secret is tested without signing
anyone in.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any
from urllib.parse import urlparse

from .school_config import WORKSPACE_SCOPES, requested_scopes

#: Google Cloud API to enable for each Workspace app (API Library id).
WORKSPACE_APIS: dict[str, tuple[str, str]] = {
    "classroom": ("Google Classroom API", "classroom.googleapis.com"),
    "calendar": ("Google Calendar API", "calendar-json.googleapis.com"),
    "meet": ("Google Meet REST API", "meet.googleapis.com"),
    "gmail": ("Gmail API", "gmail.googleapis.com"),
    "sheets": ("Google Sheets API", "sheets.googleapis.com"),
    "tasks": ("Google Tasks API", "tasks.googleapis.com"),
}

#: Scopes Google treats as "restricted": public use needs a security review.
RESTRICTED_APPS = frozenset({"gmail"})

CLIENT_ID_PATTERN = re.compile(r"^[0-9]+-[a-z0-9]+\.apps\.googleusercontent\.com$")
CALLBACK_PATH = "/api/auth/google/callback"


@dataclass(frozen=True)
class Finding:
    ok: bool
    message: str


def check_settings(
    settings: dict[str, Any], *, auth_enabled: bool, admin_exists: bool
) -> list[Finding]:
    """Return one finding per setup requirement, in the order to fix them."""
    google = settings["google"]
    findings = [
        Finding(bool(settings["enabled"]), 'School mode is on ("enabled": true in school.json).'),
        Finding(auth_enabled, 'Login is on ("enabled": true in data/user/settings/auth.json).'),
        Finding(admin_exists, "The school admin account exists (Google never creates it)."),
        Finding(bool(google["client_id"]), "Client ID is set."),
    ]
    if google["client_id"]:
        findings.append(
            Finding(
                bool(CLIENT_ID_PATTERN.match(google["client_id"])),
                "Client ID looks like 123...-abc....apps.googleusercontent.com.",
            )
        )
    findings.append(Finding(bool(google["client_secret"]), "Client secret is set."))
    redirect = urlparse(google["redirect_uri"])
    findings.append(
        Finding(
            redirect.path == CALLBACK_PATH and redirect.scheme in {"http", "https"},
            f"Redirect URI ends with {CALLBACK_PATH}.",
        )
    )
    if redirect.hostname not in {"127.0.0.1", "localhost"}:
        findings.append(
            Finding(
                redirect.scheme == "https",
                "Redirect URI uses https (Google allows plain http only for 127.0.0.1 or localhost).",
            )
        )
    return findings


def console_steps(settings: dict[str, Any]) -> list[str]:
    """What to enter in Google Cloud Console for these settings."""
    google = settings["google"]
    apps = google["workspace_scopes"]
    lines = [
        "Authorized redirect URI (OAuth client > Web application):",
        f"  {google['redirect_uri']}",
        "Scopes to add on the Data access page:",
        *(f"  {scope}" for scope in requested_scopes(settings)),
    ]
    if apps:
        lines.append("APIs to enable (APIs & Services > Library):")
        for app in apps:
            name, api_id = WORKSPACE_APIS[app]
            lines.append(f"  {name}: https://console.cloud.google.com/apis/library/{api_id}")
    restricted = sorted(set(apps) & RESTRICTED_APPS)
    if restricted:
        lines.append(
            "Note: "
            + ", ".join(restricted)
            + " uses a restricted scope. It works for test users, but publishing"
            " the app to everyone needs Google's security review."
        )
    unused = sorted(set(WORKSPACE_SCOPES) - set(apps))
    if unused:
        lines.append("Not requested (add to workspace_scopes to turn on): " + ", ".join(unused))
    return lines


def interpret_token_probe(status_code: int, payload: Any) -> Finding:
    """Read Google's answer to redeeming a made-up authorization code."""
    error = payload.get("error") if isinstance(payload, dict) else None
    if error == "invalid_grant":
        return Finding(True, "Google accepted the client ID and secret.")
    if error in {"invalid_client", "unauthorized_client"}:
        return Finding(
            False,
            "Google rejected the client ID or secret. Copy both again from the OAuth client.",
        )
    if error == "redirect_uri_mismatch":
        return Finding(False, "Google does not know this redirect URI. Add it to the OAuth client.")
    return Finding(
        False, f"Unexpected answer from Google (HTTP {status_code}, {error or 'no error code'})."
    )


def probe_client(settings: dict[str, Any]) -> Finding:
    """Test the client ID and secret against Google's token endpoint."""
    import httpx

    from .google_identity import TOKEN_URL

    google = settings["google"]
    data = {
        "code": "setup-check-not-a-real-code",
        "client_id": google["client_id"],
        "client_secret": google["client_secret"],
        "redirect_uri": google["redirect_uri"],
        "grant_type": "authorization_code",
    }
    try:
        response = httpx.post(TOKEN_URL, data=data, timeout=15)
    except httpx.HTTPError as exc:
        return Finding(False, f"Could not reach Google to test the client ({type(exc).__name__}).")
    try:
        payload = response.json()
    except ValueError:
        payload = None
    return interpret_token_probe(response.status_code, payload)
