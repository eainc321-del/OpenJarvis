"""File-backed store for the owner's profile and assistant settings.

Everything lives in one JSON file in the OpenJarvis home folder
(``~/.openjarvis/personal.json``), written atomically and readable only by
the owner's user account.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Optional

from openjarvis.personal.models import AssistantSettings, Profile


class PersonalStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        if path is None:
            from openjarvis.core.paths import get_config_dir

            path = get_config_dir() / "personal.json"
        self.path = Path(path)
        self._lock = threading.RLock()

    # -- file access ---------------------------------------------------------

    @property
    def secrets_path(self) -> Path:
        return self.path.with_name(self.path.stem + "-secrets.json")

    def _read(self, path: Optional[Path] = None) -> dict:
        try:
            return json.loads((path or self.path).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            # A damaged file must not lock the owner out; start from defaults.
            return {}

    def _write(self, data: dict, path: Optional[Path] = None) -> None:
        path = path or self.path
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".personal-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2)
            os.chmod(tmp, 0o600)
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # -- profile -------------------------------------------------------------

    def get_profile(self) -> Optional[Profile]:
        with self._lock:
            raw = self._read().get("profile")
            if not raw:
                return None
            try:
                return Profile.model_validate(raw)
            except ValueError:
                return None

    def set_profile(self, display_name: str) -> Profile:
        with self._lock:
            data = self._read()
            existing = self.get_profile()
            profile = Profile(
                display_name=display_name.strip(),
                created_at=existing.created_at if existing else time.time(),
            )
            data["profile"] = profile.model_dump()
            self._write(data)
            return profile

    # -- settings ------------------------------------------------------------

    def get_settings(self) -> AssistantSettings:
        with self._lock:
            raw = self._read().get("settings")
            if not raw:
                return AssistantSettings()
            try:
                return AssistantSettings.model_validate(raw)
            except ValueError:
                return AssistantSettings()

    def put_settings(self, settings: AssistantSettings) -> AssistantSettings:
        with self._lock:
            data = self._read()
            data["settings"] = settings.model_dump()
            self._write(data)
            return settings

    # -- secrets -------------------------------------------------------------
    # API keys live in their own file so the settings file can be read,
    # copied or shown without ever exposing a key. Keys are never returned
    # by the HTTP API; it only says whether one is set.

    def get_secret(self, name: str) -> str:
        with self._lock:
            value = self._read(self.secrets_path).get(name, "")
            return value if isinstance(value, str) else ""

    def set_secret(self, name: str, value: str) -> None:
        with self._lock:
            data = self._read(self.secrets_path)
            if value:
                data[name] = value
            else:
                data.pop(name, None)
            self._write(data, self.secrets_path)
