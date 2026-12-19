"""Which outside services ALFRED uses, and how each one is doing.

Statuses are honest: a light is green only after a real call to the service
worked. Every call to CoinGecko, Finnhub and Shopify reports here, so the
page shows the last real result and when it happened. Nothing is checked
while ALFRED is closed.

Statuses:
- connected:        the last real call worked
- configured:       set up, not called yet since ALFRED started
- limited:          the service said "too many requests" last time
- auth_required:    the service refused the key
- disconnected:     the service couldn't be reached, or the module is off
- error:            the service answered with another error
- config_required:  needs a key or a connection first
- planned:          not built yet (the phase is named)
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Callable, Optional

CONNECTED = "connected"
CONFIGURED = "configured"
LIMITED = "limited"
AUTH_REQUIRED = "auth_required"
DISCONNECTED = "disconnected"
ERROR = "error"
CONFIG_REQUIRED = "config_required"
PLANNED = "planned"

# Health keys are the service names the market clients report under.
MARKET_KEYS = {"twelvedata": "twelve data", "sec_edgar": "sec edgar"}

MONITORING = (
    "Checked while ALFRED runs on this PC. Nothing is checked while it's closed, "
    "unless you link your own cloud worker on the Background page."
)

# Which module's checks a service belongs to, for the "checked 24/7" label.
WATCHED_BY = {
    "shopify": "store",
    "finnhub": "markets",
    "coingecko": "markets",
    "twelvedata": "markets",
    "librelinkup": "health",
    "nightscout": "health",
    "email": "email",
    "ops_api": "ops",
}


# -- what each service can do ---------------------------------------------------


@dataclass(frozen=True)
class Capability:
    id: str
    name: str
    category: str
    scope: str  # personal | business | any
    reads: str
    writes: str
    auth: str
    cost: str
    notes: str = ""
    phase: str = ""  # set when not built yet
    docs: str = ""

    def record(self) -> dict:
        return asdict(self)


CATALOGUE: tuple[Capability, ...] = (
    Capability(
        "shopify",
        "Shopify",
        "E-commerce",
        "business",
        reads="Orders, products, stock, returns",
        writes="Prices, stock, discounts, fulfilment (each one waits for your yes)",
        auth="App from the store's Dev Dashboard (client ID and secret)",
        cost="Free",
        notes="Up to 5 stores per business workspace.",
    ),
    Capability(
        "coingecko",
        "CoinGecko",
        "Markets",
        "personal",
        reads="Crypto prices, history, coin facts",
        writes="None",
        auth="None needed",
        cost="Free (a few calls a minute)",
        notes="Research only. When it's busy, the last good price is shown.",
    ),
    Capability(
        "finnhub",
        "Finnhub",
        "Markets",
        "personal",
        reads="Stock quotes, company facts, analyst views, earnings dates, news",
        writes="None",
        auth="Free key from finnhub.io",
        cost="Free (about 60 calls a minute)",
        notes="Research only.",
    ),
    Capability(
        "twelvedata",
        "Twelve Data",
        "Markets",
        "personal",
        reads="Daily price history for stocks, funds and currencies (charts)",
        writes="None",
        auth="Free key from twelvedata.com",
        cost="Free for personal use (8 calls a minute, 800 a day)",
        notes="Research only. Charts are kept for 6 hours to stay inside the "
        "free limit.",
    ),
    Capability(
        "sec_edgar",
        "SEC EDGAR",
        "Markets",
        "personal",
        reads="US company filings: yearly accounts, balance sheets, filing list",
        writes="None",
        auth="None; the SEC asks for a contact email",
        cost="Free",
        notes="Research only. Funds and companies listed outside the US have "
        "no filings here.",
    ),
    Capability(
        "anthropic",
        "Claude (Anthropic)",
        "AI models",
        "any",
        reads="Your messages, to answer them",
        writes="None",
        auth="API key",
        cost="Pay per use",
        notes="ALFRED's default thinking model.",
    ),
    Capability(
        "elevenlabs",
        "ElevenLabs",
        "Voice",
        "any",
        reads="Text ALFRED speaks; your speech when you talk",
        writes="None",
        auth="API key",
        cost="Free tier, then monthly plans",
        notes="Without a key ALFRED uses the free built-in voice.",
    ),
    Capability(
        "librelinkup",
        "FreeStyle Libre (LibreLinkUp)",
        "Health",
        "personal",
        reads="Latest glucose, trend, about 12 hours of history",
        writes="None (read-only by design)",
        auth="LibreLinkUp follower login",
        cost="Free",
        notes="Unofficial: Abbott can change or block it. Asked once a minute "
        "at most. Not a medical device.",
    ),
    Capability(
        "nightscout",
        "Nightscout",
        "Health",
        "personal",
        reads="Glucose readings and history",
        writes="None",
        auth="A read-only access token from your Nightscout site",
        cost="Optional; hosting about $0–12 a month",
        notes="Instead of LibreLinkUp, for owners who already run Nightscout.",
    ),
    Capability(
        "email",
        "Email (Gmail, Microsoft 365, iCloud, Zoho, IMAP)",
        "Communications",
        "any",
        reads="Inbox and sent mail, read-only (nothing is marked read, moved "
        "or deleted)",
        writes="Replies you approve (and, only if you choose level 3, routine "
        "delivery updates with real tracking)",
        auth="App password (IMAP and SMTP)",
        cost="Free",
        notes="One mailbox per workspace. Checked every 5 minutes while ALFRED "
        "runs. Stored encrypted on this PC.",
    ),
    Capability(
        "ops_api",
        "Your business system (read-only ALFRED API)",
        "Operations",
        "business",
        reads="Orders, delivery runs, stock by yard, stock on its way, money "
        "owed, unanswered inquiries (customers by order number only)",
        writes="None",
        auth="One read-only key from your developer, kept in Windows' credential vault",
        cost="Free (your developer adds the API once; see jarvis/OPS_API.md)",
        notes="Checked every 15 minutes while ALFRED runs. A refused key stops "
        "the checks until you enter a new one.",
    ),
    Capability(
        "google_calendar",
        "Google Calendar",
        "Communications",
        "personal",
        reads="Today's and tomorrow's events (read-only)",
        writes="None: ALFRED asks Google for read-only access",
        auth="Your own Google OAuth client (free), then Google sign-in",
        cost="Free",
        notes="Used for today's plan and briefings.",
    ),
    Capability(
        "meta_ads",
        "Meta and TikTok ad spend",
        "E-commerce",
        "business",
        reads="Spend and return on ad spend",
        writes="None",
        auth="Sign-in plus the platform's app review",
        cost="Free",
        notes="Not connected: the ad platforms' app review can take weeks. "
        "Enter ad spend on the Store page meanwhile.",
    ),
    Capability(
        "whatsapp_export",
        "WhatsApp chat export",
        "WhatsApp",
        "any",
        reads="Chats you export from the WhatsApp app",
        writes="None",
        auth="None (you choose the chats)",
        cost="Free",
        notes="Nothing connects to WhatsApp: a chat is as new as its last "
        "import. Stored encrypted on this PC.",
    ),
    Capability(
        "whatsapp_business",
        "WhatsApp Business Cloud API",
        "WhatsApp",
        "business",
        reads="New messages to a business number",
        writes="Replies (each one waits for your yes)",
        auth="Meta business verification",
        cost="Per-conversation fees",
        notes="Doesn't give personal chat history. Optional; not built until "
        "you decide on a business number.",
        phase="later",
    ),
    Capability(
        "youtube",
        "YouTube",
        "Content",
        "any",
        reads="Search, video numbers, channel sizes (read-only)",
        writes="None",
        auth="Your own free YouTube Data API key",
        cost="Free (10,000 units a day; a search uses about 102)",
        notes="ALFRED counts what it uses and stops before the daily limit.",
    ),
    Capability(
        "assisted_browsing",
        "TikTok Creative Center and Meta Ad Library (assisted browsing)",
        "Content",
        "any",
        reads="Trending sounds, hashtags and ads, read at a human pace in your "
        "own browser",
        writes="None",
        auth="Your own logged-in browser",
        cost="Free",
        notes="Not built yet: type in what you find on the Content page; each "
        "number keeps the date you read it.",
        phase="later",
    ),
    Capability(
        "instagram_tiktok",
        "Instagram and TikTok",
        "Content",
        "any",
        reads="Your own posts and their stats",
        writes="Posts to your own accounts (each one waits for your yes)",
        auth="Sign-in plus the platform's app review",
        cost="Free",
        notes="Neither lets businesses read the public feed. Needs each "
        "platform's app review first.",
        phase="later",
    ),
    Capability(
        "ntfy",
        "Phone notifications (ntfy)",
        "Background",
        "any",
        reads="None",
        writes="Short alerts to your phone; health is never put in a message",
        auth="A private topic name ALFRED makes (optional access token for "
        "your own server)",
        cost="Free (ntfy.sh, or your own ntfy server)",
        notes="Set up on the Background page. Messages say which kind of alert "
        "it is unless you choose full detail.",
    ),
    Capability(
        "cloud_worker",
        "Your cloud worker",
        "Background",
        "any",
        reads="Only the modules you choose, encrypted in transit and at rest",
        writes="None (it checks, then tells your phone and this PC)",
        auth="A pairing code the worker makes (shown by its code command)",
        cost="Your own small server, about $5 to $25 a month; nothing is "
        "rented for you",
        notes="Optional. Keeps chosen checks running while this PC is off. "
        "Health moves only if you say yes.",
    ),
)

BY_ID = {c.id: c for c in CATALOGUE}


# -- what really happened -------------------------------------------------------


@dataclass
class Health:
    status: str
    message: str
    at: float
    last_ok: Optional[float] = None
    calls: int = 0
    failures: int = 0
    extra: dict = field(default_factory=dict)


def classify(message: str) -> str:
    text = message.lower()
    if "too many requests" in text or "rate limit" in text:
        return LIMITED
    if (
        "key" in text
        and any(w in text for w in ("accept", "refused", "invalid"))
        or "client id and secret" in text
        or (
            any(w in text for w in ("login", "token", "password"))
            and any(w in text for w in ("refused", "invalid"))
        )
        or "missing some access" in text
    ):
        return AUTH_REQUIRED
    if "couldn't reach" in text or "timed out" in text:
        return DISCONNECTED
    return ERROR


class HealthBook:
    """The last real result of each service, since ALFRED started."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self.clock = clock
        self._lock = threading.Lock()
        self._book: dict[str, Health] = {}

    def ok(self, key: str) -> None:
        with self._lock:
            now = self.clock()
            h = self._book.get(key)
            if h is None:
                h = self._book[key] = Health(CONNECTED, "", now)
            h.status, h.message, h.at, h.last_ok = CONNECTED, "", now, now
            h.calls += 1

    def failed(self, key: str, message: str) -> None:
        with self._lock:
            now = self.clock()
            h = self._book.get(key)
            if h is None:
                h = self._book[key] = Health(ERROR, "", now)
            h.status, h.message, h.at = classify(message), message, now
            h.calls += 1
            h.failures += 1

    def get(self, key: str) -> Optional[Health]:
        with self._lock:
            h = self._book.get(key)
            return None if h is None else Health(**asdict(h))

    def snapshot(self) -> dict[str, Health]:
        with self._lock:
            return {k: Health(**asdict(h)) for k, h in self._book.items()}

    def clear(self) -> None:
        with self._lock:
            self._book.clear()


