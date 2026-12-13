"""Class curriculum designed by teachers: subject -> chapters -> dated lessons.

A teacher builds one curriculum per class and subject. The AI can draft it
from the board, grade and subject (chapters in teaching order, lessons with
objectives, notes, practice questions at three levels and a chapter test);
the teacher then edits titles, dates, notes and questions and publishes it.
Students see only published curricula for their own class.

A lesson **unlocks** on its date in the school's time zone (a lesson with no
date is open at once). A chapter's test unlocks once every lesson in it is
done. Answer keys never leave the server until the student has answered.

Files:

* ``data/system/school/curriculum/<class>__<subject>.json`` - one curriculum.
* ``data/system/school/curriculum_progress/<user id>.json`` - a student's done
  lessons and answers.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import json
import logging
import os
from pathlib import Path
import re
import secrets
import threading
import time
from typing import Any

from . import paths

logger = logging.getLogger(__name__)

LEVELS = ("easy", "medium", "hard")
MAX_CHAPTERS = 40
MAX_LESSONS = 40
MAX_QUESTIONS = 30
MAX_TEXT = 20_000
_LOCK = threading.Lock()


class CurriculumError(ValueError):
    """The curriculum payload is not valid."""


# ------------------------------------------------------------------ storage


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(value).strip().lower()).strip("-")
    if not slug:
        raise CurriculumError("Class and subject must have letters or numbers.")
    return slug[:60]


def _dir() -> Path:
    return paths.SYSTEM_ROOT / "school" / "curriculum"


def _path(class_key: str, subject: str) -> Path:
    return _dir() / f"{_slug(class_key)}__{_slug(subject)}.json"


def _write_json(target: Path, data: Any) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, target)


def _read_json(target: Path) -> Any:
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def load_curriculum(class_key: str, subject: str) -> dict[str, Any] | None:
    data = _read_json(_path(class_key, subject))
    return data if isinstance(data, dict) else None


def list_curricula(classes: list[str] | None = None) -> list[dict[str, Any]]:
    """Every stored curriculum (optionally only for ``classes``), newest first."""
    wanted = {c.upper() for c in classes} if classes is not None else None
    result = []
    directory = _dir()
    if not directory.is_dir():
        return []
    for path in directory.glob("*.json"):
        data = _read_json(path)
        if not isinstance(data, dict):
            continue
        if wanted is not None and str(data.get("class", "")).upper() not in wanted:
            continue
        result.append(data)
    return sorted(result, key=lambda c: (c.get("class", ""), c.get("subject", "")))


def save_curriculum(curriculum: dict[str, Any], *, by: str) -> dict[str, Any]:
    clean = normalize_curriculum(curriculum)
    clean["updated_at"] = time.time()
    clean["updated_by"] = by
    with _LOCK:
        _write_json(_path(clean["class"], clean["subject"]), clean)
    return clean


def set_published(class_key: str, subject: str, published: bool, *, by: str) -> dict[str, Any]:
    current = load_curriculum(class_key, subject)
    if current is None:
        raise CurriculumError("No curriculum for this class and subject yet.")
    current["status"] = "published" if published else "draft"
    return save_curriculum(current, by=by)


# ------------------------------------------------------------- validation


def _text(value: Any, limit: int = 300) -> str:
    return str(value or "").strip()[:limit]


def _new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(5)}"


def _id(value: Any, prefix: str, seen: set[str]) -> str:
    candidate = str(value or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{3,40}", candidate) or candidate in seen:
        candidate = _new_id(prefix)
    seen.add(candidate)
    return candidate


def _date(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        return date.fromisoformat(text[:10]).isoformat()
    except ValueError:
        return ""


def _question(raw: Any, seen: set[str], default_level: str = "medium") -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    text = _text(raw.get("question"), 1000)
    options = [_text(o, 300) for o in raw.get("options") or [] if _text(o, 300)][:6]
    if not text or len(options) < 2:
        return None
    try:
        answer = int(raw.get("answer_index"))
    except (TypeError, ValueError):
        answer = -1
    if not 0 <= answer < len(options):
        return None
    level = str(raw.get("level") or default_level).strip().lower()
    return {
        "id": _id(raw.get("id"), "q", seen),
        "level": level if level in LEVELS else default_level,
        "question": text,
        "options": options,
        "answer_index": answer,
        "explanation": _text(raw.get("explanation"), 1500),
    }


def normalize_curriculum(raw: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise CurriculumError("The curriculum must be an object.")
    class_key = _text(raw.get("class"), 40)
    subject = _text(raw.get("subject"), 80)
    _slug(class_key)
    _slug(subject)
    seen: set[str] = set()
    chapters = []
    lesson_count = 0
    for chapter in (raw.get("chapters") or [])[:MAX_CHAPTERS]:
        if not isinstance(chapter, dict) or not _text(chapter.get("title")):
            continue
        lessons = []
        for lesson in chapter.get("lessons") or []:
            if not isinstance(lesson, dict) or not _text(lesson.get("title")):
                continue
            lesson_count += 1
            if lesson_count > MAX_LESSONS * MAX_CHAPTERS:
                break
            practice = [
                q
                for q in (
                    _question(item, seen) for item in (lesson.get("practice") or [])[:MAX_QUESTIONS]
                )
                if q
            ]
            lessons.append(
                {
                    "id": _id(lesson.get("id"), "l", seen),
                    "title": _text(lesson.get("title")),
                    "date": _date(lesson.get("date")),
                    "objectives": [
                        _text(o, 300) for o in (lesson.get("objectives") or [])[:10] if _text(o)
                    ],
                    "notes": _text(lesson.get("notes"), MAX_TEXT),
                    "practice": practice,
                }
            )
        test = [
            q
            for q in (
                _question(item, seen, "medium")
                for item in (chapter.get("test") or [])[:MAX_QUESTIONS]
            )
            if q
        ]
        chapters.append(
            {
                "id": _id(chapter.get("id"), "c", seen),
                "title": _text(chapter.get("title")),
                "summary": _text(chapter.get("summary"), 1000),
                "lessons": lessons[:MAX_LESSONS],
                "test": test,
            }
        )
    status = str(raw.get("status") or "draft").strip().lower()
    return {
        "class": class_key,
        "subject": subject,
        "board": _text(raw.get("board"), 40),
        "grade": _text(raw.get("grade"), 20),
        "book": _text(raw.get("book"), 120),
        "status": status if status in {"draft", "published"} else "draft",
        "chapters": chapters,
        "updated_at": raw.get("updated_at"),
        "updated_by": _text(raw.get("updated_by"), 200),
    }


# --------------------------------------------------------------- AI draft

_DRAFT_SYSTEM = (
    "You design school curricula for Indian K-12 classes. Reply with one JSON "
    "object only, in UK English. Follow the named board's syllabus for the grade "
    "and subject, in the order it is normally taught."
)


def _draft_prompt(
    *, board: str, grade: str, subject: str, chapters: int, lessons: int, notes: str
) -> str:
    from .school_syllabus import find_subject

    known = find_subject(board or "CBSE", grade, subject)
    outline = ""
    if known:
        outline = (
            f"Textbook: {known['book']}. Use these chapters, in this order, as the chapter "
            "titles (pick the next ones in order if asked for fewer):\n"
            + "\n".join(f"- {c['title']}" for c in known["chapters"])
            + "\n"
        )
    return (
        f"Board: {board or 'CBSE'}. Grade: {grade}. Subject: {subject}.\n"
        + outline
        + f"Make {chapters} chapters, each with {lessons} lessons.\n"
        + (f"Teacher's notes: {notes}\n" if notes else "")
        + "For each lesson give: title, 2-4 objectives, notes (a short, clear "
        "explanation a student can read in 5 minutes, using markdown), and 3 "
        "practice questions: one easy, one medium, one hard. For each chapter add a "
        "summary and a 5-question test. Every question is multiple choice with 4 "
        "options, answer_index (0-3) and a one-line explanation.\n"
        'JSON shape: {"chapters": [{"title": "", "summary": "", "lessons": [{"title": "", '
        '"objectives": [""], "notes": "", "practice": [{"level": "easy", "question": "", '
        '"options": ["", "", "", ""], "answer_index": 0, "explanation": ""}]}], '
        '"test": [{"question": "", "options": ["", "", "", ""], "answer_index": 0, '
        '"explanation": ""}]}]}'
    )


def _parse_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", cleaned, re.S)
    if fence:
        cleaned = fence.group(1)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        raise CurriculumError("The AI draft was not valid. Please try again.")
    try:
        data = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise CurriculumError("The AI draft was not valid. Please try again.") from exc
    if not isinstance(data, dict):
        raise CurriculumError("The AI draft was not valid. Please try again.")
    return data


def schedule(chapters: list[dict[str, Any]], start: date, *, per_week: int = 3) -> None:
    """Give undated lessons school days from ``start``: ``per_week`` a week, Mon-Sat."""
    gap = max(1, 6 // max(1, per_week))
    day = start
    for chapter in chapters:
        for lesson in chapter["lessons"]:
            while day.weekday() == 6:
                day += timedelta(days=1)
            if not lesson.get("date"):
                lesson["date"] = day.isoformat()
            day += timedelta(days=gap)


async def draft_curriculum(
    *,
    class_key: str,
    subject: str,
    board: str,
    grade: str,
    chapters: int = 6,
    lessons: int = 4,
    notes: str = "",
    start_date: str = "",
    lessons_per_week: int = 3,
    by: str,
) -> dict[str, Any]:
    """Ask the AI for a draft, keep it as an unpublished draft, and return it."""
    from deeptutor.services.llm import complete

    chapters = max(1, min(chapters, 15))
    lessons = max(1, min(lessons, 8))
    reply = await complete(
        prompt=_draft_prompt(
            board=board,
            grade=grade,
            subject=subject,
            chapters=chapters,
            lessons=lessons,
            notes=notes,
        ),
        system_prompt=_DRAFT_SYSTEM,
        temperature=0.4,
        max_tokens=8000,
        response_format={"type": "json_object"},
    )
    data = _parse_json(reply)
    draft = normalize_curriculum(
        {
            "class": class_key,
            "subject": subject,
            "board": board,
            "grade": grade,
            "status": "draft",
            "chapters": data.get("chapters") or [],
        }
    )
    if not draft["chapters"]:
        raise CurriculumError("The AI draft had no chapters. Please try again.")
    start = date.fromisoformat(_date(start_date)) if _date(start_date) else None
    if start:
        schedule(draft["chapters"], start, per_week=lessons_per_week)
    return save_curriculum(draft, by=by)


# --------------------------------------------------------- student progress


def _progress_path(user_id: str) -> Path:
    return paths.SYSTEM_ROOT / "school" / "curriculum_progress" / f"{user_id}.json"


def load_progress(user_id: str) -> dict[str, Any]:
    data = _read_json(_progress_path(user_id))
    if not isinstance(data, dict):
        data = {}
    data.setdefault("lessons", {})
    data.setdefault("answers", {})
    return data


def _save_progress(user_id: str, data: dict[str, Any]) -> None:
    _write_json(_progress_path(user_id), data)


def curriculum_answers(user_id: str) -> list[tuple[float, bool]]:
    """(time, correct) for every curriculum question answered (counts towards points)."""
    return [
        (float(a.get("at") or 0), bool(a.get("correct")))
        for a in load_progress(user_id)["answers"].values()
        if isinstance(a, dict)
    ]


def _today(settings: dict[str, Any], now: float | None = None) -> date:
    from .school_config import school_timezone

    return datetime.fromtimestamp(
        time.time() if now is None else now, school_timezone(settings)
    ).date()


def _unlocked(lesson: dict[str, Any], today: date) -> bool:
    return not lesson["date"] or date.fromisoformat(lesson["date"]) <= today


def _public_question(question: dict[str, Any], answer: dict[str, Any] | None) -> dict[str, Any]:
    public = {k: question[k] for k in ("id", "level", "question", "options")}
    if answer:
        public.update(
            answered=True,
            chosen=answer.get("chosen"),
            correct=answer.get("correct"),
            answer_index=question["answer_index"],
            explanation=question["explanation"],
        )
    else:
        public["answered"] = False
    return public


def student_curricula(
    class_key: str, user_id: str, settings: dict[str, Any], *, now: float | None = None
) -> list[dict[str, Any]]:
    """Published curricula for the class, with what is unlocked and done."""
    today = _today(settings, now)
    progress = load_progress(user_id)
    done = progress["lessons"]
    answers = progress["answers"]
    result = []
    for curriculum in list_curricula([class_key]):
        if curriculum.get("status") != "published":
            continue
        chapters = []
        total = finished = 0
        for chapter in curriculum["chapters"]:
            lessons = []
            for lesson in chapter["lessons"]:
                answered = sum(1 for q in lesson["practice"] if q["id"] in answers)
                is_done = lesson["id"] in done
                total += 1
                finished += int(is_done)
                lessons.append(
                    {
                        "id": lesson["id"],
                        "title": lesson["title"],
                        "date": lesson["date"],
                        "unlocked": _unlocked(lesson, today),
                        "done": is_done,
                        "practice_total": len(lesson["practice"]),
                        "practice_answered": answered,
                    }
                )
            test_answers = [answers[q["id"]] for q in chapter["test"] if q["id"] in answers]
            chapters.append(
                {
                    "id": chapter["id"],
                    "title": chapter["title"],
                    "summary": chapter["summary"],
                    "lessons": lessons,
                    "progress_percent": round(100 * sum(item["done"] for item in lessons) / len(lessons))
                    if lessons
                    else 0,
                    "test": {
                        "questions": len(chapter["test"]),
                        "unlocked": bool(chapter["test"]) and all(item["done"] for item in lessons),
                        "answered": len(test_answers),
                        "score_percent": round(
                            100
                            * sum(1 for a in test_answers if a.get("correct"))
                            / len(chapter["test"])
                        )
                        if chapter["test"] and len(test_answers) == len(chapter["test"])
                        else None,
                    },
                }
            )
        result.append(
            {
                "subject": curriculum["subject"],
                "board": curriculum["board"],
                "chapters": chapters,
                "progress_percent": round(100 * finished / total) if total else 0,
            }
        )
    return result


def _find(
    class_key: str, item_id: str
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any] | None] | None:
    """(curriculum, chapter, lesson or None) holding a lesson, practice or test question."""
    for curriculum in list_curricula([class_key]):
        if curriculum.get("status") != "published":
            continue
        for chapter in curriculum["chapters"]:
            if any(q["id"] == item_id for q in chapter["test"]):
                return curriculum, chapter, None
            for lesson in chapter["lessons"]:
                if lesson["id"] == item_id or any(q["id"] == item_id for q in lesson["practice"]):
                    return curriculum, chapter, lesson
    return None


def student_lesson(
    class_key: str, user_id: str, lesson_id: str, settings: dict[str, Any]
) -> dict[str, Any]:
    found = _find(class_key, lesson_id)
    if not found or found[2] is None or found[2]["id"] != lesson_id:
        raise LookupError("Lesson not found.")
    curriculum, chapter, lesson = found
    if not _unlocked(lesson, _today(settings)):
        raise PermissionError("This lesson opens on its date.")
    answers = load_progress(user_id)["answers"]
    return {
        "subject": curriculum["subject"],
        "chapter": {"id": chapter["id"], "title": chapter["title"]},
        "id": lesson["id"],
        "title": lesson["title"],
        "date": lesson["date"],
        "objectives": lesson["objectives"],
        "notes": lesson["notes"],
        "done": lesson["id"] in load_progress(user_id)["lessons"],
        "practice": [_public_question(q, answers.get(q["id"])) for q in lesson["practice"]],
    }


def student_test(class_key: str, user_id: str, chapter_id: str) -> dict[str, Any]:
    progress = load_progress(user_id)
    for curriculum in list_curricula([class_key]):
        if curriculum.get("status") != "published":
            continue
        for chapter in curriculum["chapters"]:
            if chapter["id"] != chapter_id:
                continue
            if not chapter["test"] or not all(
                item["id"] in progress["lessons"] for item in chapter["lessons"]
            ):
                raise PermissionError("Finish every lesson in this chapter to unlock its test.")
            return {
                "subject": curriculum["subject"],
                "chapter": {"id": chapter["id"], "title": chapter["title"]},
                "questions": [
                    _public_question(q, progress["answers"].get(q["id"])) for q in chapter["test"]
                ],
            }
    raise LookupError("Chapter not found.")


def mark_lesson_done(
    class_key: str, user_id: str, lesson_id: str, settings: dict[str, Any]
) -> None:
    found = _find(class_key, lesson_id)
    if not found or found[2] is None or found[2]["id"] != lesson_id:
        raise LookupError("Lesson not found.")
    if not _unlocked(found[2], _today(settings)):
        raise PermissionError("This lesson opens on its date.")
    with _LOCK:
        progress = load_progress(user_id)
        progress["lessons"].setdefault(lesson_id, {"done_at": time.time()})
        _save_progress(user_id, progress)


def answer_question(
    class_key: str, user_id: str, question_id: str, choice: int, settings: dict[str, Any]
) -> dict[str, Any]:
    """Record a student's first answer to a question and return the key."""
    found = _find(class_key, question_id)
    if not found:
        raise LookupError("Question not found.")
    _curriculum, chapter, lesson = found
    if lesson is not None:
        if not _unlocked(lesson, _today(settings)):
            raise PermissionError("This lesson opens on its date.")
        question = next(q for q in lesson["practice"] if q["id"] == question_id)
    else:
        progress = load_progress(user_id)
        if not all(item["id"] in progress["lessons"] for item in chapter["lessons"]):
            raise PermissionError("Finish every lesson in this chapter to unlock its test.")
        question = next(q for q in chapter["test"] if q["id"] == question_id)
    if not 0 <= choice < len(question["options"]):
        raise CurriculumError("Choose one of the options.")
    with _LOCK:
        progress = load_progress(user_id)
        # The first answer counts; trying again shows the same key.
        answer = progress["answers"].setdefault(
            question_id,
            {"chosen": choice, "correct": choice == question["answer_index"], "at": time.time()},
        )
        _save_progress(user_id, progress)
    return _public_question(question, answer)


