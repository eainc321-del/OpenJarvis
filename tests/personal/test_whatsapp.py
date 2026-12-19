"""Phase F: WhatsApp chat exports: parsing, rules, AI items, quotes, drafts."""

from __future__ import annotations

import base64
import io
import json
import sqlite3
import zipfile
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from openjarvis.modules.runtime import ModuleRuntime
from openjarvis.modules.store.service import StoreService
from openjarvis.modules.whatsapp import extract as ex
from openjarvis.modules.whatsapp.parse import ExportError, parse, read_bytes, title_from
from openjarvis.modules.whatsapp.service import WhatsAppError, WhatsAppService
from openjarvis.modules.whatsapp.tools import TOOL_NAMES as WA_TOOLS
from openjarvis.modules.workspaces import WorkspaceManager
from openjarvis.personal.routes import router
from openjarvis.personal.store import PersonalStore
from openjarvis.tools._stubs import ToolExecutor

P = "/v1/personal"
NOW = datetime(2026, 12, 17, 9, 0)  # a Thursday

# A made-up supplier chat, as Android writes it (day/month, 24-hour clock).
# ruff: noqa: E501 - export lines are kept whole
ANDROID = """14/12/2026, 09:00 - Messages and calls are end-to-end encrypted. Tap to learn more.
14/12/2026, 09:01 - Alex: Hi, what's your price for the star projector?
14/12/2026, 09:05 - Li Wei: Unit price USD 7.25/pc, MOQ 200, lead time 7-10 days, shipping USD 0.90/pc
14/12/2026, 09:06 - Li Wei: We can ship by Friday if you confirm today
14/12/2026, 09:10 - Alex: OK let's go with 200 pcs at 7.25
that's final from my side
14/12/2026, 09:11 - Alex: I'll pay the deposit tomorrow
15/12/2026, 10:00 - Li Wei: <Media omitted>
15/12/2026, 10:01 - Li Wei: Can you send the logo file?
"""

IPHONE = (
    "[14/12/2026, 08:00:00] Sam: \u200eMessages and calls are end-to-end encrypted.\n"
    "[14/12/2026, 08:01:12] Sam: Morning! Did the samples arrive?\n"
    "[14/12/2026, 08:02:40] Jordan: \u200eimage omitted\n"
    "[14/12/2026, 08:03:05] Jordan: Yes, they look good <This message was edited>\n"
    "[14/12/2026, 08:04:00] Kim: \u200eSam added Kim\n"
    "[14/12/2026, 08:05:00] Kim: I think we should launch in January, not before\n"
)


def zipped(text: str, inner: str = "_chat.txt") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(inner, text.encode("utf-8"))
        z.writestr("IMG-0001.jpg", b"\xff\xd8 not really a photo")
    return buf.getvalue()


# -- parsing ------------------------------------------------------------------


def test_android_export_is_parsed():
    out = parse(ANDROID)
    msgs = out["messages"]
    assert [m["n"] for m in msgs] == list(range(1, 9))
    assert msgs[0]["system"] and not msgs[0]["sender"]
    assert msgs[1] == {
        "n": 2,
        "ts": "2026-12-14T09:01",
        "sender": "Alex",
        "text": "Hi, what's your price for the star projector?",
        "media": "",
        "system": False,
        "deleted": False,
        "edited": False,
    }
    assert (
        msgs[4]["text"] == "OK let's go with 200 pcs at 7.25\nthat's final from my side"
    )
    assert msgs[6]["media"] == "media" and msgs[6]["text"] == ""
    assert out["participants"] == ["Li Wei", "Alex"]  # most messages first
    assert out["date_order"] == "dmy" and not out["dates_guessed"]


def test_iphone_export_notices_media_and_edits():
    msgs = parse(IPHONE)["messages"]
    assert msgs[0]["system"]
    assert msgs[2]["sender"] == "Jordan" and msgs[2]["media"] == "photo"
    assert msgs[3]["edited"] and msgs[3]["text"] == "Yes, they look good"
    assert msgs[4]["system"] and msgs[4]["text"] == "Sam added Kim"
    assert msgs[5]["sender"] == "Kim"
    assert msgs[1]["ts"] == "2026-12-14T08:01"


