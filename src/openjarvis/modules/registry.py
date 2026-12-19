"""Which modules exist, which are switched on, and their (non-secret) settings.

Each workspace has its own ``modules.json`` (in its folder) and its own keys
(see ``workspaces.py``). A module belongs to one kind of workspace: personal
ones (markets, health) only in the private Personal workspace, business ones
(the store) only in business workspaces, so a business workspace never holds
personal data.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Optional


@dataclass(frozen=True)
class ModuleInfo:
    id: str
    name: str
    summary: str
    available: bool  # False: planned, shown as "coming soon"
    scope: str = "any"  # "personal", "business" or "any"

    def fits(self, kind: str) -> bool:
        return self.scope in ("any", kind)


CATALOG: list[ModuleInfo] = [
    ModuleInfo(
        "store",
        "Store",
        "Your Shopify store: sales, orders to ship, stock and profit, by screen "
        "and by voice. Changes wait for your approval.",
        True,
        "business",
    ),
    ModuleInfo(
        "email",
        "Email",
        "Customer and supplier email sorted and tracked, matched to Shopify "
        "orders, with checked reply drafts that wait for your approval, and "
        "a supplier quote table.",
        True,
        "any",
    ),
    ModuleInfo(
        "whatsapp",
        "WhatsApp",
        "Chats you export from WhatsApp, read for quotes, decisions, promises, "
        "dates and open questions, with a timeline per person and reply drafts "
        "you send yourself. Nothing connects to WhatsApp.",
        True,
        "any",
    ),
    ModuleInfo(
        "ops",
        "Operations",
        "Your business system (orders, deliveries, stock by yard, money owed, "
        "inquiries) read through its own read-only ALFRED API, with alerts and "
        "a daily picture. ALFRED never changes anything there.",
        True,
        "business",
    ),
    ModuleInfo(
        "research",
        "Product research",
        "Find and score winning products: demand, competition and margin.",
        False,
        "business",
    ),
    ModuleInfo(
        "content",
        "Content",
        "Brand profiles, trending YouTube videos, research with a transparent "
        "score, original scripts, a rules check and named review for regulated "
        "brands, a library and calendar. ALFRED never posts.",
        True,
        "any",
    ),
    ModuleInfo(
        "markets",
        "Stocks and crypto",
        "Watchlist, research, price alerts and your movers in the daily "
        "briefing. Research only, no trading.",
        True,
        "personal",
    ),
    ModuleInfo(
        "health",
        "Health",
        "FreeStyle Libre glucose with its age and trend, time in range, "
        "patterns, and a log of meals, training, sleep and weight. Read-only; "
        "not a medical device; never gives doses.",
        True,
        "personal",
    ),
]


def module_info(module_id: str) -> Optional[ModuleInfo]:
    return next((m for m in CATALOG if m.id == module_id), None)


class ModuleStore:
    """Small JSON file of per-module settings (thread-safe)."""

    def __init__(self, path: Optional[Path] = None) -> None:
        if path is None:
            from openjarvis.core.paths import get_config_dir

            path = get_config_dir() / "modules.json"
        self.path = Path(path)
        self._lock = threading.Lock()

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".modules-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def get(self, module_id: str) -> dict:
        with self._lock:
            return dict(self._read().get(module_id) or {})

    def update(self, module_id: str, **values: Any) -> dict:
        with self._lock:
            data = self._read()
            current = dict(data.get(module_id) or {})
            current.update(values)
            data[module_id] = current
            self._write(data)
            return current

    def enabled(self, module_id: str) -> bool:
        return bool(self.get(module_id).get("enabled"))

    def listing(self, kind: Optional[str] = None) -> list[dict]:
        """The modules that fit a workspace of this kind (all when None)."""
        data = self._read()
        return [
            {**asdict(m), "enabled": bool((data.get(m.id) or {}).get("enabled"))}
            for m in CATALOG
            if kind is None or m.fits(kind)
        ]
