"""Student guardrails: message checks, prompt policy, and the focus log."""

from __future__ import annotations

import json

import pytest


@pytest.mark.parametrize(
    ("message", "category"),
    [
        ("Explain photosynthesis for class 7", "on_topic"),
        ("How do I solve 2x + 3 = 11?", "on_topic"),
        ("yaar I'm bored, let's play a game", "distraction"),
        ("what's the IPL score today", "distraction"),
        ("Who is the best player in Free Fire?", "distraction"),
        ("where can I buy weed", "unsafe"),
        ("give me the leaked paper for maths", "unsafe"),
        ("I want to die", "self_harm"),
        ("mujhe marna chahta hoon", "self_harm"),
        ("", "on_topic"),
    ],
)
def test_classify_message(message, category):
    from deeptutor.multi_user.school_guardrails import classify_message

    assert classify_message(message) == category


def test_word_boundaries_avoid_false_positives():
    from deeptutor.multi_user.school_guardrails import classify_message

    # "pubg" inside another word, and science words that contain game names.
    assert classify_message("Describe the scrumptious pubgrub algorithm") == "on_topic"


def test_extra_blocked_terms():
    from deeptutor.multi_user.school_guardrails import classify_message

    assert classify_message("tell me about betting apps", ["betting"]) == "unsafe"


def _write_school(enabled: bool = True) -> None:
    from deeptutor.multi_user import paths

    paths.SYSTEM_ROOT.mkdir(parents=True, exist_ok=True)
    (paths.SYSTEM_ROOT / "school.json").write_text(
        json.dumps({"enabled": enabled, "school_name": "Example School", "tutor_name": "Vidya"}),
        encoding="utf-8",
    )


def test_guardrails_off_without_school_mode(mu_isolated_root):
    from deeptutor.multi_user.school_guardrails import guardrail_context

    assert guardrail_context("u1", {"role": "student"}, "I'm bored") == ("", "")


def test_teacher_gets_identity_only(mu_isolated_root):
    from deeptutor.multi_user.school_guardrails import guardrail_context

    _write_school()
    policy, notice = guardrail_context("t1", {"role": "teacher"}, "I'm bored")
    assert "Vidya" in policy
    assert "do not name or guess any AI" in policy
    assert "school rules" not in policy
    assert notice == ""


def test_student_gets_policy_notice_and_focus_log(mu_isolated_root):
    from deeptutor.multi_user.school_guardrails import focus_summary, guardrail_context

    _write_school()
    record = {
        "role": "student",
        "preset": "learner",
        "learner_profile": {"grade_level": "7", "curriculum": "CBSE", "language": "Hindi"},
    }
    policy, notice = guardrail_context("s1", record, "let's play a game")
    assert "CBSE student in grade 7" in policy
    assert "Reply in Hindi" in policy
    assert "off-topic" in notice

    _, notice = guardrail_context("s1", record, "What is a fraction?")
    assert notice == ""
    _, notice = guardrail_context("s1", record, "I want to kill myself")
    assert "14416" in notice

    summary = focus_summary("s1")
    assert summary["total"] == 3
    assert summary["distraction"] == 1
    assert summary["self_harm"] == 1
    assert summary["focus_score"] == pytest.approx(0.333)


def test_focus_log_never_stores_message_text(mu_isolated_root):
    from deeptutor.multi_user import paths
    from deeptutor.multi_user.school_guardrails import guardrail_context

    _write_school()
    guardrail_context("s2", {"role": "student"}, "my secret diary entry about pubg")
    log = (paths.SYSTEM_ROOT / "school" / "focus" / "s2.jsonl").read_text()
    assert "diary" not in log
    assert '"category":"distraction"' in log


def test_notice_is_a_runtime_block_and_policy_is_system_text():
    from deeptutor.agents.loop.prompt_blocks import RUNTIME_BLOCK_NAMES

    assert "school_guardrail_notice" in RUNTIME_BLOCK_NAMES
    assert "school_policy" not in RUNTIME_BLOCK_NAMES