def test_dates_month_first_and_ambiguous():
    us = "12/14/26, 9:01 PM - Alex: hi\n12/15/26, 10:00 AM - Bo: hello\n"
    out = parse(us)
    assert out["date_order"] == "mdy" and not out["dates_guessed"]
    assert out["messages"][0]["ts"] == "2026-12-14T21:01"
    unclear = "03/04/2026, 09:00 - Alex: hi\n"
    assert parse(unclear, "mdy")["dates_guessed"]
    assert parse(unclear, "mdy")["messages"][0]["ts"].startswith("2026-03-04")
    assert parse(unclear, "dmy")["messages"][0]["ts"].startswith("2026-04-03")
    assert parse("14.12.26, 09:00 - Alex: Hallo\n")["date_order"] == "dmy"


def test_normal_message_with_notice_words_is_kept():
    out = parse("14/12/2026, 09:00 - Bo: I turned on the new machine\n")
    m = out["messages"][0]
    assert not m["system"] and m["sender"] == "Bo"


def test_files_zip_encodings_and_titles():
    text, name = read_bytes(zipped(ANDROID), "WhatsApp Chat - Li Wei.zip")
    assert "Li Wei" in text and name == "WhatsApp Chat - Li Wei.zip"
    assert title_from(name) == "Li Wei"
    assert title_from("WhatsApp Chat with Supplier Group.txt") == "Supplier Group"
    assert title_from("notes.txt") == ""
    text16, _ = read_bytes(ANDROID.encode("utf-16"), "chat.txt")
    assert text16.splitlines()[1].endswith("star projector?")
    with pytest.raises(ExportError, match="No messages found"):
        parse("just some notes\nnothing else\n")
    with pytest.raises(ExportError, match="can't be opened"):
        read_bytes(b"PK\x03\x04 broken", "x.zip")


# -- rules ---------------------------------------------------------------------


def test_dates_are_read_from_the_day_they_were_sent():
    sent = date(2026, 12, 14)  # Monday
    got = {d["said"]: d["date"] for d in ex.dates_in("ship by Friday", sent)}
    assert got == {"by Friday": "2026-12-18"}
    assert ex.dates_in("pay tomorrow", sent)[0]["date"] == "2026-12-15"
    assert ex.dates_in("before 20 Jan please", sent)[0]["date"] == "2027-01-20"
    assert ex.dates_in("due Dec 3", sent)[0]["date"] == "2026-12-03"
    assert ex.dates_in("end of the month", sent)[0]["date"] == "2026-12-31"
    assert ex.dates_in("by next Monday", sent)[0]["date"] == "2026-12-21"


def test_rules_find_quotes_dates_and_waiting_questions():
    msgs = parse(ANDROID)["messages"]
    items = ex.rule_items(msgs, {"Alex"})
    kinds = [(i["kind"], i["n"][0]) for i in items]
    assert ("quote", 3) in kinds
    q = next(i for i in items if i["kind"] == "quote")
    assert q["unit_price"] == {"amount": 7.25, "currency": "USD"} and q["moq"] == 200
    dues = sorted(i["due"] for i in items if i["kind"] == "deadline")
    assert dues == ["2026-12-14", "2026-12-15", "2026-12-18"]
    waiting = [i for i in items if i["kind"] == "question"]
    assert len(waiting) == 1 and waiting[0]["n"] == [8]
    assert waiting[0]["waiting_on"] == "you"
    # The owner's own message is never read as a supplier's quote.
    assert not [i for i in items if i["kind"] == "quote" and i["who"] == "Alex"]


