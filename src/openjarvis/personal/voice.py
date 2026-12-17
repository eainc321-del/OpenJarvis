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
from dataclasses import replace
from typing import Any, Optional

from openjarvis.personal.models import AssistantSettings
from openjarvis.personal.store import PersonalStore

logger = logging.getLogger(__name__)

LOCAL_TTS = "kokoro"
LOCAL_STT = "faster-whisper"


def personal_settings(app: Any) -> AssistantSettings:
    """Return the saved settings, or defaults when they can't be read."""
    store = getattr(app.state, "personal_store", None)
    if store is None:
        store = PersonalStore()
        app.state.personal_store = store
    try:
        return store.get_settings()
    except Exception:  # pragma: no cover - the store already falls back
        logger.debug("Could not read personal settings", exc_info=True)
        return AssistantSettings()


def _local_only(settings: AssistantSettings) -> bool:
    return settings.privacy.data_retention == "local_only"


def tts_preferences(
    app: Any, config_backend: str, config_voice: str, config_speed: float
) -> tuple[str, str, float, bool]:
    """Return ``(backend, voice_id, speed, only_this_backend)`` for voice output.

    Values from config.toml are used where the owner left a setting on
    "auto" or blank. ``only_this_backend`` is true when cloud services are
    ruled out, so discovery must not fall back to them.
    """
    voice = personal_settings(app).voice
    if _local_only(personal_settings(app)):
        backend = LOCAL_TTS
        same = (voice.tts_backend in ("auto", LOCAL_TTS)) and (
            config_backend == LOCAL_TTS or voice.tts_backend == LOCAL_TTS
        )
        voice_id = (voice.voice_id or config_voice) if same else ""
        return backend, voice_id, voice.speed, True

    if voice.tts_backend != "auto":
        backend = voice.tts_backend
        # A voice from config.toml belongs to the config's backend only.
        voice_id = voice.voice_id or (
            config_voice if backend == config_backend else ""
        )
    else:
        backend = config_backend
        voice_id = voice.voice_id or config_voice
    speed = voice.speed if voice.speed != 1.0 else config_speed
    return backend, voice_id, speed, False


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
    app.state.stt_checked = None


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
    lines = [f"You are {p.assistant_name}, a private personal assistant."]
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
    "forget_voice_backends",
    "personal_settings",
    "resolve_stt_backend",
    "system_prompt",
    "tts_preferences",
]
