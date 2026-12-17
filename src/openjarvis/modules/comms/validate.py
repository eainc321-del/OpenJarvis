"""The draft check: a reply may only state what the facts say.

Every number, date, tracking-like code, link and email address in a draft
must appear in the facts it was written from: the order (totals, dates,
tracking), the store's policies, the owner's signature or the customer's own
email. Vague promises of time ("tomorrow", "next week") need a delivery
estimate from the carrier. A draft with a problem can't be sent until it's
fixed, so ALFRED never invents tracking numbers or delivery dates.
"""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

MONTHS = {
    m: i + 1
    for i, names in enumerate(
        [
            ("january", "jan", "enero", "janvier", "januar", "gennaio", "janeiro"),
            ("february", "feb", "febrero", "février", "fevrier", "februar", "febbraio"),
            ("march", "mar", "marzo", "mars", "märz", "marz", "março", "marco"),
            ("april", "apr", "abril", "avril", "aprile"),
            ("may", "mayo", "mai", "maggio", "maio"),
            ("june", "jun", "junio", "juin", "juni", "giugno", "junho"),
            ("july", "jul", "julio", "juillet", "juli", "luglio", "julho"),
            ("august", "aug", "agosto", "août", "aout"),
            (
                "september",
                "sep",
                "sept",
                "septiembre",
                "septembre",
                "settembre",
                "setembro",
            ),
            ("october", "oct", "octubre", "octobre", "oktober", "ottobre", "outubro"),
            ("november", "nov", "noviembre", "novembre", "novembro"),
            (
                "december",
                "dec",
                "diciembre",
                "décembre",
                "decembre",
                "dezember",
                "dicembre",
                "dezembro",
            ),
        ]
    )
    for m in names
}
_MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))
DATE_RX = (
    re.compile(rf"\b({_MONTH})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", re.I),
    re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+|de\s+)?({_MONTH})\b", re.I),
    re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"),
    re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b"),
)
WEEKDAYS = re.compile(
    r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday|lunes|martes|"
    r"miércoles|jueves|viernes|lundi|mardi|mercredi|jeudi|vendredi|montag|dienstag|"
    r"mittwoch|donnerstag|freitag)\b",
    re.I,
)
PROMISE = re.compile(
    r"\b(tomorrow|next week|this week|by the end of the week|within the next|"
    r"in a (?:day|couple of days|few days)|mañana|la próxima semana|demain|"
    r"la semaine prochaine|morgen|nächste woche)\b",
    re.I,
)
URL_RX = re.compile(r"https?://[^\s<>\")\]]+", re.I)
EMAIL_RX = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
CODE_RX = re.compile(r"\b(?=[A-Z0-9-]*\d)(?=[A-Z0-9-]*[A-Z])[A-Z0-9][A-Z0-9-]{7,34}\b")
MONEY_RX = re.compile(
    r"(?:[$€£¥]|US\$|USD|EUR|GBP)\s?(\d[\d,]*(?:\.\d+)?)|"
    r"(\d[\d,]*(?:\.\d+)?)\s?(?:USD|EUR|GBP|dollars?|euros?|pounds?)\b",
    re.I,
)
NUM_RX = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?(?![\w])")