def current_lessons(class_key: str, user_id: str, settings: dict[str, Any]) -> list[dict[str, str]]:
    """Unlocked lessons the student has not finished, oldest first (for the tutor)."""
    today = _today(settings)
    done = load_progress(user_id)["lessons"]
    pending = []
    for curriculum in list_curricula([class_key]):
        if curriculum.get("status") != "published":
            continue
        for chapter in curriculum["chapters"]:
            for lesson in chapter["lessons"]:
                if lesson["id"] not in done and _unlocked(lesson, today):
                    pending.append(
                        {
                            "subject": curriculum["subject"],
                            "chapter": chapter["title"],
                            "lesson": lesson["title"],
                            "date": lesson["date"],
                        }
                    )
    return sorted(pending, key=lambda item: item["date"])


def prompt_block(lessons: list[dict[str, str]]) -> str:
    if not lessons:
        return ""
    lines = ["Lessons the student's class has reached but the student has not finished yet:"]
    for item in lessons[:6]:
        lines.append(
            f"- {item['subject']}: {item['chapter']} - {item['lesson']} ({item['date'] or 'open'})"
        )
    lines.append(
        "When it fits, connect your help to these lessons and nudge the student to finish them."
    )
    return "\n".join(lines)


__all__ = [
    "CurriculumError",
    "answer_question",
    "current_lessons",
    "curriculum_answers",
    "draft_curriculum",
    "list_curricula",
    "load_curriculum",
    "mark_lesson_done",
    "normalize_curriculum",
    "prompt_block",
    "save_curriculum",
    "schedule",
    "set_published",
    "student_curricula",
    "student_lesson",
    "student_test",
]
