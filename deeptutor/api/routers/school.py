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
* ``GET  /me/curriculum``                   published subjects for the student's class
* ``GET  /me/curriculum/lessons/{id}``      one unlocked lesson: notes, objectives, practice
* ``POST /me/curriculum/lessons/{id}/done`` mark a lesson finished
* ``GET  /me/curriculum/tests/{chapter}``   a chapter test, once every lesson is done
* ``POST /me/curriculum/questions/{id}/answer``  answer a practice or test question
* ``GET  /teacher/curriculum``              curricula for the teacher's classes
* ``GET|PUT /teacher/curriculum/{class}/{subject}``  read or save one curriculum
* ``POST /teacher/curriculum/{class}/{subject}/draft``    AI draft (saved unpublished)
* ``POST /teacher/curriculum/{class}/{subject}/publish``  publish or unpublish
* ``GET|POST /me/doubts``                   Ask my teacher: list or raise a doubt
* ``POST /me/doubts/{id}/reply|resolve``    reply to the teacher, or mark resolved
* ``GET  /teacher/doubts``                  doubts from the teacher's classes
* ``POST /teacher/doubts/{id}/reply|resolve``  answer a doubt, or close it
* ``GET  /students/{user_id}/dmit``         stored DMIT profile and guidance (admin, teacher)
* ``PUT  /students/{user_id}/dmit``         upload or replace a DMIT report (admin)
* ``GET  /admin/syllabus``                  board syllabus shipped with the app: grades,
                                             subjects, chapter and lesson counts (staff)
* ``GET  /admin/syllabus/{grade}/{subject}``  one subject's chapters and topics (staff)
* ``POST /admin/schools/{school}/syllabus`` create every class's curricula from the
                                             board syllabus (admin)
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
        school_names,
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
        ],
        "schools": school_names(settings),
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


# ------------------------------------------------------------- curriculum


def _student_class(payload: Any) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
    from deeptutor.multi_user.school_progress import class_key

    _require_enabled()
    user_id, _role = _caller(payload)
    username, record = _student(user_id)
    settings = load_school_settings()
    return user_id, class_key(username, record, settings), record, settings


def _curriculum_http(exc: Exception) -> HTTPException:
    from deeptutor.multi_user.school_curriculum import CurriculumError

    if isinstance(exc, LookupError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, PermissionError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, CurriculumError):
        return HTTPException(status_code=422, detail=str(exc))
    raise exc


@router.get("/me/curriculum")
async def my_curriculum(payload: Any = Depends(require_auth)) -> dict[str, Any]:
    from deeptutor.multi_user.school_curriculum import student_curricula

    user_id, key, _record, settings = _student_class(payload)
    return {"class": key, "subjects": student_curricula(key, user_id, settings)}


@router.get("/me/curriculum/lessons/{lesson_id}")
async def my_lesson(lesson_id: str, payload: Any = Depends(require_auth)) -> dict[str, Any]:
    from deeptutor.multi_user.school_curriculum import student_lesson

    user_id, key, _record, settings = _student_class(payload)
    try:
        return student_lesson(key, user_id, lesson_id, settings)
    except (LookupError, PermissionError) as exc:
        raise _curriculum_http(exc) from exc


@router.post("/me/curriculum/lessons/{lesson_id}/done")
async def finish_lesson(lesson_id: str, payload: Any = Depends(require_auth)) -> dict[str, Any]:
    from deeptutor.multi_user.school_curriculum import mark_lesson_done

    user_id, key, _record, settings = _student_class(payload)
    try:
        mark_lesson_done(key, user_id, lesson_id, settings)
    except (LookupError, PermissionError) as exc:
        raise _curriculum_http(exc) from exc
    return {"lesson": lesson_id, "done": True}


@router.get("/me/curriculum/tests/{chapter_id}")
async def my_test(chapter_id: str, payload: Any = Depends(require_auth)) -> dict[str, Any]:
    from deeptutor.multi_user.school_curriculum import student_test

    user_id, key, _record, _settings = _student_class(payload)
    try:
        return student_test(key, user_id, chapter_id)
    except (LookupError, PermissionError) as exc:
        raise _curriculum_http(exc) from exc


