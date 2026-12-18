"""Sorting email by fixed rules: categories, warning signs, language, order numbers.

Rules rather than a model, so sorting costs nothing, works offline, gives the
same answer every time and can say why ("mentions a refund"). The owner can
move a thread to another category; ALFRED then files that sender's mail the
same way.
"""

from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urlparse

CATEGORIES = (
    "urgent",
    "complaint",
    "refund",
    "delivery",
    "supplier",
    "partnership",
    "suspicious",
    "other",
)
LABELS = {
    "urgent": "Urgent",
    "complaint": "Complaint",
    "refund": "Refund or return",
    "delivery": "Delivery question",
    "supplier": "Supplier",
    "partnership": "Partnership",
    "suspicious": "Suspicious",
    "other": "Other",
}
# Never sent without the owner's approval, whatever the automation level.
SENSITIVE = ("urgent", "complaint", "refund", "suspicious", "partnership")
# Hours before an unanswered customer email counts as overdue.
DEFAULT_DUE_HOURS = {
    "urgent": 4,
    "complaint": 12,
    "refund": 12,
    "delivery": 24,
    "supplier": 48,
    "partnership": 72,
    "suspicious": 0,  # never "overdue": don't answer these
    "other": 48,
}

_I = re.IGNORECASE


def _rx(*words: str) -> re.Pattern:
    return re.compile(r"(?<!\w)(?:" + "|".join(words) + r")(?!\w)", _I)


REFUND = _rx(
    r"refund(?:ed|s)?",
    r"money back",
    r"charge ?back",
    r"dispute",
    r"reimburse(?:ment)?",
    r"cancel (?:my|the|this) order",
    r"return (?:it|this|them|the (?:item|product|order)|my (?:order|item))",
    r"return label",
    r"reembolso",
    r"devoluci[oó]n",
    r"remboursement",
    r"r[uü]ckerstattung",
    r"rimborso",
    r"terugbetaling",
)
COMPLAINT = _rx(
    r"broken",
    r"damaged",
    r"defective",
    r"faulty",
    r"wrong (?:item|size|colou?r|product)",
    r"not as described",
    r"disappointed",
    r"terrible",
    r"worst",
    r"awful",
    r"scam(?:med)?",
    r"never again",
    r"complain(?:t|ing)?",
    r"poor quality",
    r"(?:doesn'?t|does not|didn'?t|stopped) work(?:ing)?",
    r"missing (?:item|part|piece)s?",
    r"roto",
    r"da[nñ]ado",
    r"cass[ée]",
    r"kaputt",
    r"besch[aä]digt",
)
DELIVERY = _rx(
    r"where(?:'s| is) my (?:order|package|parcel)",
    r"tracking(?: number| code| link| info(?:rmation)?)?",
    r"track (?:my|the) (?:order|package|parcel)",
    r"(?:hasn'?t|has not|haven'?t|have not|not yet|still not|never) (?:arrived|received|come|shipped)",  # noqa: E501
    r"not (?:arrived|received)",
    r"when will (?:it|my order|my package|they|the order) (?:arrive|ship|be delivered|come)",  # noqa: E501
    r"shipping (?:status|update|time)",
    r"delivery (?:date|status|time)",
    r"order status",
    r"d[oó]nde est[aá] mi pedido",
    r"env[ií]o",
    r"seguimiento",
    r"livraison",
    r"suivi",
    r"lieferung",
    r"sendungsverfolgung",
    r"spedizione",
)
SUPPLIER = _rx(
    r"quotation",
    r"quote[ds]?",
    r"moq",
    r"minimum order(?: quantity)?",
    r"unit price",
    r"lead time",
    r"production time",
    r"fob",
    r"exw",
    r"per (?:piece|pc|unit|set)",
    r"pcs",
    r"factory",
    r"wholesale",
    r"sample (?:cost|fee|price)",
    r"proforma",
    r"pi invoice",
)
PARTNERSHIP = _rx(
    r"collab(?:oration)?",
    r"partner(?:ship)?",
    r"sponsor(?:ship|ed)?",
    r"influencer",
    r"affiliate",
    r"ugc",
    r"promote your (?:brand|store|products?)",
    r"feature your (?:brand|store|products?)",
    r"brand deal",
    r"paid post",
)
URGENT = _rx(
    r"urgent(?:ly)?",
    r"asap",
    r"immediately",
    r"charge ?back",
    r"dispute",
    r"legal action",
    r"lawyer",
    r"attorney",
    r"solicitor",
    r"trading standards",
    r"better business bureau",
    r"bbb",
    r"final notice",
    r"small claims",
)
PHISHING = _rx(
    r"verify your (?:account|identity|store|email)",
    r"(?:account|store|shop) (?:will be |has been )?(?:suspended|disabled|closed|deleted|locked)",  # noqa: E501
    r"confirm your (?:password|identity|payment|billing)",
    r"unusual (?:sign[- ]?in|login|activity)",
    r"gift cards?",
    r"wire transfer",
    r"bitcoin",
    r"crypto(?:currency)? wallet",
    r"click (?:here|below|the link) to (?:avoid|restore|unlock|verify|confirm)",
    r"update your (?:payment|billing) (?:details|information|method)",
    r"copyright (?:infringement|violation|strike)",
    r"within 24 hours or",
    r"seed phrase",
    r"you(?:'ve| have) won",
)
# Display names that impersonators like to borrow, and their real domains.
BRANDS = {
    "shopify": ("shopify.com", "myshopify.com", "shopifyemail.com"),
    "paypal": ("paypal.com", "paypal.co.uk", "e.paypal.com"),
    "stripe": ("stripe.com",),
    "meta": ("meta.com", "facebookmail.com", "facebook.com", "instagram.com"),
    "facebook": ("facebookmail.com", "facebook.com", "meta.com"),
    "instagram": ("instagram.com", "mail.instagram.com", "facebookmail.com"),
    "tiktok": ("tiktok.com", "tiktokv.com"),
    "google": ("google.com", "accounts.google.com"),
    "amazon": ("amazon.com", "amazon.co.uk", "amazon.de"),
    "apple": ("apple.com", "id.apple.com"),
    "microsoft": ("microsoft.com", "accountprotection.microsoft.com"),
    "dhl": ("dhl.com", "dhl.de"),
    "fedex": ("fedex.com",),
    "ups": ("ups.com",),
    "usps": ("usps.com", "usps.gov"),
}
SHORTENERS = ("bit.ly", "tinyurl.com", "t.co", "goo.gl", "is.gd", "cutt.ly", "rb.gy")
RISKY_FILES = re.compile(r"\.(exe|scr|js|vbs|bat|cmd|msi|iso|html?|zip|rar|7z)$", _I)