HEALTH = HealthBook()


def shopify_key(shop: str) -> str:
    return f"shopify:{shop.lower()}"


# -- the page -------------------------------------------------------------------


def _cloud_keys() -> dict:
    try:
        from openjarvis.server.cloud_router import _load_keys

        return _load_keys()
    except Exception:  # noqa: BLE001 - only used for a status light
        return {}


def _elevenlabs_configured(personal_store) -> bool:
    if os.environ.get("ELEVENLABS_API_KEY"):
        return True
    try:
        from openjarvis.personal.voice import ELEVENLABS_KEY

        return bool(personal_store and personal_store.get_secret(ELEVENLABS_KEY))
    except Exception:  # noqa: BLE001
        return False


def _from_health(key: str, configured_msg: str) -> dict:
    h = HEALTH.get(key)
    if h is None:
        return {"status": CONFIGURED, "message": configured_msg}
    out = {
        "status": h.status,
        "message": h.message,
        "checked_at": h.at,
        "last_ok": h.last_ok,
        "calls": h.calls,
        "failures": h.failures,
    }
    return out


def status_for(cap: Capability, rt, personal_store=None, calendar=None) -> dict:
    """The light for one service, as seen from the workspace ``rt``."""
    if cap.phase:
        when = f"phase {cap.phase}" if len(cap.phase) == 1 else cap.phase
        return {
            "status": PLANNED,
            "message": f"Planned for {when}. Not built yet.",
        }
    kind = getattr(rt, "kind", "personal")
    if cap.scope not in ("any", kind):
        where = "a Personal" if cap.scope == "personal" else "a business"
        return {
            "status": DISCONNECTED,
            "message": f"Used in {where} workspace.",
            "other_workspace": True,
            "off": True,
        }
    if cap.id == "shopify":
        if not rt.on("store"):
            return {
                "status": DISCONNECTED,
                "message": "The Store module is off.",
                "off": True,
            }
        if not rt.store.connected():
            return {
                "status": CONFIG_REQUIRED,
                "message": "Connect the store on the Store page.",
            }
        shop = rt.store.credentials().shop
        out = _from_health(shopify_key(shop), "Connected; not checked yet.")
        out["account"] = shop
        return out
    if cap.id in ("coingecko", "finnhub", "twelvedata", "sec_edgar"):
        if not rt.on("markets"):
            return {
                "status": DISCONNECTED,
                "message": "The Markets module is off.",
                "off": True,
            }
        if cap.id == "finnhub" and not rt.markets.has_stock_key():
            return {
                "status": CONFIG_REQUIRED,
                "message": "Add a free Finnhub key on the Markets page to see stocks.",
            }
        if cap.id == "twelvedata" and not rt.markets.has_history_key():
            return {
                "status": CONFIG_REQUIRED,
                "message": "Add a free Twelve Data key in Markets, Research "
                "settings, for stock charts.",
            }
        if cap.id == "sec_edgar" and not rt.markets.research_settings()["sec_contact"]:
            return {
                "status": CONFIG_REQUIRED,
                "message": "Add the contact email the SEC asks for in Markets, "
                "Research settings.",
            }
        return _from_health(MARKET_KEYS.get(cap.id, cap.id), "Ready; not called yet.")
    if cap.id in ("librelinkup", "nightscout"):
        health = getattr(rt, "health", None)
        if health is None or not rt.on("health"):
            return {
                "status": DISCONNECTED,
                "message": "The Health module is off.",
                "off": True,
            }
        if health.source() != cap.id or not health.connected():
            other = "nightscout" if cap.id == "librelinkup" else "librelinkup"
            if health.source() == other and health.connected():
                return {
                    "status": DISCONNECTED,
                    "message": f"Not used: glucose comes from {BY_ID[other].name}.",
                    "off": True,
                }
            return {
                "status": CONFIG_REQUIRED,
                "message": "Connect it on the Health page.",
            }
        return _from_health(cap.id, "Connected; not read yet.")
    if cap.id == "email":
        comms = getattr(rt, "comms", None)
        if comms is None or not rt.on("email"):
            return {
                "status": DISCONNECTED,
                "message": "The Email module is off.",
                "off": True,
            }
        if not comms.connected():
            return {
                "status": CONFIG_REQUIRED,
                "message": "Connect the mailbox on the Email page.",
            }
        out = _from_health("email", "Connected; not checked yet.")
        out["account"] = comms.settings()["address"]
        return out
    if cap.id == "ops_api":
        ops = getattr(rt, "ops", None)
        if ops is None or not rt.on("ops"):
            return {
                "status": DISCONNECTED,
                "message": "The Operations module is off.",
                "off": True,
            }
        if not ops.connected():
            return {
                "status": CONFIG_REQUIRED,
                "message": "Enter the API address and key on the Operations page.",
            }
        out = _from_health("ops_api", "Connected; not checked yet.")
        if ops.refused:
            out = {"status": AUTH_REQUIRED, "message": ops.last_error}
        out["account"] = ops.settings()["name"] or ops.settings()["base_url"]
        return out
    if cap.id == "whatsapp_export":
        chats = getattr(rt, "whatsapp", None)
        if chats is None or not rt.on("whatsapp"):
            return {
                "status": DISCONNECTED,
                "message": "The WhatsApp module is off.",
                "off": True,
            }
        n = chats.status()["chats"]
        if not n:
            return {
                "status": CONFIG_REQUIRED,
                "message": "Import a chat export on the WhatsApp page.",
            }
        newest = max((c["last"] or "" for c in chats.chats()), default="")
        return {
            "status": CONFIGURED,
            "message": f"{n} chat{'s' if n != 1 else ''} imported; newest "
            f"message {newest[:10] or 'unknown'}. Exports only: nothing "
            "connects to WhatsApp.",
        }
    if cap.id == "youtube":
        content = getattr(rt, "content", None)
        if content is None or not rt.on("content"):
            return {
                "status": DISCONNECTED,
                "message": "The Content module is off.",
                "off": True,
            }
        st = content.settings()
        if not st["has_youtube_key"]:
            return {
                "status": CONFIG_REQUIRED,
                "message": "Add a free YouTube Data API key on the Content page.",
            }
        out = _from_health("youtube", "Key saved; not called yet.")
        out["account"] = (
            f"{st['quota_used']:,} of {st['quota_limit']:,} units used today"
        )
        return out
    if cap.id == "meta_ads":
        return {
            "status": CONFIG_REQUIRED,
            "message": "Not connected: needs Meta's or TikTok's app review. "
            "Enter ad spend by hand on the Store page.",
        }
    if cap.id == "google_calendar":
        if calendar is None or not calendar.connected():
            return {
                "status": CONFIG_REQUIRED,
                "message": "Connect it on the Executive page (read-only).",
            }
        return _from_health("google_calendar", "Connected; not read yet.")
    if cap.id == "anthropic":
        if _cloud_keys().get("ANTHROPIC_API_KEY"):
            return {
                "status": CONFIGURED,
                "message": "Key is set. Usage shows in your Anthropic account.",
            }
        return {
            "status": CONFIG_REQUIRED,
            "message": "Add a Claude key in Settings to use Claude.",
        }
    if cap.id == "elevenlabs":
        if _elevenlabs_configured(personal_store):
            return {"status": CONFIGURED, "message": "Key is set."}
        return {
            "status": CONFIG_REQUIRED,
            "message": (
                "Optional. Add a key on the Assistant page for the Butler voice."
            ),
        }
    return {"status": CONFIG_REQUIRED, "message": ""}


