"""Ask my teacher: doubts the AI tutor could not settle go to the class's teachers.

A student raises a doubt (subject, question, optionally what they already
tried). Teachers who can see the student's class answer it from their queue.
Each doubt is ``waiting`` (no teacher reply yet), ``replied`` (the teacher
answered; the student can reply back or mark it resolved) or ``resolved``.
A student reply after a teacher's answer sets it back to ``waiting``.

Doubts are stored one file each under ``data/system/school/doubts/``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import threading
import time
from typing import Any

from . import paths

WAITING = "waiting"
REPLIED = "replied"
RESOLVED = "resolved"
STATUSES = (WAITING, REPLIED, RESOLVED)
MAX_TEXT = 4000
MAX_OPEN_PER_STUDENT = 20
_LOCK = threading.Lock()


class DoubtError(ValueError):
    """The doubt or reply is not valid."""


def _dir() -> Path:
    return paths.SYSTEM_ROOT / "school" / "doubts"


def _path(doubt_id: str) -> Path:
    if not doubt_id.startswith("d_") or not doubt_id[2:].isalnum():
        raise LookupError("Doubt not found.")
    return _dir() / f"{doubt_id}.json"


def _save(doubt: dict[str, Any]) -> None:
    target = _path(doubt["id"])
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(doubt, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, target)


def load_doubt(doubt_id: str) -> dict[str, Any]:
    try:
        data = json.loads(_path(doubt_id).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LookupError("Doubt not found.") from exc
    if not isinstance(data, dict):
        raise LookupError("Doubt not found.")
    return data


def all_doubts() -> list[dict[str, Any]]:
    directory = _dir()
    if not directory.is_dir():
        return []
    result = []
    for path in directory.glob("d_*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict):
            result.append(data)
    return sorted(result, key=lambda d: d.get("updated_at") or 0, reverse=True)


def _text(value: Any, field: str, limit: int = MAX_TEXT) -> str:
    text = str(value or "").strip()
    if not text:
        raise DoubtError(f"Please write the {field}.")
    return text[:limit]


def raise_doubt(
    *,
    student_id: str,
    student_email: str,
    student_name: str,
    class_key: str,
    subject: str,
    question: str,
    tried: str = "",
) -> dict[str, Any]:
    with _LOCK:
        open_count = sum(
            1 for d in all_doubts() if d["student_id"] == student_id and d["status"] != RESOLVED
        )
        if open_count >= MAX_OPEN_PER_STUDENT:
            raise DoubtError(
                "You have many open doubts. Mark answered ones as resolved before asking more."
            )
        now = time.time()
        doubt = {
            "id": f"d_{secrets.token_hex(8)}",
            "student_id": student_id,
            "student_email": student_email,
            "student_name": student_name,
            "class": class_key,
            "subject": _text(subject, "subject", 80),
            "question": _text(question, "question"),
            "tried": str(tried or "").strip()[:MAX_TEXT],
            "status": WAITING,
            "created_at": now,
            "updated_at": now,
            "messages": [],
        }
        _save(doubt)
    return doubt


def _append(doubt_id: str, *, author: str, name: str, text: str, status: str) -> dict[str, Any]:
    with _LOCK:
        doubt = load_doubt(doubt_id)
        if doubt["status"] == RESOLVED and author == "student":
            raise DoubtError("This doubt is resolved. Ask a new one instead.")
        now = time.time()
        doubt["messages"].append(
            {"author": author, "name": name, "text": _text(text, "reply"), "at": now}
        )
        doubt["status"] = status
        doubt["updated_at"] = now
        _save(doubt)
    return doubt


def teacher_reply(doubt_id: str, *, teacher_name: str, text: str) -> dict[str, Any]:
    return _append(doubt_id, author="teacher", name=teacher_name, text=text, status=REPLIED)


def student_reply(doubt_id: str, *, student_name: str, text: str) -> dict[str, Any]:
    return _append(doubt_id, author="student", name=student_name, text=text, status=WAITING)


def resolve(doubt_id: str) -> dict[str, Any]:
    with _LOCK:
        doubt = load_doubt(doubt_id)
        doubt["status"] = RESOLVED
        doubt["updated_at"] = time.time()
        _save(doubt)
    return doubt


def for_student(student_id: str) -> list[dict[str, Any]]:
    return [_student_view(d) for d in all_doubts() if d["student_id"] == student_id]


def _student_view(doubt: dict[str, Any]) -> dict[str, Any]:
    # A student sees their own thread; the email stays with staff.
    return {k: v for k, v in doubt.items() if k not in {"student_email", "student_id"}}


def for_classes(classes: list[str], status: str | None = None) -> list[dict[str, Any]]:
    allowed = {c.upper() for c in classes}
    doubts = [d for d in all_doubts() if str(d.get("class", "")).upper() in allowed]
    if status in STATUSES:
        doubts = [d for d in doubts if d["status"] == status]
    # Oldest waiting doubts first: they have waited longest.
    return sorted(
        doubts,
        key=lambda d: (
            d["status"] != WAITING,
            d["updated_at"] if d["status"] == WAITING else -d["updated_at"],
        ),
    )


def counts(classes: list[str]) -> dict[str, int]:
    doubts = for_classes(classes)
    return {status: sum(1 for d in doubts if d["status"] == status) for status in STATUSES}


__all__ = [
    "DoubtError",
    "REPLIED",
    "RESOLVED",
    "WAITING",
    "all_doubts",
    "counts",
    "for_classes",
    "for_student",
    "load_doubt",
    "raise_doubt",
    "resolve",
    "student_reply",
    "teacher_reply",
]
