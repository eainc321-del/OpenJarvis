"""Glucose statistics as plain functions (no I/O), tested against known values.

Readings are ``(ts, mg)`` pairs: ``ts`` in UTC epoch seconds, ``mg`` in
mg/dL (what the sensors report). Everything shown to the owner is in mmol/L.

**Time-weighted.** Each reading counts for the time until the next one, at
most ``MAX_GAP`` (15 minutes, the sensor's history interval). With evenly
spaced 15-minute history, as in a LibreView export, this is the same as
counting readings, which is how LibreView works out time in range. With
minute-by-minute live readings mixed in, it stops the busy stretches from
counting for more than they should, and a gap in the data counts for
nothing.

Bands (international consensus, the same as LibreView): very low < 3.0,
low 3.0–3.8, in range 3.9–10.0, high 10.1–13.9, very high > 13.9 mmol/L.
The owner can change the target range; the very low and very high lines
stay where they are.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from typing import Iterable, Optional, Sequence

MG_PER_MMOL = 18.0
MAX_GAP = 15 * 60  # seconds: one reading counts for at most this long

Reading = tuple[int, int]  # (UTC epoch seconds, mg/dL)


def to_mmol(mg: float) -> float:
    return round(float(mg) / MG_PER_MMOL, 1)


def to_mg(mmol: float) -> int:
    return int(round(float(mmol) * MG_PER_MMOL))


@dataclass(frozen=True)
class Range:
    low: int = 70  # 3.9 mmol/L
    high: int = 180  # 10.0 mmol/L
    very_low: int = 54  # 3.0 mmol/L
    very_high: int = 250  # 13.9 mmol/L

    @classmethod
    def from_mmol(cls, low: float, high: float) -> "Range":
        lo, hi = to_mg(low), to_mg(high)
        if not 54 <= lo < hi <= 300:
            raise ValueError("The range must be between 3.0 and 16.7 mmol/L.")
        return cls(lo, hi)


# -- the basics -----------------------------------------------------------------


def clean(readings: Iterable[Reading]) -> list[Reading]:
    """Sorted, one per timestamp, plausible values only (20–600 mg/dL)."""
    seen: dict[int, int] = {}
    for ts, mg in readings:
        if 20 <= mg <= 600:
            seen[int(ts)] = int(mg)
    return sorted(seen.items())


def weights(rs: Sequence[Reading]) -> list[float]:
    """Seconds each reading stands for (see the module notes)."""
    n = len(rs)
    if n == 0:
        return []
    if n == 1:
        return [float(MAX_GAP)]
    out = [float(min(rs[i + 1][0] - rs[i][0], MAX_GAP)) for i in range(n - 1)]
    out.append(float(min(rs[-1][0] - rs[-2][0], MAX_GAP)) or float(MAX_GAP))
    return out


def window(rs: Sequence[Reading], start: float, end: float) -> list[Reading]:
    return [r for r in rs if start <= r[0] < end]


def summary(
    rs: Sequence[Reading],
    rng: Range = Range(),
    start: Optional[float] = None,
    end: Optional[float] = None,
) -> Optional[dict]:
    """Average, spread, GMI and time in each band; None without readings."""
    rs = clean(rs)
    if start is not None and end is not None:
        rs = window(rs, start, end)
    if not rs:
        return None
    w = weights(rs)
    total = sum(w)
    mean = sum(mg * wi for (_, mg), wi in zip(rs, w)) / total
    var = sum(wi * (mg - mean) ** 2 for (_, mg), wi in zip(rs, w)) / total
    sd = math.sqrt(var)

    def share(test) -> float:
        return round(100 * sum(wi for (_, mg), wi in zip(rs, w) if test(mg)) / total, 1)

    very_low = share(lambda v: v < rng.very_low)
    low = share(lambda v: rng.very_low <= v < rng.low)
    in_range = share(lambda v: rng.low <= v <= rng.high)
    high = share(lambda v: rng.high < v <= rng.very_high)
    very_high = share(lambda v: v > rng.very_high)
    out = {
        "readings": len(rs),
        "hours": round(total / 3600, 1),
        "first": rs[0][0],
        "last": rs[-1][0],
        "mean_mg": round(mean, 1),
        "mean": round(mean / MG_PER_MMOL, 1),
        "sd": round(sd / MG_PER_MMOL, 1),
        "cv": round(100 * sd / mean, 1) if mean else 0.0,
        # Glucose management indicator (Bergenstal et al., 2018).
        "gmi": round(3.31 + 0.02392 * mean, 1),
        "very_low": very_low,
        "low": low,
        "in_range": in_range,
        "high": high,
        "very_high": very_high,
        "below": round(very_low + low, 1),
        "above": round(high + very_high, 1),
        "min": to_mmol(min(mg for _, mg in rs)),
        "max": to_mmol(max(mg for _, mg in rs)),
        "range": [to_mmol(rng.low), to_mmol(rng.high)],
    }
    if start is not None and end is not None and end > start:
        out["coverage"] = round(min(100.0, 100 * total / (end - start)), 1)
    return out


def episodes(rs: Sequence[Reading], test, min_minutes: int = 15) -> list[dict]:
    """Stretches where ``test(mg)`` holds for at least ``min_minutes``."""
    rs = clean(rs)
    w = weights(rs)
    out: list[dict] = []
    run: list[int] = []

    def close() -> None:
        if not run:
            return
        first, last = run[0], run[-1]
        seconds = rs[last][0] - rs[first][0] + w[last]
        if seconds >= min_minutes * 60:
            values = [rs[i][1] for i in run]
            out.append(
                {
                    "start": rs[first][0],
                    "end": rs[last][0] + int(w[last]),
                    "minutes": int(seconds // 60),
                    "lowest": to_mmol(min(values)),
                    "highest": to_mmol(max(values)),
                }
            )

    for i, (ts, mg) in enumerate(rs):
        if test(mg) and (not run or ts - rs[run[-1]][0] <= MAX_GAP):
            run.append(i)
            continue
        close()
        run = [i] if test(mg) else []
    close()
    return out


def slope(rs: Sequence[Reading], now: float, minutes: int = 15) -> Optional[float]:
    """mg/dL per minute over the last few minutes (least squares), or None."""
    pts = [r for r in clean(rs) if now - minutes * 60 <= r[0] <= now]
    if len(pts) < 2 or pts[-1][0] - pts[0][0] < 5 * 60:
        return None
    xs = [(t - pts[0][0]) / 60 for t, _ in pts]
    ys = [float(v) for _, v in pts]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    den = sum((x - mx) ** 2 for x in xs)
    if not den:
        return None
    return round(sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den, 2)


# -- trends -------------------------------------------------------------------------

TRENDS = {
    "falling_fast": ("⇊", "falling quickly"),
    "falling": ("↓", "falling"),
    "falling_slow": ("↘", "falling slowly"),
    "steady": ("→", "steady"),
    "rising_slow": ("↗", "rising slowly"),
    "rising": ("↑", "rising"),
    "rising_fast": ("⇈", "rising quickly"),
}


def trend_from_slope(per_min: Optional[float]) -> str:
    """Abbott's bands: over 2 mg/dL a minute is quick, 1–2 is moving."""
    if per_min is None:
        return ""
    if per_min <= -2:
        return "falling_fast"
    if per_min <= -1:
        return "falling"
    if per_min >= 2:
        return "rising_fast"
    if per_min >= 1:
        return "rising"
    return "steady"


