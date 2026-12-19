"""A transparent opportunity score for a video, from numbers that were read.

Every part is shown with its weight and its own 0-100 value. A part whose
numbers weren't read is left out and the others are scaled up to fill its
weight; the result says which parts were missing. Nothing is estimated.
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime
from typing import Optional

WEIGHTS = {
    "outperformance": 0.30,  # views compared with the creator's followers
    "velocity": 0.20,  # views per day since posting
    "engagement": 0.20,  # likes, comments and shares per view
    "recency": 0.10,  # how new it is
    "fit": 0.20,  # how well it matches the brand's topics
}

LABELS = {
    "outperformance": "Views vs followers",
    "velocity": "Views per day",
    "engagement": "Engagement per view",
    "recency": "How new",
    "fit": "Fits the brand",
}


def _num(v) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f >= 0 and f == f else None


def _day(v) -> Optional[date]:
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(str(v)[:10])
        except ValueError:
            return None


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 2}


def fit(video: dict, topics: list[str]) -> Optional[float]:
    """Share of the brand's topics the video's title, tags or notes mention."""
    topics = [t for t in topics if words(t)]
    if not topics:
        return None
    have = words(
        " ".join(
            [
                video.get("title") or "",
                video.get("description") or "",
                " ".join(video.get("tags") or []),
                video.get("notes") or "",
            ]
        )
    )
    hit = sum(
        1 for t in topics if words(t) <= have or (words(t) & have and len(words(t)) > 1)
    )
    return min(1.0, hit / min(len(topics), 3))


def score(video: dict, topics: list[str], today: date) -> dict:
    views = _num(video.get("views"))
    followers = _num(video.get("followers"))
    posted = _day(video.get("posted"))
    read = _day(video.get("read_at")) or today
    parts: dict[str, Optional[float]] = {k: None for k in WEIGHTS}
    shown: dict[str, str] = {}
    if views is not None and followers:
        ratio = views / followers
        parts["outperformance"] = min(1.0, math.log10(1 + ratio) / math.log10(11))
        shown["outperformance"] = f"{ratio:.1f}× followers"
    if views is not None and posted:
        days = max(1, (read - posted).days)
        per_day = views / days
        parts["velocity"] = min(1.0, math.log10(1 + per_day) / 5)  # 100k/day = full
        shown["velocity"] = f"{per_day:,.0f} a day over {days} day{'s' * (days != 1)}"
    eng = [_num(video.get(k)) for k in ("likes", "comments", "shares")]
    if views and any(e is not None for e in eng):
        rate = sum(e or 0 for e in eng) / views
        parts["engagement"] = min(1.0, rate / 0.10)  # 10% = full
        shown["engagement"] = f"{rate * 100:.1f}% of views"
    if posted:
        age = max(0, (today - posted).days)
        parts["recency"] = max(0.0, 1 - age / 60)
        shown["recency"] = f"posted {age} day{'s' * (age != 1)} ago"
    f = fit(video, topics)
    if f is not None:
        parts["fit"] = f
        shown["fit"] = f"{round(f * 100)}% of the brand's topics"
    have = {k: v for k, v in parts.items() if v is not None}
    total_w = sum(WEIGHTS[k] for k in have)
    value = (
        round(sum(WEIGHTS[k] * v for k, v in have.items()) / total_w * 100)
        if total_w
        else None
    )
    return {
        "score": value,
        "parts": [
            {
                "id": k,
                "label": LABELS[k],
                "weight": round(WEIGHTS[k] * 100),
                "value": None if parts[k] is None else round(parts[k] * 100),
                "shown": shown.get(k, "not read"),
            }
            for k in WEIGHTS
        ],
        "missing": [LABELS[k] for k, v in parts.items() if v is None],
        "how": "Each part is 0-100 and weighted; parts not read are left out "
        "and the rest scaled to fill. Based on numbers as read on "
        f"{read.isoformat()}, not a prediction.",
    }