@router.post("/me/curriculum/questions/{question_id}/answer")
async def answer(
    question_id: str, body: dict[str, Any] = Body(...), payload: Any = Depends(require_auth)
) -> dict[str, Any]:
    from deeptutor.multi_user.school_curriculum import CurriculumError, answer_question

    user_id, key, _record, settings = _student_class(payload)
    choice = body.get("choice")
    if not isinstance(choice, int) or isinstance(choice, bool):
        raise HTTPException(status_code=422, detail='Send {"choice": option number}.')
    try:
        return answer_question(key, user_id, question_id, choice, settings)
    except (LookupError, PermissionError, CurriculumError) as exc:
        raise _curriculum_http(exc) from exc


def _staff(payload: Any) -> tuple[str, list[str]]:
    user_id, _role = _caller(payload)
    account = get_user_by_id(user_id)
    return (account[0] if account else user_id), _staff_classes(payload)


@router.get("/teacher/curriculum")
async def list_curriculum(payload: Any = Depends(require_auth)) -> dict[str, Any]:
    from deeptutor.multi_user.school_curriculum import list_curricula
    from deeptutor.multi_user.school_progress import school_names

    _require_enabled()
    _name, classes = _staff(payload)
    return {
        "classes": classes,
        "curricula": [
            {
                "class": c["class"],
                "subject": c["subject"],
                "board": c["board"],
                "status": c["status"],
                "chapters": len(c["chapters"]),
                "lessons": sum(len(ch["lessons"]) for ch in c["chapters"]),
                "updated_at": c.get("updated_at"),
            }
            for c in list_curricula(classes)
        ],
        "schools": school_names(load_school_settings()),
    }


def _own_class(class_id: str, classes: list[str]) -> None:
    if class_id not in classes:
        raise HTTPException(status_code=404, detail="Class not found.")


@router.get("/teacher/curriculum/{class_id}/{subject}")
async def get_curriculum(
    class_id: str, subject: str, payload: Any = Depends(require_auth)
) -> dict[str, Any]:
    from deeptutor.multi_user.school_curriculum import CurriculumError, load_curriculum

    _require_enabled()
    _name, classes = _staff(payload)
    _own_class(class_id, classes)
    try:
        curriculum = load_curriculum(class_id, subject)
    except CurriculumError as exc:
        raise _curriculum_http(exc) from exc
    if curriculum is None:
        raise HTTPException(status_code=404, detail="No curriculum for this class and subject yet.")
    return curriculum


@router.put("/teacher/curriculum/{class_id}/{subject}")
async def put_curriculum(
    class_id: str,
    subject: str,
    body: dict[str, Any] = Body(...),
    payload: Any = Depends(require_auth),
) -> dict[str, Any]:
    from deeptutor.multi_user.school_curriculum import CurriculumError, save_curriculum

    _require_enabled()
    name, classes = _staff(payload)
    _own_class(class_id, classes)
    try:
        return save_curriculum({**body, "class": class_id, "subject": subject}, by=name)
    except CurriculumError as exc:
        raise _curriculum_http(exc) from exc


@router.post("/teacher/curriculum/{class_id}/{subject}/draft")
async def draft(
    class_id: str,
    subject: str,
    body: dict[str, Any] = Body(default={}),
    payload: Any = Depends(require_auth),
) -> dict[str, Any]:
    from deeptutor.multi_user.school_curriculum import CurriculumError, draft_curriculum

    _require_enabled()
    name, classes = _staff(payload)
    _own_class(class_id, classes)

    def number(key: str, default: int) -> int:
        try:
            return int(body.get(key, default))
        except (TypeError, ValueError):
            return default

    try:
        return await draft_curriculum(
            class_key=class_id,
            subject=subject,
            board=str(body.get("board") or "CBSE"),
            grade=str(body.get("grade") or class_id.split("-")[0].split(":")[-1]),
            chapters=number("chapters", 6),
            lessons=number("lessons_per_chapter", 4),
            notes=str(body.get("notes") or "")[:2000],
            start_date=str(body.get("start_date") or ""),
            lessons_per_week=number("lessons_per_week", 3),
            by=name,
        )
    except CurriculumError as exc:
        raise _curriculum_http(exc) from exc