def strip_quoted(text: str) -> str:
    """The new part of a reply: drop '> ' lines and the quoted message below."""
    out = []
    for line in (text or "").splitlines():
        s = line.strip()
        if re.match(r"^On .{5,200} wrote:$", s) or re.match(
            r"^-{2,}\s*(Original Message|Forwarded message)", s, _I
        ):
            break
        if re.match(r"^(From|De|Von):\s", s) and out:
            break
        if s.startswith(">"):
            continue
        out.append(line)
    return "\n".join(out).strip()


def _domain(addr: str) -> str:
    return addr.rsplit("@", 1)[-1].lower() if "@" in addr else ""


def _same_site(domain: str, allowed: tuple[str, ...]) -> bool:
    return any(domain == d or domain.endswith("." + d) for d in allowed)


def warning_signs(msg: dict) -> list[str]:
    """Reasons a message may be a scam (empty when none)."""
    reasons: list[str] = []
    sender = _domain(msg.get("from", ""))
    name = (msg.get("from_name") or "").lower()
    for brand, domains in BRANDS.items():
        if re.search(rf"\b{brand}\b", name) and not _same_site(sender, domains):
            reasons.append(f"Says it's from {brand.title()} but was sent from {sender}")
            break
    rt = _domain(msg.get("reply_to", ""))
    if rt and sender and rt != sender and not rt.endswith("." + sender):
        reasons.append(f"Replies would go to a different address ({rt})")
    text = f"{msg.get('subject', '')}\n{msg.get('text', '')}"
    hits = sorted({m.group(0).lower() for m in PHISHING.finditer(text)})
    if hits:
        reasons.append("Pressure or account wording: " + ", ".join(hits[:3]))
    auth = (msg.get("auth") or "").lower()
    if "dmarc=fail" in auth or "spf=fail" in auth or "dkim=fail" in auth:
        reasons.append("Failed the sender checks (SPF/DKIM/DMARC)")
    for link in msg.get("links") or []:
        host = (urlparse(link).hostname or "").lower()
        if not host:
            continue
        if re.fullmatch(r"[\d.]+", host):
            reasons.append(f"Links to a bare IP address ({host})")
            break
        if host in SHORTENERS:
            reasons.append(f"Uses a link shortener ({host})")
            break
        for brand, domains in BRANDS.items():
            if brand in host and not _same_site(host, domains) and len(brand) > 3:
                reasons.append(f"Links to a look-alike site ({host})")
                break
    risky = [a for a in msg.get("attachments") or [] if RISKY_FILES.search(a)]
    if risky:
        reasons.append("Risky attachment: " + ", ".join(risky[:2]))
    return reasons


