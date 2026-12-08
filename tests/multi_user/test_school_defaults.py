"""The school's default settings for students (school.json ``student_defaults``)."""

from __future__ import annotations

from datetime import date, datetime
import json
import sqlite3
import time
from zoneinfo import ZoneInfo

import pytest

IST = ZoneInfo("Asia/Kolkata")


def _school(**defaults) -> None:
    from deeptutor.multi_user import paths

    paths.SYSTEM_ROOT.mkdir(parents=True, exist_ok=True)
    (paths.SYSTEM_ROOT / "school.json").write_text(
        json.dumps({"enabled": True, "student_defaults": defaults}), encoding="utf-8"
    )


def _students(grade: str = "4"):
    from deeptutor.multi_user.identity import save_user, set_learner_profile

    save_user("admin", "$2b$12$x", role="admin")
    kid = save_user("kid@s.in", "$2b$12$x", role="student", preset="learner")
    set_learner_profile("kid@s.in", {"grade_level": grade, "curriculum": "CBSE"})
    parent = save_user("mum@gmail.com", "$2b$12$x", role="parent")
    return kid, parent


def _chat_db(user_id: str):
    from deeptutor.multi_user.paths import get_path_service_for_scope, scope_for_user

    db = get_path_service_for_scope(scope_for_user(user_id, is_admin=False)).get_chat_history_db()
    db.parent.mkdir(parents=True, exist_ok=True)
    return db


def _seed_messages(user_id: str, stamps: list[float]) -> None:
    with sqlite3.connect(_chat_db(user_id)) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS messages (role TEXT, created_at REAL)")
        conn.executemany("INSERT INTO messages VALUES ('user', ?)", [(s,) for s in stamps])


# ------------------------------------------------------------------ settings


def test_defaults_match_the_schools_decisions(mu_isolated_root):
    from deeptutor.multi_user.school_config import load_school_settings

    _school()
    settings = load_school_settings()
    defaults = settings["student_defaults"]
    assert defaults["quizzes"] is True
    assert defaults["web_search"] is True
    assert (defaults["daily_minutes"], defaults["daily_questions"]) == (60, 100)
    assert defaults["homework_help"] == "graded"
    assert defaults["auto_read_aloud_max_grade"] == 6
    assert defaults["clear_chats_each_year"] is True
    assert defaults["timezone"] == "Asia/Kolkata"
    assert settings["default_language"] == "English (UK)"


def test_bad_values_fall_back_to_defaults(mu_isolated_root):
    from deeptutor.multi_user.school_config import load_school_settings

    _school(
        daily_minutes="lots",
        homework_help="answers",
        timezone="Mars/Base",
        academic_year_start="13-40",
    )
    defaults = load_school_settings()["student_defaults"]
    assert defaults["daily_minutes"] == 60
    assert defaults["homework_help"] == "graded"
    assert defaults["timezone"] == "Asia/Kolkata"
    assert defaults["academic_year_start"] == "04-01"


def test_school_mode_always_requires_login(mu_isolated_root):
    from deeptutor.services.config.runtime_settings import _school_requires_login

    assert _school_requires_login({"enabled": False})["enabled"] is False
    _school()
    assert _school_requires_login({"enabled": False})["enabled"] is True


@pytest.mark.parametrize(
    "grade,number",
    [("4", 4), ("Grade 10", 10), ("Class VII", 7), ("KG", 0), ("", None), ("unknown", None)],
)
def test_grade_number(grade, number):
    from deeptutor.multi_user.school_student import grade_number

    assert grade_number(grade) == number


# --------------------------------------------------------- modes and tools


def test_students_get_quizzes_and_research_search(mu_isolated_root, as_user):
    from deeptutor.multi_user.learning_access import apply_learning_policy
    from deeptutor.multi_user.tool_access import allowed_optional_tools

    _school()
    kid, _parent = _students()
    with as_user(kid["id"], role="student", username="kid@s.in"):
        payload = apply_learning_policy({"capability": "deep_question", "tools": ["imagegen"]})
        assert payload["tools"] == ["web_search"]
        assert payload["enable_web_search"] is True
        assert allowed_optional_tools() == {"web_search"}


def test_school_can_switch_quizzes_and_search_off(mu_isolated_root, as_user):
    from deeptutor.multi_user.learning_access import apply_learning_policy
    from deeptutor.multi_user.tool_access import allowed_optional_tools

    _school(quizzes=False, web_search=False)
    kid, _parent = _students()
    with as_user(kid["id"], role="student", username="kid@s.in"):
        with pytest.raises(PermissionError):
            apply_learning_policy({"capability": "deep_question"})
        assert apply_learning_policy({"capability": "chat"})["tools"] == []
        assert allowed_optional_tools() == set()


