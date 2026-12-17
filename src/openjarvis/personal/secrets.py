"""Where ALFRED keeps API keys and passwords.

On Windows (and macOS) keys go into the operating system's own credential
store: Windows Credential Manager, protected by the owner's Windows login.
The JSON file next to it then holds only the *names* of the keys, never a
value. Anywhere the credential store is missing or refuses a key, the key
stays in that file instead, readable only by the owner's account (0600), as
before.

Keys already in a file are moved into the credential store the first time
it is available, and each move is read back before the file copy is dropped,
so a key is never lost on the way.

Set ``OPENJARVIS_SECRETS=file`` to keep everything in the file.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
import threading
from pathlib import Path
from typing import Optional, Protocol

logger = logging.getLogger(__name__)

INDEX_KEY = "_in_credential_store"


class Backend(Protocol):
    def get_password(self, service: str, name: str) -> Optional[str]: ...
    def set_password(self, service: str, name: str, value: str) -> None: ...
    def delete_password(self, service: str, name: str) -> None: ...


def system_backend() -> Optional[Backend]:
    """The OS credential store, or None to use the file.

    Only Windows and macOS: on Linux the desktop keyrings can block a
    headless server waiting for an unlock prompt.
    """
    if os.environ.get("OPENJARVIS_SECRETS", "").lower() == "file":
        return None
    if sys.platform not in ("win32", "darwin"):
        return None
    try:
        import keyring
        from keyring.backends import fail
    except Exception:  # noqa: BLE001 - not installed: use the file
        return None
    try:
        kr = keyring.get_keyring()
        if isinstance(kr, fail.Keyring) or getattr(kr, "priority", 0) <= 0:
            return None
        return kr
    except Exception:  # noqa: BLE001
        return None


def describe(backend: Optional[Backend]) -> str:
    if backend is None:
        return "file"
    return "windows" if sys.platform == "win32" else "keychain"


class SecretBox:
    """``get`` / ``set`` for named secrets, in one place per owner or workspace."""

    def __init__(
        self,
        path: Path,
        service: str,
        backend: Optional[Backend] = None,
        use_system: bool = True,
    ) -> None:
        self.path = Path(path)
        self.service = service
        self.backend = (
            backend
            if backend is not None
            else (system_backend() if use_system else None)
        )
        self._lock = threading.RLock()
        self._migrated = False

    @property
    def where(self) -> str:
        """'windows', 'keychain' or 'file': shown to the owner."""
        return describe(self.backend)

    # -- the file -------------------------------------------------------------

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".secrets-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # -- the credential store -------------------------------------------------

    def _store(self, name: str, value: str) -> bool:
        """Put one key in the credential store; True only if it reads back."""
        if self.backend is None:
            return False
        try:
            self.backend.set_password(self.service, name, value)
            return self.backend.get_password(self.service, name) == value
        except Exception as exc:  # noqa: BLE001 - fall back to the file
            logger.warning("Credential store refused %s: %s", name, exc)
            return False

    def _migrate(self, data: dict) -> dict:
        """Move keys still in the file into the credential store."""
        if self._migrated or self.backend is None:
            return data
        self._migrated = True
        index = list(data.get(INDEX_KEY) or [])
        moved = False
        for name in [k for k in data if k != INDEX_KEY]:
            value = data[name]
            if isinstance(value, str) and value and self._store(name, value):
                data.pop(name)
                if name not in index:
                    index.append(name)
                moved = True
        if moved:
            data[INDEX_KEY] = index
            self._write(data)
        return data

    # -- API ------------------------------------------------------------------

    def get(self, name: str) -> str:
        with self._lock:
            data = self._migrate(self._read())
            if name in (data.get(INDEX_KEY) or []) and self.backend is not None:
                try:
                    return self.backend.get_password(self.service, name) or ""
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Credential store unreadable for %s: %s", name, exc)
                    return ""
            value = data.get(name, "")
            return value if isinstance(value, str) and name != INDEX_KEY else ""

    def set(self, name: str, value: str) -> None:
        if name == INDEX_KEY:
            raise ValueError("Reserved name.")
        with self._lock:
            data = self._migrate(self._read())
            index = [n for n in (data.get(INDEX_KEY) or []) if n != name]
            data.pop(name, None)
            if self.backend is not None:
                try:
                    self.backend.delete_password(self.service, name)
                except Exception:  # noqa: BLE001 - wasn't there
                    pass
            if value:
                if self._store(name, value):
                    index.append(name)
                else:
                    data[name] = value
            if index:
                data[INDEX_KEY] = index
            else:
                data.pop(INDEX_KEY, None)
            self._write(data)

    def names(self) -> list[str]:
        with self._lock:
            data = self._read()
            return sorted(
                {*(data.get(INDEX_KEY) or []), *(k for k in data if k != INDEX_KEY)}
            )

    def clear(self) -> None:
        """Forget every key (used when a workspace is deleted)."""
        for name in self.names():
            self.set(name, "")
        try:
            self.path.unlink()
        except OSError:
            pass
