"""How sure a news story is: confirmed, reported, or unconfirmed.

Fixed rules, so the label is explainable and the same every time:

- **Confirmed**: the company said it (an SEC filing, a press release on a
  wire service such as Business Wire or PR Newswire, or the company's own
  site) and the headline isn't hedged.
- **Reported**: a major news organisation reports it as fact, unhedged.
- **Unconfirmed**: the headline is hedged ("reportedly", "sources say", "in
  talks", "considering", "could", "rumour", a question), or it comes from an
  outlet that isn't on either list. Analysts' opinions are labelled
  **Opinion**.

Each item keeps the reason for its label.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

COMPANY = {
    "sec.gov": "SEC filing",
    "businesswire.com": "press release (Business Wire)",
    "prnewswire.com": "press release (PR Newswire)",
    "globenewswire.com": "press release (GlobeNewswire)",
    "accesswire.com": "press release (Accesswire)",
    "newsfilecorp.com": "press release (Newsfile)",
}
COMPANY_SOURCES = {
    "businesswire": "press release (Business Wire)",
    "business wire": "press release (Business Wire)",
    "pr newswire": "press release (PR Newswire)",
    "prnewswire": "press release (PR Newswire)",
    "globenewswire": "press release (GlobeNewswire)",
    "sec": "SEC filing",
}
MAJOR = {
    "reuters",
    "bloomberg",
    "associated press",
    "ap",
    "wall street journal",
    "wsj",
    "financial times",
    "ft",
    "cnbc",
    "marketwatch",
    "barron's",
    "barrons",
    "the new york times",
    "new york times",
    "bbc",
    "the economist",
    "nikkei",
    "dow jones",
    "axios",
    "fortune",
    "forbes",
    "techcrunch",
    "the verge",
    "coindesk",
    "the block",
}
MAJOR_DOMAINS = {
    "reuters.com",
    "bloomberg.com",
    "apnews.com",
    "wsj.com",
    "ft.com",
    "cnbc.com",
    "marketwatch.com",
    "barrons.com",
    "nytimes.com",
    "bbc.co.uk",
    "bbc.com",
    "economist.com",
    "asia.nikkei.com",
    "axios.com",
    "fortune.com",
    "forbes.com",
    "techcrunch.com",
    "theverge.com",
    "coindesk.com",
    "theblock.co",
}
HEDGES = re.compile(
    r"\b(reportedly|report(?:s|ed)? say|sources? (?:say|said|familiar)|people familiar|"
    r"according to (?:people|sources|a person)|rumou?rs?|rumou?red|speculat\w*|"
    r"in talks|explor(?:es|ing)|consider(?:s|ing)|weighs?|weighing|mulls?|"
    r"could|(?-i:may)|might|said to be|is said|eyeing|leak(?:ed|s)?|unconfirmed)\b",
    re.I,
)
OPINION = re.compile(
    r"\b(upgrade[sd]?|downgrade[sd]?|price target|initiates? coverage|"
    r"(?:buy|sell|hold|outperform|underperform|overweight|underweight) rating|"
    r"top pick|should you buy|is it time to|stocks? to buy|my take|opinion|"
    r"analysts? (?:say|see|expect))\b",
    re.I,
)


def _domain(url: str) -> str:
    host = urlsplit(url or "").hostname or ""
    return host[4:] if host.startswith("www.") else host


def label(headline: str, source: str = "", url: str = "") -> dict:
    """{label, why} for one story."""
    text = headline or ""
    src = (source or "").strip().lower()
    dom = _domain(url)
    company = COMPANY.get(dom) or COMPANY_SOURCES.get(src)
    major = src in MAJOR or dom in MAJOR_DOMAINS
    if OPINION.search(text):
        return {"label": "opinion", "why": "An analyst's or writer's view, not news."}
    hedge = HEDGES.search(text)
    if hedge or text.rstrip().endswith("?"):
        word = hedge.group(0) if hedge else "a question"
        return {
            "label": "unconfirmed",
            "why": f'Hedged headline ("{word}"): not confirmed by the company.',
        }
    if company:
        return {"label": "confirmed", "why": f"From the company: {company}."}
    if major:
        name = source or dom
        return {
            "label": "reported",
            "why": f"Reported as fact by {name}, not yet confirmed by the company.",
        }
    return {
        "label": "unconfirmed",
        "why": f"From {source or dom or 'an unknown source'}, which ALFRED doesn't "
        "treat as a major outlet.",
    }


LABELS = {
    "confirmed": "Confirmed",
    "reported": "Reported",
    "unconfirmed": "Unconfirmed",
    "opinion": "Opinion",
}
