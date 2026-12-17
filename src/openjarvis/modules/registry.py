"""Which modules exist, which are switched on, and their (non-secret) settings.

Settings live in ``modules.json`` next to ``personal.json``; keys live in the
private secrets file (``personal-secrets.json``) through ``PersonalStore``.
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


CATALOG: list[ModuleInfo] = [
    ModuleInfo(
        "store",
        "Store",
        "Your Shopify store: sales, orders to ship, stock and profit, by screen "
        "and by voice. Changes wait for your approval.",
        True,
    ),
    ModuleInfo(
        "research",
        "Product research",
        "Find and score winning products: demand, competition and margin.",
        False,
    ),
    ModuleInfo(
        "social",
        "Social media",
        "Plan, make and post content for your accounts.",
        False,
    ),
    ModuleInfo(
        "markets",
        "Stocks and crypto",
        "Watchlist, research, price alerts and your movers in the daily "
        "briefing. Research only, no trading.",
        True,
    ),
    ModuleInfo(
        "glucose",
        "Blood sugar",
        "FreeStyle Libre readings, trends and your own high and low alerts.",
        False,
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

    def listing(self) -> list[dict]:
        data = self._read()
        return [
            {**asdict(m), "enabled": bool((data.get(m.id) or {}).get("enabled"))}
            for m in CATALOG
        ]
