"""Where glucose readings come from. All of them are read-only.

- **LibreLinkUp**: the app Abbott made for family members to follow a
  FreeStyle Libre user. ALFRED signs in as a follower with the owner's own
  LibreLinkUp login and reads the latest reading and about 12 hours of
  history. It is *unofficial*: Abbott doesn't publish this interface and can
  change or block it at any time. ALFRED asks at most once a minute.
- **Nightscout**: the owner's own Nightscout site, with a read-only token.
- **LibreView CSV**: the history export from LibreView (the owner downloads
  it), for months of history.

Every source returns rows of ``{ts, mg, kind, source, trend?}``.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import threading
import time
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urlparse

import httpx

TIMEOUT = 20.0


class SourceError(RuntimeError):
    pass


def _json(r: httpx.Response, who: str) -> Any:
    try:
        return r.json()
    except ValueError as exc:
        raise SourceError(f"{who} sent something unexpected.") from exc


# -- LibreLinkUp ------------------------------------------------------------------

LLU_BASE = "https://api.libreview.io"
LLU_VERSION = "4.16.0"
LLU_TRENDS = {
    1: "falling_fast",
    2: "falling",
    3: "steady",
    4: "rising",
    5: "rising_fast",
}
_REGION = re.compile(r"^[a-z]{2,4}\d?$")


def llu_time(value: str) -> int:
    """'12/17/2026 9:38:00 PM' (UTC, the sensor's factory clock) to epoch."""
    try:
        dt = datetime.strptime(value.strip(), "%m/%d/%Y %I:%M:%S %p")
    except (AttributeError, ValueError) as exc:
        raise SourceError(f"Unexpected LibreLinkUp time {value!r}.") from exc
    return int(dt.replace(tzinfo=timezone.utc).timestamp())


class LibreLinkUp:
    name = "librelinkup"

    def __init__(
        self,
        email: str,
        password: str,
        region: str = "",
        transport: Optional[httpx.BaseTransport] = None,
    ) -> None:
        self.email = email.strip()
        self.password = password
        self.base = f"https://api-{region}.libreview.io" if region else LLU_BASE
        self._http = httpx.Client(timeout=TIMEOUT, transport=transport)
        self._token = ""
        self._expires = 0.0
        self._account = ""
        self._lock = threading.Lock()

    def _headers(self) -> dict:
        h = {
            "product": "llu.android",
            "version": LLU_VERSION,
            "accept": "application/json",
            "content-type": "application/json",
            "cache-control": "no-cache",
        }
        if self._token:
            h["authorization"] = f"Bearer {self._token}"
            h["account-id"] = self._account
        return h

    def _post(self, path: str, body: dict) -> dict:
        try:
            r = self._http.post(self.base + path, json=body, headers=self._headers())
        except httpx.HTTPError as exc:
            raise SourceError(f"Couldn't reach LibreLinkUp: {exc}") from exc
        return self._check(r)

    def _get(self, path: str) -> dict:
        self.login()
        try:
            r = self._http.get(self.base + path, headers=self._headers())
        except httpx.HTTPError as exc:
            raise SourceError(f"Couldn't reach LibreLinkUp: {exc}") from exc
        if r.status_code == 401:
            self._token = ""
            self.login()
            r = self._http.get(self.base + path, headers=self._headers())
        return self._check(r)

    def _check(self, r: httpx.Response) -> dict:
        if r.status_code == 429:
            raise SourceError(
                "LibreLinkUp says too many requests. ALFRED will try again shortly."
            )
        if r.status_code in (401, 403):
            raise SourceError("LibreLinkUp refused the login (invalid or expired).")
        if r.status_code >= 400:
            raise SourceError(f"LibreLinkUp answered {r.status_code}.")
        return _json(r, "LibreLinkUp")

    def login(self) -> None:
        with self._lock:
            if self._token and time.time() < self._expires - 60:
                return
            self._token = ""
            for _ in range(2):  # a second time after a region redirect
                data = self._post(
                    "/llu/auth/login", {"email": self.email, "password": self.password}
                )
                status = data.get("status")
                body = data.get("data") or {}
                if status == 2:
                    raise SourceError(
                        "LibreLinkUp refused the email or password (invalid login)."
                    )
                if status == 4:
                    raise SourceError(
                        "LibreLinkUp wants you to accept its terms first: open the "
                        "LibreLinkUp app, sign in, accept, then try again."
                    )
                if body.get("redirect") and body.get("region"):
                    region = str(body["region"]).lower()
                    if not _REGION.match(region):
                        raise SourceError("LibreLinkUp sent an unexpected region.")
                    self.base = f"https://api-{region}.libreview.io"
                    continue
                ticket = body.get("authTicket") or {}
                user = body.get("user") or {}
                if not ticket.get("token") or not user.get("id"):
                    raise SourceError("LibreLinkUp's sign-in answer was incomplete.")
                self._token = ticket["token"]
                self._expires = float(ticket.get("expires") or time.time() + 3600)
                self._account = hashlib.sha256(str(user["id"]).encode()).hexdigest()
                return
            raise SourceError("LibreLinkUp kept redirecting the sign-in.")

    def connections(self) -> list[dict]:
        data = self._get("/llu/connections").get("data") or []
        return [
            {
                "id": c.get("patientId"),
                "name": " ".join(
                    x for x in (c.get("firstName"), c.get("lastName")) if x
                ).strip(),
            }
            for c in data
            if c.get("patientId")
        ]

    def readings(self, patient: str = "") -> list[dict]:
        if not patient:
            found = self.connections()
            if not found:
                raise SourceError(
                    "This LibreLinkUp login follows nobody yet. In the Libre app, "
                    "share your readings with it (Connected apps, LibreLinkUp)."
                )
            patient = found[0]["id"]
        if not re.fullmatch(r"[A-Za-z0-9-]{8,64}", patient):
            raise SourceError("Unexpected LibreLinkUp patient id.")
        data = self._get(f"/llu/connections/{patient}/graph").get("data") or {}
        rows: list[dict] = []
        for p in data.get("graphData") or []:
            if p.get("ValueInMgPerDl") is None or not p.get("FactoryTimestamp"):
                continue
            rows.append(
                {
                    "ts": llu_time(p["FactoryTimestamp"]),
                    "mg": int(p["ValueInMgPerDl"]),
                    "kind": "history",
                    "source": self.name,
                }
            )
        now = (data.get("connection") or {}).get("glucoseMeasurement") or {}
        if now.get("ValueInMgPerDl") is not None and now.get("FactoryTimestamp"):
            rows.append(
                {
                    "ts": llu_time(now["FactoryTimestamp"]),
                    "mg": int(now["ValueInMgPerDl"]),
                    "kind": "live",
                    "source": self.name,
                    "trend": LLU_TRENDS.get(now.get("TrendArrow"), ""),
                }
            )
        return rows


# -- Nightscout ---------------------------------------------------------------------

NS_TRENDS = {
    "DoubleDown": "falling_fast",
    "SingleDown": "falling",
    "FortyFiveDown": "falling_slow",
    "Flat": "steady",
    "FortyFiveUp": "rising_slow",
    "SingleUp": "rising",
    "DoubleUp": "rising_fast",
}


def check_url(url: str) -> str:
    url = url.strip().rstrip("/")
    u = urlparse(url)
    if u.scheme != "https" or not u.hostname:
        raise SourceError("Use your Nightscout site's https:// address.")
    if u.query or u.fragment or u.username:
        raise SourceError("Give the site's address only, without a token in it.")
    return url


class Nightscout:
    name = "nightscout"

    def __init__(
        self, url: str, token: str, transport: Optional[httpx.BaseTransport] = None
    ) -> None:
        self.url = check_url(url)
        self.token = token.strip()
        self._http = httpx.Client(timeout=TIMEOUT, transport=transport)

    def _get(self, path: str, params: dict) -> Any:
        if self.token:
            params = {**params, "token": self.token}
        try:
            r = self._http.get(self.url + path, params=params)
        except httpx.HTTPError as exc:
            raise SourceError(f"Couldn't reach Nightscout: {exc}") from exc
        if r.status_code in (401, 403):
            raise SourceError("Nightscout refused the token (invalid).")
        if r.status_code >= 400:
            raise SourceError(f"Nightscout answered {r.status_code}.")
        return _json(r, "Nightscout")

    def readings(self, since: float = 0, count: int = 2000) -> list[dict]:
        params: dict = {"count": count}
        if since:
            params["find[date][$gte]"] = int(since * 1000)
        data = self._get("/api/v1/entries/sgv.json", params)
        rows = []
        for e in data if isinstance(data, list) else []:
            if e.get("sgv") is None or e.get("date") is None:
                continue
            rows.append(
                {
                    "ts": int(e["date"]) // 1000,
                    "mg": int(e["sgv"]),
                    "kind": "history",
                    "source": self.name,
                    "trend": NS_TRENDS.get(e.get("direction") or "", ""),
                }
            )
        if rows:
            newest = max(rows, key=lambda r: r["ts"])
            newest["kind"] = "live"
        return rows


# -- LibreView export ---------------------------------------------------------------


def _parse_time(value: str, order: str) -> datetime:
    value = value.strip()
    fmts = {
        "ymd": ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M"),
        "mdy": (
            "%m-%d-%Y %H:%M",
            "%m-%d-%Y %I:%M %p",
            "%m/%d/%Y %H:%M",
            "%m/%d/%Y %I:%M %p",
        ),
        "dmy": (
            "%d-%m-%Y %H:%M",
            "%d-%m-%Y %I:%M %p",
            "%d/%m/%Y %H:%M",
            "%d/%m/%Y %I:%M %p",
            "%d.%m.%Y %H:%M",
        ),
    }[order]
    for f in fmts:
        try:
            return datetime.strptime(value, f)
        except ValueError:
            continue
    raise SourceError(f"Unexpected date {value!r} in the export.")


def _date_order(stamps: list[str]) -> str:
    """Work out whether dates are month-first or day-first."""
    firsts, seconds = set(), set()
    for s in stamps:
        m = re.match(r"\s*(\d{1,4})[-/.](\d{1,2})[-/.](\d{1,4})", s)
        if not m:
            continue
        if len(m.group(1)) == 4:
            return "ymd"
        firsts.add(int(m.group(1)))
        seconds.add(int(m.group(2)))
    if any(v > 12 for v in firsts):
        return "dmy"
    if any(v > 12 for v in seconds):
        return "mdy"
    return ""


def _num(value: str) -> Optional[float]:
    value = (value or "").strip().replace(",", ".")
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        return None


def libreview_csv(text: str, order: str = "") -> dict:
    """Readings and logged food and insulin from a LibreView export.

    Times in the export are the sensor's local time. Returns
    ``{readings, logs, order, unit}``; raises when the file isn't one.
    """
    from openjarvis.modules.health.stats import MG_PER_MMOL

    lines = text.lstrip("\ufeff").splitlines()
    header_at = next(
        (i for i, line in enumerate(lines[:5]) if "Device Timestamp" in line), None
    )
    if header_at is None:
        raise SourceError(
            "This isn't a LibreView glucose export (no 'Device Timestamp' column)."
        )
    rows = list(csv.DictReader(io.StringIO("\n".join(lines[header_at:]))))
    if not rows:
        raise SourceError("The export has no rows.")
    cols = rows[0].keys()
    hist = next((c for c in cols if c and c.startswith("Historic Glucose")), None)
    scan = next((c for c in cols if c and c.startswith("Scan Glucose")), None)
    if hist is None:
        raise SourceError("The export has no 'Historic Glucose' column.")
    unit = "mmol" if "mmol" in hist else "mg"
    order = order or _date_order([r.get("Device Timestamp", "") for r in rows])
    if order not in ("ymd", "mdy", "dmy"):
        raise SourceError(
            "Can't tell whether dates are month-first or day-first: choose one."
        )

    def mg(v: Optional[float]) -> Optional[int]:
        if v is None:
            return None
        return int(round(v * MG_PER_MMOL)) if unit == "mmol" else int(round(v))

    readings, logs = [], []
    for r in rows:
        stamp = r.get("Device Timestamp") or ""
        if not stamp.strip():
            continue
        ts = int(_parse_time(stamp, order).astimezone().timestamp())
        kind = (r.get("Record Type") or "").strip()
        if kind == "0":
            v = mg(_num(r.get(hist, "")))
            if v is not None:
                readings.append(
                    {"ts": ts, "mg": v, "kind": "history", "source": "libreview"}
                )
        elif kind == "1" and scan:
            v = mg(_num(r.get(scan, "")))
            if v is not None:
                readings.append(
                    {"ts": ts, "mg": v, "kind": "scan", "source": "libreview"}
                )
        elif kind == "5":
            carbs = _num(r.get("Carbohydrates (grams)", ""))
            if carbs is not None:
                logs.append(
                    {
                        "ts": ts,
                        "kind": "meal",
                        "carbs": carbs,
                        "text": "",
                        "source": "libreview",
                    }
                )
        elif kind == "4":
            for col, what in (
                ("Rapid-Acting Insulin (units)", "rapid"),
                ("Long-Acting Insulin Value (units)", "long"),
                ("Long-Acting Insulin (units)", "long"),
            ):
                units = _num(r.get(col, ""))
                if units is not None:
                    logs.append(
                        {
                            "ts": ts,
                            "kind": "insulin",
                            "units": units,
                            "insulin": what,
                            "source": "libreview",
                        }
                    )
    return {"readings": readings, "logs": logs, "order": order, "unit": unit}
