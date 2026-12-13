"""The ULL Auremont pilot: one CBSE school, Nursery to Class 10, full syllabus.

``python scripts/setup_pilot_school.py`` adds the school to
``data/system/school.json`` (keeping every other setting), lists its classes
and creates a published curriculum for every subject of every class from the
CBSE syllabus in ``syllabus/cbse/``. With ``--fill`` it then loops over every
chapter and has the AI write the lesson notes, practice questions and chapter
tests, saving after each chapter so it can be stopped and run again.
"""

from __future__ import annotations

from datetime import date
import json
from typing import Any, Callable

PILOT_SCHOOL_ID = "ull-auremont"
PILOT_SCHOOL = {
    "name": "ULL Auremont School, Nagarbhavi",
    "board": "CBSE",
}
GROUP_NAME = "ULL India"
TUTOR_NAME = "ULL India Tutor"
BY = "ULL Auremont setup"


def _read_raw() -> dict[str, Any]:
    from .school_config import settings_path

    target = settings_path()
    if not target.exists():
        return {}
    data = json.loads(target.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def merge_pilot(raw: dict[str, Any], classes: list[str]) -> dict[str, Any]:
    """Add the pilot school and its classes to raw school.json content."""
    merged = json.loads(json.dumps(raw))
    merged["enabled"] = True
    if not str(merged.get("school_name") or "").strip():
        merged["school_name"] = GROUP_NAME
    if str(merged.get("tutor_name") or "").strip() in {"", "School Tutor"}:
        merged["tutor_name"] = TUTOR_NAME
    schools = merged.get("schools") if isinstance(merged.get("schools"), dict) else {}
    current = schools.get(PILOT_SCHOOL_ID) if isinstance(schools.get(PILOT_SCHOOL_ID), dict) else {}
    known = [str(c) for c in current.get("classes") or []]
    schools[PILOT_SCHOOL_ID] = {
        **current,
        **PILOT_SCHOOL,
        "classes": known + [c for c in classes if c not in known],
    }
    merged["schools"] = schools
    return merged


def _write_raw(data: dict[str, Any]) -> None:
    from .school_config import settings_path

    target = settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def add_classes(school_id: str, classes: list[str]) -> None:
    """List ``classes`` under an existing school in school.json (keeps the rest)."""
    raw = _read_raw()
    schools = raw.get("schools") if isinstance(raw.get("schools"), dict) else {}
    if school_id not in schools or not isinstance(schools[school_id], dict):
        raise LookupError(f"No school {school_id!r} in school.json.")
    known = [str(c) for c in schools[school_id].get("classes") or []]
    schools[school_id]["classes"] = known + [c for c in classes if c not in known]
    raw["schools"] = schools
    _write_raw(raw)


def setup(
    *,
    sections: list[str] | None = None,
    grades: list[str] | None = None,
    start: date | None = None,
    replace: bool = False,
) -> dict[str, Any]:
    """Register the school and create every class's curricula from the syllabus."""
    from .school_config import load_school_settings
    from .school_syllabus import academic_year_start, apply_syllabus, class_names, load_board

    sections = sections or ["A"]
    grade_list = grades or list(load_board("CBSE"))
    _write_raw(merge_pilot(_read_raw(), class_names(grade_list, sections)))
    settings = load_school_settings()
    result = apply_syllabus(
        school_id=PILOT_SCHOOL_ID,
        board="CBSE",
        grades=grade_list,
        sections=sections,
        start=start or academic_year_start(settings),
        replace=replace,
        by=BY,
    )
    return {**result, "school": PILOT_SCHOOL["name"], "grades": grade_list}


def pilot_curricula() -> list[dict[str, Any]]:
    from .school_curriculum import list_curricula
    from .school_syllabus import GRADE_ORDER

    order = {grade: index for index, grade in enumerate(GRADE_ORDER)}
    found = [
        c for c in list_curricula() if str(c.get("class", "")).startswith(f"{PILOT_SCHOOL_ID}:")
    ]
    return sorted(
        found, key=lambda c: (order.get(c.get("grade", ""), 99), c["class"], c["subject"])
    )


async def fill(
    *, limit: int | None = None, report: Callable[[str], None] | None = None
) -> dict[str, int]:
    """Loop over every pilot curriculum and write whatever is still empty."""
    from .school_syllabus import chapter_filled, fill_curriculum

    totals = {"written": 0, "cached": 0, "failed": 0, "done": 0}
    curricula = pilot_curricula()
    chapters_total = sum(len(c["chapters"]) for c in curricula)
    seen = 0

    def on_chapter(curriculum: dict[str, Any], chapter: dict[str, Any], source: str) -> None:
        nonlocal seen
        seen += 1
        if report:
            report(
                f"[{seen}] {curriculum['class']} {curriculum['subject']}: "
                f"{chapter['title']} ({source})"
            )

    for curriculum in curricula:
        remaining = None if limit is None else limit - totals["written"] - totals["failed"]
        if remaining is not None and remaining <= 0:
            break
        counts = await fill_curriculum(curriculum, by=BY, limit=remaining, on_chapter=on_chapter)
        for key, value in counts.items():
            totals[key] += value
    left = sum(
        1 for c in pilot_curricula() for chapter in c["chapters"] if not chapter_filled(chapter)
    )
    return {**totals, "chapters": chapters_total, "left": left}


__all__ = [
    "PILOT_SCHOOL",
    "add_classes",
    "PILOT_SCHOOL_ID",
    "fill",
    "merge_pilot",
    "pilot_curricula",
    "setup",
]
