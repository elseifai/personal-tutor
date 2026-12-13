"""Several schools in one install, and the CBSE/IB demo seed."""

from __future__ import annotations

import json

import pytest


def _write(settings: dict) -> None:
    from deeptutor.multi_user import paths

    target = paths.SYSTEM_ROOT / "school.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(settings), encoding="utf-8")


def test_school_ids_and_class_keys(mu_isolated_root):
    from deeptutor.multi_user.school_config import load_school_settings, student_school
    from deeptutor.multi_user.school_progress import class_key, split_class_key

    _write(
        {
            "enabled": True,
            "schools": {"Green Field": {"name": "Greenfield", "board": "CBSE"}},
            "staff_schools": {"T@x.in": "green-field", "u@x.in": "unknown"},
            "student_profiles": {
                "a@x.in": {"grade_level": "7", "section": "a", "school": "green-field"},
                "b@x.in": {"grade_level": "7", "section": "a"},
            },
        }
    )
    settings = load_school_settings()
    assert settings["schools"] == {"green-field": {"name": "Greenfield", "board": "CBSE", "classes": []}}
    assert settings["staff_schools"] == {"t@x.in": "green-field"}
    assert student_school("A@x.in", settings) == "green-field"
    assert class_key("a@x.in", {}, settings) == "green-field:7-A"
    assert class_key("b@x.in", {}, settings) == "7-A"
    assert split_class_key("green-field:7-A") == ("green-field", "7-A")
    assert split_class_key("7-A") == ("", "7-A")


def test_merge_keeps_the_schools_own_settings():
    from deeptutor.multi_user.school_demo import merge_settings, plan

    demo = plan()
    raw = {
        "google": {"client_id": "keep", "role_overrides": {"head@x.in": "teacher"}},
        "student_profiles": {"own@x.in": {"grade_level": "3"}},
    }
    merged = merge_settings(raw, demo)
    assert merged["enabled"] is True
    assert merged["google"]["client_id"] == "keep"
    assert merged["google"]["role_overrides"]["head@x.in"] == "teacher"
    assert "own@x.in" in merged["student_profiles"]
    assert set(merged["schools"]) == {"greenfield", "sunrise", "lakeside", "horizon"}
    assert all(email.endswith(".example") for email in demo["role_overrides"])


@pytest.fixture
def seeded(mu_isolated_root):
    from deeptutor.multi_user.identity import save_user
    from deeptutor.services.auth import hash_password

    save_user("admin", hash_password("pw-admin-123"), role="admin")
    from deeptutor.multi_user.school_demo import seed

    return seed(password="demo-pass-123")


def test_seed_builds_four_separate_schools(seeded):
    from deeptutor.multi_user.identity import get_user
    from deeptutor.multi_user.school_config import load_school_settings
    from deeptutor.multi_user.school_doubts import for_classes
    from deeptutor.multi_user.school_progress import leaderboard, teacher_classes

    assert seeded["schools"] == 4
    assert seeded["activity_added"] is True
    settings = load_school_settings()

    # Teachers see their own school only, and their mapped classes.
    assert teacher_classes("kulkarni@greenfield.example", "teacher", settings) == [
        "greenfield:4-A",
        "greenfield:4-B",
    ]
    coordinator = teacher_classes("fernandes@lakeside.example", "teacher", settings)
    assert coordinator and all(key.startswith("lakeside:") for key in coordinator)
    assert len(teacher_classes("admin", "admin", settings)) == 24

    # A leaderboard holds only the student's own class at their own school.
    student = next(
        e for e, p in settings["student_profiles"].items() if p.get("school") == "sunrise"
    )
    record = get_user(student)
    board = leaderboard(str(record["id"]), student, record, settings)
    assert board["class"].startswith("sunrise:")
    assert 1 <= len(board["entries"]) <= 2

    # Doubts were raised in each school's grade 7 or 8 A class, one answered.
    doubts = for_classes(["greenfield:7-A"])
    assert {d["status"] for d in doubts} == {"waiting", "replied"}
    assert not for_classes(["sunrise:4-A"])

    with open(seeded["accounts_file"], encoding="utf-8") as handle:
        text = handle.read()
    assert "demo-pass-123" in text and "Horizon World School (IB)" in text


def test_seed_runs_again_without_duplicating(seeded):
    from deeptutor.multi_user.school_demo import seed
    from deeptutor.multi_user.school_doubts import for_classes

    again = seed(password="demo-pass-123")
    assert again["activity_added"] is False
    assert len(for_classes(["greenfield:7-A"])) == 2


def test_seeded_pages_render(seeded):
    import asyncio

    from deeptutor.multi_user.identity import get_user
    from deeptutor.multi_user.school_config import load_school_settings
    from deeptutor.multi_user.school_curriculum import student_curricula
    from deeptutor.multi_user.school_progress import class_view, student_home

    settings = load_school_settings()
    email = next(
        e
        for e, p in settings["student_profiles"].items()
        if p.get("school") == "lakeside" and p["grade_level"] == "8" and p["section"] == "A"
    )
    record = get_user(email)
    home = asyncio.run(student_home(str(record["id"]), email, record, settings))
    assert home["class"] == "lakeside:8-A"
    subjects = student_curricula("lakeside:8-A", str(record["id"]), settings)
    assert subjects and subjects[0]["subject"] == "Science"
    view = asyncio.run(class_view("lakeside:8-A", settings))
    assert len(view["students"]) == 2
