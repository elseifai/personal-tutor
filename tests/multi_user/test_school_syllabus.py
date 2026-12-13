"""CBSE syllabus data, the ULL Auremont pilot setup, the AI fill loop and admin API."""

from __future__ import annotations

import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest


def _q(text: str, level: str = "easy") -> dict:
    return {
        "level": level,
        "question": text,
        "options": ["A", "B", "C", "D"],
        "answer_index": 1,
        "explanation": "Because.",
    }


def test_cbse_syllabus_covers_nursery_to_class_10_fully():
    from deeptutor.multi_user.school_syllabus import lesson_titles, load_board

    grades = load_board("CBSE")
    assert list(grades) == ["Nursery", "LKG", "UKG", *[str(n) for n in range(1, 11)]]
    for grade, syllabus in grades.items():
        subjects = {s["subject"] for s in syllabus["subjects"]}
        assert any(s.startswith("English") for s in subjects), grade
        assert subjects & {"Mathematics", "Numeracy"}, grade
        if grade not in {"Nursery", "LKG", "UKG"}:
            assert any(s.startswith("Hindi") for s in subjects), grade
        if grade in {"3", "4", "5"}:
            assert "EVS" in subjects
        if grade in {"6", "7", "8", "9", "10"}:
            assert {"Science", "Social Science"} <= subjects, grade
        for subject in syllabus["subjects"]:
            assert subject["chapters"], (grade, subject["subject"])
            for chapter in subject["chapters"]:
                lessons = lesson_titles(subject, chapter, grade)
                assert len(lessons) >= 3, (grade, subject["subject"], chapter["title"])
                if subject["kind"] != "language":
                    assert chapter["topics"], (grade, subject["subject"], chapter["title"])


def test_known_books_and_chapters():
    from deeptutor.multi_user.school_syllabus import find_subject

    maths6 = find_subject("CBSE", "Class 6", "Mathematics")
    assert maths6["book"] == "Ganita Prakash"
    assert maths6["chapters"][4]["title"] == "Prime Time"
    assert "Prime numbers" in maths6["chapters"][4]["topics"]
    science9 = find_subject("cbse", "9", "Science")
    assert science9["book"] == "Exploration"
    assert len(science9["chapters"]) == 13
    assert len(find_subject("CBSE", "10", "Mathematics")["chapters"]) == 14
    english1 = find_subject("CBSE", "1", "English")
    assert english1["kind"] == "language"


def test_parse_syllabus_format():
    from deeptutor.multi_user.school_syllabus import lesson_titles, parse_syllabus

    parsed = parse_syllabus(
        "# Class 4\n<!-- a note -->\n## Maths | Book\n- Health: Food | Eat well; Sleep\n"
        "## English | Reader | language\n- A Poem\n"
    )
    maths, english = parsed["subjects"]
    assert parsed["grade"] == "4"
    assert maths["chapters"] == [{"title": "Health: Food", "topics": ["Eat well", "Sleep"]}]
    assert lesson_titles(english, english["chapters"][0], "4")[0] == "Read and understand"
    assert lesson_titles(english, english["chapters"][0], "1")[0] == "Listen and read"


@pytest.fixture
def school(mu_isolated_root, monkeypatch):
    from deeptutor.api.routers import school as school_router
    import deeptutor.api.routers.auth as auth_router
    from deeptutor.multi_user import paths
    from deeptutor.multi_user.identity import save_user
    from deeptutor.services.auth import TokenPayload

    paths.SYSTEM_ROOT.mkdir(parents=True, exist_ok=True)
    (paths.SYSTEM_ROOT / "school.json").write_text(
        json.dumps({"enabled": True, "google": {"client_id": "keep-me"}}), encoding="utf-8"
    )
    admin = save_user("admin", "$2b$12$x", role="admin")
    teacher = save_user("t@aurmont.in", "$2b$12$x", role="teacher")
    tokens = {
        "admin": TokenPayload(username="admin", role="admin", user_id=admin["id"]),
        "t": TokenPayload(username="t@aurmont.in", role="teacher", user_id=teacher["id"]),
    }
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_router, "decode_token", lambda token: tokens.get(token))
    app = FastAPI()
    app.include_router(school_router.router, prefix="/api/school")
    client = TestClient(app)

    def call(method: str, path: str, who: str, **kw):
        return client.request(method, path, headers={"Authorization": f"Bearer {who}"}, **kw)

    return call


