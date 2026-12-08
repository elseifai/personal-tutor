"""The school's default settings, applied live to every student account.

``student_defaults`` in ``data/system/school.json`` is the single place the
school sets what students get (see ``school_config.DEFAULT_SETTINGS``):

* ``quizzes`` - practice quizzes (the ``deep_question`` learning mode).
* ``web_search`` - web search for school research, with the research-only
  rule in the student policy.
* ``daily_minutes`` / ``daily_questions`` - daily limits (``school_limits``).
* ``homework_help`` - ``graded`` (hints, then full solutions for harder work)
  or ``hints_only``.
* ``auto_read_aloud_max_grade`` - replies are read aloud automatically for
  students up to this grade.
* ``leaderboard`` - the class leaderboard.
* ``clear_chats_each_year`` / ``academic_year_start`` - chats are kept for one
  academic year, then summarised into a pass-on summary and cleared
  (``school_year``).

The values are read on every request rather than copied into each student's
grant, so a change to ``school.json`` reaches every student at once, without
anyone signing in again.
"""

from __future__ import annotations

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

BASE_STUDENT_CAPABILITIES = [
    "chat",
    "mastery_path",
    "immersive_reading",
    "video_lesson",
    "visualize",
]
QUIZ_CAPABILITY = "deep_question"
WEB_SEARCH_TOOL = "web_search"


def student_capabilities(settings: dict[str, Any]) -> list[str]:
    capabilities = list(BASE_STUDENT_CAPABILITIES)
    if settings["student_defaults"]["quizzes"]:
        capabilities.append(QUIZ_CAPABILITY)
    return capabilities


def grade_number(grade: Any) -> int | None:
    """``7``, ``"7"``, ``"Grade 7"``, ``"Class VII"`` -> 7; KG/nursery -> 0."""
    text = str(grade or "").strip().lower()
    if not text:
        return None
    if any(word in text for word in ("kg", "kindergarten", "nursery", "pre-primary")):
        return 0
    match = re.search(r"\d+", text)
    if match:
        return int(match.group())
    roman = re.search(r"\b([ivx]+)\b", text)
    if roman:
        values = {"i": 1, "v": 5, "x": 10}
        total = prev = 0
        for char in reversed(roman.group(1)):
            value = values[char]
            total = total - value if value < prev else total + value
            prev = max(prev, value)
        return total
    return None


def school_student(user_id: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """``(settings, account record)`` when school mode is on and this is a student."""
    from .identity import get_user_by_id
    from .school_config import load_school_settings
    from .school_guardrails import is_student_account

    try:
        settings = load_school_settings()
    except Exception:
        logger.exception("Could not read school settings")
        return None
    if not settings["enabled"]:
        return None
    account = get_user_by_id(user_id)
    if not account or not is_student_account(account[1]):
        return None
    return settings, account[1]


def current_school_student() -> tuple[dict[str, Any], dict[str, Any]] | None:
    from .context import get_current_user

    try:
        user = get_current_user()
    except Exception:
        return None
    if user.is_admin:
        return None
    return school_student(user.id)


def auto_read_aloud(settings: dict[str, Any], record: dict[str, Any]) -> bool:
    limit = settings["student_defaults"]["auto_read_aloud_max_grade"]
    grade = grade_number((record.get("learner_profile") or {}).get("grade_level"))
    return bool(limit) and grade is not None and grade <= limit


def apply_policy_defaults(policy: dict[str, Any], user_id: str) -> dict[str, Any]:
    """Overlay the school's live defaults on a student's learning policy."""
    student = school_student(user_id)
    if student is None:
        return policy
    settings, _record = student
    policy["allowed_capabilities"] = student_capabilities(settings)
    if policy.get("default_capability") not in policy["allowed_capabilities"]:
        policy["default_capability"] = "chat"
    surfaces = set(policy.get("allowed_surfaces") or [])
    policy["allowed_surfaces"] = sorted(surfaces | {"chat", "reading", "learning"})
    return policy


def student_turn_tools() -> list[str] | None:
    """The tools a student's turn may use, or ``None`` when not a school student."""
    student = current_school_student()
    if student is None:
        return None
    settings, _record = student
    return [WEB_SEARCH_TOOL] if settings["student_defaults"]["web_search"] else []


def ui_overrides(ui: dict[str, Any]) -> dict[str, Any]:
    """School-fixed UI settings: English interface, read-aloud for young students."""
    student = current_school_student()
    if student is None:
        return ui
    settings, record = student
    result = {**ui, "language": "en"}
    if auto_read_aloud(settings, record):
        result["voice_autoplay"] = True
    return result


def student_settings_view(settings: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:
    """What the student's app needs to know about the school's defaults."""
    defaults = settings["student_defaults"]
    return {
        "quizzes": defaults["quizzes"],
        "web_search": defaults["web_search"],
        "daily_minutes": defaults["daily_minutes"],
        "daily_questions": defaults["daily_questions"],
        "homework_help": defaults["homework_help"],
        "auto_read_aloud": auto_read_aloud(settings, record),
        "leaderboard": defaults["leaderboard"],
    }


__all__ = [
    "BASE_STUDENT_CAPABILITIES",
    "QUIZ_CAPABILITY",
    "apply_policy_defaults",
    "auto_read_aloud",
    "current_school_student",
    "grade_number",
    "school_student",
    "student_capabilities",
    "student_settings_view",
    "student_turn_tools",
    "ui_overrides",
]
