"""Google OAuth 2.0 sign-in for school deployments.

The flow is the standard authorization-code flow with PKCE:

1. ``build_authorization`` returns Google's consent URL plus a sealed state
   blob (random state, PKCE verifier, return path) that the router keeps in a
   short-lived HttpOnly cookie.
2. Google redirects to ``redirect_uri`` (``/api/auth/google/callback`` on port
   8001 by default). ``exchange_code`` trades the code for tokens directly with
   Google over TLS using the client secret, and ``fetch_userinfo`` reads the
   verified email from Google's OpenID userinfo endpoint.
3. ``provision_account`` maps the email to a school role and creates the local
   account on first sign-in. Students become learner accounts so their learner
   profile and guardrails apply; parents are linked to their children from the
   ``parent_links`` setting.

Refresh tokens for the read-only Workspace scopes (Classroom, Calendar, Tasks,
...) are stored encrypted under ``data/system/google_tokens`` so later
integrations can read the student's school day without asking again.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import logging
import os
from pathlib import Path
import re
import secrets
from typing import Any
from urllib.parse import urlencode

from . import paths
from .school_config import requested_scopes
from .school_student import BASE_STUDENT_CAPABILITIES, QUIZ_CAPABILITY

logger = logging.getLogger(__name__)

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # nosec B105 - public endpoint URL
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
STATE_LIFETIME_SECONDS = 600
PARENT_PERMISSIONS = frozenset({"view_reports"})


class GoogleSignInError(Exception):
    """A sign-in failure that is safe to show to the person signing in."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def build_authorization(settings: dict[str, Any], next_path: str = "/") -> tuple[str, dict]:
    """Return Google's consent URL and the state to seal into a cookie."""
    google = settings["google"]
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    query = {
        "client_id": google["client_id"],
        "redirect_uri": google["redirect_uri"],
        "response_type": "code",
        "scope": " ".join(requested_scopes(settings)),
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "access_type": "offline",
        "include_granted_scopes": "true",
        "prompt": "select_account",
    }
    sealed = {
        "state": state,
        "verifier": verifier,
        "next": next_path,
        "iat": int(datetime.now(timezone.utc).timestamp()),
    }
    return f"{AUTHORIZE_URL}?{urlencode(query)}", sealed


def state_is_fresh(sealed: dict[str, Any]) -> bool:
    try:
        issued = int(sealed.get("iat", 0))
    except (TypeError, ValueError):
        return False
    now = int(datetime.now(timezone.utc).timestamp())
    return 0 <= now - issued <= STATE_LIFETIME_SECONDS


async def exchange_code(settings: dict[str, Any], code: str, verifier: str) -> dict[str, Any]:
    """Trade an authorization code for Google tokens."""
    import httpx

    google = settings["google"]
    data = {
        "code": code,
        "client_id": google["client_id"],
        "client_secret": google["client_secret"],
        "redirect_uri": google["redirect_uri"],
        "grant_type": "authorization_code",
        "code_verifier": verifier,
    }
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.post(TOKEN_URL, data=data)
    if response.status_code != 200:
        logger.warning("Google token exchange failed with HTTP %s", response.status_code)
        raise GoogleSignInError("Google sign-in could not be completed. Please try again.")
    payload = response.json()
    if not isinstance(payload, dict) or not payload.get("access_token"):
        raise GoogleSignInError("Google sign-in returned no access token.")
    return payload


async def fetch_userinfo(access_token: str) -> dict[str, Any]:
    """Read the signed-in person's verified identity from Google."""
    import httpx

    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.get(
            USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"}
        )
    if response.status_code != 200:
        logger.warning("Google userinfo failed with HTTP %s", response.status_code)
        raise GoogleSignInError("Could not read your Google account details.")
    payload = response.json()
    if not isinstance(payload, dict):
        raise GoogleSignInError("Could not read your Google account details.")
    return payload


def verified_email(userinfo: dict[str, Any]) -> str:
    email = str(userinfo.get("email") or "").strip().lower()
    if not email or "@" not in email:
        raise GoogleSignInError("Your Google account has no email address.")
    if userinfo.get("email_verified") is not True:
        raise GoogleSignInError("Your Google email address is not verified.")
    return email


def resolve_role(email: str, settings: dict[str, Any]) -> tuple[str, str]:
    """Return ``(role, preset)`` for a first-time Google sign-in.

    Order: explicit override, teacher domain, student domain, a parent listed
    in ``parent_links``, then ``default_role`` (``student`` unless the school
    changes it, so every student email can sign in and start learning).
    Google sign-in never creates an admin; admins keep their password login.
    """
    google = settings["google"]
    domain = email.rsplit("@", 1)[-1]
    override = google["role_overrides"].get(email)
    if override in {"teacher", "student", "parent"}:
        return override, "learner" if override == "student" else "standard"
    if domain in google["teacher_domains"]:
        return "teacher", "standard"
    if domain in google["student_domains"]:
        return "student", "learner"
    if email in google["parent_links"]:
        return "parent", "standard"
    if google["default_role"] == "student":
        return "student", "learner"
    if google["default_role"] == "parent":
        return "parent", "standard"
    raise GoogleSignInError(
        "This Google account is not part of the school. Ask the school to add it.",
        status_code=403,
    )


