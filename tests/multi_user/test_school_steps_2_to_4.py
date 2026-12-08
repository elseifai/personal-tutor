"""DMIT profiles, the school day connector, regional voices, and dashboard KPIs."""

from __future__ import annotations

import json
import socket
import sqlite3
import threading
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

# Synthetic report shaped like a Brainwonders DMIT export (no real student).
DMIT_REPORT = {
    "Name": "Test Student",
    "Phone Number": "0000000000",
    "Assessment Date": "2024-03-21",
    "Learning Styles": {
        "Visual": "24.89%",
        "Auditory": 15.78,
        "Kinesthetic": 13.84,
        "Concept": 24.53,
        "Motive-based": 20.96,
    },
    "Primary Learning Style": "conception (using the brain type)",
    "Brain Dominance": {"left": 47.21, "right": 52.79},
    "Personality Types": ["Caring", "Sociable"],
    "Primary Character": "Open & Absorb",
    "Subconscious Character": "Emotional absorption",
    "Multiple Intelligences": {
        "Interpersonal intelligence": "A-",
        "Linguistic intelligence": "B+",
        "Logical-Mathematical intelligence": "B",
        "Spatial intelligence": "A-",
        "Musical intelligence": "B+",
        "Naturalist intelligence": "A-",
        "Bodily-Kinesthetic intelligence": "B+",
        "Intrapersonal intelligence": "A-",
    },
    "Predominant Strengths": ["Creative conception and association", "Visual observation"],
}


def _school(enabled: bool = True, **extra) -> None:
    from deeptutor.multi_user import paths

    paths.SYSTEM_ROOT.mkdir(parents=True, exist_ok=True)
    (paths.SYSTEM_ROOT / "school.json").write_text(
        json.dumps({"enabled": enabled, **extra}), encoding="utf-8"
    )


# --------------------------------------------------------------------- DMIT


def test_normalize_dmit_keeps_teaching_fields_and_drops_contact_details():
    from deeptutor.multi_user.dmit_profile import normalize_dmit

    profile = normalize_dmit(DMIT_REPORT)
    assert profile["learning_styles"]["visual"] == 24.89
    assert profile["learning_styles"]["motive_based"] == 20.96
    assert profile["primary_learning_style"] == "conceptual"
    assert profile["secondary_learning_style"] == "visual"
    assert profile["multiple_intelligences"]["logical_mathematical"] == "B"
    assert profile["primary_character"] == "Open & Absorb"
    text = json.dumps(profile)
    assert "0000000000" not in text
    assert "Test Student" not in text


def test_normalize_dmit_rejects_empty_reports():
    from deeptutor.multi_user.dmit_profile import DmitProfileError, normalize_dmit

    with pytest.raises(DmitProfileError):
        normalize_dmit({"name": "x"})
    with pytest.raises(DmitProfileError):
        normalize_dmit(["not", "an", "object"])


def test_teaching_guidance_is_concrete():
    from deeptutor.multi_user.dmit_profile import normalize_dmit, prompt_block

    block = prompt_block(normalize_dmit(DMIT_REPORT))
    assert "Main learning style is conceptual" in block
    assert "secondary style, visual" in block
    assert "Leans right-brain" in block
    assert "step by step" in block
    assert "never mention the assessment" in block
    assert "Needs more support in: logical-mathematical" in block


def test_dmit_reaches_student_prompt_even_without_guardrails(mu_isolated_root):
    from deeptutor.multi_user.dmit_profile import save_dmit_profile
    from deeptutor.multi_user.school_guardrails import guardrail_context

    _school(guardrails={"enabled": False})
    save_dmit_profile("s1", DMIT_REPORT, source="test")
    policy, notice = guardrail_context("s1", {"role": "student"}, "hello")
    assert "Main learning style is conceptual" in policy
    assert "school rules" not in policy
    assert notice == ""


# --------------------------------------------------------------- grant/voice


