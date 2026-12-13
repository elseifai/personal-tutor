"""Student home, rewards, class leaderboard and the teacher's class view.

Everything here is computed from data the tutor already stores (chat
messages, practice answers, learning paths) at the moment it is asked for, so
there is no separate ledger to keep in step and nothing a student can edit.

**Points (coins).** 1 per question asked, 2 per practice answer, 3 more when
the answer is right, 5 per active day, and 10 per knowledge point mastered.
A week's points (Monday to Sunday in the school's time zone) rank the class
leaderboard, so the ranking rewards effort and resets each week.

**Streak.** Consecutive days with tutor activity. Sundays never break a
streak (a rest day), and neither does today before the student has started.

**Classes.** A student's class is their grade plus ``section`` from
``student_profiles`` in ``school.json`` (for example ``7-A``). The leaderboard
shows first names only: the top 10 plus the student's own rank. A teacher or
the admin can switch it off for a class.

**Teachers** see the classes listed for them in ``teacher_classes`` (every
class when they have no entry), with each student's week and who needs
attention.
"""

from __future__ import annotations

import asyncio
from contextlib import closing
from datetime import date, datetime, timedelta
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any

from . import paths
from .school_config import staff_school, student_school

logger = logging.getLogger(__name__)

POINTS_QUESTION = 1
POINTS_ANSWER = 2
POINTS_CORRECT = 3
POINTS_ACTIVE_DAY = 5
POINTS_MASTERED = 10
LEADERBOARD_SIZE = 10
STREAK_WINDOW_DAYS = 400
_CLASS_LOCK = threading.Lock()


# ---------------------------------------------------------------- raw data


