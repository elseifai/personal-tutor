"""School mode endpoints (mounted at /api/school, any signed-in account).

* ``GET  /dashboard``                       the caller's view: a parent sees each linked
                                             child, a student sees themself
* ``GET  /dashboard/students/{user_id}``    one student (admin, teacher, or linked parent)
* ``GET  /me/school-day``                   a student's timetable, homework and tests
* ``GET  /me/settings``                     the school's defaults for this student and
                                             what is left of today's limits
* ``GET  /me/home``                         the student's Today page: classes, homework, next
                                             test, limits, streak, coins, badges, leaderboard
* ``GET  /me/leaderboard``                  this week's class leaderboard (first names only)
* ``GET  /teacher/classes``                 classes this teacher or admin can see
* ``GET  /teacher/classes/{class}``         each student's week and who needs attention
* ``PUT  /teacher/classes/{class}/leaderboard``  switch the class leaderboard on or off
* ``GET  /students/{user_id}/dmit``         stored DMIT profile and guidance (admin, teacher)
* ``PUT  /students/{user_id}/dmit``         upload or replace a DMIT report (admin)
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status

from deeptutor.api.routers.auth import require_auth
from deeptutor.multi_user.guardians import guardian_can_access, list_relationships
from deeptutor.multi_user.identity import get_user_by_id
from deeptutor.multi_user.school_config import load_school_settings
from deeptutor.multi_user.school_guardrails import is_student_account

router = APIRouter()


def _caller(payload: Any) -> tuple[str, str]:
    if payload is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in first.")
    return str(getattr(payload, "user_id", "") or ""), str(getattr(payload, "role", "") or "")


def _student(user_id: str) -> tuple[str, dict[str, Any]]:
    account = get_user_by_id(user_id)
    if account is None or not is_student_account(account[1]):
        raise HTTPException(status_code=404, detail="Student not found.")
    return account


def _require_enabled() -> None:
    if not load_school_settings()["enabled"]:
        raise HTTPException(status_code=404, detail="School mode is not enabled.")


def _days(value: int) -> int:
    if value not in {7, 30}:
        raise HTTPException(status_code=422, detail="Choose 7 or 30 days.")
    return value


@router.get("/dashboard")
async def my_dashboard(
    days: int = Query(default=7), payload: Any = Depends(require_auth)
) -> dict[str, Any]:
    from deeptutor.multi_user.school_dashboard import student_kpis

    _require_enabled()
    user_id, role = _caller(payload)
    days = _days(days)
    account = get_user_by_id(user_id)
    if account and is_student_account(account[1]):
        return {"view": "student", "students": [await student_kpis(user_id, account[0], days=days)]}
    children = []
    for relationship in list_relationships(guardian_user_id=user_id):
        if relationship["revoked_at"] or "view_reports" not in relationship["permissions"]:
            continue
        child = get_user_by_id(relationship["learner_user_id"])
        if child and is_student_account(child[1]):
            children.append(await student_kpis(child[1]["id"], child[0], days=days))
    return {"view": "parent" if role == "parent" or children else role, "students": children}


@router.get("/dashboard/students/{student_id}")
async def student_dashboard(
    student_id: str, days: int = Query(default=7), payload: Any = Depends(require_auth)
) -> dict[str, Any]:
    from deeptutor.multi_user.school_dashboard import student_kpis

    _require_enabled()
    user_id, role = _caller(payload)
    username, _record = _student(student_id)
    if not (
        role in {"admin", "teacher"}
        or user_id == student_id
        or guardian_can_access(user_id, student_id, "view_reports")
    ):
        raise HTTPException(status_code=403, detail="You cannot view this student.")
    return await student_kpis(student_id, username, days=_days(days))


@router.get("/me/school-day")
async def my_school_day(payload: Any = Depends(require_auth)) -> dict[str, Any]:
    from deeptutor.multi_user.school_day import get_school_day

    _require_enabled()
    user_id, _role = _caller(payload)
    username, _record = _student(user_id)
    return await get_school_day(user_id, username)


@router.get("/me/settings")
async def my_school_settings(payload: Any = Depends(require_auth)) -> dict[str, Any]:
    import asyncio

    from deeptutor.multi_user.school_limits import usage_for
    from deeptutor.multi_user.school_student import student_settings_view

    _require_enabled()
    user_id, _role = _caller(payload)
    _username, record = _student(user_id)
    settings = load_school_settings()
    return {
        "defaults": student_settings_view(settings, record),
        "usage_today": await asyncio.to_thread(usage_for, user_id, settings),
    }


@router.get("/me/home")
async def my_home(payload: Any = Depends(require_auth)) -> dict[str, Any]:
    from deeptutor.multi_user.school_progress import student_home

    _require_enabled()
    user_id, _role = _caller(payload)
    username, record = _student(user_id)
    return await student_home(user_id, username, record, load_school_settings())


@router.get("/me/leaderboard")
async def my_leaderboard(payload: Any = Depends(require_auth)) -> dict[str, Any]:
    import asyncio

    from deeptutor.multi_user.school_progress import leaderboard

    _require_enabled()
    user_id, _role = _caller(payload)
    username, record = _student(user_id)
    return await asyncio.to_thread(leaderboard, user_id, username, record, load_school_settings())


def _staff_classes(payload: Any) -> list[str]:
    from deeptutor.multi_user.school_progress import teacher_classes

    user_id, role = _caller(payload)
    if role not in {"admin", "teacher"}:
        raise HTTPException(status_code=403, detail="Only teachers can view classes.")
    account = get_user_by_id(user_id)
    username = account[0] if account else ""
    return teacher_classes(username, role, load_school_settings())


@router.get("/teacher/classes")
async def list_classes(payload: Any = Depends(require_auth)) -> dict[str, Any]:
    from deeptutor.multi_user.school_progress import (
        class_key,
        leaderboard_enabled,
        school_students,
    )

    _require_enabled()
    classes = _staff_classes(payload)
    settings = load_school_settings()
    sizes: dict[str, int] = {}
    for email, record in school_students(settings):
        key = class_key(email, record, settings)
        sizes[key] = sizes.get(key, 0) + 1
    return {
        "classes": [
            {
                "class": key,
                "students": sizes.get(key, 0),
                "leaderboard_enabled": leaderboard_enabled(key, settings),
            }
            for key in classes
        ]
    }


@router.get("/teacher/classes/{class_id}")
async def get_class(
    class_id: str, days: int = Query(default=7), payload: Any = Depends(require_auth)
) -> dict[str, Any]:
    from deeptutor.multi_user.school_progress import class_view

    _require_enabled()
    if class_id not in _staff_classes(payload):
        raise HTTPException(status_code=404, detail="Class not found.")
    return await class_view(class_id, load_school_settings(), days=_days(days))


@router.put("/teacher/classes/{class_id}/leaderboard")
async def put_class_leaderboard(
    class_id: str,
    body: dict[str, Any] = Body(...),
    payload: Any = Depends(require_auth),
) -> dict[str, Any]:
    from deeptutor.multi_user.school_progress import set_leaderboard_enabled

    _require_enabled()
    if class_id not in _staff_classes(payload):
        raise HTTPException(status_code=404, detail="Class not found.")
    enabled = body.get("enabled")
    if not isinstance(enabled, bool):
        raise HTTPException(status_code=422, detail='Send {"enabled": true or false}.')
    set_leaderboard_enabled(class_id, enabled)
    return {"class": class_id, "leaderboard_enabled": enabled}


@router.get("/students/{student_id}/dmit")
async def get_dmit(student_id: str, payload: Any = Depends(require_auth)) -> dict[str, Any]:
    from deeptutor.multi_user.dmit_profile import load_dmit_profile, teaching_guidance

    _user_id, role = _caller(payload)
    if role not in {"admin", "teacher"}:
        raise HTTPException(status_code=403, detail="Only staff can view DMIT profiles.")
    _student(student_id)
    profile = load_dmit_profile(student_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="No DMIT profile for this student yet.")
    return {"profile": profile, "guidance": teaching_guidance(profile)}


@router.put("/students/{student_id}/dmit")
async def put_dmit(
    student_id: str,
    report: dict[str, Any] = Body(...),
    payload: Any = Depends(require_auth),
) -> dict[str, Any]:
    from deeptutor.multi_user.dmit_profile import (
        DmitProfileError,
        save_dmit_profile,
        teaching_guidance,
    )

    _user_id, role = _caller(payload)
    if role != "admin":
        raise HTTPException(status_code=403, detail="Only an admin can upload DMIT reports.")
    _student(student_id)
    try:
        profile = save_dmit_profile(student_id, report, source="admin_upload")
    except DmitProfileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"profile": profile, "guidance": teaching_guidance(profile)}
