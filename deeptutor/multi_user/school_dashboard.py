"""Home and school KPIs for one student, for the parent (and student) dashboard.

Home KPIs come from the student's own tutor data, read-only:

* **Learning time**: minutes of tutor activity per day (chat messages grouped
  into sittings; a gap over 15 minutes starts a new sitting).
* **Active days and streak** over the window.
* **Mastery per subject**: each guided learning path's average mastery and how
  many of its knowledge points are mastered.
* **Quiz accuracy**: share of correct answers this window vs the one before.
* **Focus score**: share of on-topic messages (from the guardrail log).

School KPIs come from the school day sources (school server, Google Classroom):

* **Homework done vs set**, and Classroom work due this week.
* **Test readiness**: for each upcoming test, the mastery of learning paths
  whose name matches the test's subject or syllabus.
"""

from __future__ import annotations

import asyncio
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import sqlite3
import time
from typing import Any

logger = logging.getLogger(__name__)

SITTING_GAP_SECONDS = 15 * 60
MIN_SITTING_MINUTES = 2
DONE_STATUSES = {"done", "submitted", "completed", "turned_in", "returned", "graded"}


def _open_readonly(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        is not None
    )


def learning_time(timestamps: list[float], *, days: int, now: float) -> dict[str, Any]:
    """Minutes per day from message timestamps, grouped into sittings."""
    today = datetime.fromtimestamp(now, timezone.utc).date()
    first = today - timedelta(days=days - 1)
    daily = {(first + timedelta(days=i)).isoformat(): 0.0 for i in range(days)}
    stamps = sorted(
        t
        for t in timestamps
        if t >= datetime.combine(first, datetime.min.time(), timezone.utc).timestamp()
    )
    start = prev = None
    for ts in stamps + [None]:  # type: ignore[list-item]
        if start is not None and (ts is None or ts - prev > SITTING_GAP_SECONDS):
            minutes = max(MIN_SITTING_MINUTES, (prev - start) / 60)
            day = datetime.fromtimestamp(start, timezone.utc).date().isoformat()
            if day in daily:
                daily[day] += minutes
            start = None
        if ts is None:
            break
        if start is None:
            start = ts
        prev = ts
    rounded = {day: round(value) for day, value in daily.items()}
    streak = 0
    for day in sorted(rounded, reverse=True):
        if rounded[day] <= 0:
            break
        streak += 1
    return {
        "total_minutes": sum(rounded.values()),
        "daily_minutes": rounded,
        "active_days": sum(1 for v in rounded.values() if v > 0),
        "streak_days": streak,
    }


def _message_timestamps(chat_db: Path, since: float) -> list[float]:
    if not chat_db.exists():
        return []
    with closing(_open_readonly(chat_db)) as conn:
        if not _table_exists(conn, "messages"):
            return []
        return [
            float(row[0])
            for row in conn.execute(
                "SELECT created_at FROM messages WHERE role = 'user' AND created_at >= ?",
                (since,),
            )
        ]


def _mastery_paths(mastery_db: Path) -> list[dict[str, Any]]:
    if not mastery_db.exists():
        return []
    with closing(_open_readonly(mastery_db)) as conn:
        if not _table_exists(conn, "mastery_paths"):
            return []
        rows = conn.execute("SELECT state_json, updated_at FROM mastery_paths").fetchall()
    paths: list[dict[str, Any]] = []
    for row in rows:
        try:
            state = json.loads(row["state_json"])
        except (TypeError, json.JSONDecodeError):
            continue
        paths.append({"state": state, "updated_at": row["updated_at"]})
    return paths


def mastery_summary(paths: list[dict[str, Any]]) -> list[dict[str, Any]]:
    subjects: list[dict[str, Any]] = []
    for item in paths:
        state = item["state"]
        points: dict[str, float] = {}
        thresholds: dict[str, float] = {}
        names: list[str] = []
        for module in state.get("modules") or []:
            names.append(str(module.get("name") or ""))
            for kp in module.get("knowledge_points") or []:
                points[kp["id"]] = 0.0
                thresholds[kp["id"]] = float(module.get("pass_threshold") or 0.7)
        for kp_id, level in (state.get("mastery_levels") or {}).items():
            if kp_id in points:
                points[kp_id] = float(level)
        qualitative = state.get("qualitative_mastery") or {}
        mastered = sum(
            1
            for kp_id, level in points.items()
            if level >= thresholds[kp_id] or qualitative.get(kp_id) is True
        )
        name = str(state.get("name") or "").strip() or (names[0] if names else "Learning path")
        subjects.append(
            {
                "name": name,
                "modules": [n for n in names if n],
                "mastery_percent": round(100 * sum(points.values()) / len(points)) if points else 0,
                "mastered_points": mastered,
                "total_points": len(points),
                "updated_at": item["updated_at"],
            }
        )
    return sorted(subjects, key=lambda s: s["updated_at"] or 0, reverse=True)


