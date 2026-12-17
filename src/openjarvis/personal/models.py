"""Profile and assistant settings for a private, single-owner install."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Profile(_Strict):
    """Who owns this install. Stays on this computer."""

    display_name: str = Field(min_length=1, max_length=60)
    created_at: float = 0.0


# Voice, personality and AI-provider choices are configurable now and applied
# by the runtime in later phases. Empty strings mean "use the system default".


class PersonalitySettings(_Strict):
    assistant_name: str = Field(default="Alfred", min_length=1, max_length=40)
    address_user_as: str = Field(default="", max_length=60)
    formality: Literal["formal", "balanced", "casual"] = "balanced"
    humor: Literal["none", "dry", "playful"] = "none"
    verbosity: Literal["brief", "balanced", "detailed"] = "balanced"
    notes: str = Field(default="", max_length=4000)


# The "Butler" voice: an original older-British-gentleman voice designed on
# ElevenLabs for this project. It needs an ElevenLabs API key; without one, or
# if ElevenLabs fails, speech falls back to the free local British voice.
BUTLER_VOICE_ID = "PX2XsmX6lYdad797Q88G"


class VoiceSettings(_Strict):
    enabled: bool = True
    stt_backend: Literal["auto", "faster-whisper", "openai", "deepgram"] = "auto"
    tts_backend: Literal["auto", "kokoro", "openai_tts", "cartesia", "elevenlabs"] = (
        "elevenlabs"
    )
    voice_id: str = Field(default=BUTLER_VOICE_ID, max_length=120)
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    # Say "Hey Alfred" to open the assistant (needs the wake listener).
    wake_word: bool = True
    wake_sensitivity: float = Field(default=0.5, ge=0.0, le=1.0)
    # Said when the assistant wakes up; blank picks one for the time of day.
    greeting: str = Field(default="", max_length=200)


class AISettings(_Strict):
    provider: Literal[
        "auto", "local", "anthropic", "openai", "google", "openrouter"
    ] = "auto"
    default_model: str = Field(default="", max_length=200)
    allow_cloud: bool = True
    monthly_budget_usd: Optional[float] = Field(default=None, ge=0)


class PrivacySettings(_Strict):
    data_retention: Literal["standard", "zero_retention_providers", "local_only"] = (
        "standard"
    )


class AssistantSettings(_Strict):
    personality: PersonalitySettings = Field(default_factory=PersonalitySettings)
    voice: VoiceSettings = Field(default_factory=VoiceSettings)
    ai: AISettings = Field(default_factory=AISettings)
    privacy: PrivacySettings = Field(default_factory=PrivacySettings)