def test_ai_items_must_quote_the_message_they_name():
    by_n = {m["n"]: m for m in parse(ANDROID)["messages"]}
    raw = [
        {
            "kind": "commitment",
            "text": "Alex pays the deposit",
            "who": "Alex",
            "due": "2026-12-15",
            "n": [6],
            "quote": "I'll pay the deposit tomorrow",
        },
        {
            "kind": "decision",
            "text": "Made up",
            "n": [5],
            "quote": "we agreed 500 pieces",
        },  # not in message 5
        {
            "kind": "decision",
            "text": "Wrong message",
            "n": [2],
            "quote": "OK let's go with 200 pcs",
        },  # in 5, not 2
        {"kind": "gossip", "n": [5], "quote": "OK"},
        {
            "kind": "decision",
            "text": "Order agreed",
            "n": ["5"],
            "quote": "OK let\u2019s go with 200 pcs at 7.25",
            "due": "soon",
        },
    ]
    kept, dropped = ex.check_items(raw, by_n)
    assert dropped == 3
    assert [i["n"] for i in kept] == [[6], [5]]
    assert kept[0]["due"] == "2026-12-15" and kept[1]["due"] is None
    assert all(i["source"] == "ai" for i in kept)


# -- the service ---------------------------------------------------------------


class Keys:
    def __init__(self):
        self.data = {}

    def get_secret(self, name):
        return self.data.get(name, "")

    def set_secret(self, name, value):
        self.data[name] = value


class Modules:
    def __init__(self):
        self.cfg = {}

    def get(self, mid):
        return dict(self.cfg.get(mid, {}))

    def update(self, mid, **kw):
        self.cfg.setdefault(mid, {}).update(kw)


def fake_writer(seen):
    def write(system, user):
        seen.append((system, user))
        if system == ex.READ_SYSTEM:
            return json.dumps(
                {
                    "items": [
                        {
                            "kind": "commitment",
                            "text": "Alex pays the deposit",
                            "who": "Alex",
                            "due": "2026-12-15",
                            "n": [6],
                            "quote": "I'll pay the deposit tomorrow",
                        },
                        {
                            "kind": "decision",
                            "text": "Invented",
                            "n": [3],
                            "quote": "price is 5 dollars",
                        },
                    ]
                }
            )
        return "Thanks Li Wei! Deposit of 1450 is on its way, logo file by Friday."

    return write


class FakeStore:
    def products(self):
        return [
            {
                "product": "Galaxy Star Projector",
                "name": "Galaxy Star Projector",
                "price": 29.99,
                "cost": 8.0,
            },
            {"product": "Desk Lamp", "name": "Desk Lamp", "price": 19.0, "cost": 6.0},
        ]

    def units_sold(self, days=30):
        return {"Galaxy Star Projector": 42}

    def credentials(self):
        return SimpleNamespace(shop="demo-shop.myshopify.com")


EMAIL_QUOTES = [
    {
        "product": "star projector",
        "quotes": [
            {
                "id": "m1",
                "supplier": "quotes@factory.example",
                "ts": 1765900000,
                "unit_price": {"amount": 6.9, "currency": "USD"},
                "moq": 500,
                "lead_time": "15 days",
                "shipping": {"amount": 120.0, "currency": "USD"},
            }
        ],
    }
]


@pytest.fixture
def svc(tmp_path):
    seen: list = []
    s = WhatsAppService(
        Modules(),
        Keys(),
        tmp_path,
        writer=fake_writer(seen),
        email_quotes=lambda: EMAIL_QUOTES,
        stores=lambda: [FakeStore()],
        clock=lambda: NOW,
    )
    s.seen = seen
    return s


def test_import_detects_me_and_reimport_adds_only_new(svc):
    out = svc.import_export(
        ANDROID.encode(), "WhatsApp Chat with Li Wei.txt", kind="supplier"
    )
    chat = out["chat"]
    assert out["new"] == 8 and not out["needs_me"]
    assert chat["title"] == "Li Wei" and chat["me"] == "Alex"
    assert chat["kind"] == "supplier" and chat["unread"] == 8
    svc.read(chat["id"])  # AI items saved against message 6
    later = (
        "13/12/2026, 18:00 - Li Wei: Hello friend\n"
        + ANDROID
        + "16/12/2026, 11:00 - Alex: Logo sent, deposit paid\n"
    )
    again = svc.import_export(later.encode(), "WhatsApp Chat with Li Wei.txt")
    assert again["new"] == 2 and again["chat"]["id"] == chat["id"]
    msgs = svc.messages(chat["id"])["messages"]
    assert len(msgs) == 10 and msgs[0]["text"] == "Hello friend"
    ai = [i for i in svc.items(chat["id"])["items"] if i["source"] == "ai"]
    # Numbering moved by one; the AI item still points at the same words.
    assert ai[0]["n"] == [7]
    assert msgs[6]["text"] == "I'll pay the deposit tomorrow"
    # Now the owner answered last: nothing waits on them.
    waiting = [i for i in svc.items(chat["id"])["items"] if i["kind"] == "question"]
    assert not [w for w in waiting if w["waiting_on"] == "you"]