def quiz_accuracy(paths: list[dict[str, Any]], *, days: int, now: float) -> dict[str, Any]:
    window = days * 86400
    current = [0, 0]
    previous = [0, 0]
    for item in paths:
        for attempt in item["state"].get("quiz_attempts") or []:
            if attempt.get("voided"):
                continue
            ts = float(attempt.get("timestamp") or 0)
            bucket = current if ts >= now - window else previous if ts >= now - 2 * window else None
            if bucket is None:
                continue
            bucket[1] += 1
            if attempt.get("is_correct"):
                bucket[0] += 1

    def pct(pair: list[int]) -> int | None:
        return round(100 * pair[0] / pair[1]) if pair[1] else None

    now_pct, before_pct = pct(current), pct(previous)
    return {
        "answered": current[1],
        "accuracy_percent": now_pct,
        "previous_accuracy_percent": before_pct,
        "change": (now_pct - before_pct)
        if now_pct is not None and before_pct is not None
        else None,
    }


def homework_summary(school_day: dict[str, Any]) -> dict[str, Any]:
    items = school_day.get("homework") if isinstance(school_day.get("homework"), list) else []
    done = sum(
        1
        for item in items
        if isinstance(item, dict) and str(item.get("status") or "").lower() in DONE_STATUSES
    )
    classroom = school_day.get("classroom_due") or []
    return {
        "assigned": len(items),
        "done": done,
        "pending": [
            {"subject": i.get("subject", ""), "task": i.get("task", ""), "due": i.get("due", "")}
            for i in items
            if isinstance(i, dict) and str(i.get("status") or "").lower() not in DONE_STATUSES
        ],
        "completion_percent": round(100 * done / len(items)) if items else None,
        "classroom_due_this_week": len(classroom) if isinstance(classroom, list) else 0,
    }


def _matches(test: dict[str, Any], subject: dict[str, Any]) -> bool:
    haystack = " ".join([subject["name"], *subject["modules"]]).lower()
    needles = [str(test.get("subject") or "")] + [str(s) for s in test.get("syllabus") or []]
    return any(n.strip() and n.strip().lower() in haystack for n in needles)


def test_readiness(
    school_day: dict[str, Any], subjects: list[dict[str, Any]], *, now: float
) -> list[dict[str, Any]]:
    tests = school_day.get("tests") if isinstance(school_day.get("tests"), list) else []
    today = datetime.fromtimestamp(now, timezone.utc).date()
    result = []
    for test in tests:
        if not isinstance(test, dict):
            continue
        related = [s for s in subjects if _matches(test, s)]
        readiness = (
            round(sum(s["mastery_percent"] for s in related) / len(related)) if related else None
        )
        try:
            days_left = (datetime.fromisoformat(str(test.get("date"))).date() - today).days
        except ValueError:
            days_left = None
        result.append(
            {
                "subject": test.get("subject", ""),
                "name": test.get("name", ""),
                "date": test.get("date", ""),
                "days_left": days_left,
                "readiness_percent": readiness,
                "practised": bool(related),
            }
        )
    return sorted(result, key=lambda t: (t["days_left"] is None, t["days_left"] or 0))


def _home_metrics(user_id: str, days: int, now: float) -> dict[str, Any]:
    from .paths import get_path_service_for_scope, scope_for_user

    paths = get_path_service_for_scope(scope_for_user(user_id, is_admin=False))
    since = now - days * 86400
    try:
        stamps = _message_timestamps(paths.get_chat_history_db(), since)
    except sqlite3.Error:
        logger.warning("Could not read chat history for the dashboard")
        stamps = []
    mastery_db = paths.get_workspace_dir() / "learning" / "mastery" / "mastery.sqlite3"
    try:
        learning_paths = _mastery_paths(mastery_db)
    except sqlite3.Error:
        logger.warning("Could not read learning paths for the dashboard")
        learning_paths = []
    return {
        "time": learning_time(stamps, days=days, now=now),
        "subjects": mastery_summary(learning_paths),
        "quiz": quiz_accuracy(learning_paths, days=days, now=now),
    }


async def student_kpis(user_id: str, username: str, *, days: int = 7) -> dict[str, Any]:
    """Every dashboard KPI for one student."""
    from .school_day import get_school_day
    from .school_guardrails import focus_summary

    now = time.time()
    home = await asyncio.to_thread(_home_metrics, user_id, days, now)
    try:
        school_day = await get_school_day(user_id, username)
    except Exception:
        logger.warning("School data unavailable for the dashboard")
        school_day = {}
    focus = focus_summary(user_id, days=days)
    subjects = home["subjects"]
    return {
        "student": {"id": user_id, "username": username},
        "days": days,
        "home": {
            "learning_minutes": home["time"]["total_minutes"],
            "daily_minutes": home["time"]["daily_minutes"],
            "active_days": home["time"]["active_days"],
            "streak_days": home["time"]["streak_days"],
            "subjects": subjects,
            "average_mastery_percent": round(
                sum(s["mastery_percent"] for s in subjects) / len(subjects)
            )
            if subjects
            else None,
            "quiz": home["quiz"],
            "focus": focus,
        },
        "school": {
            "homework": homework_summary(school_day),
            "tests": test_readiness(school_day, subjects, now=now),
            "timetable_today": school_day.get("timetable") or [],
            "connected": bool(school_day),
        },
    }
