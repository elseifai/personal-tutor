"""Brainwonders DMIT results as a teaching profile for each student.

A DMIT report arrives once, as JSON, when a student first signs in (see
``fetch_dmit_report``), or an admin uploads it. Only the parts that change how
a tutor should teach are kept: learning-style mix, brain dominance, personality
and character types, the eight multiple-intelligence grades, strengths and
areas to strengthen. Contact details, birthdays and raw fingerprint metrics are
dropped on purpose.

Accepted JSON (keys are case-insensitive; spaces and dashes become ``_``)::

    {
      "assessment_date": "2024-03-21",
      "learning_styles": {"visual": 24.89, "auditory": 15.78, "kinesthetic": 13.84,
                          "conceptual": 24.53, "motive_based": 20.96},
      "primary_learning_style": "conceptual",
      "secondary_learning_style": "visual",
      "brain_dominance": {"left": 47.21, "right": 52.79},
      "personality_types": ["Caring", "Sociable"],
      "primary_character": "Open & Absorb",
      "subconscious_character": "Emotional absorption",
      "multiple_intelligences": {"logical_mathematical": "B", "spatial": "A-", ...},
      "predominant_strengths": ["Creative conception and association"],
      "intelligences_to_strengthen": ["Concentration", "Music appreciation"],
      "recommendations": "Step by step learning, set goals ..."
    }

The profile is stored under ``data/system/school/dmit/<user id>.json`` (outside
every workspace) and turned into plain teaching guidance for the tutor.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import re
import threading
from typing import Any
import unicodedata

from . import paths

logger = logging.getLogger(__name__)

LEARNING_STYLES = ("visual", "auditory", "kinesthetic", "conceptual", "motive_based")
_STYLE_ALIASES = {
    "visual": "visual",
    "auditory": "auditory",
    "audio": "auditory",
    "kinesthetic": "kinesthetic",
    "kinaesthetic": "kinesthetic",
    "conceptual": "conceptual",
    "concept": "conceptual",
    "conception": "conceptual",
    "logical": "conceptual",
    "motive_based": "motive_based",
    "motive": "motive_based",
    "motivational": "motive_based",
}
INTELLIGENCES = (
    "interpersonal",
    "intrapersonal",
    "linguistic",
    "logical_mathematical",
    "spatial",
    "naturalist",
    "musical",
    "bodily_kinesthetic",
)
_INTELLIGENCE_ALIASES = {
    "logical": "logical_mathematical",
    "logical_mathematical": "logical_mathematical",
    "mathematical": "logical_mathematical",
    "bodily": "bodily_kinesthetic",
    "bodily_kinesthetic": "bodily_kinesthetic",
    "kinesthetic": "bodily_kinesthetic",
    "verbal": "linguistic",
    "language": "linguistic",
}
_GRADE_RE = re.compile(r"^[A-E][+-]?$")
_MAX_TEXT = 160
_MAX_LIST = 8
_MAX_RECOMMENDATIONS = 1200

STYLE_GUIDANCE = {
    "visual": "Show, don't just tell: use diagrams, tables, colour-coded notes, mind maps "
    "and pictures; offer to draw or visualise a concept.",
    "auditory": "Explain out loud in a conversational way, use rhymes, mnemonics and "
    "read-aloud; invite the student to explain back in their own words.",
    "kinesthetic": "Make it hands-on: short activities, experiments at home, counting with "
    "objects, role-play, and frequent small tasks instead of long reading.",
    "conceptual": "Start with the 'why' and the big idea, build a clear logical structure, "
    "connect new ideas to ones already learnt, and avoid interrupting their train of thought.",
    "motive_based": "Link every topic to a goal or real-life use the student cares about, "
    "set small targets, and celebrate progress to keep motivation high.",
}

CHARACTER_GUIDANCE = {
    "open & absorb": "Teach step by step with clear plans and worked examples to follow; "
    "set gentle goals and check in regularly, since they learn best by following a "
    "good model and practising consistently.",
    "emotional absorption": "Be warm and encouraging; keep pressure moderate and reassure "
    "after mistakes, as mood strongly affects their learning.",
    "goal-oriented": "Give clear targets, challenges and measurable progress.",
    "self-motivated": "Offer choices and let them lead; give challenges rather than drills.",
    "reflective": "Leave time to think; ask open questions and invite reflection.",
}


class DmitProfileError(ValueError):
    """The submitted DMIT JSON cannot be used."""


def _key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value).strip().lower()).strip("_")


def _clean_text(value: Any, limit: int = _MAX_TEXT) -> str:
    text = " ".join(str(value or "").split())
    text = "".join(ch for ch in text if not unicodedata.category(ch).startswith("C"))
    return text[:limit]


def _percent(value: Any) -> float | None:
    try:
        number = float(str(value).strip().rstrip("%"))
    except (TypeError, ValueError):
        return None
    if not 0 <= number <= 100:
        return None
    return round(number, 2)


def _text_list(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [part for part in re.split(r"[;\n|]", value) if part.strip()]
    if not isinstance(value, list):
        return []
    items = [_clean_text(item) for item in value if _clean_text(item)]
    return items[:_MAX_LIST]


def normalize_dmit(payload: Any) -> dict[str, Any]:
    """Validate and reduce a DMIT JSON report to the teaching-relevant fields."""
    if not isinstance(payload, dict):
        raise DmitProfileError("The DMIT report must be a JSON object.")
    data = {_key(k): v for k, v in payload.items()}
    # Some exports wrap the report, e.g. {"report": {...}} or {"data": {...}}.
    for wrapper in ("report", "data", "dmit", "result"):
        if isinstance(data.get(wrapper), dict) and "learning_styles" not in data:
            data = {_key(k): v for k, v in data[wrapper].items()}

    result: dict[str, Any] = {"schema_version": 1}

    styles: dict[str, float] = {}
    raw_styles = data.get("learning_styles")
    if isinstance(raw_styles, dict):
        for name, value in raw_styles.items():
            style = _STYLE_ALIASES.get(_key(name))
            share = _percent(value)
            if style and share is not None:
                styles[style] = share
    if styles:
        result["learning_styles"] = styles

    ranked = sorted(styles, key=lambda s: styles[s], reverse=True)

    def _style(raw: Any) -> str | None:
        if not raw:
            return None
        style = _STYLE_ALIASES.get(_key(raw))
        # Free text such as "conception (using the brain type)".
        return style or next((v for k, v in _STYLE_ALIASES.items() if k in _key(raw)), None)

    primary = _style(data.get("primary_learning_style")) or (ranked[0] if ranked else None)
    others = [s for s in ranked if s != primary]
    secondary = _style(data.get("secondary_learning_style")) or (others[0] if others else None)
    if primary:
        result["primary_learning_style"] = primary
    if secondary and secondary != primary:
        result["secondary_learning_style"] = secondary

    brain = data.get("brain_dominance")
    if isinstance(brain, dict):
        left = _percent(brain.get("left") or brain.get("Left"))
        right = _percent(brain.get("right") or brain.get("Right"))
        if left is not None and right is not None:
            result["brain_dominance"] = {"left": left, "right": right}

    personality = _text_list(data.get("personality_types") or data.get("personality"))
    if personality:
        result["personality_types"] = personality
    for field in ("primary_character", "subconscious_character"):
        text = _clean_text(data.get(field))
        if text:
            result[field] = text

    intelligences: dict[str, str] = {}
    raw_mi = data.get("multiple_intelligences")
    if isinstance(raw_mi, dict):
        for name, grade in raw_mi.items():
            key = _key(name).removesuffix("_intelligence")
            key = _INTELLIGENCE_ALIASES.get(key, key)
            grade_text = str(grade).strip().upper()
            if key in INTELLIGENCES and _GRADE_RE.match(grade_text):
                intelligences[key] = grade_text
    if intelligences:
        result["multiple_intelligences"] = intelligences

    for field in ("predominant_strengths", "intelligences_to_strengthen"):
        items = _text_list(data.get(field))
        if items:
            result[field] = items

    recommendations = _clean_text(
        data.get("recommendations") or data.get("guidance"), _MAX_RECOMMENDATIONS
    )
    if recommendations:
        result["recommendations"] = recommendations

    date = _clean_text(data.get("assessment_date"), 32)
    if date:
        result["assessment_date"] = date

    if len(result) == 1 or not (styles or intelligences or result.get("primary_character")):
        raise DmitProfileError(
            "The DMIT report has no learning styles, intelligences or character type."
        )
    return result


def _grade_rank(grade: str) -> float:
    base = {"A": 4.0, "B": 3.0, "C": 2.0, "D": 1.0, "E": 0.0}[grade[0]]
    return base + (0.3 if grade.endswith("+") else -0.3 if grade.endswith("-") else 0)


def _label(key: str) -> str:
    return key.replace("_", "-")


def teaching_guidance(profile: dict[str, Any] | None) -> list[str]:
    """Turn a stored DMIT profile into short, concrete instructions for the tutor."""
    if not profile:
        return []
    lines: list[str] = []
    primary = profile.get("primary_learning_style")
    secondary = profile.get("secondary_learning_style")
    if primary in STYLE_GUIDANCE:
        lines.append(
            f"Main learning style is {primary.replace('_', '-')}: {STYLE_GUIDANCE[primary]}"
        )
    if secondary in STYLE_GUIDANCE and secondary != primary:
        lines.append(
            f"Support with their secondary style, {secondary.replace('_', '-')}: "
            f"{STYLE_GUIDANCE[secondary]}"
        )

    brain = profile.get("brain_dominance") or {}
    if brain:
        if brain["right"] - brain["left"] >= 3:
            lines.append(
                "Leans right-brain: give the big picture, stories and visuals before details."
            )
        elif brain["left"] - brain["right"] >= 3:
            lines.append(
                "Leans left-brain: give clear sequence, rules and logic before the big picture."
            )
        else:
            lines.append("Balanced brain dominance: mix the big picture with clear steps.")

    for field in ("primary_character", "subconscious_character"):
        character = str(profile.get(field) or "")
        advice = CHARACTER_GUIDANCE.get(character.lower())
        if advice:
            lines.append(f"{character} character: {advice}")
        elif character:
            lines.append(f"Character type: {character}. Adapt pace and encouragement to it.")

    personality = profile.get("personality_types") or []
    if personality:
        lines.append(
            "Personality: "
            + ", ".join(personality)
            + ". Keep the tone friendly and matched to this personality."
        )

    grades = profile.get("multiple_intelligences") or {}
    if grades:
        ordered = sorted(grades, key=lambda k: _grade_rank(grades[k]), reverse=True)
        strong = [k for k in ordered if _grade_rank(grades[k]) >= 3.7][:3]
        weak = [k for k in reversed(ordered) if _grade_rank(grades[k]) <= 3.0][:2]
        if strong:
            lines.append(
                "Strongest intelligences: "
                + ", ".join(_label(k) for k in strong)
                + ". Use them as hooks for examples and activities."
            )
        if weak:
            lines.append(
                "Needs more support in: "
                + ", ".join(_label(k) for k in weak)
                + ". Scaffold these with smaller steps and extra practice."
            )

    strengths = profile.get("predominant_strengths") or []
    if strengths:
        lines.append("Predominant strengths: " + "; ".join(strengths) + ".")
    to_strengthen = profile.get("intelligences_to_strengthen") or []
    if to_strengthen:
        lines.append("Areas to strengthen gently: " + "; ".join(to_strengthen) + ".")
    return lines


def prompt_block(profile: dict[str, Any] | None) -> str:
    lines = teaching_guidance(profile)
    if not lines:
        return ""
    body = "\n".join(f"- {line}" for line in lines)
    return (
        "How this student learns best, from their DMIT assessment (use it to choose how "
        "to explain, never mention the assessment or label the student):\n" + body
    )


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

_LOCK = threading.Lock()


def _profile_file(user_id: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_\-]", "_", user_id)
    return paths.SYSTEM_ROOT / "school" / "dmit" / f"{safe}.json"


def save_dmit_profile(user_id: str, payload: Any, *, source: str) -> dict[str, Any]:
    profile = normalize_dmit(payload)
    profile["source"] = source
    profile["saved_at"] = datetime.now(timezone.utc).isoformat()
    target = _profile_file(user_id)
    with _LOCK:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(target)
    return profile


def load_dmit_profile(user_id: str) -> dict[str, Any] | None:
    try:
        data = json.loads(_profile_file(user_id).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError):
        logger.warning("A stored DMIT profile could not be read")
        return None
    return data if isinstance(data, dict) else None


def has_dmit_profile(user_id: str) -> bool:
    return _profile_file(user_id).exists()


async def fetch_dmit_report(email: str, settings: dict[str, Any]) -> dict[str, Any] | None:
    """One-time fetch of a student's DMIT JSON from the configured endpoint.

    The endpoint receives ``POST {"email": "<student email>"}`` with the
    configured API key as a Bearer token and returns the report JSON.
    """
    import httpx

    dmit = settings.get("dmit") or {}
    endpoint = str(dmit.get("endpoint") or "").strip()
    if not endpoint:
        return None
    headers = {"Accept": "application/json"}
    if dmit.get("api_key"):
        headers["Authorization"] = f"Bearer {dmit['api_key']}"
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(endpoint, json={"email": email}, headers=headers)
    if response.status_code == 404:
        return None
    response.raise_for_status()
    payload = response.json()
    return payload if isinstance(payload, dict) else None
