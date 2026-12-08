"""Keep a student's chats for one academic year, then pass a summary on.

When a new academic year starts (``student_defaults.academic_year_start``,
1 April by default, in the school's time zone), the first activity of each
student in the new year does a one-time roll-over:

1. A **pass-on summary** of the year that ended is saved: learning time,
   subjects and their mastery, quiz accuracy, focus, and the topics the
   student worked on (conversation titles). It is built from stored data,
   with no AI call, so it is the same every time and costs nothing.
2. Conversations last active before the new year started are deleted.
   Learning paths and their mastery are kept: they are the student's
   progress, not chat.

The latest summary is given to the tutor as context, so next year's tutor
knows where the student left off, and the dashboards can show it to
parents and teachers. Set ``clear_chats_each_year`` to false to keep chats
(the summary is still made).
"""

from __future__ import annotations

from contextlib import closing
from datetime import date, datetime
import json
import logging
import os
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any

from . import paths

logger = logging.getLogger(__name__)

MAX_TOPICS = 25
_LOCK = threading.Lock()


def year_start(settings: dict[str, Any], *, now: float | None = None) -> date:
    """First day of the academic year that ``now`` falls in."""
    from .school_config import school_timezone

    now = time.time() if now is None else now
    today = datetime.fromtimestamp(now, school_timezone(settings)).date()
    month, day = (
        int(part) for part in settings["student_defaults"]["academic_year_start"].split("-")
    )
    start = date(today.year, month, day)
    return start if today >= start else date(today.year - 1, month, day)


def year_label(start: date) -> str:
    return f"{start.year}-{str(start.year + 1)[-2:]}"


def _timestamp(day: date, settings: dict[str, Any]) -> float:
    from .school_config import school_timezone

    return datetime(day.year, day.month, day.day, tzinfo=school_timezone(settings)).timestamp()


def _summary_dir(user_id: str) -> Path:
    return paths.SYSTEM_ROOT / "school" / "passon" / user_id


def load_pass_on(user_id: str) -> dict[str, Any] | None:
    """The most recent pass-on summary for this student, if any."""
    directory = _summary_dir(user_id)
    if not directory.is_dir():
        return None
    for path in sorted(directory.glob("*.json"), reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict):
            return data
    return None


def _save(user_id: str, label: str, summary: dict[str, Any]) -> None:
    directory = _summary_dir(user_id)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{label}.json"
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, target)


def _old_sessions(db: Path, before: float) -> list[dict[str, Any]]:
    if not db.exists():
        return []
    with closing(sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)) as conn:
        conn.row_factory = sqlite3.Row
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sessions'"
        ).fetchone():
            return []
        rows = conn.execute(
            "SELECT id, title, created_at, updated_at FROM sessions WHERE updated_at < ? "
            "ORDER BY updated_at DESC",
            (before,),
        ).fetchall()
    return [dict(row) for row in rows]


def _year_message_times(db: Path, since: float, until: float) -> list[float]:
    if not db.exists():
        return []
    with closing(sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)) as conn:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='messages'"
        ).fetchone():
            return []
        return [
            float(row[0])
            for row in conn.execute(
                "SELECT created_at FROM messages WHERE role = 'user' "
                "AND created_at >= ? AND created_at < ?",
                (since, until),
            )
        ]