def test_policy_names_homework_search_and_uk_english_rules(mu_isolated_root):
    from deeptutor.multi_user.school_config import load_school_settings
    from deeptutor.multi_user.school_guardrails import student_policy

    _school()
    policy = student_policy(load_school_settings(), {"grade_level": "8"})
    assert "UK English" in policy and "colour" in policy
    assert "full worked solution" in policy
    assert "Web search is for school research and learning only" in policy

    _school(homework_help="hints_only", web_search=False)
    policy = student_policy(load_school_settings(), {"language": "Hindi"})
    assert "never the final answer" in policy
    assert "Web search" not in policy
    assert "Reply in Hindi" in policy and "UK spelling" in policy


# ------------------------------------------------------------ read-aloud & UI


def test_young_students_get_replies_read_aloud(mu_isolated_root, as_user):
    from deeptutor.multi_user.identity import set_learner_profile
    from deeptutor.multi_user.school_student import ui_overrides

    _school()
    kid, parent = _students(grade="3")
    with as_user(kid["id"], role="student", username="kid@s.in"):
        ui = ui_overrides({"voice_autoplay": False, "language": "zh"})
        assert ui == {"voice_autoplay": True, "language": "en"}
    set_learner_profile("kid@s.in", {"grade_level": "9"})
    with as_user(kid["id"], role="student", username="kid@s.in"):
        assert ui_overrides({"voice_autoplay": False})["voice_autoplay"] is False
    with as_user(parent["id"], role="parent", username="mum@gmail.com"):
        assert ui_overrides({"voice_autoplay": False}) == {"voice_autoplay": False}


# ------------------------------------------------------------- daily limits


def test_active_seconds_counts_sittings():
    from deeptutor.multi_user.school_limits import active_seconds

    now = 10_000.0
    # Two sittings: 0..600 s, then one message 2 h later still open at now.
    stamps = [0.0, 300.0, 600.0, 7800.0]
    assert active_seconds(stamps, now=8100.0) == 600 + 300
    assert active_seconds([], now=now) == 0


def test_question_limit_blocks_the_next_turn(mu_isolated_root, as_user):
    from deeptutor.multi_user.learning_access import apply_learning_policy
    from deeptutor.multi_user.school_limits import DailyLimitReached

    _school(daily_questions=3, daily_minutes=0)
    kid, _parent = _students()
    now = time.time()
    _seed_messages(kid["id"], [now - 30, now - 20])
    with as_user(kid["id"], role="student", username="kid@s.in"):
        apply_learning_policy({"capability": "chat"})
        _seed_messages(kid["id"], [now - 10])
        with pytest.raises(DailyLimitReached, match="3 questions"):
            apply_learning_policy({"capability": "chat"})


def test_time_limit_blocks_after_an_hour(mu_isolated_root):
    from deeptutor.multi_user.school_config import load_school_settings
    from deeptutor.multi_user.school_limits import limit_message, usage_for

    _school()
    kid, _parent = _students()
    now = datetime(2026, 12, 9, 18, 0, tzinfo=IST).timestamp()
    # One message every 10 minutes for 61 minutes.
    _seed_messages(kid["id"], [now - 3660 + i * 600 for i in range(7)])
    usage = usage_for(kid["id"], load_school_settings(), now=now)
    assert usage["minutes_used"] >= 60
    assert usage["minutes_left"] == 0
    assert "1 hour" in limit_message(usage)
    usage = usage_for(kid["id"], load_school_settings(), now=now - 1800)
    assert limit_message(usage) is None


def test_usage_resets_at_midnight_in_india(mu_isolated_root):
    from deeptutor.multi_user.school_config import load_school_settings
    from deeptutor.multi_user.school_limits import usage_for

    _school()
    kid, _parent = _students()
    now = datetime(2026, 12, 9, 0, 30, tzinfo=IST).timestamp()
    yesterday = datetime(2026, 12, 8, 23, 50, tzinfo=IST).timestamp()
    _seed_messages(kid["id"], [yesterday, now - 60])
    usage = usage_for(kid["id"], load_school_settings(), now=now)
    assert usage["questions_used"] == 1
    assert usage["questions_left"] == 99
    assert usage["resets_at"].startswith("2026-12-10T00:00:00+05:30")


# ---------------------------------------------------- academic year roll-over


