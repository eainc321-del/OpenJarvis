"""Read a WhatsApp chat export (the app's own "Export chat" feature).

Android and iPhone write slightly different text files, in the phone's own
date style; a zip (when media was included) holds the text file. This turns
either into a list of messages: number, time, sender, text, and whether it
was media, deleted or a system notice. Nothing is sent anywhere.
"""

from __future__ import annotations

import io
import re
import zipfile
from datetime import datetime
from pathlib import PurePath
from typing import Optional

MAX_BYTES = 30 * 1024 * 1024  # a text export this big is already ~300k messages

_INVISIBLE = dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202b\u202c\u202d\u202e\ufeff"))
_SPACES = {0x202F: " ", 0x00A0: " ", 0x2009: " "}

_DATE = r"(\d{1,4})[./-](\d{1,2})[./-](\d{1,4})"
_TIME = r"(\d{1,2})[:.](\d{2})(?:[:.](\d{2}))?(?:\s*([AaPp])\.?\s?[Mm]\.?)?"
IOS = re.compile(rf"^\[{_DATE},?\s+{_TIME}\]\s?(.*)$")
ANDROID = re.compile(rf"^{_DATE},?\s+{_TIME}\s?[-–]\s(.*)$")
SENDER = re.compile(r"^(.{1,80}?):\s(.*)$", re.S)

MEDIA = [
    (
        re.compile(
            r"^<?(media omitted|médias omis|medien ausgeschlossen|archivo omitido)>?$",
            re.I,
        ),
        "media",
    ),
    (re.compile(r"^(image|photo) omitted$", re.I), "photo"),
    (re.compile(r"^video omitted$", re.I), "video"),
    (re.compile(r"^(audio|voice message) omitted$", re.I), "voice note"),
    (re.compile(r"^sticker omitted$", re.I), "sticker"),
    (re.compile(r"^gif omitted$", re.I), "GIF"),
    (re.compile(r"^(document|contact card|location) omitted$", re.I), "attachment"),
    (re.compile(r"^.*document omitted$", re.I), "attachment"),
    (re.compile(r"^<attached: [^>]+>$", re.I), "attachment"),
    (
        re.compile(
            r"^\S+\.(jpe?g|png|webp|opus|mp4|pdf|vcf|docx?|xlsx?) \(file attached\)",
            re.I,
        ),
        "attachment",
    ),
]
DELETED = re.compile(
    r"^(this message was deleted|you deleted this message|null)$", re.I
)
EDITED = re.compile(r"\s*<this message was edited>$", re.I)
SYSTEM = re.compile(
    r"(end-to-end encrypted|created (the )?group|changed the (subject|group)|"
    r"changed this group's|added you|added \S|left$|joined using|security code "
    r"(with|changed)|was removed|removed \S|now an admin|disappearing messages|"
    r"turned on|turned off|is a contact|blocked this contact|unblocked)",
    re.I,
)

TITLE = re.compile(
    r"^(?:WhatsApp Chat (?:with|-)\s*|Chat de WhatsApp con\s*|"
    r"WhatsApp-Chat mit\s*|Discussion WhatsApp avec\s*)(.+?)(?:\.txt|\.zip)?$",
    re.I,
)


class ExportError(ValueError):
    pass


def _clean(line: str) -> str:
    return line.translate(_INVISIBLE).translate(_SPACES).rstrip("\r")


def read_bytes(data: bytes, filename: str = "") -> tuple[str, str]:
    """The export's text, and the name to title the chat from."""
    if len(data) > MAX_BYTES * 3:
        raise ExportError("That file is too big for a chat export.")
    name = PurePath(filename or "chat.txt").name
    if data[:2] == b"PK":
        try:
            zf = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as exc:
            raise ExportError("That zip file can't be opened.") from exc
        texts = [i for i in zf.infolist() if i.filename.lower().endswith(".txt")]
        if not texts:
            raise ExportError("The zip has no chat text file (.txt) in it.")
        texts.sort(
            key=lambda i: (PurePath(i.filename).name != "_chat.txt", -i.file_size)
        )
        info = texts[0]
        if info.file_size > MAX_BYTES:
            raise ExportError("The chat text in that zip is too big.")
        data = zf.read(info)
        inner = PurePath(info.filename).name
        if inner != "_chat.txt":
            name = inner
    elif len(data) > MAX_BYTES:
        raise ExportError("That file is too big for a chat export.")
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            text = data.decode(enc)
            if enc == "utf-16" and not text.lstrip("\ufeff")[:1].isprintable():
                continue
            return text, name
        except UnicodeDecodeError:
            continue
    raise ExportError("That file isn't a text chat export.")


