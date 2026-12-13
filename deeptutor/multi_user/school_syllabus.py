"""Board syllabi shipped with the app, and turning them into class curricula.

The CBSE syllabus for Nursery to Class 10 lives in ``syllabus/cbse/*.md``, one
file per grade, in a format a school admin can read and edit::

    # Class 6
    ## Mathematics | Ganita Prakash
    - Prime Time | Common multiples and common factors; Prime numbers; ...
    ## English | Poorvi | language
    - A Bottle of Dew

``## Subject | Book [| language]`` starts a subject. Each ``- Chapter | topic;
topic`` line is a chapter whose topics become its lessons. A chapter with no
topics (a story or poem in a language book) gets the standard language
lessons: reading, words, grammar, speaking and writing. ``<!-- -->`` lines are
notes for people and are ignored.

:func:`build_curriculum` turns one grade and subject into a curriculum for a
class (see :mod:`school_curriculum`): one chapter per syllabus chapter, one
lesson per topic, dated across the school year. :func:`fill_curriculum` then
asks the AI, chapter by chapter, for each lesson's objectives, notes and
practice questions and the chapter test, keeping what is already written.
"""

from __future__ import annotations

from datetime import date, datetime
import json
import logging
from pathlib import Path
import re
from typing import Any

from . import paths

logger = logging.getLogger(__name__)

SYLLABUS_ROOT = Path(__file__).with_name("syllabus")

#: Grades in teaching order, as they appear in student profiles.
GRADE_ORDER = ["Nursery", "LKG", "UKG", *[str(n) for n in range(1, 13)]]

_FILE_GRADES = {"nursery": "Nursery", "lkg": "LKG", "ukg": "UKG"}

LANGUAGE_LESSONS = {
    "english": [
        "Read and understand",
        "Words and meanings",
        "Grammar in context",
        "Speaking and writing",
    ],
    "hindi": [
        "पाठ पढ़ें और समझें",
        "शब्द और अर्थ",
        "व्याकरण",
        "बोलना और लिखना",
    ],
}
EARLY_LANGUAGE_LESSONS = {
    "english": ["Listen and read", "New words", "Talk and draw"],
    "hindi": ["सुनो और पढ़ो", "नए शब्द", "बोलो और बनाओ"],
}


class SyllabusError(ValueError):
    """The syllabus asked for does not exist."""


# ------------------------------------------------------------------ parsing


def normalize_grade(value: Any) -> str:
    """``"class 7"``, ``"VII"`` -> ``"7"``; ``"kg1"``/``"lkg"`` -> ``"LKG"``."""
    text = str(value or "").strip()
    lowered = text.lower().replace(" ", "")
    if lowered in {"nursery", "prenursery", "pre-kg", "prekg"}:
        return "Nursery"
    if lowered in {"lkg", "kg1", "kg-1", "juniorkg", "balvatika2"}:
        return "LKG"
    if lowered in {"ukg", "kg2", "kg-2", "seniorkg", "kg", "balvatika3"}:
        return "UKG"
    from .school_student import grade_number

    number = grade_number(text)
    if number:
        return str(number)
    return text


def _grade_of(path: Path) -> str:
    stem = path.stem.lower()
    if stem in _FILE_GRADES:
        return _FILE_GRADES[stem]
    return stem.removeprefix("class-")