# -- days and graphs ---------------------------------------------------------------


def local(ts: float, tz: Optional[tzinfo] = None) -> datetime:
    return datetime.fromtimestamp(ts, tz) if tz else datetime.fromtimestamp(ts)


def day_bounds(day: date, tz: Optional[tzinfo] = None) -> tuple[float, float]:
    start = datetime.combine(day, datetime.min.time(), tz)
    if tz is None:
        start = start.astimezone()
    return start.timestamp(), (start + timedelta(days=1)).timestamp()


def series(rs: Sequence[Reading], start: float, end: float) -> list[dict]:
    return [{"t": ts, "v": to_mmol(mg)} for ts, mg in window(clean(rs), start, end)]


def overlay(
    rs: Sequence[Reading], days: Sequence[date], tz: Optional[tzinfo] = None
) -> list[dict]:
    """Each day on a 24-hour axis (minute of the day), to compare days."""
    rs = clean(rs)
    out = []
    for d in days:
        a, b = day_bounds(d, tz)
        pts = []
        for ts, mg in window(rs, a, b):
            t = local(ts, tz)
            pts.append({"m": t.hour * 60 + t.minute, "v": to_mmol(mg)})
        out.append({"day": d.isoformat(), "points": pts})
    return out


# -- patterns -----------------------------------------------------------------------


def _nearest(rs: Sequence[Reading], ts: float, within: int = 20 * 60) -> Optional[int]:
    best = None
    for t, mg in rs:
        d = abs(t - ts)
        if d <= within and (best is None or d < best[0]):
            best = (d, mg)
    return None if best is None else best[1]