@router.post("/teacher/curriculum/{class_id}/{subject}/publish")
async def publish(
    class_id: str,
    subject: str,
    body: dict[str, Any] = Body(default={}),
    payload: Any = Depends(require_auth),
) -> dict[str, Any]:
    from deeptutor.multi_user.school_curriculum import CurriculumError, set_published

    _require_enabled()
    name, classes = _staff(payload)
    _own_class(class_id, classes)
    try:
        return set_published(class_id, subject, body.get("published", True) is not False, by=name)
    except CurriculumError as exc:
        raise _curriculum_http(exc) from exc


# ---------------------------------------------------------- ask my teacher


def _doubt_http(exc: Exception) -> HTTPException:
    from deeptutor.multi_user.school_doubts import DoubtError

    if isinstance(exc, LookupError):
        return HTTPException(status_code=404, detail="Doubt not found.")
    if isinstance(exc, DoubtError):
        return HTTPException(status_code=422, detail=str(exc))
    raise exc


def _my_doubt(doubt_id: str, user_id: str) -> None:
    from deeptutor.multi_user.school_doubts import load_doubt

    try:
        doubt = load_doubt(doubt_id)
    except LookupError as exc:
        raise _doubt_http(exc) from exc
    if doubt["student_id"] != user_id:
        raise HTTPException(status_code=404, detail="Doubt not found.")


@router.get("/me/doubts")
async def my_doubts(payload: Any = Depends(require_auth)) -> dict[str, Any]:
    from deeptutor.multi_user.school_doubts import for_student

    user_id, _key, _record, _settings = _student_class(payload)
    return {"doubts": for_student(user_id)}


@router.post("/me/doubts")
async def ask_teacher(
    body: dict[str, Any] = Body(...), payload: Any = Depends(require_auth)
) -> dict[str, Any]:
    from deeptutor.multi_user.school_doubts import DoubtError, raise_doubt
    from deeptutor.multi_user.school_progress import first_name

    user_id, key, _record, settings = _student_class(payload)
    username, _r = _student(user_id)
    try:
        return raise_doubt(
            student_id=user_id,
            student_email=username,
            student_name=first_name(username, settings),
            class_key=key,
            subject=body.get("subject"),
            question=body.get("question"),
            tried=body.get("tried") or "",
        )
    except DoubtError as exc:
        raise _doubt_http(exc) from exc


@router.post("/me/doubts/{doubt_id}/reply")
async def reply_to_teacher(
    doubt_id: str, body: dict[str, Any] = Body(...), payload: Any = Depends(require_auth)
) -> dict[str, Any]:
    from deeptutor.multi_user.school_doubts import DoubtError, student_reply
    from deeptutor.multi_user.school_progress import first_name

    user_id, _key, _record, settings = _student_class(payload)
    _my_doubt(doubt_id, user_id)
    username, _r = _student(user_id)
    try:
        return student_reply(
            doubt_id, student_name=first_name(username, settings), text=body.get("text")
        )
    except (LookupError, DoubtError) as exc:
        raise _doubt_http(exc) from exc


@router.post("/me/doubts/{doubt_id}/resolve")
async def resolve_my_doubt(doubt_id: str, payload: Any = Depends(require_auth)) -> dict[str, Any]:
    from deeptutor.multi_user.school_doubts import resolve

    user_id, _key, _record, _settings = _student_class(payload)
    _my_doubt(doubt_id, user_id)
    return resolve(doubt_id)


def _teacher_doubt(doubt_id: str, classes: list[str]) -> None:
    from deeptutor.multi_user.school_doubts import load_doubt

    try:
        doubt = load_doubt(doubt_id)
    except LookupError as exc:
        raise _doubt_http(exc) from exc
    if doubt["class"] not in classes:
        raise HTTPException(status_code=404, detail="Doubt not found.")


@router.get("/teacher/doubts")
async def teacher_doubts(
    status_filter: str = Query(default="", alias="status"), payload: Any = Depends(require_auth)
) -> dict[str, Any]:
    from deeptutor.multi_user.school_doubts import counts, for_classes

    _require_enabled()
    _name, classes = _staff(payload)
    from deeptutor.multi_user.school_progress import school_names

    return {
        "doubts": for_classes(classes, status_filter or None),
        "counts": counts(classes),
        "schools": school_names(load_school_settings()),
    }


