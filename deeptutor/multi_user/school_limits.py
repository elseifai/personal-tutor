"""Daily limits for school students: minutes of tutor time and questions asked.

The school sets both in ``student_defaults`` (``daily_minutes`` and
``daily_questions``; 0 turns a limit off). The day runs midnight to midnight
in the school's time zone. Questions are the student's own chat messages;
minutes are sittings of tutor activity, counted the same way as on the parent
dashboard (a gap over 15 minutes starts a new sitting).

When a limit is reached the next turn is refused with a friendly message, and
the app shows what is left today from ``usage_today``.
"""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta
import logging
import sqlite3
import time
from typing import Any

logger = logging.getLogger(__name__)

SITTING_GAP_SECONDS = 15 * 60
# One message on its own still counts as a short sitting.
MIN_SITTING_SECONDS = 60


class DailyLimitReached(PermissionError):
    """The student has used today's tutor time or questions."""


def _day_start(now: float, tz: Any) -> float:
    local = datetime.fromtimestamp(now, tz)
    return local.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def _user_message_times(user_id: str, since: float) -> list[float]:
    from .paths import get_path_service_for_scope, scope_for_user

    db = get_path_service_for_scope(scope_for_user(user_id, is_admin=False)).get_chat_history_db()
    if not db.exists():
        return []
    try:
        with closing(sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)) as conn:
            table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='messages'"
            ).fetchone()
            if table is None:
                return []
            rows = conn.execute(
                "SELECT created_at FROM messages WHERE role = 'user' AND created_at >= ?",
                (since,),
            ).fetchall()
    except sqlite3.Error:
        logger.warning("Could not read chat history for the daily limits")
        return []
    return sorted(float(row[0]) for row in rows)


def active_seconds(stamps: list[float], *, now: float) -> float:
    """Seconds of tutor activity: sittings of messages, the open one up to now."""
    total = 0.0
    start = prev = None
    for ts in stamps:
        if start is not None and ts - prev > SITTING_GAP_SECONDS:
            total += max(MIN_SITTING_SECONDS, prev - start)
            start = None
        if start is None:
            start = ts
        prev = ts
    if start is not None:
        # A sitting still going on counts up to now (at most one gap past
        # the last message), so time spent reading a reply counts too.
        end = min(now, prev + SITTING_GAP_SECONDS)
        total += max(MIN_SITTING_SECONDS, end - start)
    return total


def usage_for(
    user_id: str, settings: dict[str, Any], *, now: float | None = None
) -> dict[str, Any]:
    from .school_config import school_timezone

    now = time.time() if now is None else now
    tz = school_timezone(settings)
    start = _day_start(now, tz)
    stamps = _user_message_times(user_id, start)
    defaults = settings["student_defaults"]
    minutes_used = int(active_seconds(stamps, now=now) // 60)
    questions_used = len(stamps)
    minute_limit = defaults["daily_minutes"]
    question_limit = defaults["daily_questions"]
    resets_at = datetime.fromtimestamp(start, tz) + timedelta(days=1)
    return {
        "minutes_used": minutes_used,
        "minutes_limit": minute_limit,
        "minutes_left": max(0, minute_limit - minutes_used) if minute_limit else None,
        "questions_used": questions_used,
        "questions_limit": question_limit,
        "questions_left": max(0, question_limit - questions_used) if question_limit else None,
        "resets_at": resets_at.isoformat(),
    }


def limit_message(usage: dict[str, Any]) -> str | None:
    if usage["questions_limit"] and usage["questions_used"] >= usage["questions_limit"]:
        return (
            f"You've asked your {usage['questions_limit']} questions for today. Brilliant "
            "effort! Take a break, revise what you learnt, and come back tomorrow."
        )
    if usage["minutes_limit"] and usage["minutes_used"] >= usage["minutes_limit"]:
        hours = usage["minutes_limit"] / 60
        amount = (
            f"{usage['minutes_limit']} minutes"
            if usage["minutes_limit"] % 60
            else f"{int(hours)} hour{'s' if hours != 1 else ''}"
        )
        return (
            f"You've used your {amount} with the tutor today. Well done! Time for a "
            "break: come back tomorrow to carry on."
        )
    return None


def enforce_daily_limits() -> None:
    """Refuse the turn when the signed-in student has used today's limits."""
    from .context import get_current_user
    from .school_student import current_school_student

    student = current_school_student()
    if student is None:
        return
    settings, _record = student
    message = limit_message(usage_for(get_current_user().id, settings))
    if message:
        raise DailyLimitReached(message)


__all__ = [
    "DailyLimitReached",
    "active_seconds",
    "enforce_daily_limits",
    "limit_message",
    "usage_for",
]
