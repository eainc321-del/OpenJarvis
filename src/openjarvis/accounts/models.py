"""Data model for accounts, workspaces and per-workspace assistant settings."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

# Roles, most privileged first. See JARVIS_MASTER_PLAN.md section 5.1.
ROLES: tuple[str, ...] = ("owner", "admin", "operator", "viewer", "auditor")
Role = Literal["owner", "admin", "operator", "viewer", "auditor"]
MANAGER_ROLES = frozenset({"owner", "admin"})

# Business types a workspace can be. "general" is a plain workspace; the
# others will receive their business pack (agents, dashboards, compliance
# rules) in later phases.
WORKSPACE_KINDS: dict[str, str] = {
    "general": "General",
    "ecommerce": "E-commerce",
    "containers": "Shipping containers",
    "finance": "Online finance",
    "education": "Online education",
    "peptides": "Licensed peptides",
}
WorkspaceKind = Literal[
    "general", "ecommerce", "containers", "finance", "education", "peptides"
]

# Accent tints a workspace may use. All are muted and sit inside the Jarvis
# palette so a workspace is recognisable without breaking the design.
WORKSPACE_ACCENTS: tuple[str, ...] = (
    "#80DCE8",  # ice blue
    "#76BCA4",  # emerald
    "#9DB4E8",  # steel blue
    "#C9B27C",  # brass
    "#B79AD9",  # lavender
    "#D98F8F",  # rose
)


@dataclass(slots=True)
class User:
    id: str
    display_name: str
    email: str
    is_admin: bool
    avatar_color: str
    created_at: float


@dataclass(slots=True)
class Workspace:
    id: str
    name: str
    kind: str
    accent: str
    description: str
    created_at: float
    archived: bool = False


@dataclass(slots=True)
class Membership:
    workspace_id: str
    user_id: str
    role: str
    created_at: float


# -- Assistant settings ------------------------------------------------------
#
# Voice, personality and AI-provider choices are deliberately deferred (see
# the Phase 1 ADR). They are stored per workspace so they can be configured in
# the settings screen now; the runtime starts applying them in later phases.
# Empty strings mean "use the system default".


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PersonalitySettings(_Strict):
    assistant_name: str = Field(default="Jarvis", min_length=1, max_length=40)
    address_user_as: str = Field(default="", max_length=60)
    formality: Literal["formal", "balanced", "casual"] = "balanced"
    humor: Literal["none", "dry", "playful"] = "none"
    verbosity: Literal["brief", "balanced", "detailed"] = "balanced"
    notes: str = Field(default="", max_length=4000)


class VoiceSettings(_Strict):
    enabled: bool = False
    stt_backend: Literal["auto", "faster-whisper", "openai", "deepgram"] = "auto"
    tts_backend: Literal["auto", "kokoro", "openai_tts", "cartesia", "elevenlabs"] = (
        "auto"
    )
    voice_id: str = Field(default="", max_length=120)
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    wake_word: bool = False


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
    share_memory_across_workspaces: bool = False


class AssistantSettings(_Strict):
    personality: PersonalitySettings = Field(default_factory=PersonalitySettings)
    voice: VoiceSettings = Field(default_factory=VoiceSettings)
    ai: AISettings = Field(default_factory=AISettings)
    privacy: PrivacySettings = Field(default_factory=PrivacySettings)


def default_settings_for(kind: str) -> AssistantSettings:
    """Return starting settings for a new workspace of *kind*.

    Regulated businesses start with stricter privacy: data stays with local
    models until the owner chooses otherwise.
    """
    settings = AssistantSettings()
    if kind in ("finance", "peptides"):
        settings.privacy.data_retention = "local_only"
        settings.ai.allow_cloud = False
        settings.ai.provider = "local"
    return settings
