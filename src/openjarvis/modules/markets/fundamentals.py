"""Reported figures from SEC filings: what the company itself filed.

Pure functions over the SEC's ``companyfacts`` and ``submissions`` JSON. Every
figure keeps the filing it came from (form, fiscal year, filing date), so the
page and Alfred can cite it.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Optional

# The first concept a company reports wins (companies name things differently).
CONCEPTS: dict[str, tuple[str, ...]] = {
    "revenue": (
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
    ),
    "net_income": ("NetIncomeLoss", "ProfitLoss"),
    "operating_income": ("OperatingIncomeLoss",),
    "eps_diluted": ("EarningsPerShareDiluted", "EarningsPerShareBasic"),
    "operating_cash_flow": ("NetCashProvidedByUsedInOperatingActivities",),
    "capex": ("PaymentsToAcquirePropertyPlantAndEquipment",),
    "interest_expense": ("InterestExpense", "InterestExpenseNonoperating"),
    "interest_income": (
        "InvestmentIncomeInterest",
        "InterestIncomeOther",
        "InvestmentIncomeInterestAndDividend",
    ),
    # Balance sheet (a point in time).
    "assets": ("Assets",),
    "liabilities": ("Liabilities",),
    "equity": (
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    ),
    "cash": (
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    ),
    "short_investments": (
        "MarketableSecuritiesCurrent",
        "ShortTermInvestments",
        "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
    ),
    "receivables": ("AccountsReceivableNetCurrent", "ReceivablesNetCurrent"),
    "debt_long": ("LongTermDebtNoncurrent", "LongTermDebt"),
    "debt_current": ("LongTermDebtCurrent", "DebtCurrent", "ShortTermBorrowings"),
}
FLOWS = (
    "revenue",
    "net_income",
    "operating_income",
    "eps_diluted",
    "operating_cash_flow",
    "capex",
    "interest_expense",
    "interest_income",
)
POINTS = tuple(k for k in CONCEPTS if k not in FLOWS)


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _entries(facts: dict, concept: str) -> list[dict]:
    units = (((facts.get("facts") or {}).get("us-gaap") or {}).get(concept) or {}).get(
        "units"
    ) or {}
    for unit in ("USD", "USD/shares"):
        if unit in units:
            return units[unit]
    return []


def _pick(facts: dict, key: str) -> tuple[str, list[dict]]:
    for concept in CONCEPTS[key]:
        rows = _entries(facts, concept)
        if rows:
            return concept, rows
    return "", []


def _source(e: dict, concept: str) -> dict:
    return {
        "form": e.get("form", ""),
        "fy": e.get("fy"),
        "fp": e.get("fp", ""),
        "filed": e.get("filed", ""),
        "end": e.get("end", ""),
        "accn": e.get("accn", ""),
        "concept": concept,
    }


def annual(facts: dict, years: int = 4) -> list[dict]:
    """Yearly figures from 10-K filings, newest first.

    [{year_end, revenue, net_income, …, free_cash_flow, sources: {key: source}}]
    """
    by_end: dict[str, dict] = {}
    for key in FLOWS:
        concept, rows = _pick(facts, key)
        for e in rows:
            if e.get("form") not in ("10-K", "10-K/A", "20-F", "40-F"):
                continue
            start, end = e.get("start"), e.get("end")
            if not start or not end or not 340 <= _days(start, end) <= 380:
                continue
            row = by_end.setdefault(end, {"year_end": end, "sources": {}})
            old = row["sources"].get(key)
            if old is None or e.get("filed", "") > old["filed"]:
                row[key] = float(e["val"])
                row["sources"][key] = _source(e, concept)
    out = sorted(by_end.values(), key=lambda r: r["year_end"], reverse=True)[:years]
    for r in out:
        ocf, capex = r.get("operating_cash_flow"), r.get("capex")
        r["free_cash_flow"] = (
            ocf - capex if ocf is not None and capex is not None else None
        )
    return out


def latest_balance(facts: dict) -> dict:
    """The newest reported balance-sheet figures, each with its filing."""
    out: dict[str, Any] = {"sources": {}}
    for key in POINTS:
        concept, rows = _pick(facts, key)
        rows = [
            e
            for e in rows
            if e.get("form") in ("10-K", "10-Q", "10-K/A", "10-Q/A", "20-F", "40-F")
            and e.get("end")
            and not e.get("start")
        ]
        if not rows:
            out[key] = None
            continue
        e = max(rows, key=lambda x: (x["end"], x.get("filed", "")))
        out[key] = float(e["val"])
        out["sources"][key] = _source(e, concept)
    debt = [out.get("debt_long"), out.get("debt_current")]
    out["debt"] = (
        sum(d for d in debt if d) if any(d is not None for d in debt) else None
    )
    return out


def shares_outstanding(facts: dict) -> Optional[dict]:
    dei = ((facts.get("facts") or {}).get("dei") or {}).get(
        "EntityCommonStockSharesOutstanding"
    ) or {}
    rows = (dei.get("units") or {}).get("shares") or []
    if not rows:
        return None
    e = max(rows, key=lambda x: (x.get("end", ""), x.get("filed", "")))
    return {"value": float(e["val"]), "source": _source(e, "dei:SharesOutstanding")}


def filings(subs: dict, cik: int, limit: int = 8) -> list[dict]:
    """Recent 10-K, 10-Q and 8-K filings with links to the document."""
    recent = (subs.get("filings") or {}).get("recent") or {}
    forms = recent.get("form") or []
    out = []
    for i, form in enumerate(forms):
        if form not in ("10-K", "10-Q", "8-K", "20-F", "6-K", "10-K/A", "10-Q/A"):
            continue
        accn = recent["accessionNumber"][i]
        doc = (recent.get("primaryDocument") or [""] * len(forms))[i]
        items = (recent.get("items") or [""] * len(forms))[i]
        out.append(
            {
                "form": form,
                "filed": recent["filingDate"][i],
                "period": (recent.get("reportDate") or [""] * len(forms))[i],
                "items": items,
                "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/"
                f"{accn.replace('-', '')}/{doc}"
                if doc
                else f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}",
            }
        )
        if len(out) >= limit:
            break
    return out


def company(subs: dict) -> dict:
    return {
        "name": subs.get("name", ""),
        "sic": str(subs.get("sic") or ""),
        "industry": subs.get("sicDescription", ""),
        "fiscal_year_end": subs.get("fiscalYearEnd", ""),
        "exchanges": subs.get("exchanges") or [],
    }


def growth(rows: list[dict], key: str) -> Optional[float]:
    """Change (%) from the year before, newest year first in ``rows``."""
    if len(rows) < 2:
        return None
    a, b = rows[1].get(key), rows[0].get(key)
    if a in (None, 0) or b is None:
        return None
    return (b / a - 1) * 100 * (1 if a > 0 else -1)