def suspicious(msg: dict) -> list[str]:
    """Warning signs, when there are enough of them to call it suspicious."""
    reasons = warning_signs(msg)
    strong = [
        r
        for r in reasons
        if r.startswith(("Says it's from", "Failed", "Links to", "Risky"))
    ]
    return reasons if (strong and len(reasons) >= 2) or len(reasons) >= 3 else []


def classify(
    msg: dict, suppliers: tuple[str, ...] = (), rules: Optional[dict] = None
) -> dict:
    """{category, urgent, reasons} for the first message of a thread."""
    sender = (msg.get("from") or "").lower()
    rules = rules or {}
    text = f"{msg.get('subject', '')}\n{strip_quoted(msg.get('text', ''))}"
    urgent_hits = sorted({m.group(0).lower() for m in URGENT.finditer(text)})
    urgent = bool(urgent_hits)
    flags = suspicious(msg)
    if flags:
        return {"category": "suspicious", "urgent": False, "reasons": flags}
    fixed = rules.get(sender) or rules.get("@" + _domain(sender))
    if fixed in CATEGORIES:
        return {
            "category": fixed,
            "urgent": urgent,
            "reasons": ["You filed this sender's mail here before"],
        }
    dom = _domain(sender) if sender else ""
    if sender and (sender in suppliers or dom in suppliers or "@" + dom in suppliers):
        return {
            "category": "supplier",
            "urgent": urgent,
            "reasons": ["From one of your suppliers"],
        }
    for name, rx in (
        ("refund", REFUND),
        ("complaint", COMPLAINT),
        ("delivery", DELIVERY),
        ("supplier", SUPPLIER),
        ("partnership", PARTNERSHIP),
    ):
        hits = sorted({m.group(0).lower() for m in rx.finditer(text)})
        if name == "supplier" and len(hits) < 2:
            continue  # one word like "quote" isn't enough
        if hits:
            return {
                "category": name,
                "urgent": urgent,
                "reasons": ["Mentions " + ", ".join(f'"{h}"' for h in hits[:3])],
            }
    if urgent:
        return {
            "category": "urgent",
            "urgent": True,
            "reasons": ["Mentions " + ", ".join(f'"{h}"' for h in urgent_hits[:3])],
        }
    return {"category": "other", "urgent": False, "reasons": []}


# -- language -------------------------------------------------------------------

_STOP = {
    "en": "the and you your is are was my have not this that with for order please "
    "a i it no when will where what thanks hi can of to",
    "es": "el la los las que de mi por para con pedido gracias hola usted no",
    "fr": "le la les des que de mon ma pour avec commande merci bonjour vous pas",
    "de": "der die das und ich mein meine nicht mit für bestellung danke hallo sie",
    "it": "il lo la gli che di mio mia per con ordine grazie ciao non sono",
    "pt": "o a os as que de meu minha para com pedido obrigado olá não você",
    "nl": "de het een en ik mijn niet met voor bestelling bedankt hallo u",
}
LANGUAGES = {
    "en": "English",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "it": "Italian",
    "pt": "Portuguese",
    "nl": "Dutch",
}
_EN = set(_STOP["en"].split())
# Words that are English too ("a", "no") don't count for another language.
_STOPSETS = {
    k: set(v.split()) - (_EN if k != "en" else set()) for k, v in _STOP.items()
}


def language(text: str) -> str:
    """Best guess at the language a customer wrote in (ISO code; 'en' default)."""
    words = re.findall(r"[a-zà-ÿß]+", (text or "").lower())[:400]
    if not words:
        return "en"
    distinct = set(words)
    scores = {k: len(distinct & s) for k, s in _STOPSETS.items()}
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] >= 2 and scores[best] > scores["en"] else "en"


# -- order numbers --------------------------------------------------------------

