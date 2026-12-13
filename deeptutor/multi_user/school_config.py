"""School deployment settings: Google sign-in, roles, defaults and guardrails.

The settings live in ``data/system/school.json`` next to the account store, so
the OAuth client secret is never inside a workspace that the sandbox mounts.
A missing file means "school mode off": Google sign-in is unavailable and the
tutor behaves exactly as before.

Example ``data/system/school.json``::

    {
      "enabled": true,
      "school_name": "Example Public School",
      "tutor_name": "ULL India Tutor",
      "default_language": "English",
      "google": {
        "client_id": "....apps.googleusercontent.com",
        "client_secret": "...",
        "redirect_uri": "http://127.0.0.1:8001/api/auth/google/callback",
        "frontend_url": "http://127.0.0.1:3782/",
        "student_domains": ["students.example.edu.in"],
        "teacher_domains": ["example.edu.in"],
        "default_role": "student",
        "role_overrides": {"principal@example.edu.in": "teacher"},
        "parent_links": {"parent@gmail.com": ["child@students.example.edu.in"]},
        "workspace_scopes": ["classroom", "calendar", "tasks"]
      },
      "student_profiles": {
        "child@students.example.edu.in": {"grade_level": "7", "curriculum": "CBSE", "language": "Hindi"}
      },
      "guardrails": {"enabled": true, "extra_blocked_terms": []}
    }

One install can serve several schools. List them under ``schools`` (id ->
name and board), put each student in one with ``student_profiles[email].school``
and each teacher with ``staff_schools[email]``. Classes, leaderboards,
curriculum and doubts are then kept apart per school::

    "schools": {"dps-north": {"name": "DPS North", "board": "CBSE", "classes": ["7-A"]}},
    "staff_schools": {"teacher@dpsnorth.example.in": "dps-north"}

``student_profiles`` is the per-student board, grade and language. It is
applied every time the student signs in, so the school's record stays the
source of truth; a student without a language gets ``default_language``.

``GOOGLE_OAUTH_CLIENT_ID`` and ``GOOGLE_OAUTH_CLIENT_SECRET`` environment
variables override the file, so packaged apps can inject them at launch.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import json
import logging
import os
from pathlib import Path
import re
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import paths

logger = logging.getLogger(__name__)

DEFAULT_REDIRECT_URI = "http://127.0.0.1:8001/api/auth/google/callback"
DEFAULT_FRONTEND_URL = "http://127.0.0.1:3782/"
DEFAULT_LANGUAGE = "English (UK)"
DEFAULT_TIMEZONE = "Asia/Kolkata"

#: Google Workspace apps a school can connect. Each name expands to the
#: read-only scopes the tutor needs; nothing here can send mail or edit data.
WORKSPACE_SCOPES: dict[str, tuple[str, ...]] = {
    "classroom": (
        "https://www.googleapis.com/auth/classroom.courses.readonly",
        "https://www.googleapis.com/auth/classroom.coursework.me.readonly",
        "https://www.googleapis.com/auth/classroom.announcements.readonly",
    ),
    "calendar": ("https://www.googleapis.com/auth/calendar.readonly",),
    "meet": ("https://www.googleapis.com/auth/meetings.space.readonly",),
    "gmail": ("https://www.googleapis.com/auth/gmail.readonly",),
    "sheets": ("https://www.googleapis.com/auth/spreadsheets.readonly",),
    "tasks": ("https://www.googleapis.com/auth/tasks.readonly",),
}
BASE_SCOPES: tuple[str, ...] = ("openid", "email", "profile")

DEFAULT_SETTINGS: dict[str, Any] = {
    "enabled": False,
    "school_name": "",
    "tutor_name": "ULL India Tutor",
    "default_language": DEFAULT_LANGUAGE,
    "google": {
        "client_id": "",
        "client_secret": "",
        # Empty means "work it out from the ports this install runs on".
        "redirect_uri": "",
        "frontend_url": "",
        "student_domains": [],
        "teacher_domains": [],
        "default_role": "student",
        "role_overrides": {},
        "parent_links": {},
        "workspace_scopes": ["classroom", "calendar", "tasks"],
    },
    "student_profiles": {},
    # school id -> {"name": ..., "board": ...}. Empty means a single school.
    "schools": {},
    # teacher email -> school id they teach at.
    "staff_schools": {},
    # teacher email -> classes they see on the teacher dashboard, e.g. ["7-A"].
    # A teacher without an entry sees every class.
    "teacher_classes": {},
    # teacher email -> name shown on their replies, e.g. "Mrs Sharma".
    "staff_names": {},
    "dmit": {"endpoint": "", "api_key": ""},
    "school_mcp": {
        "url": "",
        "headers": {},
        "student_id_field": "email",
        "tools": {
            "timetable": "get_timetable",
            "homework": "get_homework",
            "tests": "get_upcoming_tests",
            "week_plan": "get_week_plan",
        },
    },
    "guardrails": {"enabled": True, "extra_blocked_terms": []},
    # The school's defaults for every student account. Students cannot change
    # these; only the school (this file) can.
    "student_defaults": {
        "quizzes": True,
        "web_search": True,
        "daily_minutes": 60,
        "daily_questions": 100,
        "homework_help": "graded",
        "auto_read_aloud_max_grade": 6,
        "leaderboard": True,
        "clear_chats_each_year": True,
        "academic_year_start": "04-01",
        "timezone": DEFAULT_TIMEZONE,
    },
}


def settings_path() -> Path:
    # Resolved on each call so test fixtures that move SYSTEM_ROOT apply.
    return paths.SYSTEM_ROOT / "school.json"


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(base)
    for key, value in override.items():
        # Recurse into fixed sections; free-form maps (empty by default, such
        # as role_overrides) are taken whole.
        if isinstance(result.get(key), dict) and result[key] and isinstance(value, dict):
            result[key] = _merge(result[key], value)
        elif key in result:
            result[key] = value
    return result


def _local_urls() -> tuple[str, str]:
    """Google callback and web app URLs for the ports this install uses."""
    try:
        from deeptutor.services.config.launch_settings import load_launch_settings

        launch = load_launch_settings()
        backend, frontend = launch.backend_port, launch.frontend_port
    except Exception:
        return DEFAULT_REDIRECT_URI, DEFAULT_FRONTEND_URL
    return (
        f"http://127.0.0.1:{backend}/api/auth/google/callback",
        f"http://127.0.0.1:{frontend}/",
    )


def _lower_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return sorted({str(item).strip().lower() for item in value if str(item).strip()})


def load_school_settings() -> dict[str, Any]:
    """Return validated school settings, falling back to defaults."""
    raw: dict[str, Any] = {}
    path = settings_path()
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                raw = loaded
            else:
                logger.warning("Ignoring %s: expected a JSON object", path)
        except (OSError, json.JSONDecodeError):
            logger.exception("Could not read school settings from %s", path)
    settings = _merge(DEFAULT_SETTINGS, raw)

    google = settings["google"]
    google["client_id"] = os.environ.get("GOOGLE_OAUTH_CLIENT_ID") or str(google["client_id"])
    google["client_secret"] = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET") or str(
        google["client_secret"]
    )
    google["redirect_uri"] = str(google.get("redirect_uri") or "").strip()
    google["frontend_url"] = str(google.get("frontend_url") or "").strip()
    if not google["redirect_uri"] or not google["frontend_url"]:
        redirect_uri, frontend_url = _local_urls()
        google["redirect_uri"] = google["redirect_uri"] or redirect_uri
        google["frontend_url"] = google["frontend_url"] or frontend_url
    google["student_domains"] = _lower_list(google.get("student_domains"))
    google["teacher_domains"] = _lower_list(google.get("teacher_domains"))
    role = str(google.get("default_role") or "student").strip().lower()
    google["default_role"] = role if role in {"student", "parent", "none"} else "student"
    overrides = google.get("role_overrides")
    google["role_overrides"] = (
        {str(k).strip().lower(): str(v) for k, v in overrides.items()}
        if isinstance(overrides, dict)
        else {}
    )
    links = google.get("parent_links")
    google["parent_links"] = (
        {str(k).strip().lower(): _lower_list(v) for k, v in links.items()}
        if isinstance(links, dict)
        else {}
    )
    google["workspace_scopes"] = [
        name for name in _lower_list(google.get("workspace_scopes")) if name in WORKSPACE_SCOPES
    ]

    raw_profiles = settings.get("student_profiles")
    settings["student_profiles"] = (
        {
            str(email).strip().lower(): dict(profile)
            for email, profile in raw_profiles.items()
            if isinstance(profile, dict)
        }
        if isinstance(raw_profiles, dict)
        else {}
    )

    settings["schools"] = _normalize_schools(settings.get("schools"))
    raw_staff = settings.get("staff_schools")
    settings["staff_schools"] = (
        {
            str(k).strip().lower(): school_slug(v)
            for k, v in raw_staff.items()
            if school_slug(v) in settings["schools"]
        }
        if isinstance(raw_staff, dict)
        else {}
    )

    raw_classes = settings.get("teacher_classes")
    settings["teacher_classes"] = (
        {
            str(k).strip().lower(): [str(c).strip() for c in v if str(c).strip()]
            for k, v in raw_classes.items()
            if isinstance(v, list)
        }
        if isinstance(raw_classes, dict)
        else {}
    )

    raw_names = settings.get("staff_names")
    settings["staff_names"] = (
        {str(k).strip().lower(): str(v).strip()[:60] for k, v in raw_names.items()}
        if isinstance(raw_names, dict)
        else {}
    )

    dmit = settings["dmit"]
    dmit["endpoint"] = str(dmit.get("endpoint") or "").strip()
    dmit["api_key"] = os.environ.get("DMIT_API_KEY") or str(dmit.get("api_key") or "")

    school_mcp = settings["school_mcp"]
    school_mcp["url"] = os.environ.get("SCHOOL_MCP_URL") or str(school_mcp.get("url") or "").strip()
    headers = school_mcp.get("headers")
    school_mcp["headers"] = (
        {str(k): str(v) for k, v in headers.items()} if isinstance(headers, dict) else {}
    )
    if os.environ.get("SCHOOL_MCP_TOKEN"):
        school_mcp["headers"]["Authorization"] = f"Bearer {os.environ['SCHOOL_MCP_TOKEN']}"
    school_mcp["student_id_field"] = str(school_mcp.get("student_id_field") or "email")
    tools = school_mcp.get("tools")
    school_mcp["tools"] = (
        {str(k): str(v) for k, v in tools.items() if str(v).strip()}
        if isinstance(tools, dict)
        else {}
    )

    guardrails = settings["guardrails"]
    guardrails["enabled"] = bool(guardrails.get("enabled", True))
    guardrails["extra_blocked_terms"] = _lower_list(guardrails.get("extra_blocked_terms"))

    settings["student_defaults"] = _normalize_student_defaults(settings["student_defaults"])

    settings["enabled"] = bool(settings.get("enabled"))
    settings["default_language"] = (
        str(settings.get("default_language") or "").strip() or DEFAULT_LANGUAGE
    )
    settings["tutor_name"] = str(settings.get("tutor_name") or "").strip() or "ULL India Tutor"
    settings["school_name"] = str(settings.get("school_name") or "").strip()
    return settings


def school_slug(value: Any) -> str:
    """A school id: lower-case letters, digits and hyphens."""
    return re.sub(r"[^a-z0-9]+", "-", str(value or "").strip().lower()).strip("-")[:40]


def _normalize_schools(raw: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(raw, dict):
        return {}
    schools: dict[str, dict[str, Any]] = {}
    for key, value in raw.items():
        school_id = school_slug(key)
        if not school_id:
            continue
        info = value if isinstance(value, dict) else {}
        classes = info.get("classes") if isinstance(info.get("classes"), list) else []
        schools[school_id] = {
            "name": str(info.get("name") or key).strip()[:80],
            "board": str(info.get("board") or "").strip()[:40],
            # Classes the school runs, e.g. ["Nursery-A", "7-B"], listed even
            # before any student in them has signed in.
            "classes": [str(c).strip()[:40] for c in classes if str(c).strip()],
        }
    return schools


def student_school(email: str, settings: dict[str, Any]) -> str:
    """The id of the student's school, or "" for a single-school install."""
    profile = settings["student_profiles"].get(str(email).lower(), {})
    school_id = school_slug(profile.get("school"))
    return school_id if school_id in settings["schools"] else ""


