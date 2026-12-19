"""Technical indicators on daily prices: pure functions, no data fetching.

These describe what prices have done. They are analysis, not prediction: the
page and Alfred say so wherever they appear.

Conventions (the common ones, so figures match charting sites):
- SMA: simple average of the last n closes.
- EMA: weight 2 / (n + 1), started from the first close (pandas ``ewm(span=n,
  adjust=False)``).
- RSI: Wilder's smoothing (``ewm(alpha=1/n, adjust=False)`` of gains and
  losses), 14 days by default; the first n values are left empty.
- MACD: EMA 12 − EMA 26, signal EMA 9 of that, histogram the difference.
- Volatility: standard deviation of daily log returns over n days, times
  √252 (stocks) or √365 (crypto, which trades every day), as a percentage.
- ATR: Wilder's average of the true range.
- Support and resistance: price levels where several swing lows or highs
  cluster (within ``tolerance``), strongest first.
"""

from __future__ import annotations

import math
from typing import Optional, Sequence

Series = list[Optional[float]]


def sma(values: Sequence[float], n: int) -> Series:
    out: Series = [None] * len(values)
    total = 0.0
    for i, v in enumerate(values):
        total += v
        if i >= n:
            total -= values[i - n]
        if i >= n - 1:
            out[i] = total / n
    return out


def ema(values: Sequence[float], n: int) -> Series:
    if not values:
        return []
    k = 2 / (n + 1)
    out: Series = [float(values[0])]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1 - k))  # type: ignore[operator]
    return out


def _wilder(values: Sequence[float], n: int) -> list[float]:
    a = 1 / n
    out = [float(values[0])]
    for v in values[1:]:
        out.append(a * v + (1 - a) * out[-1])
    return out


def rsi(closes: Sequence[float], n: int = 14) -> Series:
    if len(closes) < 2:
        return [None] * len(closes)
    gains = [0.0]
    losses = [0.0]
    for a, b in zip(closes, closes[1:]):
        d = b - a
        gains.append(max(d, 0.0))
        losses.append(max(-d, 0.0))
    # Start from the first real change, as pandas does with a NaN first diff.
    g = [None] + _wilder(gains[1:], n)
    loss = [None] + _wilder(losses[1:], n)
    out: Series = [None] * len(closes)
    for i in range(n, len(closes)):
        gi, li = g[i], loss[i]
        if li == 0:
            out[i] = 100.0 if gi else 50.0
        else:
            out[i] = 100 - 100 / (1 + gi / li)  # type: ignore[operator]
    return out


def macd(
    closes: Sequence[float], fast: int = 12, slow: int = 26, signal: int = 9
) -> dict[str, Series]:
    f = ema(closes, fast)
    s = ema(closes, slow)
    line = [a - b for a, b in zip(f, s)]  # type: ignore[operator]
    sig = ema(line, signal)
    hist = [a - b for a, b in zip(line, sig)]  # type: ignore[operator]
    # The first slow-1 values rest on too little data to show.
    blank = min(len(closes), slow - 1)
    for arr in (line, sig, hist):
        for i in range(blank):
            arr[i] = None
    return {"macd": line, "signal": sig, "hist": hist}


def volatility(
    closes: Sequence[float], n: int = 30, days: int = 252
) -> Optional[float]:
    """Annualised volatility (%) of the last n daily returns."""
    if len(closes) < n + 1:
        return None
    rets = [math.log(b / a) for a, b in zip(closes[-n - 1 :], closes[-n:]) if a > 0]
    if len(rets) < 2:
        return None
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return math.sqrt(var) * math.sqrt(days) * 100


def atr(
    highs: Sequence[float], lows: Sequence[float], closes: Sequence[float], n: int = 14
) -> Series:
    if not closes:
        return []
    tr = [highs[0] - lows[0]]
    for i in range(1, len(closes)):
        tr.append(
            max(
                highs[i] - lows[i],
                abs(highs[i] - closes[i - 1]),
                abs(lows[i] - closes[i - 1]),
            )
        )
    smooth = _wilder(tr, n)
    return [None if i < n - 1 else v for i, v in enumerate(smooth)]


