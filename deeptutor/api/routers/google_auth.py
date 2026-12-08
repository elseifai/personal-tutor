"""Google sign-in endpoints for school deployments (mounted at /api/auth/google)."""

from __future__ import annotations

import logging
from urllib.parse import urlencode, urljoin

from fastapi import APIRouter, Cookie, Query, Request, Response
from fastapi.responses import RedirectResponse

from deeptutor.multi_user.google_identity import (
    GoogleSignInError,
    build_authorization,
    exchange_code,
    fetch_userinfo,
    provision_account,
    save_workspace_tokens,
    state_is_fresh,
    verified_email,
)
from deeptutor.multi_user.school_config import (
    google_sign_in_configured,
    load_school_settings,
)

logger = logging.getLogger(__name__)

router = APIRouter()

STATE_COOKIE = "dt_google_oauth"
STATE_COOKIE_PATH = "/api/auth/google"


def _safe_next(value: str | None) -> str:
    text = str(value or "/").strip()
    if not text.startswith("/") or text.startswith("//") or "\\" in text:
        return "/"
    return text


def _clear_state_cookie(response: Response) -> None:
    from deeptutor.api.routers.auth import _cookie_attrs

    attrs = _cookie_attrs()
    attrs.update({"key": STATE_COOKIE, "path": STATE_COOKIE_PATH})
    response.delete_cookie(**attrs)


def _frontend_redirect(settings: dict, path: str, **params: str) -> RedirectResponse:
    base = settings["google"]["frontend_url"] or "/"
    target = urljoin(base if base.endswith("/") else base + "/", path.lstrip("/"))
    if params:
        target = f"{target}?{urlencode(params)}"
    return RedirectResponse(target, status_code=302)


async def _fetch_dmit_once(user_id: str, email: str, settings: dict) -> None:
    """Pull the student's DMIT report the first time they sign in."""
    from deeptutor.multi_user.dmit_profile import (
        fetch_dmit_report,
        has_dmit_profile,
        save_dmit_profile,
    )

    if not user_id or has_dmit_profile(user_id):
        return
    try:
        report = await fetch_dmit_report(email, settings)
        if report:
            save_dmit_profile(user_id, report, source="sign_up")
    except Exception:
        # Sign-in must not fail because the assessment service is down; the
        # next sign-in tries again, and an admin can upload the report.
        logger.exception("Could not fetch the DMIT report at sign-in")


@router.get("/config")
async def google_sign_in_config() -> dict:
    """Tell the login page whether to show the Google button."""
    settings = load_school_settings()
    return {
        "enabled": google_sign_in_configured(settings),
        "school_name": settings["school_name"],
    }


@router.get("/start")
async def start_google_sign_in(next: str | None = Query(default=None)) -> Response:
    """Redirect the browser to Google's consent screen."""
    from deeptutor.api.routers.auth import AUTH_ENABLED, _cookie_attrs
    from deeptutor.multi_user.session_handoff import encrypt_ticket_payload

    settings = load_school_settings()
    if not AUTH_ENABLED or not google_sign_in_configured(settings):
        return _frontend_redirect(settings, "/login", error="Google sign-in is not set up.")
    url, sealed = build_authorization(settings, _safe_next(next))
    response = RedirectResponse(url, status_code=302)
    attrs = _cookie_attrs()
    attrs.update({"key": STATE_COOKIE, "path": STATE_COOKIE_PATH})
    response.set_cookie(value=encrypt_ticket_payload(sealed), max_age=600, **attrs)
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/callback")
async def google_sign_in_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    sealed_state: str | None = Cookie(default=None, alias=STATE_COOKIE),
) -> Response:
    """Finish Google sign-in, create the account if needed, and set the session cookie."""
    from deeptutor.api.routers.auth import (
        _COOKIE_MAX_AGE,
        AUTH_ENABLED,
        _cookie_attrs,
    )
    from deeptutor.multi_user.session_handoff import HandoffRejected, decrypt_ticket_payload
    from deeptutor.services.auth import create_token

    settings = load_school_settings()

    def fail(message: str) -> Response:
        response = _frontend_redirect(settings, "/login", error=message)
        _clear_state_cookie(response)
        return response

    if not AUTH_ENABLED or not google_sign_in_configured(settings):
        return fail("Google sign-in is not set up.")
    if error:
        return fail("Google sign-in was cancelled.")
    if not code or not state or not sealed_state:
        return fail("Google sign-in expired. Please try again.")
    try:
        sealed = decrypt_ticket_payload(sealed_state)
    except HandoffRejected:
        return fail("Google sign-in expired. Please try again.")
    if not state_is_fresh(sealed) or sealed.get("state") != state:
        return fail("Google sign-in expired. Please try again.")

    try:
        tokens = await exchange_code(settings, code, str(sealed.get("verifier") or ""))
        email = verified_email(await fetch_userinfo(str(tokens["access_token"])))
        username, record = provision_account(email, settings)
    except GoogleSignInError as exc:
        return fail(exc.message)
    except Exception:
        logger.exception("Google sign-in failed unexpectedly")
        return fail("Google sign-in could not be completed. Please try again.")

    user_id = str(record.get("id") or "")
    try:
        save_workspace_tokens(user_id, tokens)
    except Exception:
        # Sign-in still works; Workspace features ask again later.
        logger.exception("Could not store Google Workspace tokens")

    role = str(record.get("role") or "user")
    if role == "student":
        await _fetch_dmit_once(user_id, username, settings)
    token = create_token(username, role, user_id)
    landing = _safe_next(sealed.get("next"))
    if landing == "/":
        # Each school role lands on its own page.
        landing = {"parent": "/progress", "student": "/today", "teacher": "/my-classes"}.get(
            role, landing
        )
    response = _frontend_redirect(settings, landing)
    response.set_cookie(value=token, max_age=_COOKIE_MAX_AGE, **_cookie_attrs())
    _clear_state_cookie(response)
    response.headers["Cache-Control"] = "no-store"
    logger.info("Google sign-in succeeded (role=%r)", role)
    return response