def listing(rt, personal_store=None, calendar=None, background=None) -> list[dict]:
    out = []
    for cap in CATALOGUE:
        item = {**cap.record(), **status_for(cap, rt, personal_store, calendar)}
        if background is not None:
            item.update(_background_status(cap, background))
        out.append(item)
    return out


def _background_status(cap: Capability, bg: dict) -> dict:
    """Lights for phone notifications and the worker, and the 24/7 label."""
    out: dict = {}
    worker = bg.get("worker") or {}
    if cap.id == "ntfy":
        push = bg.get("push") or {}
        if not push.get("enabled"):
            out = {
                "status": CONFIG_REQUIRED,
                "message": "Off. Turn on phone notifications on the Background page.",
            }
        else:
            out = _from_health("ntfy", "On; nothing sent yet.")
            out["account"] = push.get("server", "")
    elif cap.id == "cloud_worker":
        if not worker.get("configured"):
            out = {
                "status": CONFIG_REQUIRED,
                "message": "Not linked. Optional: see the Background page.",
            }
        else:
            out = _from_health("worker", "Linked; not reached yet.")
            out["account"] = worker.get("url", "")
    module = WATCHED_BY.get(cap.id)
    if module:
        chosen = (worker.get("chosen") or {}).get(bg.get("ws", ""), [])
        live = worker.get("configured") and worker.get("reachable")
        out["watched"] = "24/7" if live and module in chosen else "pc"
    return out


