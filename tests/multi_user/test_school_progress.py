"""Student home, points, streaks, class leaderboard and the teacher's class view."""

from __future__ import annotations

from datetime import date, datetime
import json
import sqlite3
import time
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

IST = ZoneInfo("Asia/Kolkata")


def _school(**extra) -> None:
    from deeptutor.multi_user import paths

    paths.SYSTEM_ROOT.mkdir(parents=True, exist_ok=True)
    (paths.SYSTEM_ROOT / "school.json").write_text(
        json.dumps({"enabled": True, **extra}), encoding="utf-8"
    )


PROFILES = {
    "asha.k@s.in": {"grade_level": "7", "section": "a", "name": "Asha Kumar"},
    "ravi@s.in": {"grade_level": "7", "section": "A"},
    "meera@s.in": {"grade_level": "7", "section": "A"},
    "dev@s.in": {"grade_level": "8", "section": "B"},
}


def _seed(user_id: str, stamps: list[float], answers: list[tuple[float, bool]] = ()) -> None:
    from deeptutor.multi_user.paths import get_path_service_for_scope, scope_for_user

    db = get_path_service_for_scope(scope_for_user(user_id, is_admin=False)).get_chat_history_db()
    db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS messages (role TEXT, created_at REAL)")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS notebook_entries (created_at REAL, is_correct INTEGER, "
            "user_answer TEXT, mastery_path_id TEXT)"
        )
        conn.executemany("INSERT INTO messages VALUES ('user', ?)", [(s,) for s in stamps])
        conn.executemany(
            "INSERT INTO notebook_entries VALUES (?, ?, 'B', '')",
            [(ts, int(ok)) for ts, ok in answers],
        )


@pytest.fixture
def school(mu_isolated_root, monkeypatch):
    from deeptutor.api.routers import school as school_router
    import deeptutor.api.routers.auth as auth_router
    from deeptutor.multi_user.identity import save_user
    from deeptutor.services.auth import TokenPayload

    _school(student_profiles=PROFILES, teacher_classes={"t8@s.in": ["8-B"]})
    admin = save_user("admin", "$2b$12$x", role="admin")
    users = {
        email: save_user(email, "$2b$12$x", role="student", preset="learner") for email in PROFILES
    }
    teacher = save_user("t7@s.in", "$2b$12$x", role="teacher")
    teacher8 = save_user("t8@s.in", "$2b$12$x", role="teacher")
    from deeptutor.multi_user.google_identity import apply_student_profile
    from deeptutor.multi_user.school_config import load_school_settings

    for email in PROFILES:
        apply_student_profile(email, load_school_settings())
    now = time.time()
    _seed(users["asha.k@s.in"]["id"], [now - 60, now - 30], [(now - 20, True), (now - 10, False)])
    _seed(users["ravi@s.in"]["id"], [now - 60 * i for i in range(1, 9)], [(now - 5, True)] * 3)
    _seed(users["meera@s.in"]["id"], [])

    tokens = {
        "admin": TokenPayload(username="admin", role="admin", user_id=admin["id"]),
        "t7": TokenPayload(username="t7@s.in", role="teacher", user_id=teacher["id"]),
        "t8": TokenPayload(username="t8@s.in", role="teacher", user_id=teacher8["id"]),
        **{
            email.split("@")[0].split(".")[0]: TokenPayload(
                username=email, role="student", user_id=record["id"]
            )
            for email, record in users.items()
        },
    }
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_router, "decode_token", lambda token: tokens.get(token))
    app = FastAPI()
    app.include_router(school_router.router, prefix="/api/school")
    client = TestClient(app)

    def get(path: str, who: str, method: str = "GET", **kw):
        return client.request(method, path, headers={"Authorization": f"Bearer {who}"}, **kw)

    return get, users


# ------------------------------------------------------------------ units


def test_streak_skips_sundays_and_an_unstarted_today():
    from deeptutor.multi_user.school_progress import streak

    # 2026-12-07 is a Monday; 2026-12-06 a Sunday.
    days = {date(2026, 12, 3), date(2026, 12, 4), date(2026, 12, 5), date(2026, 12, 7)}
    assert streak(days, date(2026, 12, 7)) == 4  # Thu, Fri, Sat, (Sun rest), Mon
    assert streak(days, date(2026, 12, 8)) == 4  # today not started yet
    assert streak(days, date(2026, 12, 10)) == 0