def max_drawdown(closes: Sequence[float]) -> Optional[float]:
    """The largest fall from a peak, as a negative percentage."""
    if not closes:
        return None
    peak = closes[0]
    worst = 0.0
    for c in closes:
        peak = max(peak, c)
        if peak > 0:
            worst = min(worst, (c - peak) / peak)
    return worst * 100


def change(closes: Sequence[float], days: int) -> Optional[float]:
    if len(closes) <= days or not closes[-days - 1]:
        return None
    return (closes[-1] / closes[-days - 1] - 1) * 100


def _swings(values: Sequence[float], width: int, high: bool) -> list[float]:
    out = []
    for i in range(width, len(values) - width):
        window = values[i - width : i + width + 1]
        v = values[i]
        if (high and v == max(window)) or (not high and v == min(window)):
            out.append(v)
    return out


def levels(
    highs: Sequence[float],
    lows: Sequence[float],
    price: float,
    width: int = 5,
    tolerance: float = 0.015,
    keep: int = 3,
) -> dict[str, list[dict]]:
    """Support (below the price) and resistance (above), strongest first.

    A level is the average of swing points within ``tolerance`` of each other;
    ``touches`` is how many swings made it.
    """
    points = sorted(_swings(highs, width, True) + _swings(lows, width, False))
    clusters: list[list[float]] = []
    for p in points:
        if clusters and abs(p - clusters[-1][0]) / clusters[-1][0] <= tolerance:
            clusters[-1].append(p)
        else:
            clusters.append([p])
    found = [
        {"price": sum(c) / len(c), "touches": len(c)} for c in clusters if len(c) >= 2
    ]
    support = [f for f in found if f["price"] < price]
    resistance = [f for f in found if f["price"] > price]

    def rank(items: list[dict]) -> list[dict]:
        items = sorted(items, key=lambda f: (-f["touches"], abs(f["price"] - price)))
        return sorted(items[:keep], key=lambda f: abs(f["price"] - price))

    return {"support": rank(support), "resistance": rank(resistance)}


def last(series: Series) -> Optional[float]:
    for v in reversed(series):
        if v is not None:
            return v
    return None


def summary(
    closes: Sequence[float],
    highs: Optional[Sequence[float]] = None,
    lows: Optional[Sequence[float]] = None,
    trading_days: int = 252,
) -> dict:
    """The figures Alfred quotes, each plain and dated by the caller."""
    if not closes:
        return {}
    price = closes[-1]
    highs = highs or closes
    lows = lows or closes
    s50, s200 = last(sma(closes, 50)), last(sma(closes, 200))
    r = last(rsi(closes))
    m = macd(closes)
    lv = levels(highs, lows, price)
    a = last(atr(highs, lows, closes)) if highs is not closes else None
    year = closes[-trading_days:]
    out = {
        "price": price,
        "sma50": s50,
        "sma200": s200,
        "above_sma50": None if s50 is None else price > s50,
        "above_sma200": None if s200 is None else price > s200,
        "golden_cross": None if s50 is None or s200 is None else s50 > s200,
        "rsi14": r,
        "rsi_zone": None
        if r is None
        else "overbought (above 70)"
        if r > 70
        else "oversold (below 30)"
        if r < 30
        else "neutral (30 to 70)",
        "macd": last(m["macd"]),
        "macd_signal": last(m["signal"]),
        "macd_above_signal": None
        if last(m["macd"]) is None or last(m["signal"]) is None
        else last(m["macd"]) > last(m["signal"]),  # type: ignore[operator]
        "volatility30": volatility(closes, 30, trading_days),
        "atr14": a,
        "max_drawdown_1y": max_drawdown(year),
        "high_1y": max(highs[-trading_days:]),
        "low_1y": min(lows[-trading_days:]),
        "change_1m": change(closes, 21 if trading_days == 252 else 30),
        "change_3m": change(closes, 63 if trading_days == 252 else 90),
        "change_1y": change(closes, trading_days),
        "support": lv["support"],
        "resistance": lv["resistance"],
    }
    return out