def title_from(filename: str) -> str:
    stem = PurePath(filename).name
    m = TITLE.match(stem)
    if m:
        return m.group(1).strip()
    return ""


def _order(
    rows: list[tuple[int, int, int]], sep_dot: bool, default: str
) -> tuple[str, bool]:
    """'dmy', 'mdy' or 'ymd' for these dates, and whether it was a guess."""
    if any(a > 31 or a >= 1000 for a, _, _ in rows):
        return "ymd", False
    if any(a > 12 for a, _, _ in rows):
        return "dmy", False
    if any(b > 12 for _, b, _ in rows):
        return "mdy", False
    if sep_dot:
        return "dmy", False
    return default, True


def _when(parts: tuple, order: str) -> Optional[datetime]:
    a, b, c, hh, mm, ss, ampm = parts
    a, b, c = int(a), int(b), int(c)
    if order == "ymd":
        y, mo, d = a, b, c
    elif order == "mdy":
        mo, d, y = a, b, c
    else:
        d, mo, y = a, b, c
    if y < 100:
        y += 2000
    h = int(hh)
    if ampm:
        h = h % 12 + (12 if ampm.lower() == "p" else 0)
    try:
        return datetime(y, mo, d, h, int(mm), int(ss or 0))
    except ValueError:
        return None


def parse(text: str, date_order: str = "dmy") -> dict:
    """{messages, participants, date_order, dates_guessed, skipped}."""
    raw = text.splitlines()
    lines = [_clean(x) for x in raw]
    heads: list[tuple[int, tuple, str, bool]] = []  # line no, date parts, rest, marked
    dot = False
    for i, line in enumerate(lines):
        m = IOS.match(line) or ANDROID.match(line)
        if m:
            g = m.groups()
            # iPhone marks notices and media with an invisible left-to-right
            # mark straight after "Name: ".
            marked = bool(re.search(r":\s\u200e", raw[i][:200]))
            heads.append((i, g[:7], g[7], marked))
            dot = dot or "." in line.split(",")[0][:10]
    if not heads:
        raise ExportError(
            "No messages found. Use WhatsApp's own Export chat (in the chat, "
            "⋮ or the contact's name, then Export chat) and import that file."
        )
    order, guessed = _order(
        [(int(p[0]), int(p[1]), int(p[2])) for _, p, _, _ in heads], dot, date_order
    )
    out: list[dict] = []
    skipped = 0
    for k, (i, parts, rest, marked) in enumerate(heads):
        end = heads[k + 1][0] if k + 1 < len(heads) else len(lines)
        body = "\n".join([rest, *lines[i + 1 : end]]).strip()
        when = _when(parts, order)
        if when is None:
            skipped += 1
            continue
        sm = SENDER.match(body)
        msg = {
            "ts": when.isoformat(timespec="minutes"),
            "sender": "",
            "text": body,
            "media": "",
            "system": False,
            "deleted": False,
            "edited": False,
        }
        if sm is None:
            msg["system"] = True  # Android notices have no "Name:"
        elif marked and SYSTEM.search(sm.group(2)):
            msg["system"] = True  # iPhone notices follow the chat's name
            msg["text"] = sm.group(2).strip()
        else:
            msg["sender"] = sm.group(1).strip()
            msg["text"] = sm.group(2).strip()
        if EDITED.search(msg["text"]):
            msg["text"] = EDITED.sub("", msg["text"])
            msg["edited"] = True
        if DELETED.match(msg["text"]):
            msg["deleted"] = True
            msg["text"] = ""
        else:
            for rx, kind in MEDIA:
                if rx.match(msg["text"]):
                    msg["media"] = kind
                    msg["text"] = ""
                    break
        out.append(msg)
    for n, msg in enumerate(out, start=1):
        msg["n"] = n
    people: dict[str, int] = {}
    for msg in out:
        if msg["sender"]:
            people[msg["sender"]] = people.get(msg["sender"], 0) + 1
    return {
        "messages": out,
        "participants": sorted(people, key=lambda p: -people[p]),
        "counts": people,
        "date_order": order,
        "dates_guessed": guessed,
        "skipped": skipped,
    }
