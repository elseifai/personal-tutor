"""Teacher-designed curriculum: AI draft, editing, publishing, and the student view."""

from __future__ import annotations

from datetime import date, timedelta
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

TODAY = date.today()


def _q(text: str, level: str = "easy", answer: int = 1) -> dict:
    return {
        "level": level,
        "question": text,
        "options": ["A", "B", "C", "D"],
        "answer_index": answer,
        "explanation": "Because.",
    }


def _curriculum(lesson_dates: tuple[str, str] = ("", "")) -> dict:
    return {
        "board": "CBSE",
        "grade": "7",
        "chapters": [
            {
                "title": "Nutrition in Plants",
                "summary": "How plants make food.",
                "lessons": [
                    {
                        "title": "Photosynthesis",
                        "date": lesson_dates[0],
                        "objectives": ["Name what plants need"],
                        "notes": "Plants use **sunlight**.",
                        "practice": [_q("What do leaves need?"), _q("Bad", answer=9)],
                    },
                    {
                        "title": "Parasites",
                        "date": lesson_dates[1],
                        "practice": [_q("Cuscuta is?")],
                    },
                ],
                "test": [_q("Test 1", "medium", 2), _q("Test 2", "hard", 0)],
            },
            {"title": "", "lessons": []},
        ],
    }


@pytest.fixture
def school(mu_isolated_root, monkeypatch):
    from deeptutor.api.routers import school as school_router
    import deeptutor.api.routers.auth as auth_router
    from deeptutor.multi_user import paths
    from deeptutor.multi_user.google_identity import apply_student_profile
    from deeptutor.multi_user.identity import save_user
    from deeptutor.multi_user.school_config import load_school_settings
    from deeptutor.services.auth import TokenPayload

    paths.SYSTEM_ROOT.mkdir(parents=True, exist_ok=True)
    (paths.SYSTEM_ROOT / "school.json").write_text(
        json.dumps(
            {
                "enabled": True,
                "student_profiles": {
                    "asha@s.in": {"grade_level": "7", "section": "A"},
                    "dev@s.in": {"grade_level": "8", "section": "B"},
                },
                "teacher_classes": {"t8@s.in": ["8-B"]},
            }
        ),
        encoding="utf-8",
    )
    admin = save_user("admin", "$2b$12$x", role="admin")
    asha = save_user("asha@s.in", "$2b$12$x", role="student", preset="learner")
    dev = save_user("dev@s.in", "$2b$12$x", role="student", preset="learner")
    t7 = save_user("t7@s.in", "$2b$12$x", role="teacher")
    t8 = save_user("t8@s.in", "$2b$12$x", role="teacher")
    for email in ("asha@s.in", "dev@s.in"):
        apply_student_profile(email, load_school_settings())
    tokens = {
        "admin": TokenPayload(username="admin", role="admin", user_id=admin["id"]),
        "asha": TokenPayload(username="asha@s.in", role="student", user_id=asha["id"]),
        "dev": TokenPayload(username="dev@s.in", role="student", user_id=dev["id"]),
        "t7": TokenPayload(username="t7@s.in", role="teacher", user_id=t7["id"]),
        "t8": TokenPayload(username="t8@s.in", role="teacher", user_id=t8["id"]),
    }
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_router, "decode_token", lambda token: tokens.get(token))
    app = FastAPI()
    app.include_router(school_router.router, prefix="/api/school")
    client = TestClient(app)

    def call(method: str, path: str, who: str, **kw):
        return client.request(method, path, headers={"Authorization": f"Bearer {who}"}, **kw)

    return call, {"asha": asha}


def test_normalize_drops_bad_questions_and_empty_chapters():
    from deeptutor.multi_user.school_curriculum import normalize_curriculum

    clean = normalize_curriculum({"class": "7-A", "subject": "Science", **_curriculum()})
    assert len(clean["chapters"]) == 1
    lesson = clean["chapters"][0]["lessons"][0]
    assert [q["question"] for q in lesson["practice"]] == ["What do leaves need?"]
    assert clean["status"] == "draft"
    ids = [lesson["id"], *[q["id"] for q in lesson["practice"]]]
    assert len(set(ids)) == len(ids)


def test_schedule_skips_sundays():
    from deeptutor.multi_user.school_curriculum import normalize_curriculum, schedule

    chapters = normalize_curriculum({"class": "7-A", "subject": "Maths", **_curriculum()})[
        "chapters"
    ]
    schedule(chapters, date(2026, 12, 5), per_week=3)  # a Saturday
    dates = [lesson["date"] for lesson in chapters[0]["lessons"]]
    assert dates == ["2026-12-05", "2026-12-07"]  # Sunday the 6th skipped


