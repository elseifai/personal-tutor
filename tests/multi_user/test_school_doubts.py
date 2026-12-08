"""Ask my teacher: students raise doubts, teachers of their class answer."""

from __future__ import annotations

import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest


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
                    "asha@s.in": {"grade_level": "7", "section": "A", "name": "Asha Rao"},
                    "dev@s.in": {"grade_level": "8", "section": "B"},
                },
                "teacher_classes": {"t8@s.in": ["8-B"]},
                "staff_names": {"t7@s.in": "Mrs Sharma"},
            }
        ),
        encoding="utf-8",
    )
    save_user("admin", "$2b$12$x", role="admin")
    asha = save_user("asha@s.in", "$2b$12$x", role="student", preset="learner")
    dev = save_user("dev@s.in", "$2b$12$x", role="student", preset="learner")
    t7 = save_user("t7@s.in", "$2b$12$x", role="teacher")
    t8 = save_user("t8@s.in", "$2b$12$x", role="teacher")
    for email in ("asha@s.in", "dev@s.in"):
        apply_student_profile(email, load_school_settings())
    tokens = {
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

    return call


def test_doubt_round_trip(school):
    call = school
    doubt = call(
        "POST",
        "/api/school/me/doubts",
        "asha",
        json={
            "subject": "Maths",
            "question": "Why is -2 x -3 positive?",
            "tried": "Asked the tutor",
        },
    ).json()
    assert doubt["status"] == "waiting" and doubt["class"] == "7-A"
    assert doubt["student_name"] == "Asha"

    queue = call("GET", "/api/school/teacher/doubts", "t7").json()
    assert queue["counts"] == {"waiting": 1, "replied": 0, "resolved": 0}
    assert queue["doubts"][0]["student_email"] == "asha@s.in"
    assert call("GET", "/api/school/teacher/doubts", "t8").json()["doubts"] == []  # other class
    assert (
        call(
            "POST", f"/api/school/teacher/doubts/{doubt['id']}/reply", "t8", json={"text": "x"}
        ).status_code
        == 404
    )

    replied = call(
        "POST",
        f"/api/school/teacher/doubts/{doubt['id']}/reply",
        "t7",
        json={"text": "Think of it as reversing direction twice."},
    ).json()
    assert replied["status"] == "replied"
    assert replied["messages"][0]["name"] == "Mrs Sharma"

    mine = call("GET", "/api/school/me/doubts", "asha").json()["doubts"]
    assert mine[0]["status"] == "replied" and "student_email" not in mine[0]
    assert call("GET", "/api/school/me/doubts", "dev").json()["doubts"] == []
    assert call("POST", f"/api/school/me/doubts/{doubt['id']}/resolve", "dev").status_code == 404

    again = call(
        "POST",
        f"/api/school/me/doubts/{doubt['id']}/reply",
        "asha",
        json={"text": "And for division?"},
    ).json()
    assert again["status"] == "waiting"
    assert (
        call("POST", f"/api/school/me/doubts/{doubt['id']}/resolve", "asha").json()["status"]
        == "resolved"
    )
    assert (
        call(
            "POST", f"/api/school/me/doubts/{doubt['id']}/reply", "asha", json={"text": "one more"}
        ).status_code
        == 422
    )


def test_empty_doubt_is_rejected(school):
    call = school
    response = call(
        "POST", "/api/school/me/doubts", "asha", json={"subject": "Maths", "question": " "}
    )
    assert response.status_code == 422
    assert (
        call(
            "POST", "/api/school/me/doubts", "t7", json={"subject": "x", "question": "y"}
        ).status_code
        == 404
    )


def test_policy_points_students_to_ask_my_teacher(mu_isolated_root):
    from deeptutor.multi_user import paths
    from deeptutor.multi_user.school_config import load_school_settings
    from deeptutor.multi_user.school_guardrails import student_policy

    paths.SYSTEM_ROOT.mkdir(parents=True, exist_ok=True)
    (paths.SYSTEM_ROOT / "school.json").write_text('{"enabled": true}', encoding="utf-8")
    assert "Ask my teacher" in student_policy(load_school_settings(), {})