@pytest.mark.parametrize(
    ("grade", "band"), [("UKG", "6-8"), ("2", "6-8"), ("Class 6", "9-12"), ("10", "13-15")]
)
def test_age_band_for_grade(grade, band):
    from deeptutor.multi_user.google_identity import age_band_for_grade

    assert age_band_for_grade(grade) == band


@pytest.mark.parametrize(
    ("language", "voice"),
    [
        ("Hindi", "hi-IN-SwaraNeural"),
        ("ta", "ta-IN-PallaviNeural"),
        ("English", None),
        ("fr", None),
    ],
)
def test_edge_voice_for_language(language, voice):
    from deeptutor.multi_user.school_voice import edge_voice_for_code

    assert edge_voice_for_code(language) == voice


def test_preferred_voice_follows_student_language(mu_isolated_root, as_user):
    from deeptutor.multi_user.identity import save_user, set_learner_profile
    from deeptutor.multi_user.school_voice import preferred_voice, stt_language_hint

    _school()
    save_user("admin", "$2b$12$x", role="admin")
    student = save_user("kid@s.in", "$2b$12$x", role="student", preset="learner")
    set_learner_profile("kid@s.in", {"language": "Marathi"})
    with as_user(student["id"], role="student", username="kid@s.in"):
        assert preferred_voice("edge") == ("mr-IN-AarohiNeural", "mr-IN")
        assert preferred_voice("openai_compat") == (None, "mr-IN")
        assert stt_language_hint() == "mr"


