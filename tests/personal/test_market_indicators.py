"""Indicators against pandas (the reference) on made-up prices."""

import math
import random

import pandas as pd
import pytest

from openjarvis.modules.markets import indicators as ind


def prices(n=300, seed=7):
    rnd = random.Random(seed)
    closes, highs, lows = [], [], []
    p = 100.0
    for _ in range(n):
        p *= math.exp(rnd.gauss(0.0004, 0.018))
        closes.append(p)
        highs.append(p * (1 + abs(rnd.gauss(0, 0.008))))
        lows.append(p * (1 - abs(rnd.gauss(0, 0.008))))
    return closes, highs, lows


def same(ours, ref, tol=1e-9):
    assert len(ours) == len(ref)
    for a, b in zip(ours, ref):
        if b is None or (isinstance(b, float) and math.isnan(b)):
            assert a is None
        else:
            assert a == pytest.approx(b, rel=tol, abs=tol)


def test_moving_averages_match_pandas():
    c, _, _ = prices()
    s = pd.Series(c)
    same(ind.sma(c, 50), s.rolling(50).mean().tolist(), 1e-9)
    same(ind.ema(c, 20), s.ewm(span=20, adjust=False).mean().tolist())


def test_rsi_matches_wilder_in_pandas():
    c, _, _ = prices()
    d = pd.Series(c).diff()
    g = d.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    loss = (-d.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    ref = (100 - 100 / (1 + g / loss)).tolist()
    ref = [None if i < 14 else v for i, v in enumerate(ref)]
    same(ind.rsi(c), ref)


def test_macd_matches_pandas():
    c, _, _ = prices()
    s = pd.Series(c)
    line = s.ewm(span=12, adjust=False).mean() - s.ewm(span=26, adjust=False).mean()
    sig = line.ewm(span=9, adjust=False).mean()
    m = ind.macd(c)
    blank = lambda xs: [None if i < 25 else v for i, v in enumerate(xs)]  # noqa: E731
    same(m["macd"], blank(line.tolist()))
    same(m["signal"], blank(sig.tolist()))
    same(m["hist"], blank((line - sig).tolist()))


def test_volatility_atr_drawdown_match_pandas():
    c, h, low = prices()
    s = pd.Series(c)
    logret = (s / s.shift(1)).apply(math.log)
    ref = logret.iloc[-30:].std() * math.sqrt(252) * 100
    assert ind.volatility(c, 30) == pytest.approx(ref)
    hs, ls = pd.Series(h), pd.Series(low)
    tr = pd.concat(
        [hs - ls, (hs - s.shift(1)).abs(), (ls - s.shift(1)).abs()], axis=1
    ).max(axis=1)
    atr_ref = tr.ewm(alpha=1 / 14, adjust=False).mean().tolist()
    same(ind.atr(h, low, c), [None if i < 13 else v for i, v in enumerate(atr_ref)])
    dd = (s / s.cummax() - 1).min() * 100
    assert ind.max_drawdown(c) == pytest.approx(dd)


def test_levels_find_repeated_turning_points():
    # Bounces between about 90 and 110, now at 100.
    wave = [100, 105, 110, 105, 100, 95, 90, 95] * 6 + [100]
    lv = ind.levels(wave, wave, 100, width=2, tolerance=0.01)
    assert [round(x["price"]) for x in lv["support"]] == [90]
    assert [round(x["price"]) for x in lv["resistance"]] == [110]
    assert lv["support"][0]["touches"] >= 5


def test_summary_labels_and_short_history():
    c, h, low = prices()
    s = ind.summary(c, h, low)
    assert s["sma200"] is not None and s["rsi_zone"].startswith(
        ("neutral", "overbought", "oversold")
    )
    assert s["high_1y"] == max(h[-252:])
    short = ind.summary(c[:30])
    assert short["sma50"] is None and short["sma200"] is None
    assert short["above_sma50"] is None and short["golden_cross"] is None
    assert ind.summary([]) == {}
    assert ind.rsi([5.0] * 20)[-1] == 50.0  # no moves at all