def _seed_sessions(user_id: str, sessions: list[tuple[str, str, float]]) -> None:
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    db = _chat_db(user_id)
    SQLiteSessionStore(db_path=db)  # creates the real schema
    with sqlite3.connect(db) as conn:
        for session_id, title, updated in sessions:
            conn.execute(
                "INSERT INTO sessions (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (session_id, title, updated, updated),
            )
            conn.execute(
                "INSERT INTO messages (session_id, role, content, created_at) "
                "VALUES (?, 'user', 'hi', ?)",
                (session_id, updated),
            )


def test_year_start_follows_the_school_calendar(mu_isolated_root):
    from deeptutor.multi_user.school_config import load_school_settings
    from deeptutor.multi_user.school_year import year_label, year_start

    _school()
    settings = load_school_settings()
    march = datetime(2027, 3, 31, 23, 0, tzinfo=IST).timestamp()
    april = datetime(2027, 4, 1, 0, 30, tzinfo=IST).timestamp()
    assert year_start(settings, now=march) == date(2026, 4, 1)
    assert year_start(settings, now=april) == date(2027, 4, 1)
    assert year_label(date(2026, 4, 1)) == "2026-27"


def test_roll_over_saves_a_pass_on_summary_and_clears_last_years_chats(mu_isolated_root):
    from deeptutor.multi_user.identity import get_user_by_id
    from deeptutor.multi_user.school_config import load_school_settings
    from deeptutor.multi_user.school_guardrails import guardrail_context
    from deeptutor.multi_user.school_year import load_pass_on, roll_over

    _school()
    kid, _parent = _students(grade="7")
    last_year = datetime(2026, 11, 2, 17, 0, tzinfo=IST).timestamp()
    this_year = datetime(2027, 4, 3, 17, 0, tzinfo=IST).timestamp()
    _seed_sessions(
        kid["id"],
        [
            ("s1", "Photosynthesis", last_year),
            ("s2", "Fractions practice", last_year + 3600),
            ("s3", "New year: Algebra", this_year),
        ],
    )
    settings = load_school_settings()
    record = get_user_by_id(kid["id"])[1]
    now = datetime(2027, 4, 4, 9, 0, tzinfo=IST).timestamp()
    assert roll_over(kid["id"], record, settings, now=now) is True
    assert roll_over(kid["id"], record, settings, now=now) is False  # once a year

    summary = load_pass_on(kid["id"])
    assert summary["academic_year"] == "2026-27"
    assert summary["grade_level"] == "7"
    assert summary["conversations"] == 2
    assert set(summary["topics"]) == {"Photosynthesis", "Fractions practice"}

    with sqlite3.connect(_chat_db(kid["id"])) as conn:
        left = [row[0] for row in conn.execute("SELECT id FROM sessions")]
        messages = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
    assert left == ["s3"]
    assert messages == 1

    policy, _notice = guardrail_context(kid["id"], record, "help me with algebra")
    assert "Pass-on summary from last academic year (2026-27)" in policy
    assert "Photosynthesis" in policy


def test_roll_over_can_keep_chats(mu_isolated_root):
    from deeptutor.multi_user.identity import get_user_by_id
    from deeptutor.multi_user.school_config import load_school_settings
    from deeptutor.multi_user.school_year import roll_over

    _school(clear_chats_each_year=False)
    kid, _parent = _students()
    _seed_sessions(kid["id"], [("s1", "Maps", datetime(2026, 6, 1, tzinfo=IST).timestamp())])
    now = datetime(2027, 4, 2, tzinfo=IST).timestamp()
    record = get_user_by_id(kid["id"])[1]
    assert roll_over(kid["id"], record, load_school_settings(), now=now) is True
    with sqlite3.connect(_chat_db(kid["id"])) as conn:
        assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1


# ----------------------------------------------------------------- endpoint


def test_student_settings_endpoint(mu_isolated_root, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from deeptutor.api.routers import school as school_router
    import deeptutor.api.routers.auth as auth_router
    from deeptutor.services.auth import TokenPayload

    _school()
    kid, parent = _students(grade="2")
    tokens = {
        "kid": TokenPayload(username="kid@s.in", role="student", user_id=kid["id"]),
        "parent": TokenPayload(username="mum@gmail.com", role="parent", user_id=parent["id"]),
    }
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_router, "decode_token", lambda token: tokens.get(token))
    app = FastAPI()
    app.include_router(school_router.router, prefix="/api/school")
    client = TestClient(app)

    body = client.get("/api/school/me/settings", headers={"Authorization": "Bearer kid"}).json()
    assert body["defaults"]["auto_read_aloud"] is True
    assert body["defaults"]["daily_questions"] == 100
    assert body["usage_today"]["questions_left"] == 100
    assert (
        client.get(
            "/api/school/me/settings", headers={"Authorization": "Bearer parent"}
        ).status_code
        == 404
    )