# --------------------------------------------------------------- school day


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def mock_school_server():
    import importlib.util
    from pathlib import Path

    import uvicorn

    spec = importlib.util.spec_from_file_location(
        "mock_school_mcp", Path(__file__).parents[2] / "scripts" / "mock_school_mcp.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    port = _free_port()
    app = module.build_server(port).streamable_http_app()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/mcp"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.mark.asyncio
async def test_school_day_reads_mock_mcp_server(mu_isolated_root, mock_school_server):
    from deeptutor.multi_user import school_day

    _school(school_mcp={"url": mock_school_server})
    school_day.clear_cache()
    data = await school_day.get_school_day("u1", "kid@s.in", use_cache=False)
    assert data["timetable"][0]["subject"] == "Mathematics"
    assert {h["status"] for h in data["homework"]} == {"pending", "submitted"}
    assert data["tests"][0]["name"] == "Unit test 2"
    block = school_day.prompt_block(data)
    assert "Today's timetable" in block
    assert "Upcoming tests" in block


@pytest.mark.asyncio
async def test_school_day_is_empty_when_unconfigured(mu_isolated_root):
    from deeptutor.multi_user import school_day

    _school()
    school_day.clear_cache()
    assert await school_day.get_school_day("u1", "kid@s.in", use_cache=False) == {}
    assert school_day.prompt_block({}) == ""


# ---------------------------------------------------------------- dashboard


def test_learning_time_groups_messages_into_sittings():
    from deeptutor.multi_user.school_dashboard import learning_time

    now = time.time()
    base = now - 3600
    stamps = [base, base + 300, base + 600, base + 3000]  # 10-min sitting, then a new one
    result = learning_time(stamps, days=7, now=now)
    assert result["total_minutes"] == 12  # 10 + minimum 2
    assert result["active_days"] >= 1
    assert result["streak_days"] >= 1


def _path_state(name: str, levels: dict[str, float], attempts: list[dict]) -> dict:
    return {
        "book_id": "b",
        "name": name,
        "modules": [
            {
                "id": "m1",
                "name": name,
                "order": 0,
                "pass_threshold": 0.7,
                "knowledge_points": [
                    {"id": kp, "name": kp, "type": "concept", "module_id": "m1"} for kp in levels
                ],
            }
        ],
        "mastery_levels": levels,
        "quiz_attempts": attempts,
    }


def test_mastery_quiz_homework_and_readiness():
    from deeptutor.multi_user.school_dashboard import (
        homework_summary,
        mastery_summary,
        quiz_accuracy,
        test_readiness,
    )

    now = time.time()
    attempts = [
        {"is_correct": True, "timestamp": now - 100},
        {"is_correct": False, "timestamp": now - 200},
        {"is_correct": True, "timestamp": now - 8 * 86400},
        {"is_correct": True, "timestamp": now - 50, "voided": True},
    ]
    paths = [
        {"state": _path_state("Fractions", {"a": 0.9, "b": 0.5}, attempts), "updated_at": now},
        {"state": _path_state("Photosynthesis", {"c": 0.2}, []), "updated_at": now - 10},
    ]
    subjects = mastery_summary(paths)
    assert subjects[0] == {
        "name": "Fractions",
        "modules": ["Fractions"],
        "mastery_percent": 70,
        "mastered_points": 1,
        "total_points": 2,
        "updated_at": now,
    }
    quiz = quiz_accuracy(paths, days=7, now=now)
    assert quiz["answered"] == 2
    assert quiz["accuracy_percent"] == 50
    assert quiz["previous_accuracy_percent"] == 100
    assert quiz["change"] == -50

    school = {
        "homework": [
            {"subject": "Maths", "task": "Ex 2.3", "status": "pending"},
            {"subject": "English", "task": "Essay", "status": "submitted"},
        ],
        "tests": [
            {
                "subject": "Mathematics",
                "name": "UT2",
                "date": "2099-01-01",
                "syllabus": ["Fractions"],
            },
            {"subject": "History", "name": "PT", "date": "2099-01-02"},
        ],
    }
    homework = homework_summary(school)
    assert (homework["assigned"], homework["done"], homework["completion_percent"]) == (2, 1, 50)
    readiness = test_readiness(school, subjects, now=now)
    assert readiness[0]["readiness_percent"] == 70
    assert readiness[0]["practised"] is True
    assert readiness[1]["readiness_percent"] is None


def _seed_chat(user_id: str) -> None:
    from deeptutor.multi_user.paths import get_path_service_for_scope, scope_for_user

    db = get_path_service_for_scope(scope_for_user(user_id, is_admin=False)).get_chat_history_db()
    db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE messages (role TEXT, created_at REAL)")
        now = time.time()
        conn.executemany(
            "INSERT INTO messages VALUES ('user', ?)", [(now - 600,), (now - 300,), (now,)]
        )


@pytest.fixture
def school_client(mu_isolated_root, monkeypatch):
    from deeptutor.api.routers import school as school_router
    import deeptutor.api.routers.auth as auth_router
    from deeptutor.multi_user.guardians import authorize_guardian
    from deeptutor.multi_user.identity import save_user
    from deeptutor.services.auth import TokenPayload

    _school()
    admin = save_user("admin", "$2b$12$x", role="admin")
    kid = save_user("kid@s.in", "$2b$12$x", role="student", preset="learner")
    other = save_user("other@s.in", "$2b$12$x", role="student", preset="learner")
    parent = save_user("mum@gmail.com", "$2b$12$x", role="parent")
    authorize_guardian(parent["id"], kid["id"], {"view_reports"})
    _seed_chat(kid["id"])

    tokens = {
        "admin": TokenPayload(username="admin", role="admin", user_id=admin["id"]),
        "kid": TokenPayload(username="kid@s.in", role="student", user_id=kid["id"]),
        "parent": TokenPayload(username="mum@gmail.com", role="parent", user_id=parent["id"]),
    }
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_router, "decode_token", lambda token: tokens.get(token))
    app = FastAPI()
    app.include_router(school_router.router, prefix="/api/school")
    client = TestClient(app)

    def as_(who: str) -> dict:
        return {"Authorization": f"Bearer {who}"}

    return client, as_, {"kid": kid, "other": other}


def test_parent_dashboard_shows_only_linked_child(school_client):
    client, as_, users = school_client
    body = client.get("/api/school/dashboard", headers=as_("parent")).json()
    assert body["view"] == "parent"
    assert [s["student"]["username"] for s in body["students"]] == ["kid@s.in"]
    home = body["students"][0]["home"]
    assert home["learning_minutes"] >= 10
    assert home["active_days"] == 1

    other = client.get(
        f"/api/school/dashboard/students/{users['other']['id']}", headers=as_("parent")
    )
    assert other.status_code == 403


