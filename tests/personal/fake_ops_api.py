"""A pretend business system that answers like jarvis/OPS_API.md says.

Made-up container-yard data, no real company. Plug it into OpsClient with
``FakeOps().factory`` (an httpx.MockTransport underneath).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import httpx

from openjarvis.modules.ops.client import OpsClient

BASE = "https://ops.example.com/api/alfred/v1"
TZ = timezone(timedelta(hours=-5))


def make_key() -> str:
    # Built at runtime so no key-looking string sits in the repository.
    return "biz_" + "test_" + "k" * 28


class FakeOps:
    def __init__(self, now: datetime) -> None:
        self.now = now
        self.key = make_key()
        self.scopes = {"ops", "money"}
        self.missing: set[str] = set()  # endpoints not built yet (404)
        self.calls: list[tuple[str, str, dict]] = []
        today = now.date()
        tomorrow = today + timedelta(days=1)
        self.runs = {
            today.isoformat(): [
                {
                    "date": today.isoformat(),
                    "driver": "Truck 1",
                    "slot": "AM",
                    "orders": ["1042"],
                    "confirmed": True,
                    "delivered": True,
                },
                {
                    "date": today.isoformat(),
                    "driver": "Hauler B",
                    "slot": "PM",
                    "orders": ["1045", "1046"],
                    "confirmed": True,
                    "delivered": False,
                },
            ],
            tomorrow.isoformat(): [
                {
                    "date": tomorrow.isoformat(),
                    "driver": "Truck 1",
                    "slot": "AM",
                    "orders": ["1050"],
                    "confirmed": True,
                    "delivered": False,
                },
                {
                    "date": tomorrow.isoformat(),
                    "driver": "Truck 1",
                    "slot": "PM",
                    "orders": ["1051"],
                    "confirmed": False,
                    "delivered": False,
                },
            ],
        }
        self.past_due = [
            {
                "date": (today - timedelta(days=2)).isoformat(),
                "driver": "Hauler B",
                "slot": "AM",
                "orders": ["1031"],
                "confirmed": True,
                "delivered": False,
            }
        ]
        self.stock = [
            {
                "yard": "North yard",
                "style": "20ft one-trip",
                "count": 9,
                "depotCount": 9,
                "depotReportedAt": today.isoformat(),
                "difference": 0,
                "oversold": False,
            },
            {
                "yard": "North yard",
                "style": "40ft high cube",
                "count": -1,
                "depotCount": 2,
                "depotReportedAt": today.isoformat(),
                "difference": -3,
                "oversold": True,
            },
            {
                "yard": "East yard",
                "style": "20ft used",
                "count": 5,
                "depotCount": None,
                "depotReportedAt": None,
                "difference": None,
                "oversold": False,
            },
        ]
        self.owed = [
            {
                "order": "1019",
                "owedCents": 525000,
                "deliveredAt": (today - timedelta(days=12)).isoformat(),
                "daysSinceDelivery": 12,
                "invoiceId": "inv_19",
                "invoiceStatus": "unpaid",
                "invoiceTotalCents": 525000,
                "orderTotalCents": 545000,
                "mismatch": True,
            },
            {
                "order": "1040",
                "owedCents": 380000,
                "deliveredAt": (today - timedelta(days=2)).isoformat(),
                "daysSinceDelivery": 2,
                "invoiceId": "inv_40",
                "invoiceStatus": "sent",
                "invoiceTotalCents": 380000,
                "orderTotalCents": 380000,
                "mismatch": False,
            },
        ]
        self.inquiries = [
            {
                "id": "inq_1",
                "channel": "website",
                "answered": False,
                "receivedAt": (now - timedelta(hours=5)).isoformat(),
            },
            {
                "id": "inq_2",
                "channel": "phone",
                "answered": False,
                "receivedAt": (now - timedelta(minutes=30)).isoformat(),
            },
        ]
        self.alerts = [
            {
                "id": "al_1",
                "type": "stock",
                "severity": "high",
                "createdAt": now.isoformat(),
                "order": "1046",
                "message": "Sold 3 high cubes, depot shows 2",
            },
            {
                "id": "al_2",
                "type": "note",
                "severity": "low",
                "createdAt": now.isoformat(),
                "order": None,
                "message": "FYI",
            },
        ]

    # -- plumbing ---------------------------------------------------------------

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def factory(self, base_url: str, token: str) -> OpsClient:
        return OpsClient(base_url, token, transport=self.transport())

    def handle(self, request: httpx.Request) -> httpx.Response:
        url = urlsplit(str(request.url))
        path = url.path.split("/api/alfred/v1/", 1)[-1]
        params = dict(request.url.params)
        self.calls.append((request.method, path, params))
        if request.method != "GET":
            return httpx.Response(405)
        if request.headers.get("Authorization") != f"Bearer {self.key}":
            return httpx.Response(401, json={"error": "unauthorized"})
        if path in self.missing:
            return httpx.Response(404)
        handler = getattr(self, "get_" + path.replace("/", "_"), None)
        if handler is None:
            return httpx.Response(404)
        need = "money" if path.startswith("money") else "ops"
        if need not in self.scopes:
            return httpx.Response(403, json={"error": "scope"})
        body = handler(params)
        return httpx.Response(
            200,
            json={"generatedAt": self.now.isoformat(), **body},
            headers={"Cache-Control": "no-store"},
        )

    # -- endpoints --------------------------------------------------------------

    def get_summary(self, _):
        return {
            "currency": "CAD",
            "orders": {"today": 3, "thisWeek": 11},
            "deliveries": {"today": 2, "tomorrow": 2},
            "inquiriesUnanswered": len(
                [i for i in self.inquiries if not i["answered"]]
            ),
            "alertsOpen": len(self.alerts),
            "stockByYard": [
                {"yard": "North yard", "available": 8},
                {"yard": "East yard", "available": 5},
            ],
            "owedCents": sum(i["owedCents"] for i in self.owed)
            if "money" in self.scopes
            else None,
        }

    def get_orders(self, params):
        orders = [
            {
                "number": "1050",
                "status": "booked",
                "style": "20ft one-trip",
                "quantity": 1,
                "yard": "North yard",
                "bookedAt": self.now.isoformat(),
                "deliveryDate": (self.now.date() + timedelta(days=1)).isoformat(),
                "delivered": False,
                "closed": False,
                "city": "Springfield",
            },
            {
                "number": "1042",
                "status": "delivered",
                "style": "20ft one-trip",
                "quantity": 1,
                "yard": "North yard",
                "bookedAt": self.now.isoformat(),
                "deliveryDate": self.now.date().isoformat(),
                "delivered": True,
                "closed": False,
            },
        ]
        if params.get("status"):
            orders = [o for o in orders if o["status"] == params["status"]]
        return {"orders": orders}

    def get_dispatch(self, params):
        day = params.get("date") or self.now.date().isoformat()
        return {"date": day, "runs": self.runs.get(day, []), "pastDue": self.past_due}

    def get_stock(self, _):
        return {"items": self.stock}

    def get_pipeline(self, _):
        return {
            "items": [
                {
                    "style": "40ft high cube",
                    "quantity": 6,
                    "eta": (self.now.date() + timedelta(days=19)).isoformat(),
                    "stage": "on the water",
                    "mode": "boat",
                }
            ]
        }

    def get_inquiries(self, params):
        items = self.inquiries
        if params.get("unanswered") == "true":
            items = [i for i in items if not i["answered"]]
        return {"items": items}

    def get_alerts(self, _):
        return {"items": self.alerts}

    def get_money_owed(self, _):
        return {"currency": "CAD", "items": self.owed}

    def get_changes(self, _):
        return {"items": []}
