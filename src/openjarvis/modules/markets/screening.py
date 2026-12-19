"""Sharia screening: a configurable checklist with every criterion shown.

This is a screen, not a ruling. Standards differ between scholars and index
providers; the owner picks one (or sets their own limits) and every result
shows each test, the figures used, the filing they came from and the date.
When a figure is missing the result is "can't tell", never "passes".

Two tests, as used by the common standards:

1. **Business activity.** The company's main line of business, from its SEC
   industry code (SIC), must not be in an excluded group (conventional
   banking and insurance, alcohol, tobacco, gambling, pork, adult
   entertainment; weapons optional). The SIC code only gives the *main*
   business; a company can earn some income from excluded activities, so the
   page says that a full check reads the annual report.
2. **Financial ratios**, each below the chosen limit, divided by market value
   (price × shares) or by total assets, as the standard says:
   - interest-bearing debt;
   - cash plus interest-bearing short-term investments;
   - receivables (only in standards that use it);
   - interest income as a share of revenue (non-compliant income).
"""

from __future__ import annotations

from typing import Optional

STANDARDS: dict[str, dict] = {
    "aaoifi": {
        "name": "AAOIFI style",
        "about": "AAOIFI Shari'ah Standard 21: ratios to market value, 30% limits.",
        "divide_by": "market_cap",
        "debt": 30.0,
        "cash": 30.0,
        "receivables": None,
        "impure_income": 5.0,
    },
    "djim": {
        "name": "Dow Jones Islamic style",
        "about": "Dow Jones Islamic Market indexes: ratios to market value, 33% "
        "limits (the index uses a 24-month average; ALFRED uses today's).",
        "divide_by": "market_cap",
        "debt": 33.0,
        "cash": 33.0,
        "receivables": 33.0,
        "impure_income": 5.0,
    },
    "msci": {
        "name": "MSCI Islamic style",
        "about": "MSCI Islamic indexes: ratios to total assets, 33.33% limits.",
        "divide_by": "assets",
        "debt": 33.33,
        "cash": 33.33,
        "receivables": 33.33,
        "impure_income": 5.0,
    },
}

# SIC code ranges and the excluded activity each one is.
EXCLUDED_SIC: list[tuple[int, int, str, str]] = [
    (6000, 6099, "banking", "Conventional banking"),
    (6100, 6199, "banking", "Conventional lending and credit"),
    (6200, 6299, "banking", "Securities and commodity brokers"),
    (6300, 6399, "insurance", "Conventional insurance"),
    (6400, 6411, "insurance", "Insurance agents and brokers"),
    (2080, 2085, "alcohol", "Alcoholic drinks"),
    (5180, 5182, "alcohol", "Wine and beer wholesale"),
    (5813, 5813, "alcohol", "Bars and drinking places"),
    (2100, 2199, "tobacco", "Tobacco"),
    (7990, 7999, "gambling", "Gambling and amusement"),
    (2011, 2011, "pork", "Meat packing (may include pork)"),
    (2013, 2013, "pork", "Sausages and prepared meats (may include pork)"),
    (7841, 7841, "adult", "Video rental (may include adult content)"),
    (3480, 3489, "weapons", "Ordnance and weapons"),
    (3760, 3769, "weapons", "Guided missiles and space vehicles"),
]
EXCLUSIONS = {
    "banking": "Conventional banking and finance",
    "insurance": "Conventional insurance",
    "alcohol": "Alcohol",
    "tobacco": "Tobacco",
    "gambling": "Gambling",
    "pork": "Pork",
    "adult": "Adult entertainment",
    "weapons": "Weapons",
}
DEFAULT_EXCLUDE = [
    "banking",
    "insurance",
    "alcohol",
    "tobacco",
    "gambling",
    "pork",
    "adult",
]
NOTE = (
    "A screen, not a ruling: standards differ, figures come from the latest "
    "filing and today's price, and the industry code shows only the main "
    "business. Ask a scholar you trust before relying on it."
)