def parse_syllabus(text: str, *, grade: str = "") -> dict[str, Any]:
    """The subjects and chapters of one grade file."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    subjects: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("## "):
            parts = [part.strip() for part in line[3:].split("|")]
            current = {
                "subject": parts[0],
                "book": parts[1] if len(parts) > 1 else "",
                "kind": "language" if "language" in [p.lower() for p in parts[2:]] else "topics",
                "chapters": [],
            }
            subjects.append(current)
        elif line.startswith("# "):
            grade = grade or line[2:].removeprefix("Class ").strip()
        elif line.startswith("- ") and current is not None:
            title, _sep, rest = line[2:].partition(" | ")
            topics = [topic.strip() for topic in rest.split(";") if topic.strip()]
            current["chapters"].append({"title": title.strip(), "topics": topics})
    return {"grade": grade, "subjects": subjects}


def _board_dir(board: str) -> Path:
    slug = re.sub(r"[^a-z0-9]+", "-", str(board or "").strip().lower()).strip("-")
    return SYLLABUS_ROOT / slug


def available_boards() -> list[str]:
    if not SYLLABUS_ROOT.is_dir():
        return []
    return sorted(p.name.upper() for p in SYLLABUS_ROOT.iterdir() if p.is_dir())


def load_board(board: str) -> dict[str, dict[str, Any]]:
    """Grade -> parsed syllabus, in teaching order."""
    directory = _board_dir(board)
    if not directory.is_dir():
        raise SyllabusError(f"No syllabus for board {board!r}.")
    grades: dict[str, dict[str, Any]] = {}
    for path in directory.glob("*.md"):
        grade = _grade_of(path)
        grades[grade] = parse_syllabus(path.read_text(encoding="utf-8"), grade=grade)
    order = {grade: index for index, grade in enumerate(GRADE_ORDER)}
    return dict(sorted(grades.items(), key=lambda item: order.get(item[0], 99)))


def load_grade(board: str, grade: Any) -> dict[str, Any]:
    grades = load_board(board)
    key = normalize_grade(grade)
    if key not in grades:
        raise SyllabusError(f"No {board} syllabus for grade {grade!r}.")
    return grades[key]


def find_subject(board: str, grade: Any, subject: str) -> dict[str, Any] | None:
    try:
        syllabus = load_grade(board, grade)
    except SyllabusError:
        return None
    wanted = str(subject or "").strip().lower()
    for item in syllabus["subjects"]:
        if item["subject"].lower() == wanted:
            return item
    return None


def board_summary(board: str) -> list[dict[str, Any]]:
    """Per grade: each subject with its book and chapter and lesson counts."""
    result = []
    for grade, syllabus in load_board(board).items():
        result.append(
            {
                "grade": grade,
                "subjects": [
                    {
                        "subject": s["subject"],
                        "book": s["book"],
                        "chapters": len(s["chapters"]),
                        "lessons": sum(len(lesson_titles(s, c, grade)) for c in s["chapters"]),
                    }
                    for s in syllabus["subjects"]
                ],
            }
        )
    return result


# ------------------------------------------------------------- curriculum


def lesson_titles(subject: dict[str, Any], chapter: dict[str, Any], grade: str) -> list[str]:
    if chapter["topics"]:
        return list(chapter["topics"])
    if subject["kind"] != "language":
        return [chapter["title"]]
    language = "hindi" if subject["subject"].lower().startswith("hindi") else "english"
    early = normalize_grade(grade) in {"Nursery", "LKG", "UKG", "1", "2"}
    return list((EARLY_LANGUAGE_LESSONS if early else LANGUAGE_LESSONS)[language])


def academic_year_start(settings: dict[str, Any], today: date | None = None) -> date:
    """The first day of the current school year (``academic_year_start``, MM-DD)."""
    today = today or datetime.now().date()
    month_day = str(settings.get("student_defaults", {}).get("academic_year_start") or "04-01")
    try:
        month, day = (int(part) for part in month_day.split("-", 1))
        start = date(today.year, month, day)
    except (ValueError, TypeError):
        start = date(today.year, 4, 1)
    return start if start <= today else start.replace(year=start.year - 1)


def build_curriculum(
    *,
    class_key: str,
    board: str,
    grade: Any,
    subject: dict[str, Any],
    start: date | None = None,
    weeks: int = 40,
    status: str = "published",
) -> dict[str, Any]:
    """A curriculum for ``class_key`` from one syllabus subject.

    Lessons are spread over ``weeks`` school weeks from ``start`` (Monday to
    Saturday); with no ``start`` they are undated and open at once.
    """
    from .school_curriculum import schedule

    grade_key = normalize_grade(grade)
    chapters = []
    for chapter in subject["chapters"]:
        chapters.append(
            {
                "title": chapter["title"],
                "summary": "",
                "lessons": [
                    {"title": title, "objectives": [], "notes": "", "practice": []}
                    for title in lesson_titles(subject, chapter, grade_key)
                ],
                "test": [],
            }
        )
    if start is not None:
        total = sum(len(chapter["lessons"]) for chapter in chapters)
        per_week = max(1, min(6, -(-total // max(1, weeks))))
        schedule(chapters, start, per_week=per_week)
    return {
        "class": class_key,
        "subject": subject["subject"],
        "board": board.upper(),
        "grade": grade_key,
        "book": subject["book"],
        "status": status,
        "chapters": chapters,
    }


def class_names(grades: list[str], sections: list[str]) -> list[str]:
    return [f"{grade}-{section}" if section else grade for grade in grades for section in sections]


def apply_syllabus(
    *,
    school_id: str,
    board: str,
    grades: list[str] | None = None,
    sections: list[str] | None = None,
    start: date | None = None,
    publish: bool = True,
    replace: bool = False,
    by: str,
) -> dict[str, Any]:
    """Create every subject's curriculum for every class of the school.

    A curriculum that already exists is kept (a teacher may have edited it)
    unless ``replace`` is set.
    """
    from .school_curriculum import load_curriculum, save_curriculum

    syllabi = load_board(board)
    wanted = [normalize_grade(g) for g in grades] if grades else list(syllabi)
    sections = sections if sections is not None else ["A"]
    created = kept = 0
    classes: list[str] = []
    for grade in wanted:
        if grade not in syllabi:
            raise SyllabusError(f"No {board} syllabus for grade {grade!r}.")
        for local in class_names([grade], sections):
            key = f"{school_id}:{local}" if school_id else local
            classes.append(local)
            for subject in syllabi[grade]["subjects"]:
                if not replace and load_curriculum(key, subject["subject"]) is not None:
                    kept += 1
                    continue
                curriculum = build_curriculum(
                    class_key=key,
                    board=board,
                    grade=grade,
                    subject=subject,
                    start=start,
                    status="published" if publish else "draft",
                )
                save_curriculum(curriculum, by=by)
                created += 1
    return {"classes": classes, "created": created, "kept": kept}


# ---------------------------------------------------------------- AI fill

_FILL_SYSTEM = (
    "You write school lessons for Indian K-12 students. Reply with one JSON object "
    "only, in UK English (lessons for a Hindi subject are written in Hindi). Follow "
    "the named board's syllabus and textbook. Pitch every explanation at the grade."
)


def _fill_prompt(
    *, board: str, grade: str, subject: str, book: str, chapter: dict[str, Any]
) -> str:
    lessons = "\n".join(f"{n}. {lesson['title']}" for n, lesson in enumerate(chapter["lessons"], 1))
    young = grade in {"Nursery", "LKG", "UKG", "1", "2"}
    return (
        f"Board: {board}. Grade: {grade}. Subject: {subject}"
        + (f" (textbook: {book})" if book else "")
        + f".\nChapter: {chapter['title']}\nLessons, in order:\n{lessons}\n\n"
        "For every lesson, in the same order, give 2-4 objectives, notes (a clear "
        "explanation the student can read in 5 minutes, in markdown"
        + (", very short sentences for a young child, with an activity to do" if young else "")
        + ") and 3 practice questions: one easy, one medium, one hard. Then give the "
        "chapter a two-sentence summary and a 5-question test. Every question is "
        "multiple choice with 4 options, answer_index (0-3) and a one-line explanation.\n"
        'JSON shape: {"summary": "", "lessons": [{"title": "", "objectives": [""], '
        '"notes": "", "practice": [{"level": "easy", "question": "", "options": '
        '["", "", "", ""], "answer_index": 0, "explanation": ""}]}], "test": '
        '[{"question": "", "options": ["", "", "", ""], "answer_index": 0, '
        '"explanation": ""}]}'
    )


def chapter_filled(chapter: dict[str, Any]) -> bool:
    return bool(chapter.get("test")) and all(
        lesson.get("notes") and lesson.get("practice") for lesson in chapter["lessons"]
    )


def _cache_path(board: str, grade: str, subject: str, chapter_title: str) -> Path:
    def slug(value: str) -> str:
        return re.sub(r"[^\w]+", "-", value.strip().lower(), flags=re.U).strip("-")[:60]

    return (
        paths.SYSTEM_ROOT
        / "school"
        / "syllabus_fill"
        / slug(board)
        / slug(grade)
        / slug(subject)
        / f"{slug(chapter_title)}.json"
    )


def _merge_fill(chapter: dict[str, Any], data: dict[str, Any]) -> None:
    """Copy written content into empty fields only, matching lessons by position."""
    if not chapter.get("summary"):
        chapter["summary"] = str(data.get("summary") or "")
    written = data.get("lessons") if isinstance(data.get("lessons"), list) else []
    for lesson, new in zip(chapter["lessons"], written, strict=False):
        if not isinstance(new, dict):
            continue
        if not lesson.get("objectives"):
            lesson["objectives"] = new.get("objectives") or []
        if not lesson.get("notes"):
            lesson["notes"] = str(new.get("notes") or "")
        if not lesson.get("practice"):
            lesson["practice"] = new.get("practice") or []
    if not chapter.get("test"):
        chapter["test"] = data.get("test") if isinstance(data.get("test"), list) else []


async def _write_chapter(
    *, board: str, grade: str, subject: str, book: str, chapter: dict[str, Any]
) -> dict[str, Any]:
    from deeptutor.services.llm import complete

    from .school_curriculum import _parse_json

    reply = await complete(
        prompt=_fill_prompt(board=board, grade=grade, subject=subject, book=book, chapter=chapter),
        system_prompt=_FILL_SYSTEM,
        temperature=0.4,
        max_tokens=8000,
        response_format={"type": "json_object"},
    )
    return _parse_json(reply)


async def fill_curriculum(
    curriculum: dict[str, Any],
    *,
    by: str,
    limit: int | None = None,
    on_chapter: Any = None,
) -> dict[str, int]:
    """Write every unfilled chapter of one curriculum, saving after each one.

    Content written for a grade, subject and chapter is cached, so the other
    sections of the same grade reuse it instead of asking again. ``limit``
    caps the number of AI calls; ``on_chapter(curriculum, chapter, source)``
    is called after each chapter (source is ``"ai"``, ``"cache"`` or
    ``"error"``).
    """
    from .school_curriculum import normalize_curriculum, save_curriculum

    counts = {"written": 0, "cached": 0, "failed": 0, "done": 0}
    board, grade = curriculum["board"], curriculum["grade"]
    subject, book = curriculum["subject"], curriculum.get("book", "")
    for index, chapter in enumerate(curriculum["chapters"]):
        if chapter_filled(chapter):
            counts["done"] += 1
            continue
        cache = _cache_path(board, grade, subject, chapter["title"])
        source = "cache"
        data: dict[str, Any] | None = None
        if cache.exists():
            try:
                data = json.loads(cache.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                data = None
        if data is None:
            if limit is not None and counts["written"] + counts["failed"] >= limit:
                break
            try:
                data = await _write_chapter(
                    board=board, grade=grade, subject=subject, book=book, chapter=chapter
                )
            except Exception as exc:  # noqa: BLE001 - one bad reply must not stop the loop
                logger.warning("Could not write %s / %s: %s", subject, chapter["title"], exc)
                counts["failed"] += 1
                if on_chapter:
                    on_chapter(curriculum, chapter, "error")
                continue
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            source = "ai"
        _merge_fill(chapter, data)
        counts["written" if source == "ai" else "cached"] += 1
        # Validate through the curriculum's own rules (drops broken questions).
        clean = normalize_curriculum({**curriculum, "chapters": curriculum["chapters"]})
        curriculum["chapters"][index] = clean["chapters"][index]
        save_curriculum(curriculum, by=by)
        if on_chapter:
            on_chapter(curriculum, curriculum["chapters"][index], source)
    return counts


__all__ = [
    "GRADE_ORDER",
    "SyllabusError",
    "academic_year_start",
    "apply_syllabus",
    "available_boards",
    "board_summary",
    "build_curriculum",
    "chapter_filled",
    "class_names",
    "fill_curriculum",
    "find_subject",
    "lesson_titles",
    "load_board",
    "load_grade",
    "normalize_grade",
    "parse_syllabus",
]