def staff_school(email: str, settings: dict[str, Any]) -> str:
    """The id of the school a teacher works at, or "" when not set."""
    return settings["staff_schools"].get(str(email).lower(), "")


def school_display_name(school_id: str, settings: dict[str, Any]) -> str:
    info = settings["schools"].get(school_id)
    return info["name"] if info else settings["school_name"]


def _int_setting(value: Any, default: int, *, minimum: int = 0) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, number)


def _normalize_student_defaults(raw: dict[str, Any]) -> dict[str, Any]:
    base = DEFAULT_SETTINGS["student_defaults"]
    result = dict(base)
    for key in ("quizzes", "web_search", "leaderboard", "clear_chats_each_year"):
        result[key] = bool(raw.get(key, base[key]))
    # 0 turns a daily limit off.
    result["daily_minutes"] = _int_setting(raw.get("daily_minutes"), base["daily_minutes"])
    result["daily_questions"] = _int_setting(raw.get("daily_questions"), base["daily_questions"])
    help_mode = str(raw.get("homework_help") or "").strip().lower()
    result["homework_help"] = help_mode if help_mode in {"graded", "hints_only"} else "graded"
    result["auto_read_aloud_max_grade"] = _int_setting(
        raw.get("auto_read_aloud_max_grade"), base["auto_read_aloud_max_grade"]
    )
    start = str(raw.get("academic_year_start") or "").strip()
    try:
        month, day = (int(part) for part in start.split("-"))
        datetime(2001, month, day)
        result["academic_year_start"] = f"{month:02d}-{day:02d}"
    except (ValueError, TypeError):
        result["academic_year_start"] = base["academic_year_start"]
    tz_name = str(raw.get("timezone") or "").strip()
    try:
        ZoneInfo(tz_name)
        result["timezone"] = tz_name
    except (ZoneInfoNotFoundError, ValueError):
        result["timezone"] = DEFAULT_TIMEZONE
    return result