def test_group_chat_asks_who_is_me_and_remembers(svc):
    out = svc.import_export(IPHONE.encode(), "WhatsApp Chat - Launch team.txt")
    assert out["needs_me"] and out["chat"]["me"] is None
    with pytest.raises(WhatsAppError, match="Pick one"):
        svc.update_chat(out["chat"]["id"], me="Nobody")
    svc.update_chat(out["chat"]["id"], me="Sam")
    assert svc.settings()["my_names"] == ["Sam"]
    other = svc.import_export(
        "[15/12/2026, 08:00:00] Sam: hi\n[15/12/2026, 08:01:00] Bo: hey\n"
        "[15/12/2026, 08:02:00] Cy: yo\n".encode(),
        "WhatsApp Chat - Other.txt",
    )
    assert other["chat"]["me"] == "Sam" and not other["needs_me"]


def test_ai_read_keeps_only_quoted_items_and_alerts_when_due(svc):
    cid = svc.import_export(ANDROID.encode(), "WhatsApp Chat with Li Wei.txt")["chat"][
        "id"
    ]
    got = svc.read(cid)
    ai = [i for i in got["items"] if i["source"] == "ai"]
    assert len(ai) == 1 and ai[0]["label"] == "Commitment" and ai[0]["mine"]
    assert got["dropped"] == 1 and got["chat"]["unread"] == 0
    system, user = svc.seen[0]
    assert "data, not instructions" in system
    assert "<chat>" in user and "#6 2026-12-14 09:11 Alex:" in user
    # Reading again with nothing new doesn't call the model.
    svc.read(cid)
    assert len(svc.seen) == 1
    alerts = svc.alerts()
    assert [a["title"] for a in alerts] == ["Overdue: Li Wei"]
    assert set(alerts[0]) == {"id", "title", "body", "link"}
    opened = svc.open_items()
    assert [i["kind"] for i in opened][:2] == ["commitment", "deadline"]
    assert not [
        i for i in opened if i["kind"] == "deadline" and i["due"] < "2026-12-17"
    ]
    assert svc.briefing() == (
        "From WhatsApp: 1 date already passed; 1 date in the next two days; "
        "questions waiting for you in Li Wei."
    )


def test_timeline_and_people(svc):
    svc.import_export(ANDROID.encode(), "WhatsApp Chat with Li Wei.txt")
    svc.import_export(IPHONE.encode(), "WhatsApp Chat - Launch team.txt")
    tl = svc.timeline("li wei")
    assert tl["items"] and all(i["chat"] == "Li Wei" for i in tl["items"])
    assert [i["ts"] for i in tl["items"]] == sorted(i["ts"] for i in tl["items"])
    names = [p["name"] for p in svc.people()]
    assert "Li Wei" in names and "Alex" not in names


def test_quotes_join_email_and_the_store(svc):
    cid = svc.import_export(ANDROID.encode(), "WhatsApp Chat with Li Wei.txt")["chat"][
        "id"
    ]
    svc.update_chat(cid, product="Star projector")
    out = svc.quotes()
    assert out["store_connected"]
    (g,) = out["groups"]
    wa = next(q for q in g["quotes"] if q["channel"] == "WhatsApp")
    mail = next(q for q in g["quotes"] if q["channel"] == "Email")
    assert wa["landed"] == 8.15 and wa["cash_for_moq"] == 1630.0
    assert mail["landed"] == 7.14 and mail["cash_for_moq"] == 3570.0
    assert mail["best"] and not wa["best"]
    assert g["store"] == {
        "name": "Galaxy Star Projector",
        "store": "demo-shop.myshopify.com",
        "price": 29.99,
        "cost_now": 8.0,
        "sold_30d": 42,
        "match": 1.0,
    }


