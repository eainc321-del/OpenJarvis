"""The email data on disk: an SQLite file whose rows are encrypted.

Messages, threads, drafts and supplier quotes are each sealed with Fernet
(AES-128 with an HMAC) using a key kept with the workspace's other keys
(Windows Credential Manager on Windows). Only a row's kind, id and time are
stored in the clear. Without the key, the file shows when mail arrived,
never who sent it or what it said. Decrypted rows are kept in memory while
ALFRED runs.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Optional

KEY_NAME = "comms_store_key"
SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    kind TEXT NOT NULL, id TEXT NOT NULL, ts INTEGER NOT NULL, data BLOB NOT NULL,
    PRIMARY KEY (kind, id)
);
"""


UPSERT = "INSERT OR REPLACE INTO items (kind, id, ts, data) VALUES (?,?,?,?)"


class MailStoreError(RuntimeError):
    pass


def new_key() -> str:
    from cryptography.fernet import Fernet

    return Fernet.generate_key().decode("ascii")


class MailStore:
    """Encrypted rows by kind and id. Other modules reuse it with their own key."""

    key_name = KEY_NAME
    what = "email data"
    page = "Email"

    def __init__(self, path: Path, secrets) -> None:  # secrets: WorkspaceSecrets
        self.path = Path(path)
        self.secrets = secrets
        self._lock = threading.RLock()
        self._box = None
        self._rows: dict[str, dict[str, dict]] = {}

    def _crypto(self):
        if self._box is None:
            from cryptography.fernet import Fernet

            key = self.secrets.get_secret(self.key_name)
            if not key:
                if self.path.exists():
                    raise MailStoreError(
                        f"The {self.what}'s key is missing, so it can't be read. "
                        f"Erase the {self.what} on the {self.page} page to start "
                        "again."
                    )
                key = new_key()
                self.secrets.set_secret(self.key_name, key)
                if self.secrets.get_secret(self.key_name) != key:
                    raise MailStoreError(f"Could not save the {self.what}'s key.")
            self._box = Fernet(key.encode("ascii"))
        return self._box

    def _db(self) -> sqlite3.Connection:
        self._crypto()  # the key first: never make a file it can't read
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=10)
        db.executescript(SCHEMA)
        return db

    def _seal(self, obj: dict) -> bytes:
        return self._crypto().encrypt(json.dumps(obj, separators=(",", ":")).encode())

    def _open(self, blob: bytes) -> dict:
        from cryptography.fernet import InvalidToken

        try:
            return json.loads(self._crypto().decrypt(blob))
        except InvalidToken as exc:
            raise MailStoreError(
                f"The {self.what} can't be decrypted with this key."
            ) from exc

    def _load(self, kind: str) -> dict[str, dict]:
        rows = self._rows.get(kind)
        if rows is None:
            rows = {}
            if self.path.exists():
                with self._db() as db:
                    for rid, blob in db.execute(
                        "SELECT id, data FROM items WHERE kind = ?", (kind,)
                    ):
                        rows[rid] = self._open(blob)
            self._rows[kind] = rows
        return rows

    # -- public ---------------------------------------------------------------

    def put(self, kind: str, rid: str, ts: float, obj: dict) -> dict:
        with self._lock:
            rows = self._load(kind)
            with self._db() as db:
                db.execute(
                    UPSERT,
                    (kind, rid, int(ts), self._seal(obj)),
                )
            rows[rid] = obj
            return obj

    def put_many(self, kind: str, items: list[tuple[str, float, dict]]) -> None:
        if not items:
            return
        with self._lock:
            rows = self._load(kind)
            with self._db() as db:
                db.executemany(
                    UPSERT,
                    [(kind, rid, int(ts), self._seal(o)) for rid, ts, o in items],
                )
            for rid, _, o in items:
                rows[rid] = o

    def get(self, kind: str, rid: str) -> Optional[dict]:
        with self._lock:
            row = self._load(kind).get(rid)
            return dict(row) if row is not None else None

    def all(self, kind: str) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._load(kind).values()]

    def has(self, kind: str, rid: str) -> bool:
        with self._lock:
            return rid in self._load(kind)

    def delete(self, kind: str, rid: str) -> bool:
        with self._lock:
            rows = self._load(kind)
            if rid not in rows:
                return False
            with self._db() as db:
                db.execute("DELETE FROM items WHERE kind = ? AND id = ?", (kind, rid))
            del rows[rid]
            return True

    def erase(self) -> None:
        """Delete every row, and the key."""
        with self._lock:
            for p in (self.path, Path(f"{self.path}-journal")):
                p.unlink(missing_ok=True)
            self.secrets.set_secret(self.key_name, "")
            self._box = None
            self._rows = {}
