"""Google Calendar, read-only, for "today's schedule".

ALFRED asks Google for one permission only: to *read* calendars
(``calendar.readonly``). Upstream's Google sign-in asks for much more (writing
to the calendar, changing Gmail), so it isn't used here.

The owner creates a free OAuth client ("Desktop app") in their own Google
Cloud project and pastes its ID and secret into ALFRED once. The refresh
token, ID and secret are kept with the Personal workspace's keys (Windows
Credential Manager). The calendar is personal: only the Personal workspace
sees it.
"""

from __future__ import annotations

import secrets as pysecrets
import time
from datetime import date, datetime, timedelta
from datetime import time as dtime
from typing import Any, Callable, Optional
from urllib.parse import urlencode

import httpx

SCOPE = "https://www.googleapis.com/auth/calendar.readonly"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
CALLBACK_PATH = "/v1/personal/executive/calendar/callback"

K_ID = "google_calendar_client_id"
K_SECRET = "google_calendar_client_secret"
K_REFRESH = "google_calendar_refresh_token"
HEALTH_KEY = "google_calendar"
STATE_TTL = 600


class CalendarError(RuntimeError):
    pass


class GoogleCalendar:
    def __init__(
        self,
        secrets,  # WorkspaceSecrets of the Personal workspace
        transport: Optional[httpx.BaseTransport] = None,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self.secrets = secrets
        self.clock = clock
        self._http = httpx.Client(timeout=20.0, transport=transport)
        self._access = ""
        self._access_until = 0.0
        self._states: dict[str, float] = {}
        self._cache: dict[str, tuple[float, list]] = {}

    # -- connection -----------------------------------------------------------

    def has_client(self) -> bool:
        return bool(self.secrets.get_secret(K_ID) and self.secrets.get_secret(K_SECRET))

    def connected(self) -> bool:
        return bool(self.secrets.get_secret(K_REFRESH))

    def start(self, client_id: str, client_secret: str, redirect_uri: str) -> str:
        """Save the OAuth client and return Google's consent page address."""
        client_id, client_secret = client_id.strip(), client_secret.strip()
        if client_id and client_secret:
            if not client_id.endswith(".apps.googleusercontent.com"):
                raise CalendarError(
                    "That isn't a Google OAuth client ID (it ends with "
                    ".apps.googleusercontent.com)."
                )
            self.secrets.set_secret(K_ID, client_id)
            self.secrets.set_secret(K_SECRET, client_secret)
        if not self.has_client():
            raise CalendarError("Paste the client ID and secret first.")
        state = pysecrets.token_urlsafe(24)
        now = time.time()
        self._states = {s: t for s, t in self._states.items() if now - t < STATE_TTL}
        self._states[state] = now
        params = {
            "client_id": self.secrets.get_secret(K_ID),
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": SCOPE,
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "false",
            "state": state,
        }
        return f"{AUTH_URL}?{urlencode(params)}"

    def finish(self, code: str, state: str, redirect_uri: str) -> None:
        """Google sent the owner back: swap the code for a refresh token."""
        started = self._states.pop(state or "", None)
        if started is None or time.time() - started > STATE_TTL:
            raise CalendarError("This sign-in link expired. Start again in ALFRED.")
        r = self._post(
            TOKEN_URL,
            {
                "code": code,
                "client_id": self.secrets.get_secret(K_ID),
                "client_secret": self.secrets.get_secret(K_SECRET),
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        granted = set(str(r.get("scope", SCOPE)).split())
        if granted - {SCOPE}:
            # More than asked for: don't keep it.
            self._revoke(r.get("refresh_token") or r.get("access_token", ""))
            raise CalendarError("Google granted more than read-only access; refused.")
        if not r.get("refresh_token"):
            raise CalendarError(
                "Google didn't send a lasting sign-in. Remove ALFRED's access in "
                "your Google account settings, then connect again."
            )
        self.secrets.set_secret(K_REFRESH, r["refresh_token"])
        self._access = r.get("access_token", "")
        self._access_until = time.time() + int(r.get("expires_in", 3600)) - 120

    def disconnect(self) -> None:
        token = self.secrets.get_secret(K_REFRESH)
        if token:
            self._revoke(token)
        for k in (K_REFRESH, K_ID, K_SECRET):
            self.secrets.set_secret(k, "")
        self._access, self._access_until = "", 0.0
        self._cache.clear()

    def _revoke(self, token: str) -> None:
        if not token:
            return
        try:
            self._http.post(REVOKE_URL, params={"token": token})
        except httpx.HTTPError:
            pass

    def _post(self, url: str, data: dict) -> dict:
        try:
            r = self._http.post(url, data=data)
        except httpx.HTTPError as exc:
            raise CalendarError(f"Couldn't reach Google ({exc}).") from exc
        try:
            body = r.json()
        except ValueError:
            body = {}
        if r.status_code >= 400:
            detail = body.get("error_description") or body.get("error") or r.status_code
            if body.get("error") == "invalid_grant":
                self.secrets.set_secret(K_REFRESH, "")
                raise CalendarError(
                    "Google refused the key: the calendar sign-in expired or was "
                    "removed. Connect it again."
                )
            raise CalendarError(f"Google answered with an error ({detail}).")
        return body

    def _token(self) -> str:
        if self._access and time.time() < self._access_until:
            return self._access
        refresh = self.secrets.get_secret(K_REFRESH)
        if not refresh:
            raise CalendarError("Google Calendar isn't connected.")
        r = self._post(
            TOKEN_URL,
            {
                "refresh_token": refresh,
                "client_id": self.secrets.get_secret(K_ID),
                "client_secret": self.secrets.get_secret(K_SECRET),
                "grant_type": "refresh_token",
            },
        )
        self._access = r["access_token"]
        self._access_until = time.time() + int(r.get("expires_in", 3600)) - 120
        return self._access

    # -- reading --------------------------------------------------------------

    def events(self, day: date) -> list[dict]:
        """That day's events, in the PC's time zone: [{title, start, end, ...}]."""
        from openjarvis.modules.integrations import HEALTH

        key = day.isoformat()
        hit = self._cache.get(key)
        if hit and time.time() - hit[0] < 300:
            return hit[1]
        tz = datetime.now().astimezone().tzinfo
        start = datetime.combine(day, dtime.min, tzinfo=tz)
        end = start + timedelta(days=1)
        try:
            token = self._token()
            try:
                r = self._http.get(
                    EVENTS_URL,
                    params={
                        "timeMin": start.isoformat(),
                        "timeMax": end.isoformat(),
                        "singleEvents": "true",
                        "orderBy": "startTime",
                        "maxResults": 50,
                    },
                    headers={"Authorization": f"Bearer {token}"},
                )
            except httpx.HTTPError as exc:
                raise CalendarError(f"Couldn't reach Google ({exc}).") from exc
            if r.status_code in (401, 403):
                self._access_until = 0
                raise CalendarError("Google refused the key for the calendar.")
            if r.status_code == 429:
                raise CalendarError("Google says too many requests; try again soon.")
            if r.status_code >= 400:
                raise CalendarError(f"Google answered with an error ({r.status_code}).")
            items = r.json().get("items") or []
        except CalendarError as exc:
            HEALTH.failed(HEALTH_KEY, str(exc))
            raise
        HEALTH.ok(HEALTH_KEY)
        out = [_event(e) for e in items if e.get("status") != "cancelled"]
        self._cache[key] = (time.time(), out)
        return out


def _event(e: dict[str, Any]) -> dict:
    s, f = e.get("start") or {}, e.get("end") or {}
    all_day = "date" in s and "dateTime" not in s
    return {
        "title": (e.get("summary") or "(no title)")[:200],
        "start": s.get("dateTime") or s.get("date") or "",
        "end": f.get("dateTime") or f.get("date") or "",
        "all_day": all_day,
        "location": (e.get("location") or "")[:200],
    }


def clock_time(iso: str) -> str:
    """'2026-12-17T09:30:00-05:00' -> '9:30am'."""
    try:
        t = datetime.fromisoformat(iso)
    except ValueError:
        return ""
    return t.strftime("%I:%M%p").lstrip("0").lower().replace(":00", "")
