"""Alerts on the owner's phone, through ntfy.

ntfy is free and open source: the owner installs the ntfy app, subscribes to
a topic ALFRED makes up (long and random, so nobody can guess it), and gets
ALFRED's pop-ups there. The public server ntfy.sh relays the messages; a
private ntfy server (for example on the Phase G worker) can be used instead.

What leaves the computer is kept small. With detail "short" (the default)
only the kind of alert goes out ("Orders not shipped in time"), never names,
amounts or messages. With "full", the title and text go out, except for
health alerts and anything marked private, which always stay short.

Pushes follow the notification centre: only alerts that pop up are pushed,
quiet hours hold them (critical ones excepted), and the daily limit applies.
With "when away" (the default), nothing is pushed while an ALFRED window is
open and in view.
"""

from __future__ import annotations

import json
import os
import re
import secrets as _secrets
import tempfile
import threading
from pathlib import Path
from typing import Callable, Optional

import httpx

from openjarvis.modules.integrations import HEALTH

DEFAULT_SERVER = "https://ntfy.sh"
SECRET_TOPIC = "push_topic"
SECRET_TOKEN = "push_token"
HEALTH_KEY = "ntfy"
DETAILS = ("short", "full")
WHEN = ("away", "always")
PRIORITY = {"critical": 5, "high": 4, "medium": 3}
MAX_PER_ROUND = 5
_LOCAL = re.compile(r"^http://(127\.0\.0\.1|localhost)(:\d+)?(/.*)?$")


class PushError(RuntimeError):
    pass


def valid_server(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if not url:
        return DEFAULT_SERVER
    if not (url.startswith("https://") or _LOCAL.match(url)):
        raise ValueError("The ntfy server address must start with https://")
    if len(url) > 200:
        raise ValueError("That address is too long.")
    return url


class Push:
    def __init__(
        self,
        path: Path,
        secrets,  # get_secret / set_secret (install-wide)
        transport: Optional[httpx.BaseTransport] = None,
        labels: Optional[Callable[[str], str]] = None,
    ) -> None:
        self.path = Path(path)
        self.secrets = secrets
        self.transport = transport
        self.labels = labels or (lambda cat: cat)
        self._lock = threading.Lock()

    # -- settings -------------------------------------------------------------

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".push-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def topic(self) -> str:
        return self.secrets.get_secret(SECRET_TOPIC) or ""

    def settings(self) -> dict:
        d = self._read()
        topic = self.topic()
        server = d.get("server") or DEFAULT_SERVER
        return {
            "enabled": bool(d.get("enabled")) and bool(topic),
            "server": server,
            "detail": d.get("detail") if d.get("detail") in DETAILS else "short",
            "when": d.get("when") if d.get("when") in WHEN else "away",
            "topic": topic,
            "subscribe_url": f"{server}/{topic}" if topic else "",
            "has_token": bool(self.secrets.get_secret(SECRET_TOKEN)),
            "last_sent": d.get("last_sent", ""),
        }

    def update(
        self,
        enabled: Optional[bool] = None,
        server: Optional[str] = None,
        detail: Optional[str] = None,
        when: Optional[str] = None,
        token: Optional[str] = None,
        new_topic: bool = False,
    ) -> dict:
        with self._lock:
            d = self._read()
            if server is not None:
                d["server"] = valid_server(server)
            if detail is not None:
                if detail not in DETAILS:
                    raise ValueError("Choose short or full.")
                d["detail"] = detail
            if when is not None:
                if when not in WHEN:
                    raise ValueError("Choose away or always.")
                d["when"] = when
            if token is not None:
                self.secrets.set_secret(SECRET_TOKEN, token.strip())
            if new_topic or (enabled and not self.topic()):
                self.secrets.set_secret(
                    SECRET_TOPIC, "alfred-" + _secrets.token_urlsafe(18)
                )
            if enabled is not None:
                d["enabled"] = bool(enabled)
            self._write(d)
        return self.settings()

    # -- what is sent ---------------------------------------------------------

    def message(self, alert: dict, detail: Optional[str] = None) -> dict:
        """The ntfy message for one alert: short unless allowed in full."""
        detail = detail or self.settings()["detail"]
        cat = alert.get("category", "other")
        private = bool(alert.get("private")) or cat.startswith("health.")
        where = alert.get("workspace_name") or ""
        if alert.get("kind") == "briefing":
            title, body = "ALFRED", "Your briefing is ready. Open ALFRED to hear it."
        elif detail == "full" and not private:
            title = alert.get("title") or "ALFRED"
            body = (alert.get("body") or "").strip() or "Open ALFRED for details."
            if where:
                title = f"{where}: {title}"
        else:
            title = "ALFRED" + (
                f" · {where}" if where and not cat.startswith("health.") else ""
            )
            body = f"{self.labels(cat)}. Open ALFRED for details."
        return {
            "title": title[:120],
            "message": body[:600],
            "priority": PRIORITY.get(alert.get("priority", ""), 3),
            "tags": ["rotating_light"] if alert.get("priority") == "critical" else [],
        }

    def _post(self, payload: dict) -> None:
        s = self.settings()
        if not s["topic"]:
            raise PushError("Set up phone notifications first.")
        headers = {}
        token = self.secrets.get_secret(SECRET_TOKEN)
        if token:
            headers["Authorization"] = f"Bearer {token}"
        body = {"topic": s["topic"], **payload}
        try:
            with httpx.Client(transport=self.transport, timeout=10) as c:
                r = c.post(s["server"], json=body, headers=headers)
        except httpx.HTTPError as exc:
            msg = f"Couldn't reach the ntfy server ({type(exc).__name__})."
            HEALTH.failed(HEALTH_KEY, msg)
            raise PushError(msg) from exc
        if r.status_code in (401, 403):
            msg = "The ntfy server refused the access token."
            HEALTH.failed(HEALTH_KEY, msg)
            raise PushError(msg)
        if r.status_code == 429:
            msg = "Too many requests: the ntfy server is limiting messages."
            HEALTH.failed(HEALTH_KEY, msg)
            raise PushError(msg)
        if r.status_code >= 400:
            msg = f"The ntfy server answered {r.status_code}."
            HEALTH.failed(HEALTH_KEY, msg)
            raise PushError(msg)
        HEALTH.ok(HEALTH_KEY)

    def test(self) -> dict:
        self._post(
            {
                "title": "ALFRED",
                "message": "Phone notifications work. This is a test.",
                "priority": 3,
                "tags": ["white_check_mark"],
            }
        )
        return self._sent()

    def _sent(self) -> dict:
        from datetime import datetime

        with self._lock:
            d = self._read()
            d["last_sent"] = datetime.now().isoformat(timespec="seconds")
            self._write(d)
        return self.settings()

    def deliver(self, pops: list[dict], away: bool = True) -> int:
        """Push the pop-ups due now; returns how many were sent."""
        s = self.settings()
        if not pops or not s["enabled"]:
            return 0
        if s["when"] == "away" and not away:
            return 0
        sent = 0
        for alert in pops[:MAX_PER_ROUND]:
            try:
                self._post(self.message(alert, s["detail"]))
                sent += 1
            except PushError:
                return sent  # recorded on the Integrations page
        rest = len(pops) - MAX_PER_ROUND
        if rest > 0:
            try:
                self._post(
                    {
                        "title": "ALFRED",
                        "message": f"{rest} more alert{'' if rest == 1 else 's'}. "
                        "Open ALFRED to see them.",
                        "priority": 3,
                        "tags": [],
                    }
                )
            except PushError:
                pass
        if sent:
            self._sent()
        return sent
