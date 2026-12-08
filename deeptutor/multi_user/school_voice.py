"""Speak and listen in the student's language.

When school mode is on and a student has a language in their profile, speech
uses an Indian voice for that language (read-aloud, voice chat and video lesson
narration all go through the same speech service), and speech-to-text gets the
matching language hint. A voice chosen explicitly by the caller always wins.

The voice names are Microsoft Edge neural voices, so they apply only when the
active text-to-speech provider is ``edge`` (free, no API key). Other providers
keep their own multilingual voice and only receive the language hint.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

#: Language name (lower case, English or native) -> (BCP-47 code, Edge voice).
LANGUAGES: dict[str, tuple[str, str]] = {
    "english": ("en-IN", "en-IN-NeerjaNeural"),
    # UK English is about spelling and usage; the voice keeps an Indian accent.
    "english (uk)": ("en-IN", "en-IN-NeerjaNeural"),
    "uk english": ("en-IN", "en-IN-NeerjaNeural"),
    "british english": ("en-IN", "en-IN-NeerjaNeural"),
    "hindi": ("hi-IN", "hi-IN-SwaraNeural"),
    "हिन्दी": ("hi-IN", "hi-IN-SwaraNeural"),
    "हिंदी": ("hi-IN", "hi-IN-SwaraNeural"),
    "marathi": ("mr-IN", "mr-IN-AarohiNeural"),
    "मराठी": ("mr-IN", "mr-IN-AarohiNeural"),
    "gujarati": ("gu-IN", "gu-IN-DhwaniNeural"),
    "ગુજરાતી": ("gu-IN", "gu-IN-DhwaniNeural"),
    "tamil": ("ta-IN", "ta-IN-PallaviNeural"),
    "தமிழ்": ("ta-IN", "ta-IN-PallaviNeural"),
    "telugu": ("te-IN", "te-IN-ShrutiNeural"),
    "తెలుగు": ("te-IN", "te-IN-ShrutiNeural"),
    "kannada": ("kn-IN", "kn-IN-SapnaNeural"),
    "ಕನ್ನಡ": ("kn-IN", "kn-IN-SapnaNeural"),
    "malayalam": ("ml-IN", "ml-IN-SobhanaNeural"),
    "മലയാളം": ("ml-IN", "ml-IN-SobhanaNeural"),
    "bengali": ("bn-IN", "bn-IN-TanishaaNeural"),
    "bangla": ("bn-IN", "bn-IN-TanishaaNeural"),
    "বাংলা": ("bn-IN", "bn-IN-TanishaaNeural"),
    "urdu": ("ur-IN", "ur-IN-GulNeural"),
    "اردو": ("ur-IN", "ur-IN-GulNeural"),
}


def edge_voice_for_code(language_code: str) -> str | None:
    """Indian Edge voice for a language code such as ``hi`` or ``ta-IN``."""
    named = language_entry(language_code)
    if named:
        return named[1] if not named[0].startswith("en") else None
    base = (language_code or "").strip().lower().replace("_", "-").split("-", 1)[0]
    if not base or base in {"en", "zh"}:
        return None
    for code, voice in LANGUAGES.values():
        if code.split("-", 1)[0] == base:
            return voice
    return None


def language_entry(language: Any) -> tuple[str, str] | None:
    return LANGUAGES.get(str(language or "").strip().lower())


def _current_student_language() -> str | None:
    """The signed-in student's profile language, or the school default."""
    from .context import get_current_user
    from .identity import get_user_by_id
    from .school_config import load_school_settings
    from .school_guardrails import is_student_account

    settings = load_school_settings()
    if not settings["enabled"]:
        return None
    try:
        user = get_current_user()
    except Exception:
        return None
    if user.is_admin:
        return None
    account = get_user_by_id(user.id)
    if not account or not is_student_account(account[1]):
        return None
    profile = account[1].get("learner_profile") or {}
    return str(profile.get("language") or settings["default_language"])


def preferred_voice(adapter: str) -> tuple[str | None, str | None]:
    """Return ``(voice, language_code)`` for the current student, if any."""
    try:
        entry = language_entry(_current_student_language())
    except Exception:
        logger.exception("Could not pick the student's speech language")
        return None, None
    if entry is None:
        return None, None
    code, voice = entry
    return (voice if adapter == "edge" else None), code


def stt_language_hint() -> str | None:
    """ISO 639-1 code for speech-to-text, e.g. ``hi`` for Hindi."""
    _voice, code = preferred_voice("")
    return code.split("-", 1)[0] if code else None
