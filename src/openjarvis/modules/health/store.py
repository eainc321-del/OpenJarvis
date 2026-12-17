"""The health data on disk: an SQLite file whose contents are encrypted.

Each reading and each log entry is encrypted on its own with Fernet
(AES-128 with an HMAC), using a key kept with the Personal workspace's other
keys (Windows Credential Manager on Windows). Only the time of each row is
stored in the clear, so the file can be searched by date without being
decrypted. Without the key the file says when readings were taken, never
what they were or what was logged.

Readings that came every minute from the live connection are trimmed after
two days, once the sensor's 15-minute history covers them, so the file stays
small and statistics stay fast. Decrypted rows are kept in memory while
ALFRED runs.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

KEY_NAME = "health_store_key"
KEEP_LIVE = 2 * 24 * 3600  # minute-by-minute readings, then history only
SCHEMA = """
CREATE TABLE IF NOT EXISTS readings (ts INTEGER PRIMARY KEY, data BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS logs (
    id TEXT PRIMARY KEY, ts INTEGER NOT NULL, data BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS logs_ts ON logs (ts);
"""


class HealthStoreError(RuntimeError):
    pass


def _fernet(key: str):
    from cryptography.fernet import Fernet

    return Fernet(key.encode("ascii"))


def new_key() -> str:
    from cryptography.fernet import Fernet

    return Fernet.generate_key().decode("ascii")


class HealthStore:
    def __init__(self, path: Path, secrets) -> None:  # secrets: WorkspaceSecrets
        self.path = Path(path)
        self.secrets = secrets
        self._lock = threading.RLock()
        self._box = None
        self._readings: Optional[dict[int, dict]] = None  # decrypted, by ts
        self._logs: Optional[dict[str, dict]] = None

    # -- the key and the file ---------------------------------------------------

    def _crypto(self):
        if self._box is None:
            key = self.secrets.get_secret(KEY_NAME)
            if not key:
                if self.path.exists():
                    raise HealthStoreError(
                        "The health data's key is missing, so it can't be read. "
                        "Erase the health data on the Health page to start again."
                    )
                key = new_key()
                self.secrets.set_secret(KEY_NAME, key)
                if self.secrets.get_secret(KEY_NAME) != key:
                    raise HealthStoreError("Could not save the health data's key.")
            self._box = _fernet(key)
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
            raise HealthStoreError(
                "The health data can't be decrypted with this key."
            ) from exc

    def erase(self) -> None:
        """Delete every reading and log, and the key."""
        with self._lock:
            for p in (self.path, Path(f"{self.path}-journal")):
                p.unlink(missing_ok=True)
            self.secrets.set_secret(KEY_NAME, "")
            self._box = None
            self._readings = None
            self._logs = None

    # -- readings ---------------------------------------------------------------

    def _load_readings(self) -> dict[int, dict]:
        if self._readings is None:
            out: dict[int, dict] = {}
            if self.path.exists():
                with self._db() as db:
                    for ts, blob in db.execute("SELECT ts, data FROM readings"):
                        out[int(ts)] = self._open(blob)
            self._readings = out
        return self._readings

    def add_readings(self, rows: list[dict]) -> int:
        """Rows: {ts, mg, kind: history|live|scan, source, trend?}. New ones only.

        History replaces a live reading at the same minute; a live reading
        never replaces history.
        """
        with self._lock:
            have = self._load_readings()
            fresh: list[tuple[int, dict]] = []
            for r in rows:
                ts = int(r["ts"]) // 60 * 60  # to the minute
                mg = int(r["mg"])
                if not 20 <= mg <= 600:
                    continue
                old = have.get(ts)
                if old and not (old["kind"] == "live" and r["kind"] == "history"):
                    continue
                item = {"mg": mg, "kind": r["kind"], "source": r.get("source", "")}
                if r.get("trend"):
                    item["trend"] = r["trend"]
                fresh.append((ts, item))
            if not fresh:
                return 0
            with self._db() as db:
                db.executemany(
                    "INSERT OR REPLACE INTO readings (ts, data) VALUES (?, ?)",
                    [(ts, self._seal(item)) for ts, item in fresh],
                )
            for ts, item in fresh:
                have[ts] = item
            return len(fresh)

    def trim_live(self, now: Optional[float] = None) -> int:
        """Drop minute-by-minute readings older than two days."""
        now = now or time.time()
        with self._lock:
            have = self._load_readings()
            old = [
                ts
                for ts, r in have.items()
                if r["kind"] == "live" and ts < now - KEEP_LIVE
            ]
            if old:
                with self._db() as db:
                    db.executemany(
                        "DELETE FROM readings WHERE ts = ?", [(ts,) for ts in old]
                    )
                for ts in old:
                    del have[ts]
            return len(old)

    def readings(
        self,
        start: float = 0,
        end: float = float("inf"),
        kinds: tuple[str, ...] = ("history", "live"),
    ) -> list[tuple[int, int]]:
        with self._lock:
            have = self._load_readings()
            return sorted(
                (ts, r["mg"])
                for ts, r in have.items()
                if start <= ts < end and r["kind"] in kinds
            )

    def latest(self) -> Optional[dict]:
        with self._lock:
            have = self._load_readings()
            live = [ts for ts, r in have.items() if r["kind"] in ("history", "live")]
            if not live:
                return None
            ts = max(live)
            return {"ts": ts, **have[ts]}

    def count(self) -> int:
        with self._lock:
            return len(self._load_readings())

    def span(self) -> Optional[tuple[int, int]]:
        with self._lock:
            have = self._load_readings()
            return (min(have), max(have)) if have else None

    # -- the log ------------------------------------------------------------------

    def _load_logs(self) -> dict[str, dict]:
        if self._logs is None:
            out: dict[str, dict] = {}
            if self.path.exists():
                with self._db() as db:
                    for lid, ts, blob in db.execute("SELECT id, ts, data FROM logs"):
                        out[lid] = {**self._open(blob), "id": lid, "ts": int(ts)}
            self._logs = out
        return self._logs

    def add_log(self, entry: dict) -> dict:
        with self._lock:
            logs = self._load_logs()
            lid = entry.get("id") or uuid.uuid4().hex[:12]
            ts = int(entry["ts"])
            body = {k: v for k, v in entry.items() if k not in ("id", "ts")}
            with self._db() as db:
                db.execute(
                    "INSERT OR REPLACE INTO logs (id, ts, data) VALUES (?, ?, ?)",
                    (lid, ts, self._seal(body)),
                )
            logs[lid] = {**body, "id": lid, "ts": ts}
            return dict(logs[lid])

    def delete_log(self, lid: str) -> bool:
        with self._lock:
            logs = self._load_logs()
            if lid not in logs:
                return False
            with self._db() as db:
                db.execute("DELETE FROM logs WHERE id = ?", (lid,))
            del logs[lid]
            return True

    def get_log(self, lid: str) -> Optional[dict]:
        with self._lock:
            item = self._load_logs().get(lid)
            return dict(item) if item else None

    def logs(
        self, start: float = 0, end: float = float("inf"), kind: str = ""
    ) -> list[dict]:
        with self._lock:
            return sorted(
                (
                    dict(e)
                    for e in self._load_logs().values()
                    if start <= e["ts"] < end and (not kind or e.get("kind") == kind)
                ),
                key=lambda e: e["ts"],
            )