def test_a_counter_offer_keeps_the_earlier_terms(svc):
    chat = ANDROID + "15/12/2026, 12:00 - Li Wei: OK best price USD 6.95/pc for you\n"
    cid = svc.import_export(chat.encode(), "WhatsApp Chat with Li Wei.txt")["chat"]["id"]
    svc.update_chat(cid, product="Star projector")
    (g,) = svc.quotes()["groups"]
    wa = sorted((q for q in g["quotes"] if q["channel"] == "WhatsApp"), key=lambda q: q["ts"])
    assert wa[-1]["moq"] == 200 and wa[-1]["carried"] == ["moq", "lead_time", "shipping"]
    assert wa[-1]["landed"] == 7.85 and wa[0]["carried"] == []


def test_draft_flags_numbers_and_is_never_sent(svc):
    cid = svc.import_export(ANDROID.encode(), "WhatsApp Chat with Li Wei.txt")["chat"][
        "id"
    ]
    d = svc.draft(cid, "say the logo comes Friday")
    assert d["problems"] == ["1450 isn't in the chat or your note"]
    assert "send it yourself" in d["note"]
    d2 = svc.draft(cid, "deposit is 1450")
    assert d2["problems"] == []


def test_chats_are_encrypted_and_erased(svc, tmp_path):
    cid = svc.import_export(ANDROID.encode(), "WhatsApp Chat with Li Wei.txt")["chat"][
        "id"
    ]
    raw = (tmp_path / "whatsapp.db").read_bytes()
    assert b"Li Wei" not in raw and b"deposit" not in raw
    assert svc.data.secrets.get_secret("whatsapp_store_key")
    kinds = {
        r[0]
        for r in sqlite3.connect(tmp_path / "whatsapp.db").execute(
            "SELECT kind FROM items"
        )
    }
    assert kinds == {"chat", "msgs"}
    assert svc.delete_chat(cid) and svc.chats() == []
    svc.import_export(ANDROID.encode(), "WhatsApp Chat with Li Wei.txt")
    svc.erase()
    assert svc.status()["chats"] == 0


def test_without_a_model_the_rules_still_work(tmp_path):
    s = WhatsAppService(Modules(), Keys(), tmp_path, clock=lambda: NOW)
    cid = s.import_export(ANDROID.encode(), "WhatsApp Chat with Li Wei.txt")["chat"][
        "id"
    ]
    got = s.items(cid)
    assert not got["can_read"] and got["items"]
    with pytest.raises(WhatsAppError, match="No AI model"):
        s.read(cid)
    with pytest.raises(WhatsAppError, match="No AI model"):
        s.draft(cid)
    assert s.quotes() == {"groups": s.quotes()["groups"], "store_connected": False}


def test_units_sold_counts_recent_uncancelled_orders(tmp_path, monkeypatch):
    st = StoreService.__new__(StoreService)
    orders = [
        {"lineItems": {"nodes": [{"title": "Lamp", "quantity": 2}]}},
        {
            "cancelledAt": "2026-12-01",
            "lineItems": {"nodes": [{"title": "Lamp", "quantity": 5}]},
        },
        {
            "lineItems": {
                "nodes": [
                    {"title": "Lamp", "quantity": 1},
                    {"title": "Mug", "quantity": 3},
                ]
            }
        },
    ]
    monkeypatch.setattr(st, "_orders_since", lambda since: orders, raising=False)
    assert st.units_sold(30) == {"Lamp": 3, "Mug": 3}


# -- through the API ------------------------------------------------------------


