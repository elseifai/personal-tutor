"""Demo data for trying school mode: two CBSE and two IB schools.

``python scripts/seed_school_demo.py`` adds four schools to
``data/system/school.json``, creates teacher, student and parent accounts with
one generated password, and gives the students a week of activity, a published
curriculum per school and a few "Ask my teacher" doubts. It never removes or
changes the school's own settings (Google keys, existing profiles) and can be
run again safely: existing demo accounts are kept, activity is added once.

Every demo email ends in ``.example`` (a reserved domain), so no real person
can be reached or impersonated by these accounts.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import json
import random
import secrets
import time
from typing import Any

from . import paths

DEMO_DOMAIN_SUFFIX = ".example"

#: id -> (name, board, grades taught in the demo)
SCHOOLS: dict[str, dict[str, Any]] = {
    "greenfield": {"name": "Greenfield Public School", "board": "CBSE", "grades": ["4", "7", "10"]},
    "sunrise": {"name": "Sunrise Vidyalaya", "board": "CBSE", "grades": ["4", "7", "10"]},
    "lakeside": {
        "name": "Lakeside International School",
        "board": "IB",
        "grades": ["5", "8", "11"],
    },
    "horizon": {"name": "Horizon World School", "board": "IB", "grades": ["5", "8", "11"]},
}
SECTIONS = ("A", "B")
STUDENTS_PER_CLASS = 2

FIRST_NAMES = [
    "Aarav", "Diya", "Vihaan", "Ananya", "Arjun", "Ishita", "Kabir", "Meera",
    "Reyansh", "Saanvi", "Aditya", "Kavya", "Rohan", "Nisha", "Dev", "Tara",
    "Vivaan", "Riya", "Krish", "Aisha", "Yash", "Pooja", "Neel", "Sara",
]  # fmt: skip
LAST_NAMES = ["Sharma", "Iyer", "Reddy", "Patel", "Nair", "Gupta", "Das", "Khan", "Joshi", "Rao"]
TEACHERS = [("Mrs", "Kulkarni"), ("Mr", "Menon"), ("Ms", "Fernandes")]

CHAT_TOPICS = [
    "Can you explain photosynthesis simply?",
    "How do I find the area of a triangle?",
    "What is the difference between speed and velocity?",
    "Help me write a paragraph about my school trip.",
    "Why does the moon change shape?",
    "Give me a hint for this fractions question.",
]


DOUBTS = [
    "Why are most leaves green and not another colour?",
    "Is a mushroom a plant? My book has it in the plants chapter.",
]


def _email(local: str, school_id: str) -> str:
    return f"{local}@{school_id}{DEMO_DOMAIN_SUFFIX}"


def plan() -> dict[str, Any]:
    """Every demo account and school setting, without touching any files."""
    rng = random.Random(7)  # the same names on every run
    schools: dict[str, dict[str, str]] = {}
    profiles: dict[str, dict[str, str]] = {}
    staff_schools: dict[str, str] = {}
    staff_names: dict[str, str] = {}
    teacher_classes: dict[str, list[str]] = {}
    role_overrides: dict[str, str] = {}
    parent_links: dict[str, list[str]] = {}
    students: list[str] = []
    for school_id, info in SCHOOLS.items():
        schools[school_id] = {"name": info["name"], "board": info["board"]}
        grades: list[str] = info["grades"]
        # Teacher 1 takes the youngest grade, teacher 2 the other two, and the
        # coordinator (no class list) sees the whole school.
        assignments = [
            [f"{grades[0]}-{s}" for s in SECTIONS],
            [f"{g}-{s}" for g in grades[1:] for s in SECTIONS],
            [],
        ]
        for (title, surname), classes in zip(TEACHERS, assignments, strict=True):
            email = _email(f"{surname.lower()}", school_id)
            role_overrides[email] = "teacher"
            staff_schools[email] = school_id
            staff_names[email] = f"{title} {surname}"
            if classes:
                teacher_classes[email] = classes
        for grade in grades:
            for section in SECTIONS:
                for _ in range(STUDENTS_PER_CLASS):
                    first = rng.choice(FIRST_NAMES)
                    last = rng.choice(LAST_NAMES)
                    local = f"{first}.{last}{grade}{section}".lower()
                    email = _email(local, school_id)
                    while email in profiles:
                        local += "x"
                        email = _email(local, school_id)
                    role_overrides[email] = "student"
                    profiles[email] = {
                        "name": f"{first} {last}",
                        "school": school_id,
                        "grade_level": grade,
                        "section": section,
                        "curriculum": info["board"],
                        "language": "English (UK)",
                    }
                    students.append(email)
        first_student = next(e for e in students if profiles[e]["school"] == school_id)
        parent = _email("parent", school_id)
        role_overrides[parent] = "parent"
        parent_links[parent] = [first_student]
    return {
        "schools": schools,
        "student_profiles": profiles,
        "staff_schools": staff_schools,
        "staff_names": staff_names,
        "teacher_classes": teacher_classes,
        "role_overrides": role_overrides,
        "parent_links": parent_links,
        "students": students,
    }


def merge_settings(raw: dict[str, Any], demo: dict[str, Any]) -> dict[str, Any]:
    """Add the demo schools to raw school.json content, keeping everything else."""
    merged = json.loads(json.dumps(raw))
    merged["enabled"] = True
    for key in ("schools", "student_profiles", "staff_schools", "staff_names", "teacher_classes"):
        section = merged.get(key) if isinstance(merged.get(key), dict) else {}
        merged[key] = {**section, **demo[key]}
    google = merged.get("google") if isinstance(merged.get("google"), dict) else {}
    for key in ("role_overrides", "parent_links"):
        section = google.get(key) if isinstance(google.get(key), dict) else {}
        google[key] = {**section, **demo[key]}
    merged["google"] = google
    return merged


def _write_settings(demo: dict[str, Any]) -> None:
    from .school_config import settings_path

    target = settings_path()
    raw: dict[str, Any] = {}
    if target.exists():
        raw = json.loads(target.read_text(encoding="utf-8"))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(merge_settings(raw, demo), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _create_accounts(demo: dict[str, Any], password: str) -> list[tuple[str, str]]:
    from deeptutor.services.auth import hash_password

    from .google_identity import provision_account
    from .identity import set_must_change_password, set_password
    from .school_config import load_school_settings

    settings = load_school_settings()
    hashed = hash_password(password)
    created: list[tuple[str, str]] = []
    overrides: dict[str, str] = demo["role_overrides"]
    # Students first, so parents are linked as they are created.
    order = sorted(overrides, key=lambda e: {"student": 0, "teacher": 1, "parent": 2}[overrides[e]])
    for email in order:
        provision_account(email, settings)
        set_password(email, hashed)
        set_must_change_password(email, False)
        created.append((email, overrides[email]))
    return created


def _seed_chats(user_id: str, rng: random.Random, now: float) -> None:
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    from .school_progress import _student_paths

    store = SQLiteSessionStore(_student_paths(user_id).get_chat_history_db())
    session = store._create_session_sync(title="Revision")
    times: list[float] = []
    for day in rng.sample(range(7), k=rng.randint(2, 6)):
        start = now - day * 86400 - rng.randint(1, 6) * 3600
        times += [start + n * 150 for n in range(rng.randint(2, 7))]
    stamps: list[tuple[int, float]] = []
    for at in sorted(times):
        question = store._add_message_sync(session["id"], "user", rng.choice(CHAT_TOPICS))
        answer = store._add_message_sync(
            session["id"], "assistant", "Let's work through it together, step by step."
        )
        stamps += [(question, at), (answer, at + 20)]
    # Back-date the messages so the week's activity shows on the dashboards.
    with store._connect() as conn:
        conn.executemany(
            "UPDATE messages SET created_at = ? WHERE id = ?", [(at, mid) for mid, at in stamps]
        )
        conn.execute(
            "UPDATE sessions SET created_at = ?, updated_at = ? WHERE id = ?",
            (min(times), max(times), session["id"]),
        )


def _question(text: str, options: list[str], answer: int, why: str, level: str) -> dict[str, Any]:
    return {
        "question": text,
        "options": options,
        "answer_index": answer,
        "explanation": why,
        "level": level,
    }


def sample_curriculum(class_key: str, board: str, grade: str, today: date) -> dict[str, Any]:
    """A short science chapter: two lessons already open, one coming up."""
    lessons = [
        {
            "title": "How plants make food",
            "objectives": ["Explain photosynthesis", "Name what a leaf needs to make food"],
            "notes": "Leaves use sunlight, water and carbon dioxide to make glucose and oxygen.",
            "practice": [
                _question(
                    "Which gas do leaves take in to make food?",
                    ["Oxygen", "Carbon dioxide", "Nitrogen"],
                    1,
                    "Leaves take in carbon dioxide and give out oxygen.",
                    "easy",
                ),
                _question(
                    "Where in the leaf does photosynthesis mostly happen?",
                    ["Chloroplasts", "Roots", "Stem"],
                    0,
                    "Chloroplasts hold the green pigment chlorophyll.",
                    "medium",
                ),
            ],
        },
        {
            "title": "Other ways living things get food",
            "objectives": ["Tell autotrophs from heterotrophs", "Give examples of saprotrophs"],
            "notes": "Mushrooms feed on dead matter (saprotrophs); some plants trap insects.",
            "practice": [
                _question(
                    "A mushroom gets its food from…",
                    ["sunlight", "dead and decaying matter", "the air"],
                    1,
                    "Fungi are saprotrophs: they break down dead matter.",
                    "easy",
                ),
                _question(
                    "Which plant traps insects for extra nutrients?",
                    ["Pitcher plant", "Mango tree", "Rose"],
                    0,
                    "The pitcher plant gets nitrogen from the insects it traps.",
                    "hard",
                ),
            ],
        },
        {
            "title": "Living together: symbiosis",
            "objectives": ["Explain how lichens are a partnership"],
            "notes": "In a lichen, an alga makes food and a fungus gives shelter and water.",
            "practice": [
                _question(
                    "A lichen is a partnership between…",
                    ["an alga and a fungus", "two trees", "a bird and a plant"],
                    0,
                    "The alga makes food; the fungus gives shelter and water.",
                    "medium",
                ),
            ],
        },
    ]
    dates = [today - timedelta(days=3), today - timedelta(days=1), today + timedelta(days=2)]
    for lesson, day in zip(lessons, dates, strict=True):
        lesson["date"] = day.isoformat()
    return {
        "class": class_key,
        "subject": "Science",
        "board": board,
        "grade": grade,
        "status": "published",
        "chapters": [
            {
                "title": "Nutrition in living things",
                "summary": "How plants, fungi and animals get the food they need.",
                "lessons": lessons,
                "test": [
                    _question(
                        "What does a plant give out during photosynthesis?",
                        ["Oxygen", "Carbon dioxide", "Smoke"],
                        0,
                        "Oxygen is released as glucose is made.",
                        "medium",
                    )
                ],
            }
        ],
    }


def _seed_learning(demo: dict[str, Any], rng: random.Random) -> None:
    from .identity import get_user
    from .school_config import load_school_settings, school_timezone
    from .school_curriculum import answer_question, mark_lesson_done, save_curriculum
    from .school_doubts import raise_doubt, teacher_reply
    from .school_progress import class_key, first_name

    settings = load_school_settings()
    today = datetime.now(school_timezone(settings)).date()
    now = time.time()
    by_class: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for email in demo["students"]:
        record = get_user(email)
        if not record:
            continue
        by_class.setdefault(class_key(email, record, settings), []).append((email, record))
        _seed_chats(str(record["id"]), rng, now)

    for school_id, info in SCHOOLS.items():
        grade = info["grades"][1]
        key = f"{school_id}:{grade}-A"
        curriculum = save_curriculum(
            sample_curriculum(key, info["board"], grade, today), by=f"{school_id} demo"
        )
        chapter = curriculum["chapters"][0]
        for index, (email, record) in enumerate(by_class.get(key, [])):
            user_id = str(record["id"])
            for lesson in chapter["lessons"][: 2 - index % 2]:
                mark_lesson_done(key, user_id, lesson["id"], settings)
                for question in lesson["practice"]:
                    choice = question["answer_index"]
                    if rng.random() > 0.75:  # about a quarter wrong
                        choice = (choice + 1) % len(question["options"])
                    answer_question(key, user_id, question["id"], choice, settings)
        # Two doubts per school: one answered, one waiting.
        pupils = by_class.get(key, [])
        teacher = next(
            email
            for email, classes in demo["teacher_classes"].items()
            if demo["staff_schools"][email] == school_id and f"{grade}-A" in classes
        )
        for n, (email, record) in enumerate(pupils[:2]):
            doubt = raise_doubt(
                student_id=str(record["id"]),
                student_email=email,
                student_name=first_name(email, settings),
                class_key=key,
                subject="Science",
                question=DOUBTS[n],
                tried=["I read the notes on chlorophyll.", ""][n],
            )
            if n == 0:
                teacher_reply(
                    doubt["id"],
                    teacher_name=demo["staff_names"][teacher],
                    text=(
                        "Chlorophyll absorbs red and blue light and reflects green, "
                        "so we see green. Good question!"
                    ),
                )


def _marker():
    return paths.SYSTEM_ROOT / "school" / "demo_seeded.json"


def accounts_file():
    return paths.SYSTEM_ROOT / "school" / "demo_accounts.txt"


def seed(*, password: str | None = None) -> dict[str, Any]:
    """Add the demo schools, accounts and (once) their sample activity."""
    from .identity import load_users

    if not load_users():
        raise RuntimeError("Register the admin account first, then run the demo seed.")
    demo = plan()
    _write_settings(demo)
    password = password or secrets.token_urlsafe(9)
    created = _create_accounts(demo, password)
    marker = _marker()
    seeded_activity = False
    if not marker.exists():
        _seed_learning(demo, random.Random(11))
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(json.dumps({"seeded_at": time.time()}), encoding="utf-8")
        seeded_activity = True

    lines = [
        "School mode demo accounts. Sign in with the email and this password.",
        f"Password for every demo account: {password}",
        "",
    ]
    for school_id, info in SCHOOLS.items():
        lines.append(f"{info['name']} ({info['board']})")
        for email, role in created:
            if email.split("@", 1)[1] == f"{school_id}{DEMO_DOMAIN_SUFFIX}":
                profile = demo["student_profiles"].get(email)
                where = f" class {profile['grade_level']}-{profile['section']}" if profile else ""
                note = demo["staff_names"].get(email, "")
                classes = demo["teacher_classes"].get(email)
                if role == "teacher":
                    where = f" classes {', '.join(classes)}" if classes else " whole school"
                lines.append(f"  {role:8} {email}{where}{'  ' + note if note else ''}")
        lines.append("")
    target = accounts_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines), encoding="utf-8")
    target.chmod(0o600)
    return {
        "accounts": len(created),
        "schools": len(SCHOOLS),
        "activity_added": seeded_activity,
        "accounts_file": str(target),
    }
