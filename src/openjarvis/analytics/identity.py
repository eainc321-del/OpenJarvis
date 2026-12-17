"""Anonymous identity for external analytics.

One UUID v4 per install, persisted to disk on first use. The same file
is referenced by ``scripts/install/install.sh`` so install-time beacon
events tie back to the same person across the install→first-run funnel.

No email, no name, no hardware fingerprint — just an opaque UUID.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

from openjarvis.core.config import AnalyticsConfig


def get_or_create_anon_id(path: Path | str) -> str:
    """Return the persisted anon ID, generating one on first call.

    Idempotent across processes — if the file already exists with a
    non-empty value, return it; otherwise generate a fresh UUID v4 and
    write atomically (rename-after-write so a crashed write leaves no
    half-file).
    """
    p = Path(path)
    if p.exists():
        existing = p.read_text(encoding="utf-8").strip()
        if existing:
            return existing
    new_id = str(uuid.uuid4())
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(new_id + "\n", encoding="utf-8")
    tmp.replace(p)
    return new_id


def reset_anon_id(path: Path | str) -> str:
    """Delete the persisted ID and generate a fresh one (privacy reset)."""
    p = Path(path)
    if p.exists():
        p.unlink()
    return get_or_create_anon_id(p)


_TRUTHY = {"1", "true", "yes", "on"}


def analytics_locked_off() -> bool:
    """Return True when the deployment forbids external analytics.

    Set ``OPENJARVIS_DISABLE_ANALYTICS=1`` (or the cross-tool convention
    ``DO_NOT_TRACK=1``) to turn analytics off for every user of this
    installation. The lock overrides ``[analytics].enabled`` in config,
    suppresses consent prompts, and refuses later opt-ins. Business and
    multi-user deployments should always set it.
    """
    for name in ("OPENJARVIS_DISABLE_ANALYTICS", "DO_NOT_TRACK"):
        if os.environ.get(name, "").strip().lower() in _TRUTHY:
            return True
    return False


def is_analytics_enabled(cfg: AnalyticsConfig) -> bool:
    """Return True if analytics is enabled in config and not locked off."""
    if analytics_locked_off():
        return False
    return cfg.enabled