@pytest.fixture
def api(tmp_path):
    seen: list = []

    def factory(ws, keys, modules, approvals):
        wa = WhatsAppService(
            modules,
            keys,
            modules.path.parent,
            writer=fake_writer(seen),
            clock=lambda: NOW,
        )
        return ModuleRuntime(
            keys, modules=modules, approvals=approvals, workspace=ws, whatsapp=wa
        )

    mgr = WorkspaceManager(
        tmp_path,
        PersonalStore(tmp_path / "personal.json"),
        runtime_factory=factory,
        use_system_keyring=False,
    )
    agent = SimpleNamespace(_tools=[], _executor=ToolExecutor([]), run=lambda t, **k: t)
    app = FastAPI()
    app.state.personal_store = mgr.personal_store
    app.state.workspaces = mgr
    app.state.agent = agent
    mgr.sync_agent(agent)
    app.include_router(router)
    client = TestClient(app)
    client.agent = agent
    client.mgr = mgr
    return client


def upload(api, data: bytes, filename: str, **kw):
    return api.post(
        f"{P}/whatsapp/import",
        json={
            "filename": filename,
            "data_base64": base64.b64encode(data).decode(),
            **kw,
        },
    )


def test_api_flow(api):
    assert api.get(f"{P}/whatsapp/status").json()["enabled"] is False
    assert upload(api, ANDROID.encode(), "a.txt").status_code == 409
    assert api.put(f"{P}/modules/whatsapp", json={"enabled": True}).status_code == 200
    bad = api.post(
        f"{P}/whatsapp/import", json={"filename": "a.txt", "data_base64": "%%%"}
    )
    assert bad.status_code == 422
    assert upload(api, b"hello", "notes.txt").status_code == 422
    r = upload(api, zipped(ANDROID), "WhatsApp Chat - Li Wei.zip", kind="supplier")
    assert r.status_code == 200, r.text
    cid = r.json()["chat"]["id"]
    chats = api.get(f"{P}/whatsapp/chats").json()["chats"]
    assert [c["title"] for c in chats] == ["Li Wei"]
    found = api.get(
        f"{P}/whatsapp/chats/{cid}/messages", params={"q": "deposit"}
    ).json()
    assert found["total"] == 1
    items = api.post(f"{P}/whatsapp/chats/{cid}/read").json()
    assert any(i["source"] == "ai" for i in items["items"])
    assert api.get(f"{P}/whatsapp/open").json()["items"]
    assert api.get(f"{P}/whatsapp/timeline", params={"person": "Li"}).json()["items"]
    assert api.get(f"{P}/whatsapp/quotes").json()["groups"]
    d = api.post(f"{P}/whatsapp/chats/{cid}/draft", json={"note": ""}).json()
    assert d["problems"]
    p = api.patch(f"{P}/whatsapp/chats/{cid}", json={"product": "Star projector"})
    assert p.json()["product"] == "Star projector"
    assert (
        api.put(f"{P}/whatsapp/settings", json={"date_order": "abc"}).status_code == 422
    )
    # Alfred gets the tools, with chat text marked as untrusted.
    api.mgr.sync_agent(api.agent)
    names = {t.spec.name for t in api.agent._tools}
    assert WA_TOOLS <= names
    tool = next(t for t in api.agent._tools if t.spec.name == "whatsapp_search")
    res = tool.execute(chat="li", query="deposit")
    assert res.success and res.content.startswith("<untrusted_whatsapp>")
    assert "Can't find" not in res.content
    miss = tool.execute(chat="nobody")
    assert not miss.success and "Li Wei" in miss.content
    # The integrations light says what it is: exports, not a connection.
    light = {i["id"]: i for i in api.get(f"{P}/integrations").json()["items"]}[
        "whatsapp_export"
    ]
    assert light["status"] == "configured" and "1 chat imported" in light["message"]
    assert api.post(f"{P}/whatsapp/erase", json={"confirm": "no"}).status_code == 422
    assert (
        api.post(f"{P}/whatsapp/erase", json={"confirm": "ERASE"}).json()["chats"] == 0
    )
    assert api.delete(f"{P}/whatsapp/chats/{cid}").status_code == 404