def check(cap_id: str, rt, personal_store=None, calendar=None, background=None) -> dict:
    """Make one real, read-only call now and report what happened."""
    cap = BY_ID.get(cap_id)
    if cap is None:
        raise KeyError(cap_id)
    if background is not None:
        probe = background.get("probe")
        if cap.id in ("ntfy", "cloud_worker") and probe is not None:
            try:
                probe(cap.id)
            except Exception:  # noqa: BLE001 - recorded in HEALTH by the call
                pass
        result = (
            {**cap.record(), **status_for(cap, rt, personal_store, calendar)}
            if cap.id in ("ntfy", "cloud_worker")
            else _check(cap, rt, personal_store, calendar)
        )
        bg = {
            k: v() if callable(v) else v for k, v in background.items() if k != "probe"
        }
        return {**result, **_background_status(cap, bg)}
    return _check(cap, rt, personal_store, calendar)


def _check(cap, rt, personal_store=None, calendar=None) -> dict:
    before = status_for(cap, rt, personal_store, calendar)
    if before["status"] in (PLANNED, CONFIG_REQUIRED):
        return {**cap.record(), **before}
    if before.get("off"):
        return {**cap.record(), **before}
    key, call = _probe(cap.id, rt, calendar)
    if call is not None:
        try:
            call()
        except Exception as exc:  # noqa: BLE001 - reported on the page
            HEALTH.failed(key, str(exc))
        else:
            HEALTH.ok(key)
    return {**cap.record(), **status_for(cap, rt, personal_store, calendar)}