def test_student_sees_own_dashboard(school_client):
    client, as_, _users = school_client
    body = client.get("/api/school/dashboard?days=30", headers=as_("kid")).json()
    assert body["view"] == "student"
    assert body["students"][0]["days"] == 30
    assert client.get("/api/school/dashboard?days=3", headers=as_("kid")).status_code == 422


def test_dmit_upload_is_admin_only(school_client):
    client, as_, users = school_client
    url = f"/api/school/students/{users['kid']['id']}/dmit"
    assert client.put(url, json=DMIT_REPORT, headers=as_("parent")).status_code == 403
    saved = client.put(url, json=DMIT_REPORT, headers=as_("admin"))
    assert saved.status_code == 200
    assert saved.json()["guidance"]
    assert client.get(url, headers=as_("kid")).status_code == 403
    assert client.get(url, headers=as_("admin")).json()["profile"]["primary_character"]
    bad = client.put(url, json={"name": "x"}, headers=as_("admin"))
    assert bad.status_code == 422


# ------------------------------------------------------- school-managed accounts


def test_every_non_admin_gets_the_school_policy_in_school_mode(mu_isolated_root):
    from deeptutor.multi_user.identity import save_user
    from deeptutor.multi_user.learning_access import learning_policy_for_user

    save_user("admin", "$2b$12$x", role="admin")
    parent = save_user("mum@gmail.com", "$2b$12$x", role="parent")
    assert learning_policy_for_user(parent["id"]) is None  # school mode off

    _school()
    policy = learning_policy_for_user(parent["id"])
    assert policy is not None
    assert "chat" in policy["allowed_capabilities"]
    assert learning_policy_for_user("x", is_admin=True) is None


def test_settings_surface_is_denied_to_school_accounts(mu_isolated_root, as_user):
    from deeptutor.api.routers.auth import _learning_surface_for_path
    from deeptutor.multi_user.identity import save_user
    from deeptutor.multi_user.learning_access import assert_learning_surface

    _school()
    save_user("admin", "$2b$12$x", role="admin")
    teacher = save_user("t@s.in", "$2b$12$x", role="teacher")
    surface = _learning_surface_for_path("/api/settings/apply/provider", "POST")
    with as_user(teacher["id"], role="teacher"):
        with pytest.raises(PermissionError):
            assert_learning_surface(surface)
        assert_learning_surface("chat")


def test_school_accounts_default_to_the_admins_active_model(mu_isolated_root, as_user, monkeypatch):
    from deeptutor.multi_user import model_access
    from deeptutor.multi_user.identity import save_user

    catalog = {
        "services": {
            "llm": {
                "active_profile_id": "p1",
                "active_model_id": "m1",
                "profiles": [
                    {
                        "id": "p1",
                        "name": "School model",
                        "binding": "openai",
                        "models": [{"id": "m1", "name": "Default", "model": "x"}],
                    }
                ],
            }
        }
    }
    monkeypatch.setattr(model_access, "admin_catalog", lambda: catalog)
    monkeypatch.setattr(
        model_access, "resolve_profile_provider", lambda _c, _s, profile, _m: profile
    )
    save_user("admin", "$2b$12$x", role="admin")
    kid = save_user("kid@s.in", "$2b$12$x", role="student", preset="learner")
    with as_user(kid["id"], role="student"):
        monkeypatch.setattr("deeptutor.multi_user.personal_models.personal_llm_rows", lambda: [])
        assert model_access.redacted_model_access()["llm"] == []  # school mode off
        _school()
        rows = model_access.redacted_model_access()["llm"]
        assert [(r["profile_id"], r["model_id"], r["available"]) for r in rows] == [
            ("p1", "m1", True)
        ]
        assert model_access.has_capability_access("llm")