def school_timezone(settings: dict[str, Any] | None = None) -> ZoneInfo:
    settings = settings or load_school_settings()
    return ZoneInfo(settings["student_defaults"]["timezone"])


def google_sign_in_configured(settings: dict[str, Any] | None = None) -> bool:
    settings = settings or load_school_settings()
    google = settings["google"]
    return bool(settings["enabled"] and google["client_id"] and google["client_secret"])


def requested_scopes(settings: dict[str, Any]) -> list[str]:
    scopes = list(BASE_SCOPES)
    for name in settings["google"]["workspace_scopes"]:
        scopes.extend(WORKSPACE_SCOPES[name])
    return scopes


def school_mode_enabled() -> bool:
    try:
        return bool(load_school_settings()["enabled"])
    except Exception:
        logger.exception("Could not read school settings")
        return False


def school_managed_policy(user_id: str) -> dict[str, Any] | None:
    """Default learning policy for non-admin accounts in school mode.

    Students get theirs from their grant at sign-up; this covers every other
    ordinary account (parents, teachers, accounts an admin created with a
    password) so no one but the admin can change models, services, tools or
    settings. Returns None outside school mode.
    """
    if not school_mode_enabled():
        return None
    from .google_identity import school_student_grant
    from .identity import get_user_by_id

    account = get_user_by_id(user_id)
    username = account[0] if account else ""
    return school_student_grant(user_id, username)["learning_policy"]