def _probe(cap_id: str, rt, calendar=None):
    if cap_id == "shopify":
        return shopify_key(
            rt.store.credentials().shop
        ), lambda: rt.store.client().shop()
    if cap_id == "coingecko":
        return "coingecko", lambda: rt.markets.crypto_factory().search("bitcoin")
    if cap_id == "finnhub":
        from openjarvis.modules.markets.service import SECRET_FINNHUB

        key = rt.markets.secrets.get_secret(SECRET_FINNHUB)
        return "finnhub", lambda: rt.markets.stocks_factory(key).quote("AAPL")
    if cap_id == "twelvedata":
        return "twelve data", lambda: rt.markets.history_client().series("AAPL", 2)
    if cap_id == "sec_edgar":
        return "sec edgar", lambda: rt.markets.edgar().tickers()
    if cap_id in ("librelinkup", "nightscout"):
        # sync() records its own result; force a real call now.
        return cap_id, None if rt.health is None else (lambda: _health_probe(rt.health))
    if cap_id == "ops_api" and getattr(rt, "ops", None) is not None:
        return "ops_api", lambda: rt.ops.snapshot(force=True)
    if cap_id == "youtube" and getattr(rt, "content", None) is not None:
        # One unit: read a well-known video's numbers.
        return "youtube", lambda: rt.content.youtube().videos(["dQw4w9WgXcQ"])
    if cap_id == "email" and getattr(rt, "comms", None) is not None:
        return "email", lambda: rt.comms.sync(force=True)
    if cap_id == "google_calendar" and calendar is not None:
        from datetime import date

        # events() records its own health; clear the cache so this is a real call.
        def read():
            calendar._cache.clear()
            return calendar.events(date.today())

        return "google_calendar", read
    return cap_id, None


def _health_probe(health) -> None:
    out = health.sync(force=True)
    if out.get("error"):
        raise RuntimeError(out["error"])