def _connect_ro(db: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _student_paths(user_id: str):
    from .paths import get_path_service_for_scope, scope_for_user

    return get_path_service_for_scope(scope_for_user(user_id, is_admin=False))


def activity(user_id: str) -> dict[str, Any]:
    """Message times, practice answers and learning paths for one student."""
    from .school_dashboard import _mastery_paths

    service = _student_paths(user_id)
    db = service.get_chat_history_db()
    messages: list[float] = []
    answers: list[tuple[float, bool]] = []
    latest_session: dict[str, Any] | None = None
    if db.exists():
        try:
            with closing(_connect_ro(db)) as conn:
                tables = _tables(conn)
                if "messages" in tables:
                    messages = [
                        float(row[0])
                        for row in conn.execute(
                            "SELECT created_at FROM messages WHERE role = 'user'"
                        )
                    ]
                if "notebook_entries" in tables:
                    # Learning-path answers are counted from the path itself.
                    answers = [
                        (float(row[0]), bool(row[1]))
                        for row in conn.execute(
                            "SELECT created_at, is_correct FROM notebook_entries "
                            "WHERE user_answer != '' AND mastery_path_id = ''"
                        )
                    ]
                if "sessions" in tables:
                    columns = {row[1] for row in conn.execute("PRAGMA table_info(sessions)")}
                    where = "WHERE deleted_at IS NULL" if "deleted_at" in columns else ""
                    row = conn.execute(
                        f"SELECT id, title, updated_at FROM sessions {where} "
                        "ORDER BY updated_at DESC LIMIT 1"
                    ).fetchone()
                    if row is not None:
                        latest_session = dict(row)
        except sqlite3.Error:
            logger.warning("Could not read a student's chat data")
    mastery_db = service.get_workspace_dir() / "learning" / "mastery" / "mastery.sqlite3"
    try:
        learning_paths = _mastery_paths(mastery_db)
    except sqlite3.Error:
        learning_paths = []
    for item in learning_paths:
        for attempt in item["state"].get("quiz_attempts") or []:
            if attempt.get("voided"):
                continue
            answers.append((float(attempt.get("timestamp") or 0), bool(attempt.get("is_correct"))))
    from .school_curriculum import curriculum_answers

    answers.extend(curriculum_answers(user_id))
    return {
        "messages": sorted(messages),
        "answers": sorted(answers),
        "learning_paths": learning_paths,
        "latest_session": latest_session,
    }


# ------------------------------------------------------- streaks and points


def _local_day(ts: float, tz: Any) -> date:
    return datetime.fromtimestamp(ts, tz).date()


def streak(active_days: set[date], today: date) -> int:
    """Consecutive active days up to today; Sundays and an unstarted today don't break it."""
    count = 0
    day = today
    if day not in active_days:
        day -= timedelta(days=1)
    for _ in range(STREAK_WINDOW_DAYS):
        if day in active_days:
            count += 1
        elif day.weekday() != 6:  # not a Sunday
            break
        day -= timedelta(days=1)
    return count


def _mastered_points(learning_paths: list[dict[str, Any]]) -> int:
    from .school_dashboard import mastery_summary

    return sum(subject["mastered_points"] for subject in mastery_summary(learning_paths))


def points(
    messages: list[float],
    answers: list[tuple[float, bool]],
    *,
    tz: Any,
    since: float = 0.0,
    mastered: int = 0,
) -> int:
    questions = [ts for ts in messages if ts >= since]
    answered = [(ts, ok) for ts, ok in answers if ts >= since]
    days = {_local_day(ts, tz) for ts in questions}
    return (
        POINTS_QUESTION * len(questions)
        + POINTS_ANSWER * len(answered)
        + POINTS_CORRECT * sum(1 for _ts, ok in answered if ok)
        + POINTS_ACTIVE_DAY * len(days)
        + POINTS_MASTERED * mastered
    )


def week_start(now: float, tz: Any) -> float:
    today = datetime.fromtimestamp(now, tz)
    monday = (today - timedelta(days=today.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return monday.timestamp()


def badges(data: dict[str, Any], streak_days: int) -> list[dict[str, str]]:
    from .school_dashboard import mastery_summary

    earned: list[dict[str, str]] = []
    for days, name in ((3, "3-day streak"), (7, "7-day streak"), (30, "30-day streak")):
        if streak_days >= days:
            earned.append({"id": f"streak_{days}", "name": name})
    if len(data["messages"]) >= 100:
        earned.append({"id": "curious_mind", "name": "Curious mind"})
    correct = sum(1 for _ts, ok in data["answers"] if ok)
    if correct >= 20:
        earned.append({"id": "quiz_whiz", "name": "Quiz whiz"})
    for subject in mastery_summary(data["learning_paths"]):
        if subject["total_points"] and subject["mastery_percent"] >= 80:
            earned.append(
                {"id": f"subject_star:{subject['name']}", "name": f"{subject['name']} star"}
            )
    return earned


def rewards(data: dict[str, Any], *, tz: Any, now: float) -> dict[str, Any]:
    today = _local_day(now, tz)
    active = {_local_day(ts, tz) for ts in data["messages"]}
    streak_days = streak(active, today)
    return {
        "coins": points(
            data["messages"],
            data["answers"],
            tz=tz,
            mastered=_mastered_points(data["learning_paths"]),
        ),
        "points_this_week": points(
            data["messages"], data["answers"], tz=tz, since=week_start(now, tz)
        ),
        "streak_days": streak_days,
        "badges": badges(data, streak_days),
    }


# -------------------------------------------------------------- classes


def class_key(email: str, record: dict[str, Any], settings: dict[str, Any]) -> str:
    school_profile = settings["student_profiles"].get(email.lower(), {})
    grade = str(
        (record.get("learner_profile") or {}).get("grade_level")
        or school_profile.get("grade_level")
        or ""
    ).strip()
    section = str(school_profile.get("section") or "").strip().upper()
    local = (f"{grade}-{section}" if section else grade) if grade else "Unassigned"
    school_id = student_school(email, settings)
    # With several schools the key carries the school, so "7-A" at one school
    # never mixes with "7-A" at another.
    return f"{school_id}:{local}" if school_id else local


def split_class_key(key: str) -> tuple[str, str]:
    """``("dps-north", "7-A")`` for ``"dps-north:7-A"``; ``("", key)`` otherwise."""
    school_id, sep, local = str(key).partition(":")
    return (school_id, local) if sep else ("", str(key))


def school_names(settings: dict[str, Any]) -> dict[str, str]:
    """School id -> display name, for labelling class keys."""
    return {school_id: info["name"] for school_id, info in settings["schools"].items()}


def first_name(email: str, settings: dict[str, Any]) -> str:
    name = str(settings["student_profiles"].get(email.lower(), {}).get("name") or "").strip()
    if not name:
        name = re.split(r"[._\-+0-9]", email.split("@", 1)[0])[0]
    first = name.split()[0] if name.split() else "Student"
    return first[:1].upper() + first[1:]


def school_students(settings: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    from .identity import load_users
    from .school_guardrails import is_student_account

    return [
        (username, record)
        for username, record in load_users().items()
        if isinstance(record, dict) and is_student_account(record) and not record.get("disabled")
    ]


def _class_settings_path() -> Path:
    return paths.SYSTEM_ROOT / "school" / "class_settings.json"


def load_class_settings() -> dict[str, dict[str, Any]]:
    try:
        data = json.loads(_class_settings_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def set_leaderboard_enabled(key: str, enabled: bool) -> None:
    with _CLASS_LOCK:
        data = load_class_settings()
        data.setdefault(key, {})["leaderboard"] = bool(enabled)
        target = _class_settings_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, target)


def leaderboard_enabled(key: str, settings: dict[str, Any]) -> bool:
    if not settings["student_defaults"]["leaderboard"]:
        return False
    return bool(load_class_settings().get(key, {}).get("leaderboard", True))


def teacher_classes(username: str, role: str, settings: dict[str, Any]) -> list[str]:
    """Classes a staff member may see: every class for the admin or an unmapped teacher."""
    every = sorted(
        {class_key(e, r, settings) for e, r in school_students(settings)}
        | {
            f"{school_id}:{local}"
            for school_id, info in settings["schools"].items()
            for local in info.get("classes", [])
        }
    )
    if role == "admin":
        return every
    school_id = staff_school(username, settings)
    if settings["schools"]:
        # A teacher sees only their own school's classes; one with no school
        # set sees none rather than every school's.
        every = [key for key in every if split_class_key(key)[0] == school_id] if school_id else []
    mapped = settings.get("teacher_classes", {}).get(username.lower())
    if not mapped:
        return every
    allowed = {str(item).strip().upper() for item in mapped}
    return [
        key for key in every if key.upper() in allowed or split_class_key(key)[1].upper() in allowed
    ]


def _week_points(user_id: str, tz: Any, since: float) -> int:
    data = activity(user_id)
    return points(data["messages"], data["answers"], tz=tz, since=since)


def leaderboard(
    user_id: str,
    username: str,
    record: dict[str, Any],
    settings: dict[str, Any],
    *,
    now: float | None = None,
) -> dict[str, Any]:
    """The student's class leaderboard for this week: top 10 and their own rank."""
    from .school_config import school_timezone

    now = time.time() if now is None else now
    key = class_key(username, record, settings)
    if not leaderboard_enabled(key, settings):
        return {"enabled": False, "class": key, "entries": [], "me": None}
    tz = school_timezone(settings)
    since = week_start(now, tz)
    rows = []
    for email, student in school_students(settings):
        if class_key(email, student, settings) != key:
            continue
        rows.append(
            {
                "id": str(student.get("id") or ""),
                "name": first_name(email, settings),
                "points": _week_points(str(student.get("id") or ""), tz, since),
            }
        )
    rows.sort(key=lambda row: (-row["points"], row["name"]))
    ranked = []
    previous = None
    rank = 0
    for index, row in enumerate(rows, start=1):
        if row["points"] != previous:
            rank = index
            previous = row["points"]
        ranked.append({**row, "rank": rank, "is_me": row["id"] == user_id})
    me = next((row for row in ranked if row["is_me"]), None)
    week_ends = datetime.fromtimestamp(since, tz) + timedelta(days=7)
    return {
        "enabled": True,
        "class": key,
        "class_size": len(ranked),
        "resets_at": week_ends.isoformat(),
        # Other students are shown by first name only; ids stay server-side.
        "entries": [
            {"rank": r["rank"], "name": r["name"], "points": r["points"], "is_me": r["is_me"]}
            for r in ranked[:LEADERBOARD_SIZE]
        ],
        "me": {"rank": me["rank"], "name": me["name"], "points": me["points"]} if me else None,
    }


# ----------------------------------------------------------- student home


def _next_test(tests: list[dict[str, Any]]) -> dict[str, Any] | None:
    upcoming = [t for t in tests if t.get("days_left") is not None and t["days_left"] >= 0]
    return upcoming[0] if upcoming else None


def _latest_path(learning_paths: list[dict[str, Any]]) -> dict[str, Any] | None:
    from .school_dashboard import mastery_summary

    subjects = mastery_summary(learning_paths)
    if not subjects:
        return None
    top = subjects[0]
    return {"name": top["name"], "mastery_percent": top["mastery_percent"]}


async def student_home(
    user_id: str, username: str, record: dict[str, Any], settings: dict[str, Any]
) -> dict[str, Any]:
    """Everything the student's Today page shows."""
    from .school_config import school_timezone
    from .school_dashboard import student_kpis
    from .school_limits import usage_for
    from .school_student import student_settings_view

    now = time.time()
    tz = school_timezone(settings)
    kpis, data, usage = await asyncio.gather(
        student_kpis(user_id, username, days=7),
        asyncio.to_thread(activity, user_id),
        asyncio.to_thread(usage_for, user_id, settings, now=now),
    )
    board = await asyncio.to_thread(leaderboard, user_id, username, record, settings, now=now)
    reward = rewards(data, tz=tz, now=now)
    school = kpis["school"]
    home = kpis["home"]
    readiness = [
        t["readiness_percent"] for t in school["tests"] if t["readiness_percent"] is not None
    ]
    latest = data["latest_session"]
    return {
        "name": first_name(username, settings),
        "date": datetime.fromtimestamp(now, tz).date().isoformat(),
        "class": class_key(username, record, settings),
        "defaults": student_settings_view(settings, record),
        "usage_today": usage,
        "today": {
            "timetable": school["timetable_today"],
            "homework_pending": school["homework"]["pending"],
            "next_test": _next_test(school["tests"]),
            "school_connected": school["connected"],
        },
        "continue": {
            "learning_path": _latest_path(data["learning_paths"]),
            "chat": {"id": latest["id"], "title": latest["title"]} if latest else None,
        },
        "stats": {
            "streak_days": reward["streak_days"],
            "minutes_today": usage["minutes_used"],
            "practice_accuracy_percent": home["quiz"]["accuracy_percent"],
            "practice_answered": home["quiz"]["answered"],
            "homework_percent": school["homework"]["completion_percent"],
            "test_readiness_percent": round(sum(readiness) / len(readiness)) if readiness else None,
            "average_mastery_percent": home["average_mastery_percent"],
        },
        "rewards": reward,
        "leaderboard": board,
        "doubts": _doubt_counts(user_id),
    }


def _doubt_counts(user_id: str) -> dict[str, int]:
    from .school_doubts import for_student

    doubts = for_student(user_id)
    return {
        "waiting": sum(1 for d in doubts if d["status"] == "waiting"),
        "replied": sum(1 for d in doubts if d["status"] == "replied"),
    }


# ---------------------------------------------------------- teacher view


def _attention(row: dict[str, Any]) -> list[str]:
    reasons = []
    if row["active_days"] == 0:
        reasons.append("No tutor activity this week")
    if row["focus_percent"] is not None and row["focus_percent"] < 60:
        reasons.append("Often off-topic")
    if row["quiz_accuracy_percent"] is not None and row["quiz_accuracy_percent"] < 50:
        reasons.append("Low practice accuracy")
    if row["homework_percent"] is not None and row["homework_percent"] < 50:
        reasons.append("Homework behind")
    if any(
        t["days_left"] is not None
        and 0 <= t["days_left"] <= 7
        and (t["readiness_percent"] or 0) < 50
        for t in row["tests"]
    ):
        reasons.append("Test soon, not ready")
    if row["self_harm_flags"]:
        reasons.append("Raised a wellbeing concern: please check in")
    return reasons


async def class_view(key: str, settings: dict[str, Any], *, days: int = 7) -> dict[str, Any]:
    """Every student in a class with their week, plus class averages."""
    from .school_config import school_timezone
    from .school_dashboard import student_kpis
    from .school_guardrails import focus_summary

    tz = school_timezone(settings)
    now = time.time()
    members = [
        (email, record)
        for email, record in school_students(settings)
        if class_key(email, record, settings) == key
    ]
    limiter = asyncio.Semaphore(8)

    async def one(email: str, record: dict[str, Any]) -> dict[str, Any]:
        user_id = str(record.get("id") or "")
        async with limiter:
            kpis = await student_kpis(user_id, email, days=days)
            data = await asyncio.to_thread(activity, user_id)
        focus = focus_summary(user_id, days=days)
        home, school = kpis["home"], kpis["school"]
        since = now - days * 86400
        row = {
            "id": user_id,
            "email": email,
            "name": first_name(email, settings),
            "learning_minutes": home["learning_minutes"],
            "active_days": home["active_days"],
            "streak_days": rewards(data, tz=tz, now=now)["streak_days"],
            "questions": sum(1 for ts in data["messages"] if ts >= since),
            "quiz_accuracy_percent": home["quiz"]["accuracy_percent"],
            "practice_answered": home["quiz"]["answered"],
            "average_mastery_percent": home["average_mastery_percent"],
            "weakest_subject": min(home["subjects"], key=lambda s: s["mastery_percent"])["name"]
            if home["subjects"]
            else None,
            "homework_percent": school["homework"]["completion_percent"],
            "focus_percent": round(100 * focus["focus_score"])
            if focus["focus_score"] is not None
            else None,
            "self_harm_flags": focus.get("self_harm", 0),
            "tests": school["tests"],
            "points_this_week": points(
                data["messages"], data["answers"], tz=tz, since=week_start(now, tz)
            ),
        }
        row["needs_attention"] = _attention(row)
        row.pop("tests")
        return row

    rows = await asyncio.gather(*(one(email, record) for email, record in members))
    rows = sorted(rows, key=lambda r: (-len(r["needs_attention"]), r["name"]))

    def average(field: str) -> int | None:
        values = [r[field] for r in rows if r[field] is not None]
        return round(sum(values) / len(values)) if values else None

    return {
        "class": key,
        "days": days,
        "students": rows,
        "leaderboard_enabled": leaderboard_enabled(key, settings),
        "averages": {
            "learning_minutes": average("learning_minutes"),
            "quiz_accuracy_percent": average("quiz_accuracy_percent"),
            "average_mastery_percent": average("average_mastery_percent"),
            "homework_percent": average("homework_percent"),
            "focus_percent": average("focus_percent"),
        },
        "active_students": sum(1 for r in rows if r["active_days"]),
        "needs_attention": sum(1 for r in rows if r["needs_attention"]),
    }


__all__ = [
    "activity",
    "badges",
    "class_key",
    "class_view",
    "first_name",
    "leaderboard",
    "leaderboard_enabled",
    "load_class_settings",
    "points",
    "rewards",
    "set_leaderboard_enabled",
    "streak",
    "student_home",
    "teacher_classes",
    "week_start",
]