def test_pilot_setup_creates_every_class_and_subject(school):
    from deeptutor.multi_user import school_pilot
    from deeptutor.multi_user.school_config import load_school_settings
    from deeptutor.multi_user.school_curriculum import list_curricula
    from deeptutor.multi_user.school_progress import teacher_classes
    from deeptutor.multi_user.school_syllabus import load_board

    result = school_pilot.setup(sections=["A", "B"])
    settings = load_school_settings()
    assert settings["google"]["client_id"] == "keep-me"
    assert settings["school_name"] == "ULL India"
    assert settings["tutor_name"] == "ULL India Tutor"
    school = settings["schools"]["ull-auremont"]
    assert school["board"] == "CBSE"
    assert school["classes"][:2] == ["Nursery-A", "Nursery-B"]
    assert len(school["classes"]) == 26

    subjects = sum(len(s["subjects"]) for s in load_board("CBSE").values())
    assert result["created"] == subjects * 2
    stored = list_curricula()
    assert len(stored) == subjects * 2
    assert all(c["status"] == "published" for c in stored)
    lessons = [lesson for c in stored for ch in c["chapters"] for lesson in ch["lessons"]]
    assert all(lesson["date"] for lesson in lessons)  # spread across the school year
    assert "ull-auremont:10-B" in teacher_classes("admin", "admin", settings)

    again = school_pilot.setup(sections=["A", "B"])
    assert again["created"] == 0 and again["kept"] == subjects * 2


@pytest.mark.asyncio
async def test_fill_loop_writes_each_chapter_once_and_resumes(school, monkeypatch):
    from deeptutor.multi_user import school_pilot

    school_pilot.setup(grades=["5"], sections=["A", "B"])
    calls = []

    async def fake_complete(prompt, **kwargs):
        calls.append(prompt)
        lessons = [
            line.split(". ", 1)[1]
            for line in prompt.split("Lessons, in order:\n", 1)[1].split("\n\n", 1)[0].splitlines()
        ]
        return json.dumps(
            {
                "summary": "A chapter.",
                "lessons": [
                    {
                        "title": t,
                        "objectives": ["Know it"],
                        "notes": f"About {t}.",
                        "practice": [_q("Q1"), _q("Q2", "medium"), _q("Q3", "hard")],
                    }
                    for t in lessons
                ],
                "test": [_q("T1", "medium")],
            }
        )

    monkeypatch.setattr("deeptutor.services.llm.complete", fake_complete)
    first = await school_pilot.fill(limit=3)
    assert first["written"] == 3 and len(calls) == 3
    assert first["left"] > 0

    total = await school_pilot.fill()
    chapters_5 = sum(len(c["chapters"]) for c in school_pilot.pilot_curricula()) // 2
    assert len(calls) == chapters_5  # section B reused section A's content
    assert total["left"] == 0
    lesson = school_pilot.pilot_curricula()[0]["chapters"][0]["lessons"][0]
    assert lesson["notes"].startswith("About") and len(lesson["practice"]) == 3


def test_admin_syllabus_api(school):
    call = school
    summary = call("GET", "/api/school/admin/syllabus", "t").json()
    assert summary["board"] == "CBSE" and "CBSE" in summary["boards"]
    assert [g["grade"] for g in summary["grades"]][:3] == ["Nursery", "LKG", "UKG"]
    detail = call("GET", "/api/school/admin/syllabus/7/Science", "t").json()
    assert detail["book"] == "Curiosity"
    assert call("GET", "/api/school/admin/syllabus/7/Latin", "t").status_code == 404

    from deeptutor.multi_user import school_pilot

    school_pilot.setup(grades=["1"])
    denied = call("POST", "/api/school/admin/schools/ull-auremont/syllabus", "t", json={})
    assert denied.status_code == 403
    done = call(
        "POST",
        "/api/school/admin/schools/ull-auremont/syllabus",
        "admin",
        json={"grades": ["UKG"], "sections": ["A", "B"], "publish": False},
    ).json()
    assert done["classes"] == ["UKG-A", "UKG-B"] and done["created"] > 0
    listing = call("GET", "/api/school/teacher/curriculum", "admin").json()
    assert {c["class"] for c in listing["curricula"]} >= {"ull-auremont:UKG-B"}
    missing = call("POST", "/api/school/admin/schools/nope/syllabus", "admin", json={})
    assert missing.status_code == 404


def test_teacher_draft_follows_the_syllabus(school, monkeypatch):
    from deeptutor.multi_user.school_curriculum import _draft_prompt

    prompt = _draft_prompt(
        board="CBSE", grade="8", subject="Science", chapters=2, lessons=3, notes=""
    )
    assert "Textbook: Curiosity." in prompt
    assert "- Health: The Ultimate Treasure" in prompt