def _num(text: str) -> str:
    """'1,234.50' -> '1234.5'; '24,99' -> '24.99'; '25.00' -> '25'."""
    t = text.strip()
    if "," in t and "." not in t and re.fullmatch(r"\d+,\d{1,2}", t):
        t = t.replace(",", ".")
    t = t.replace(",", "")
    try:
        d = Decimal(t).normalize()
    except InvalidOperation:
        return t
    s = format(d, "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def _dates(text: str) -> set[tuple[int, int]]:
    out: set[tuple[int, int]] = set()
    for i, rx in enumerate(DATE_RX):
        for m in rx.finditer(text):
            try:
                if i == 0:
                    out.add((MONTHS[m.group(1).lower()], int(m.group(2))))
                elif i == 1:
                    out.add((MONTHS[m.group(2).lower()], int(m.group(1))))
                elif i == 2:
                    out.add((int(m.group(2)), int(m.group(3))))
                else:
                    a, b = int(m.group(1)), int(m.group(2))
                    out.add((a, b))
                    out.add((b, a))  # 03/12 could be either way round
            except (KeyError, ValueError):
                continue
    return out


def _iso_dates(text: str) -> set[tuple[int, int]]:
    out = set()
    for m in re.finditer(r"\b\d{4}-\d{2}-\d{2}T[\d:.]+(?:Z|[+-]\d{2}:\d{2})?", text):
        try:
            d = datetime.fromisoformat(m.group(0).replace("Z", "+00:00"))
            out.add((d.month, d.day))
        except ValueError:
            continue
    return out


def facts_index(facts: str) -> dict:
    words = facts.lower()
    return {
        "numbers": {_num(n) for n in NUM_RX.findall(facts)},
        "money": {_num(a or b) for a, b in MONEY_RX.findall(facts)},
        "dates": _dates(facts) | _iso_dates(facts),
        "codes": {c.upper() for c in CODE_RX.findall(facts.upper())},
        "urls": {u.rstrip(".,;").lower() for u in URL_RX.findall(facts)},
        "emails": {e.lower() for e in EMAIL_RX.findall(facts)},
        "weekdays": {w.lower() for w in WEEKDAYS.findall(facts)},
        "estimate": "estimated delivery" in words or "estimateddelivery" in words,
        "text": words,
    }


def check(draft: str, facts: str) -> dict:
    """{ok, problems: [{text, why}]} for a draft against its facts."""
    idx = facts_index(facts)
    problems: list[dict] = []
    seen: set[str] = set()

    def flag(text: str, why: str) -> None:
        if text.lower() not in seen:
            seen.add(text.lower())
            problems.append({"text": text, "why": why})

    body = draft or ""
    for u in URL_RX.findall(body):
        u = u.rstrip(".,;")
        if u.lower() not in idx["urls"]:
            flag(u, "This link isn't in the order or your policies.")
    no_urls = URL_RX.sub(" ", body)
    for e in EMAIL_RX.findall(no_urls):
        if e.lower() not in idx["emails"]:
            flag(e, "This email address isn't in the facts.")
    no_urls = EMAIL_RX.sub(" ", no_urls)
    for c in CODE_RX.findall(no_urls.upper()):
        if c not in idx["codes"]:
            flag(
                c, "Looks like a tracking or reference number that isn't on the order."
            )
    for rx in DATE_RX[:3]:
        for m in rx.finditer(no_urls):
            found = _dates(m.group(0))
            if found and not (found & idx["dates"]):
                flag(m.group(0), "This date isn't in the order or tracking data.")
    for m in DATE_RX[3].finditer(no_urls):
        found = _dates(m.group(0))
        if (
            found
            and not (found & idx["dates"])
            and _num(m.group(0)) not in idx["numbers"]
        ):
            flag(m.group(0), "This date isn't in the order or tracking data.")
    for w in WEEKDAYS.findall(no_urls):
        if w.lower() not in idx["weekdays"]:
            flag(w, "Names a day that isn't in the order or tracking data.")
    for p in PROMISE.findall(no_urls):
        if not idx["estimate"]:
            flag(p, "Promises a time, but the carrier hasn't given an estimate.")
    for a, b in MONEY_RX.findall(no_urls):
        amount = a or b
        if _num(amount) not in idx["money"]:
            flag(amount, "This amount of money isn't on the order or in your policies.")
    stripped = MONEY_RX.sub(" ", no_urls)
    for rx in DATE_RX:
        stripped = rx.sub(" ", stripped)
    stripped = CODE_RX.sub(" ", stripped.upper())
    for n in NUM_RX.findall(stripped):
        if _num(n) not in idx["numbers"]:
            flag(n, "This number isn't in the order, your policies or their email.")
    return {"ok": not problems, "problems": problems}