def apply_student_profile(username: str, settings: dict[str, Any]) -> None:
    """Merge the school's board/grade/language record into the learner profile."""
    from .identity import get_learner_profile, set_learner_profile

    current = dict(get_learner_profile(username) or {})
    current.pop("schema_version", None)
    merged = {**current, **settings["student_profiles"].get(username.lower(), {})}
    if not merged.get("language"):
        merged["language"] = settings["default_language"]
    if merged != current:
        try:
            set_learner_profile(username, merged)
        except ValueError:
            logger.warning("Ignoring an invalid student profile in school settings")


def _link_parents(email: str, role: str, settings: dict[str, Any]) -> None:
    from .guardians import authorize_guardian
    from .identity import get_user

    links: dict[str, list[str]] = settings["google"]["parent_links"]
    pairs: list[tuple[str, str]] = []
    if role == "parent":
        pairs = [(email, child) for child in links.get(email, [])]
    elif role == "student":
        pairs = [(parent, email) for parent, children in links.items() if email in children]
    for parent_email, child_email in pairs:
        parent = get_user(parent_email)
        child = get_user(child_email)
        if not parent or not child:
            continue  # linked when the other side signs in
        try:
            authorize_guardian(str(parent["id"]), str(child["id"]), PARENT_PERMISSIONS)
        except ValueError:
            pass  # already linked, or the account types do not allow it


#: Learning modes a school student may use: chat, the guided learning path,
#: reading, short video lessons and visual explanations.
# Every mode a school may turn on; school_student narrows it to the school's
# live defaults on each request (quizzes can be switched off in school.json).
SCHOOL_STUDENT_CAPABILITIES = [*BASE_STUDENT_CAPABILITIES, QUIZ_CAPABILITY]


def age_band_for_grade(grade: Any) -> str:
    """Map a school grade (1-12, or LKG/UKG) to the tutor's age bands."""
    text = str(grade or "").strip().lower()
    match = re.search(r"\d+", text)
    if not match:
        return "6-8" if text in {"lkg", "ukg", "nursery", "kg"} else "9-12"
    number = int(match.group())
    if number <= 3:
        return "6-8"
    if number <= 7:
        return "9-12"
    return "13-15"


def school_student_grant(user_id: str, username: str) -> dict[str, Any]:
    """The learner grant, widened to the school's learning modes and the student's age."""
    from .grants import learner_grant
    from .identity import get_learner_profile

    grant = learner_grant(user_id)
    profile = get_learner_profile(username) or {}
    policy = grant["learning_policy"]
    policy["age_band"] = age_band_for_grade(profile.get("grade_level"))
    policy["allowed_capabilities"] = list(SCHOOL_STUDENT_CAPABILITIES)
    policy["default_capability"] = "chat"
    policy["allowed_surfaces"] = ["chat", "reading", "learning"]
    return grant


def provision_account(email: str, settings: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Return ``(username, record)`` for ``email``, creating it on first sign-in."""
    from deeptutor.services.auth import hash_password

    from .grants import save_grant
    from .identity import get_user, load_users, save_user

    existing = get_user(email)
    if existing is not None:
        if existing.get("disabled"):
            raise GoogleSignInError("This account has been disabled.", status_code=403)
        if str(existing.get("preset") or "standard") == "learner":
            apply_student_profile(email, settings)
        _link_parents(email, str(existing.get("role") or "user"), settings)
        return email, get_user(email) or existing

    if not load_users():
        raise GoogleSignInError(
            "The school administrator must finish setup before anyone can sign in.",
            status_code=403,
        )

    role, preset = resolve_role(email, settings)
    # A random password the person never sees: Google is how they sign in.
    record = save_user(email, hash_password(secrets.token_urlsafe(32)), role=role, preset=preset)  # type: ignore[arg-type]
    if record.get("role") != role:
        # save_user promotes the first account to admin; never via Google.
        from .identity import delete_user

        delete_user(email)
        raise GoogleSignInError(
            "The school administrator must finish setup before anyone can sign in.",
            status_code=403,
        )
    if preset == "learner":
        apply_student_profile(email, settings)
        save_grant(str(record["id"]), school_student_grant(str(record["id"]), email))
    _link_parents(email, role, settings)
    logger.info("Created %s account for a Google sign-in", role)
    return email, get_user(email) or record


# ---------------------------------------------------------------------------
# Workspace token storage
# ---------------------------------------------------------------------------


def _token_dir() -> Path:
    return paths.SYSTEM_ROOT / "google_tokens"


def save_workspace_tokens(user_id: str, tokens: dict[str, Any]) -> None:
    """Keep the refresh token (encrypted) for later read-only Workspace calls."""
    from .session_handoff import encrypt_ticket_payload

    refresh = tokens.get("refresh_token")
    if not refresh or not user_id:
        return
    directory = _token_dir()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    sealed = encrypt_ticket_payload(
        {
            "refresh_token": refresh,
            "scope": str(tokens.get("scope") or ""),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    target = directory / f"{user_id}.jwe"
    tmp = target.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as handle:
        handle.write(sealed)
    os.replace(tmp, target)


def load_workspace_tokens(user_id: str) -> dict[str, Any] | None:
    from .session_handoff import HandoffRejected, decrypt_ticket_payload

    target = _token_dir() / f"{user_id}.jwe"
    try:
        return decrypt_ticket_payload(target.read_text(encoding="ascii").strip())
    except FileNotFoundError:
        return None
    except (OSError, HandoffRejected):
        logger.warning("Stored Google tokens for a user could not be read")
        return None