def overnight(
    rs: Sequence[Reading],
    rng: Range,
    days: Sequence[date],
    tz: Optional[tzinfo] = None,
) -> list[dict]:
    """Midnight to 6am of each day: lowest, highest, lows and highs."""
    rs = clean(rs)
    out = []
    for d in days:
        a, _ = day_bounds(d, tz)
        night = window(rs, a, a + 6 * 3600)
        if len(night) < 4:
            continue
        lows = episodes(night, lambda v: v < rng.low)
        highs = episodes(night, lambda v: v > rng.high)
        out.append(
            {
                "day": d.isoformat(),
                "lowest": to_mmol(min(v for _, v in night)),
                "highest": to_mmol(max(v for _, v in night)),
                "lows": len(lows),
                "highs": len(highs),
                "low_at": [local(e["start"], tz).strftime("%H:%M") for e in lows],
            }
        )
    return out


def meals(rs: Sequence[Reading], logs: Sequence[dict]) -> list[dict]:
    """How far glucose rose in the 3 hours after each logged meal."""
    rs = clean(rs)
    out = []
    for m in logs:
        if m.get("kind") != "meal":
            continue
        ts = int(m["ts"])
        start = _nearest(rs, ts)
        after = window(rs, ts + 1, ts + 3 * 3600 + 1)
        if start is None or len(after) < 3:
            continue
        peak_ts, peak = max(after, key=lambda r: r[1])
        out.append(
            {
                "id": m.get("id"),
                "ts": ts,
                "what": m.get("text") or "",
                "carbs": m.get("carbs"),
                "start": to_mmol(start),
                "peak": to_mmol(peak),
                "rise": round((peak - start) / MG_PER_MMOL, 1),
                "minutes_to_peak": int((peak_ts - ts) // 60),
            }
        )
    return out


EXERCISE_AFTER = 4 * 3600


def exercise(rs: Sequence[Reading], logs: Sequence[dict], rng: Range) -> list[dict]:
    """Glucose during each logged session and in the 4 hours after it."""
    rs = clean(rs)
    out = []
    for s in logs:
        if s.get("kind") != "exercise":
            continue
        ts = int(s["ts"])
        end = ts + int(s.get("minutes") or 60) * 60
        during = window(rs, ts, end + 1)
        after = window(rs, end + 1, end + EXERCISE_AFTER)
        start_v, end_v = _nearest(rs, ts), _nearest(rs, end)
        row = {
            "id": s.get("id"),
            "ts": ts,
            "activity": s.get("activity") or "exercise",
            "minutes": int(s.get("minutes") or 60),
            "start": to_mmol(start_v) if start_v is not None else None,
            "end": to_mmol(end_v) if end_v is not None else None,
            "change": round((end_v - start_v) / MG_PER_MMOL, 1)
            if start_v is not None and end_v is not None
            else None,
            "lowest_during": to_mmol(min(v for _, v in during)) if during else None,
            "lowest_after": to_mmol(min(v for _, v in after)) if after else None,
            "lows_after": len(episodes(after, lambda v: v < rng.low)),
            "lows_during": len(episodes(during, lambda v: v < rng.low)),
            "has_data": bool(during or after),
        }
        out.append(row)
    return out


def by_activity(sessions: Sequence[dict]) -> list[dict]:
    """Averages per activity (boxing, weightlifting, ...)."""
    groups: dict[str, list[dict]] = {}
    for s in sessions:
        if s["has_data"]:
            groups.setdefault(s["activity"], []).append(s)
    out = []
    for name, items in sorted(groups.items()):
        changes = [s["change"] for s in items if s["change"] is not None]
        lows_after = [s["lowest_after"] for s in items if s["lowest_after"] is not None]
        out.append(
            {
                "activity": name,
                "sessions": len(items),
                "average_change": round(sum(changes) / len(changes), 1)
                if changes
                else None,
                "lowest_after": min(lows_after) if lows_after else None,
                "lows": sum(s["lows_during"] + s["lows_after"] for s in items),
            }
        )
    return out


def training_days(
    rs: Sequence[Reading],
    logs: Sequence[dict],
    rng: Range,
    days: Sequence[date],
    tz: Optional[tzinfo] = None,
) -> dict:
    """Time in range on days with a logged session against days without."""
    trained = {
        local(int(s["ts"]), tz).date() for s in logs if s.get("kind") == "exercise"
    }
    rs = clean(rs)
    groups: dict[str, list[Reading]] = {"training": [], "rest": []}
    count = {"training": 0, "rest": 0}
    for d in days:
        a, b = day_bounds(d, tz)
        part = window(rs, a, b)
        if not part:
            continue
        key = "training" if d in trained else "rest"
        groups[key] += part
        count[key] += 1
    out = {}
    for key, part in groups.items():
        s = summary(part, rng)
        out[key] = {
            "days": count[key],
            "in_range": s["in_range"] if s else None,
            "below": s["below"] if s else None,
            "mean": s["mean"] if s else None,
        }
    return out