def test_points_reward_effort():
    from deeptutor.multi_user.school_progress import points

    t = datetime(2026, 12, 8, 10, 0, tzinfo=IST).timestamp()
    total = points([t, t + 60], [(t + 30, True), (t + 40, False)], tz=IST, mastered=1)
    # 2 questions + 2 answers*2 + 1 correct*3 + 1 active day*5 + 1 mastered*10
    assert total == 2 + 4 + 3 + 5 + 10


def test_class_key_and_first_name(mu_isolated_root):
    from deeptutor.multi_user.school_config import load_school_settings
    from deeptutor.multi_user.school_progress import class_key, first_name

    _school(student_profiles=PROFILES)
    settings = load_school_settings()
    assert class_key("asha.k@s.in", {}, settings) == "7-A"
    assert class_key("x@s.in", {"learner_profile": {"grade_level": "5"}}, settings) == "5"
    assert class_key("x@s.in", {}, settings) == "Unassigned"
    assert first_name("asha.k@s.in", settings) == "Asha"
    assert first_name("ravi@s.in", settings) == "Ravi"
    assert first_name("john.doe99@s.in", settings) == "John"


# ------------------------------------------------------------- endpoints


def test_leaderboard_shows_first_names_and_own_rank(school):
    get, _users = school
    board = get("/api/school/me/leaderboard", "asha").json()
    assert board["enabled"] is True
    assert board["class"] == "7-A"
    assert board["class_size"] == 3
    names = [entry["name"] for entry in board["entries"]]
    assert names[0] == "Ravi"  # most effort this week
    assert "Dev" not in names  # another class
    assert board["me"]["name"] == "Asha" and board["me"]["rank"] == 2
    assert all("@" not in json.dumps(entry) for entry in board["entries"])


def test_teacher_can_switch_the_leaderboard_off(school):
    get, _users = school
    assert get(
        "/api/school/teacher/classes/7-A/leaderboard", "t7", "PUT", json={"enabled": False}
    ).json() == {"class": "7-A", "leaderboard_enabled": False}
    assert get("/api/school/me/leaderboard", "asha").json()["enabled"] is False
    assert (
        get(
            "/api/school/teacher/classes/7-A/leaderboard", "asha", "PUT", json={"enabled": True}
        ).status_code
        == 403
    )


def test_teacher_sees_their_classes_only(school):
    get, _users = school
    every = [c["class"] for c in get("/api/school/teacher/classes", "t7").json()["classes"]]
    assert every == ["7-A", "8-B"]  # no mapping: every class
    mine = get("/api/school/teacher/classes", "t8").json()["classes"]
    assert [c["class"] for c in mine] == ["8-B"]
    assert get("/api/school/teacher/classes/7-A", "t8").status_code == 404
    assert get("/api/school/teacher/classes", "ravi").status_code == 403


def test_class_view_flags_who_needs_attention(school):
    get, _users = school
    view = get("/api/school/teacher/classes/7-A", "admin").json()
    assert view["class"] == "7-A"
    assert {s["name"] for s in view["students"]} == {"Asha", "Ravi", "Meera"}
    meera = next(s for s in view["students"] if s["name"] == "Meera")
    assert "No tutor activity this week" in meera["needs_attention"]
    ravi = next(s for s in view["students"] if s["name"] == "Ravi")
    assert ravi["questions"] == 8
    assert ravi["practice_answered"] == 0  # path quizzes only; notebook answers count as points
    assert view["active_students"] == 2
    assert view["students"][0]["name"] == "Meera"  # most attention first


def test_student_home_has_everything_for_today(school):
    get, _users = school
    home = get("/api/school/me/home", "asha").json()
    assert home["name"] == "Asha"
    assert home["class"] == "7-A"
    assert home["usage_today"]["questions_used"] == 2
    assert home["usage_today"]["questions_left"] == 98
    assert home["stats"]["streak_days"] == 1
    assert home["rewards"]["points_this_week"] == 2 + 4 + 3 + 5
    assert home["leaderboard"]["me"]["rank"] == 2
    assert home["today"]["school_connected"] is False
    assert get("/api/school/me/home", "t7").status_code == 404