def build_pass_on(
    user_id: str,
    record: dict[str, Any],
    settings: dict[str, Any],
    *,
    ended_year_start: date,
    new_year_start: date,
    sessions: list[dict[str, Any]],
) -> dict[str, Any]:
    from .paths import get_path_service_for_scope, scope_for_user
    from .school_dashboard import _mastery_paths, mastery_summary, quiz_accuracy
    from .school_guardrails import focus_summary
    from .school_limits import active_seconds

    path_service = get_path_service_for_scope(scope_for_user(user_id, is_admin=False))
    since = _timestamp(ended_year_start, settings)
    until = _timestamp(new_year_start, settings)
    stamps = sorted(_year_message_times(path_service.get_chat_history_db(), since, until))
    # Sum sittings; active_seconds treats a trailing sitting as open, so close
    # it at its last message.
    minutes = int(active_seconds(stamps, now=stamps[-1] if stamps else until) // 60)
    mastery_db = path_service.get_workspace_dir() / "learning" / "mastery" / "mastery.sqlite3"
    try:
        learning_paths = _mastery_paths(mastery_db)
    except sqlite3.Error:
        learning_paths = []
    subjects = mastery_summary(learning_paths)
    days = max(1, (new_year_start - ended_year_start).days)
    quiz = quiz_accuracy(learning_paths, days=days, now=until)
    focus = focus_summary(user_id, days=days)
    profile = record.get("learner_profile") or {}
    topics = []
    for session in sessions:
        title = str(session.get("title") or "").strip()
        if title and title != "New conversation" and title not in topics:
            topics.append(title)
        if len(topics) >= MAX_TOPICS:
            break
    strong = [s["name"] for s in subjects if s["mastery_percent"] >= 70]
    needs_work = [s["name"] for s in subjects if s["mastery_percent"] < 50]
    return {
        "academic_year": year_label(ended_year_start),
        "created_at": datetime.now().astimezone().isoformat(),
        "grade_level": str(profile.get("grade_level") or ""),
        "curriculum": str(profile.get("curriculum") or ""),
        "learning_minutes": minutes,
        "questions_asked": len(stamps),
        "conversations": len(sessions),
        "subjects": [
            {
                "name": s["name"],
                "mastery_percent": s["mastery_percent"],
                "mastered_points": s["mastered_points"],
                "total_points": s["total_points"],
            }
            for s in subjects
        ],
        "strong_subjects": strong,
        "needs_work": needs_work,
        "quiz_accuracy_percent": quiz["accuracy_percent"],
        "quiz_answers": quiz["answered"],
        "focus_score": focus["focus_score"],
        "topics": topics,
    }


def prompt_block(summary: dict[str, Any] | None) -> str:
    """The pass-on summary as tutor context for the new year."""
    if not summary:
        return ""
    lines = [
        f"Pass-on summary from last academic year ({summary.get('academic_year', '')}). "
        "Use it to pick up where the student left off; do not read it out to them.",
    ]
    grade = summary.get("grade_level")
    if grade:
        lines.append(f"- Last year's grade: {grade} {summary.get('curriculum') or ''}".rstrip())
    if summary.get("strong_subjects"):
        lines.append(f"- Strong in: {', '.join(summary['strong_subjects'])}")
    if summary.get("needs_work"):
        lines.append(f"- Needed more work in: {', '.join(summary['needs_work'])}")
    for subject in summary.get("subjects", [])[:8]:
        lines.append(f"- {subject['name']}: {subject['mastery_percent']}% mastery")
    if summary.get("quiz_accuracy_percent") is not None:
        lines.append(f"- Quiz accuracy: {summary['quiz_accuracy_percent']}%")
    if summary.get("topics"):
        lines.append(f"- Topics studied: {'; '.join(summary['topics'][:12])}")
    return "\n".join(lines)


def roll_over(
    user_id: str, record: dict[str, Any], settings: dict[str, Any], *, now: float | None = None
) -> bool:
    """Run the yearly roll-over for one student if it is due. True if it ran."""
    from .paths import get_path_service_for_scope, scope_for_user

    new_start = year_start(settings, now=now)
    ended_start = date(new_start.year - 1, new_start.month, new_start.day)
    label = year_label(ended_start)
    if (_summary_dir(user_id) / f"{label}.json").exists():
        return False
    db = get_path_service_for_scope(scope_for_user(user_id, is_admin=False)).get_chat_history_db()
    with _LOCK:
        if (_summary_dir(user_id) / f"{label}.json").exists():
            return False
        try:
            sessions = _old_sessions(db, _timestamp(new_start, settings))
        except sqlite3.Error:
            logger.warning("Could not read chats for the academic year roll-over")
            return False
        if not sessions:
            return False
        summary = build_pass_on(
            user_id,
            record,
            settings,
            ended_year_start=ended_start,
            new_year_start=new_start,
            sessions=sessions,
        )
        _save(user_id, label, summary)
        if settings["student_defaults"]["clear_chats_each_year"]:
            _delete_sessions(db, [str(s["id"]) for s in sessions])
        logger.info("Academic year roll-over done for a student (%d chats)", len(sessions))
        return True


def _delete_sessions(db: Path, session_ids: list[str]) -> None:
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    store = SQLiteSessionStore(db_path=db)
    for session_id in session_ids:
        store._delete_session_sync(session_id)


def pass_on_context(user_id: str, record: dict[str, Any], settings: dict[str, Any]) -> str:
    """Roll over if due, then return the latest pass-on summary as prompt text."""
    try:
        roll_over(user_id, record, settings)
    except Exception:
        logger.exception("Academic year roll-over failed")
    return prompt_block(load_pass_on(user_id))


__all__ = [
    "build_pass_on",
    "load_pass_on",
    "pass_on_context",
    "prompt_block",
    "roll_over",
    "year_label",
    "year_start",
]
