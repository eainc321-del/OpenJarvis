"""YouTube Data API v3: search, video numbers and channel sizes, read-only.

Uses the owner's own free API key. The free quota is 10,000 units a day
(a search costs 100, reading videos or channels costs 1); ALFRED counts what
it spends per Pacific day and stops before the limit.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

import httpx

API = "https://www.googleapis.com/youtube/v3/"
TIMEOUT = 20.0
DAILY_UNITS = 10_000
STOP_AT = 9_500
COST = {"search": 100, "videos": 1, "channels": 1}


class YouTubeError(RuntimeError):
    pass


def pacific_day(now: datetime) -> str:
    """YouTube's quota resets at midnight Pacific time (UTC-8, or -7 in summer)."""
    utc = now.astimezone(timezone.utc) if now.tzinfo else now
    return (utc - timedelta(hours=8)).date().isoformat()


def seconds(duration: str) -> Optional[int]:
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", duration or "")
    if not m or not any(m.groups()):
        return None
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


class YouTube:
    def __init__(
        self,
        key: str,
        spend: Callable[[int], None],
        left: Callable[[], int],
        transport: Optional[httpx.BaseTransport] = None,
    ) -> None:
        self.key = key
        self.spend = spend
        self.left = left
        self._http = httpx.Client(timeout=TIMEOUT, transport=transport)

    def _get(self, path: str, **params: Any) -> dict:
        from openjarvis.modules.integrations import HEALTH

        cost = COST[path]
        if self.left() < cost:
            raise YouTubeError(
                "Today's free YouTube quota is nearly used up; it resets at "
                "midnight Pacific time."
            )
        try:
            r = self._http.get(API + path, params={**params, "key": self.key})
        except httpx.HTTPError as exc:
            HEALTH.failed("youtube", f"Couldn't reach YouTube ({exc}).")
            raise YouTubeError(f"Couldn't reach YouTube ({exc}).") from exc
        self.spend(cost)
        if r.status_code >= 400:
            reason = ""
            try:
                reason = r.json()["error"]["errors"][0]["reason"]
            except (ValueError, KeyError, IndexError, TypeError):
                pass
            if reason in ("quotaExceeded", "dailyLimitExceeded"):
                msg = "YouTube says today's quota is used up (resets midnight Pacific)."
                HEALTH.failed("youtube", "Too many requests: " + msg)
            elif r.status_code in (400, 403) and (
                "key" in reason.lower()
                or reason in ("forbidden", "accessNotConfigured")
            ):
                msg = "YouTube didn't accept the key (is YouTube Data API v3 enabled?)."
                HEALTH.failed("youtube", msg)
            else:
                msg = f"YouTube answered with an error ({r.status_code})."
                HEALTH.failed("youtube", msg)
            raise YouTubeError(msg)
        HEALTH.ok("youtube")
        try:
            return r.json()
        except ValueError as exc:
            raise YouTubeError("YouTube sent something unreadable.") from exc

    def search(
        self, query: str, days: int = 30, region: str = "", limit: int = 15
    ) -> list[str]:
        """Video ids for a search, most viewed first, posted in the last ``days``."""
        after = (datetime.now(timezone.utc) - timedelta(days=days)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        params: dict[str, Any] = {
            "part": "id",
            "q": query[:100],
            "type": "video",
            "order": "viewCount",
            "publishedAfter": after,
            "maxResults": max(1, min(limit, 25)),
        }
        if region:
            params["regionCode"] = region.upper()[:2]
        data = self._get("search", **params)
        return [
            i["id"]["videoId"]
            for i in data.get("items", [])
            if isinstance(i.get("id"), dict) and i["id"].get("videoId")
        ]

    def videos(self, ids: list[str]) -> list[dict]:
        if not ids:
            return []
        data = self._get(
            "videos", part="snippet,statistics,contentDetails", id=",".join(ids[:50])
        )
        out = []
        for v in data.get("items", []):
            sn, st = v.get("snippet", {}), v.get("statistics", {})

            def n(k: str) -> Optional[int]:
                return int(st[k]) if str(st.get(k, "")).isdigit() else None

            out.append(
                {
                    "platform": "YouTube",
                    "external_id": v["id"],
                    "url": f"https://www.youtube.com/watch?v={v['id']}",
                    "title": sn.get("title", "")[:300],
                    "description": sn.get("description", "")[:2000],
                    "tags": (sn.get("tags") or [])[:20],
                    "creator": sn.get("channelTitle", "")[:120],
                    "channel_id": sn.get("channelId", ""),
                    "posted": (sn.get("publishedAt") or "")[:10],
                    "views": n("viewCount"),
                    "likes": n("likeCount"),  # hidden by some creators
                    "comments": n("commentCount"),
                    "shares": None,  # YouTube doesn't publish shares
                    "length_s": seconds(
                        (v.get("contentDetails") or {}).get("duration", "")
                    ),
                }
            )
        return out

    def subscribers(self, channel_ids: list[str]) -> dict[str, Optional[int]]:
        ids = sorted({c for c in channel_ids if c})[:50]
        if not ids:
            return {}
        data = self._get("channels", part="statistics", id=",".join(ids))
        out: dict[str, Optional[int]] = {}
        for c in data.get("items", []):
            st = c.get("statistics", {})
            hidden = st.get("hiddenSubscriberCount")
            sc = st.get("subscriberCount")
            out[c["id"]] = None if hidden or not str(sc or "").isdigit() else int(sc)
        return out