def settings_for(cfg: Optional[dict]) -> dict:
    """The owner's screening settings, filled in from the chosen standard."""
    cfg = dict(cfg or {})
    std = STANDARDS.get(cfg.get("standard") or "aaoifi", STANDARDS["aaoifi"])
    out = {
        "enabled": bool(cfg.get("enabled", False)),
        "standard": cfg.get("standard") or "aaoifi",
        "exclude": list(cfg.get("exclude") or DEFAULT_EXCLUDE),
    }
    for k in ("divide_by", "debt", "cash", "receivables", "impure_income"):
        out[k] = cfg[k] if cfg.get(k) is not None or k in cfg else std[k]
    return out


def _test(name: str, value: Optional[float], limit: Optional[float], how: str) -> dict:
    if limit is None:
        return {
            "name": name,
            "result": "not used",
            "value": value,
            "limit": None,
            "how": how,
        }
    if value is None:
        return {
            "name": name,
            "result": "can't tell",
            "value": None,
            "limit": limit,
            "how": how,
        }
    return {
        "name": name,
        "result": "pass" if value < limit else "fail",
        "value": round(value, 2),
        "limit": limit,
        "how": how,
    }


def screen(
    sic: str,
    industry: str,
    balance: dict,
    year: Optional[dict],
    market_cap: Optional[float],
    cfg: Optional[dict] = None,
    kind: str = "stock",
) -> dict:
    """{overall, tests: [...], settings, note}. overall is pass/fail/can't tell."""
    s = settings_for(cfg)
    if kind == "crypto":
        return {
            "overall": "not screened",
            "tests": [],
            "settings": s,
            "note": "Cryptocurrencies aren't screened: scholars differ on them, and "
            "there are no company accounts to test.",
        }
    tests = []
    code = int(sic) if str(sic).isdigit() else None
    hit = None
    if code is not None:
        for lo, hi, group, label in EXCLUDED_SIC:
            if lo <= code <= hi and group in s["exclude"]:
                hit = (group, label)
                break
    tests.append(
        {
            "name": "Main business",
            "result": "can't tell" if code is None else "fail" if hit else "pass",
            "value": f"SIC {sic}: {industry}" if code is not None else None,
            "limit": None,
            "how": f"Excluded: {hit[1]}"
            if hit
            else "Not in an excluded industry: "
            + ", ".join(EXCLUSIONS[g] for g in s["exclude"]),
        }
    )
    base_name = "market value" if s["divide_by"] == "market_cap" else "total assets"
    base = market_cap if s["divide_by"] == "market_cap" else balance.get("assets")

    def ratio(x: Optional[float]) -> Optional[float]:
        if x is None or not base:
            return None
        return x / base * 100

    cash = balance.get("cash")
    inv = balance.get("short_investments")
    cash_total = None if cash is None else cash + (inv or 0)
    tests.append(
        _test(
            "Debt",
            ratio(balance.get("debt")),
            s["debt"],
            f"Interest-bearing debt ÷ {base_name}",
        )
    )
    tests.append(
        _test(
            "Cash and interest-bearing investments",
            ratio(cash_total),
            s["cash"],
            f"Cash + short-term investments ÷ {base_name}",
        )
    )
    tests.append(
        _test(
            "Receivables",
            ratio(balance.get("receivables")),
            s["receivables"],
            f"Receivables ÷ {base_name}",
        )
    )
    impure = None
    if year and year.get("revenue"):
        ii = year.get("interest_income")
        impure = None if ii is None else ii / year["revenue"] * 100
    tests.append(
        _test(
            "Non-compliant income",
            impure,
            s["impure_income"],
            "Interest income ÷ revenue (other impure income isn't in the filings' "
            "figures)",
        )
    )
    used = [t for t in tests if t["result"] != "not used"]
    if any(t["result"] == "fail" for t in used):
        overall = "fail"
    elif any(t["result"] == "can't tell" for t in used):
        overall = "can't tell"
    else:
        overall = "pass"
    return {"overall": overall, "tests": tests, "settings": s, "note": NOTE}