@router.post("/teacher/doubts/{doubt_id}/reply")
async def answer_doubt(
    doubt_id: str, body: dict[str, Any] = Body(...), payload: Any = Depends(require_auth)
) -> dict[str, Any]:
    from deeptutor.multi_user.school_doubts import DoubtError, teacher_reply

    _require_enabled()
    name, classes = _staff(payload)
    _teacher_doubt(doubt_id, classes)
    try:
        return teacher_reply(doubt_id, teacher_name=_teacher_name(name), text=body.get("text"))
    except (LookupError, DoubtError) as exc:
        raise _doubt_http(exc) from exc


@router.post("/teacher/doubts/{doubt_id}/resolve")
async def close_doubt(doubt_id: str, payload: Any = Depends(require_auth)) -> dict[str, Any]:
    from deeptutor.multi_user.school_doubts import resolve

    _require_enabled()
    _name, classes = _staff(payload)
    _teacher_doubt(doubt_id, classes)
    return resolve(doubt_id)


def _teacher_name(username: str) -> str:
    """How a teacher's reply is signed: their configured name, else 'Teacher'."""
    staff = load_school_settings().get("staff_names", {})
    return str(staff.get(username.lower()) or "Teacher")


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


# ---------------------------------------------------------- board syllabus


def _require_staff(payload: Any) -> str:
    _user_id, role = _caller(payload)
    if role not in {"admin", "teacher"}:
        raise HTTPException(status_code=403, detail="Only staff can view the syllabus.")
    return role


@router.get("/admin/syllabus")
async def syllabus_summary(
    board: str = Query("CBSE"), payload: Any = Depends(require_auth)
) -> dict[str, Any]:
    from deeptutor.multi_user.school_syllabus import (
        SyllabusError,
        available_boards,
        board_summary,
    )

    _require_staff(payload)
    try:
        grades = board_summary(board)
    except SyllabusError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"boards": available_boards(), "board": board.upper(), "grades": grades}


@router.get("/admin/syllabus/{grade}/{subject}")
async def syllabus_subject(
    grade: str, subject: str, board: str = Query("CBSE"), payload: Any = Depends(require_auth)
) -> dict[str, Any]:
    from deeptutor.multi_user.school_syllabus import find_subject, lesson_titles

    _require_staff(payload)
    found = find_subject(board, grade, subject)
    if found is None:
        raise HTTPException(status_code=404, detail="No syllabus for this grade and subject.")
    return {
        "board": board.upper(),
        "grade": grade,
        "subject": found["subject"],
        "book": found["book"],
        "chapters": [
            {"title": c["title"], "lessons": lesson_titles(found, c, grade)}
            for c in found["chapters"]
        ],
    }


@router.post("/admin/schools/{school_id}/syllabus")
async def apply_school_syllabus(
    school_id: str,
    body: dict[str, Any] = Body(default={}),
    payload: Any = Depends(require_auth),
) -> dict[str, Any]:
    """Body: ``{"grades": ["Nursery", "1"], "sections": ["A", "B"], "board": "CBSE",
    "start_date": "2026-04-01", "publish": true, "replace": false}``; all optional."""
    from datetime import date

    from deeptutor.multi_user.school_pilot import add_classes
    from deeptutor.multi_user.school_syllabus import (
        SyllabusError,
        academic_year_start,
        apply_syllabus,
        class_names,
        load_board,
        normalize_grade,
    )

    _require_enabled()
    user_id, role = _caller(payload)
    if role != "admin":
        raise HTTPException(status_code=403, detail="Only an admin can set up a school's syllabus.")
    settings = load_school_settings()
    if school_id not in settings["schools"]:
        raise HTTPException(status_code=404, detail="School not found.")
    board = str(body.get("board") or settings["schools"][school_id]["board"] or "CBSE")
    sections = [str(s).strip().upper() for s in body.get("sections") or ["A"] if str(s).strip()]
    try:
        grades = [normalize_grade(g) for g in body.get("grades") or []] or list(load_board(board))
        start = (
            date.fromisoformat(str(body["start_date"])[:10])
            if body.get("start_date")
            else academic_year_start(settings)
        )
        add_classes(school_id, class_names(grades, sections))
        account = get_user_by_id(user_id)
        return apply_syllabus(
            school_id=school_id,
            board=board,
            grades=grades,
            sections=sections,
            start=start,
            publish=body.get("publish", True) is not False,
            replace=bool(body.get("replace")),
            by=account[0] if account else "admin",
        )
    except (SyllabusError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
