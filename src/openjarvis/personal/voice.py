"""Apply the owner's voice and personality settings to the running server.

The upstream speech routes read their choices from ``config.toml``. This
module lets the settings the owner picks on the Assistant page win over that
file, without changing how the upstream backends work:

* ``tts_preferences`` gives the backend, voice and speed for voice output.
* ``resolve_stt_backend`` picks (and caches) the speech-to-text backend.
* ``forget_voice_backends`` drops cached backends after the settings change,
  so the next request picks up the new choice.
* ``system_prompt`` turns the personality settings into instructions for the
  model.

When the privacy setting is "local only", cloud speech services are never
used, whatever the voice settings say.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import replace
from typing import Any, Optional

from openjarvis.personal.models import AssistantSettings
from openjarvis.personal.store import PersonalStore

logger = logging.getLogger(__name__)

LOCAL_TTS = "kokoro"
LOCAL_STT = "faster-whisper"


def _store(app: Any) -> PersonalStore:
    store = getattr(app.state, "personal_store", None)
    if store is None:
        store = PersonalStore()
        app.state.personal_store = store
    return store


def personal_settings(app: Any) -> AssistantSettings:
    """Return the saved settings, or defaults when they can't be read."""
    try:
        return _store(app).get_settings()
    except Exception:  # pragma: no cover - the store already falls back
        logger.debug("Could not read personal settings", exc_info=True)
        return AssistantSettings()


def _local_only(settings: AssistantSettings) -> bool:
    return settings.privacy.data_retention == "local_only"


_KOKORO_VOICE = re.compile(r"^[a-z][fm]_[a-z]+$")


def tts_preferences(
    app: Any, config_backend: str, config_voice: str, config_speed: float
) -> tuple[str, str, float, bool]:
    """Return ``(backend, voice_id, speed, local_only)`` for voice output.

    config.toml fills in a setting the owner left on "auto" or blank.
    ``local_only`` is true when the privacy setting rules out cloud services,
    so discovery must not fall back to them.
    """
    settings = personal_settings(app)
    voice = settings.voice
    local_only = _local_only(settings)

    backend = voice.tts_backend if voice.tts_backend != "auto" else config_backend
    if local_only:
        backend = LOCAL_TTS
    # A voice ID only means something to the backend it was made for.
    voice_id = voice.voice_id or (config_voice if backend == config_backend else "")
    if backend == LOCAL_TTS and not _KOKORO_VOICE.match(voice_id):
        voice_id = ""
    speed = voice.speed if voice.speed != 1.0 else config_speed
    return backend, voice_id, speed, local_only


def resolve_stt_backend(app: Any) -> Optional[Any]:
    """Return the speech-to-text backend the owner's settings call for.

    The backend found at startup is kept when it matches. Otherwise the
    chosen one is created on first use and cached on ``app.state``.
    """
    settings = personal_settings(app)
    wanted = LOCAL_STT if _local_only(settings) else settings.voice.stt_backend
    current = getattr(app.state, "speech_backend", None)
    if current is not None and (
        wanted == "auto" or getattr(current, "backend_id", "") == wanted
    ):
        return current
    if getattr(app.state, "stt_checked", None) == wanted:
        return current if wanted == "auto" else None

    from openjarvis.speech._discovery import get_speech_backend

    config = getattr(app.state, "config", None)
    if config is None:
        from openjarvis.core.config import load_config

        config = load_config()
    try:
        speech = replace(config.speech, backend=wanted)
        backend = get_speech_backend(replace(config, speech=speech))
    except Exception:
        logger.debug("Speech-to-text backend %s unavailable", wanted, exc_info=True)
        backend = None
    app.state.stt_checked = wanted
    if backend is not None:
        app.state.speech_backend = backend
    return backend


def forget_voice_backends(app: Any) -> None:
    """Drop cached speech backends so new settings apply on the next request."""
    app.state.tts_resolved = False
    app.state.tts_backend = None
    app.state.tts_fallback = None
    app.state.stt_checked = None


ELEVENLABS_KEY = "elevenlabs_api_key"
_ENV_KEY = "ELEVENLABS_API_KEY"


def elevenlabs_key_status(app: Any) -> dict[str, bool]:
    """Say whether an ElevenLabs key is set, and where from. Never the key."""
    from_env = bool(os.environ.get(_ENV_KEY)) and not getattr(
        app.state, "elevenlabs_key_from_store", False
    )
    saved = bool(_store(app).get_secret(ELEVENLABS_KEY))
    return {"configured": from_env or saved, "from_environment": from_env}


def apply_saved_keys(app: Any) -> None:
    """Make a key saved on the Assistant page visible to the speech backends.

    A key already set in the environment wins: whoever started the server
    chose it deliberately.
    """
    key = _store(app).get_secret(ELEVENLABS_KEY)
    owned = getattr(app.state, "elevenlabs_key_from_store", False)
    if os.environ.get(_ENV_KEY) and not owned:
        return
    if key:
        os.environ[_ENV_KEY] = key
        app.state.elevenlabs_key_from_store = True
    elif owned:
        os.environ.pop(_ENV_KEY, None)
        app.state.elevenlabs_key_from_store = False


def set_elevenlabs_key(app: Any, key: str) -> None:
    _store(app).set_secret(ELEVENLABS_KEY, key.strip())
    apply_saved_keys(app)
    forget_voice_backends(app)


_FORMALITY = {
    "formal": "Speak formally and courteously, like a trusted private secretary.",
    "balanced": "Be warm and professional.",
    "casual": "Be relaxed and conversational.",
}
_HUMOR = {
    "none": "Keep humour out of it.",
    "dry": "A little dry, understated wit is welcome when it fits.",
    "playful": "Light, friendly humour is welcome.",
}
_VERBOSITY = {
    "brief": "Keep answers short and to the point.",
    "balanced": "Give enough detail to be useful, and no more.",
    "detailed": "Give thorough, well-organised answers.",
}


def system_prompt(settings: AssistantSettings, *, voice: bool = False) -> str:
    """Build the instructions that give the assistant its personality."""
    p = settings.personality
    lines = [
        f"You are {p.assistant_name}, a private personal assistant. If asked "
        f"your name, you are {p.assistant_name}; this takes priority over any "
        "other name given above."
    ]
    if p.address_user_as.strip():
        lines.append(f'Address the user as "{p.address_user_as.strip()}".')
    lines += [_FORMALITY[p.formality], _HUMOR[p.humor], _VERBOSITY[p.verbosity]]
    if voice:
        lines.append(
            "This is a spoken conversation and your reply will be read aloud. "
            "Answer in plain sentences: no markdown, lists, tables, code "
            "blocks, links or emoji. Keep it to a few sentences unless asked "
            "for more, and spell out symbols and units as words."
        )
    if p.notes.strip():
        lines.append("Notes from the user:\n" + p.notes.strip())
    return "\n".join(lines)


__all__ = [
    "apply_saved_keys",
    "elevenlabs_key_status",
    "set_elevenlabs_key",
    "forget_voice_backends",
    "personal_settings",
    "resolve_stt_backend",
    "system_prompt",
    "tts_preferences",
]