def test_teacher_saves_publishes_and_student_learns(school):
    call, _users = school
    tomorrow = (TODAY + timedelta(days=3)).isoformat()
    saved = call(
        "PUT", "/api/school/teacher/curriculum/7-A/Science", "t7", json=_curriculum(("", tomorrow))
    )
    assert saved.status_code == 200
    assert (
        call("PUT", "/api/school/teacher/curriculum/7-A/Science", "t8", json={}).status_code == 404
    )
    assert (
        call("PUT", "/api/school/teacher/curriculum/7-A/Science", "asha", json={}).status_code
        == 403
    )

    # Drafts are invisible to students.
    assert call("GET", "/api/school/me/curriculum", "asha").json()["subjects"] == []
    call(
        "POST", "/api/school/teacher/curriculum/7-A/Science/publish", "t7", json={"published": True}
    )
    subjects = call("GET", "/api/school/me/curriculum", "asha").json()["subjects"]
    assert [s["subject"] for s in subjects] == ["Science"]
    assert call("GET", "/api/school/me/curriculum", "dev").json()["subjects"] == []  # other class

    lessons = subjects[0]["chapters"][0]["lessons"]
    assert [lesson["unlocked"] for lesson in lessons] == [True, False]
    open_id, locked_id = lessons[0]["id"], lessons[1]["id"]
    lesson = call("GET", f"/api/school/me/curriculum/lessons/{open_id}", "asha").json()
    assert lesson["notes"] == "Plants use **sunlight**."
    question = lesson["practice"][0]
    assert "answer_index" not in question  # key stays hidden until answered
    assert call("GET", f"/api/school/me/curriculum/lessons/{locked_id}", "asha").status_code == 403

    result = call(
        "POST",
        f"/api/school/me/curriculum/questions/{question['id']}/answer",
        "asha",
        json={"choice": 1},
    ).json()
    assert result["correct"] is True and result["explanation"] == "Because."
    again = call(
        "POST",
        f"/api/school/me/curriculum/questions/{question['id']}/answer",
        "asha",
        json={"choice": 0},
    ).json()
    assert again["chosen"] == 1  # the first answer counts

    chapter_id = subjects[0]["chapters"][0]["id"]
    assert call("GET", f"/api/school/me/curriculum/tests/{chapter_id}", "asha").status_code == 403
    assert (
        call("POST", f"/api/school/me/curriculum/lessons/{open_id}/done", "asha").status_code == 200
    )
    assert (
        call("POST", f"/api/school/me/curriculum/lessons/{locked_id}/done", "asha").status_code
        == 403
    )


def test_chapter_test_unlocks_when_lessons_are_done(school):
    call, users = school
    call(
        "PUT",
        "/api/school/teacher/curriculum/7-A/Science",
        "t7",
        json={**_curriculum(), "status": "published"},
    )
    chapter = call("GET", "/api/school/me/curriculum", "asha").json()["subjects"][0]["chapters"][0]
    for lesson in chapter["lessons"]:
        call("POST", f"/api/school/me/curriculum/lessons/{lesson['id']}/done", "asha")
    test = call("GET", f"/api/school/me/curriculum/tests/{chapter['id']}", "asha").json()
    for question, choice in zip(test["questions"], (2, 1)):
        call(
            "POST",
            f"/api/school/me/curriculum/questions/{question['id']}/answer",
            "asha",
            json={"choice": choice},
        )
    chapter = call("GET", "/api/school/me/curriculum", "asha").json()["subjects"][0]["chapters"][0]
    assert chapter["progress_percent"] == 100
    assert chapter["test"]["score_percent"] == 50

    from deeptutor.multi_user.school_curriculum import curriculum_answers

    assert len(curriculum_answers(users["asha"]["id"])) == 2


def test_tutor_hears_about_unfinished_lessons(school):
    call, users = school
    from deeptutor.multi_user.identity import get_user_by_id
    from deeptutor.multi_user.school_guardrails import guardrail_context

    call(
        "PUT",
        "/api/school/teacher/curriculum/7-A/Science",
        "t7",
        json={**_curriculum(), "status": "published"},
    )
    record = get_user_by_id(users["asha"]["id"])[1]
    policy, _notice = guardrail_context(users["asha"]["id"], record, "help")
    assert "Science: Nutrition in Plants - Photosynthesis" in policy


def test_ai_draft_is_saved_unpublished(school, monkeypatch):
    call, _users = school
    draft = {
        "chapters": [
            {
                "title": "Integers",
                "summary": "Whole numbers and negatives.",
                "lessons": [
                    {
                        "title": "Adding integers",
                        "notes": "Use a number line.",
                        "practice": [_q("2 + -3?")],
                    }
                ],
                "test": [_q("-1 - 1?")],
            }
        ]
    }
    seen = {}

    async def fake_complete(prompt, **kwargs):
        seen["prompt"] = prompt
        return "```json\n" + json.dumps(draft) + "\n```"

    monkeypatch.setattr("deeptutor.services.llm.complete", fake_complete)
    result = call(
        "POST",
        "/api/school/teacher/curriculum/7-A/Maths/draft",
        "t7",
        json={"board": "IB", "chapters": 1, "start_date": "2026-12-07"},
    ).json()
    assert "Board: IB. Grade: 7. Subject: Maths." in seen["prompt"]
    assert result["status"] == "draft"
    assert result["chapters"][0]["lessons"][0]["date"] == "2026-12-07"
    listing = call("GET", "/api/school/teacher/curriculum", "t7").json()["curricula"]
    assert [(c["subject"], c["status"]) for c in listing] == [("Maths", "draft")]