_ORDER_WORDS = r"(?:order|pedido|commande|bestellung|ordine|encomenda|bestelling)"
_ORDER_RX = (
    re.compile(r"(?<![\w#])#\s?(\d{3,8})(?!\d)"),
    re.compile(
        _ORDER_WORDS
        + r"\s*(?:no\.?|number|num(?:ber)?|n[ºo°]\.?|nr\.?|id)?\s*[:#]?\s*#?(\d{3,8})(?!\d)",  # noqa: E501
        _I,
    ),
)


def order_numbers(text: str) -> list[str]:
    seen: list[str] = []
    for rx in _ORDER_RX:
        for m in rx.finditer(text or ""):
            n = m.group(1)
            if n not in seen:
                seen.append(n)
    return seen[:5]


# -- supplier quotes ----------------------------------------------------------------

_CUR = r"(US\$|USD|\$|€|EUR|£|GBP|RMB|CNY|¥)"
_NUM = r"(\d{1,6}(?:[.,]\d{1,2})?)"
_PRICE = (
    re.compile(
        r"(?:unit price|price|cost|quoted?|offer)\b[^\n\d$€£¥]{0,25}?"
        + _CUR
        + r"\s?"
        + _NUM,
        _I,
    ),
    re.compile(
        _CUR + r"\s?" + _NUM + r"\s?(?:/|per|each)\s?(?:pc|pcs|piece|unit|set|pair)", _I
    ),
    re.compile(
        _NUM + r"\s?" + _CUR + r"\s?(?:/|per|each)\s?(?:pc|pcs|piece|unit|set|pair)", _I
    ),
)
_MOQ = re.compile(
    r"(?:MOQ|minimum order(?: quantity)?|min\.? order)\b\D{0,15}?(\d[\d,]{0,7})\s*"
    r"(pcs|pieces|units|sets|pairs)?",
    _I,
)
_LEAD = re.compile(
    r"(?:lead time|production time|delivery time|ready in|ships? (?:with)?in|"
    r"production takes?)\D{0,15}?(\d{1,3}\s?(?:-|to|–|~)\s?\d{1,3}|\d{1,3})\s*"
    r"(?:working |business |calendar )?(days|weeks)",
    _I,
)
_SHIP = re.compile(
    r"(?:shipping|freight|delivery|postage)(?: cost| fee| price| charge)?\b"
    r"[^\n\d$€£¥]{0,25}?" + _CUR + r"\s?" + _NUM,
    _I,
)
_PER_UNIT = re.compile(r"\s?(?:/|per|each|a)\s?(?:pc|pcs|piece|unit|set|pair)\b", _I)
_QUOTE_WORDS = set(
    "quote quotes quotation price prices pricing rfq inquiry enquiry offer for the "
    "our your of new request best".split()
)


def quote_product(subject: str) -> str:
    """The product a quote is about, from its subject ("Re: projector price")."""
    words = re.findall(r"[a-z0-9][a-z0-9+\-]*", (subject or "").lower())
    while words and words[0] in ("re", "fw", "fwd", "aw", "wg", "sv"):
        words = words[1:]
    kept = [w for w in words if w not in _QUOTE_WORDS]
    return " ".join(kept or words)


_CURRENCY = {
    "$": "USD",
    "US$": "USD",
    "USD": "USD",
    "€": "EUR",
    "EUR": "EUR",
    "£": "GBP",
    "GBP": "GBP",
    "RMB": "CNY",
    "CNY": "CNY",
    "¥": "CNY",
}


def _money(cur: str, num: str) -> dict:
    return {
        "amount": float(num.replace(",", ".")),
        "currency": _CURRENCY.get(cur.upper(), cur.upper()),
    }


def supplier_quote(text: str) -> dict:
    """Price, MOQ, lead time and shipping found in a supplier's email."""
    body = strip_quoted(text)
    out: dict = {}
    for i, rx in enumerate(_PRICE):
        m = rx.search(body)
        if m:
            cur, num = (m.group(1), m.group(2)) if i < 2 else (m.group(2), m.group(1))
            out["unit_price"] = _money(cur, num)
            break
    m = _MOQ.search(body)
    if m:
        out["moq"] = int(m.group(1).replace(",", ""))
    m = _LEAD.search(body)
    if m:
        out["lead_time"] = re.sub(r"\s+", " ", f"{m.group(1)} {m.group(2)}").strip()
    m = _SHIP.search(body)
    if m:
        out["shipping"] = _money(m.group(1), m.group(2))
        if _PER_UNIT.match(body, m.end()):
            out["shipping"]["per_unit"] = True
    return out if ("unit_price" in out or "moq" in out) else {}
