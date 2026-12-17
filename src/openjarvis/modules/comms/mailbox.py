"""Reading and sending mail with an app password (IMAP and SMTP).

ALFRED opens folders read-only (``EXAMINE``) and fetches with ``BODY.PEEK``,
so nothing is marked as read, moved or deleted in the owner's mailbox. The
only thing it ever sends is a reply the owner approved (or, at automation
level 3, a routine delivery update that passed the draft check).

An app password is used instead of Google or Microsoft sign-in: it doesn't
expire after a week the way a personal Google OAuth client in testing mode
does, and needs no Google verification to share ALFRED with family (see
ADR 0016). It is kept with the workspace's keys (Windows Credential Manager).
"""

from __future__ import annotations

import email
import email.policy
import hashlib
import imaplib
import re
import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import format_datetime, getaddresses, make_msgid, parsedate_to_datetime
from typing import Any, Callable, Optional

TIMEOUT = 30
MAX_BODY = 20_000
BATCH = 50

# provider -> (imap host, imap port, smtp host, smtp port, smtp security, help)
PRESETS: dict[str, dict[str, Any]] = {
    "gmail": {
        "name": "Gmail",
        "imap": ("imap.gmail.com", 993),
        "smtp": ("smtp.gmail.com", 465, "ssl"),
        "help": "myaccount.google.com/apppasswords (needs 2-Step Verification)",
    },
    "microsoft": {
        "name": "Microsoft 365 / Outlook",
        "imap": ("outlook.office365.com", 993),
        "smtp": ("smtp.office365.com", 587, "starttls"),
        "help": "account.microsoft.com/security, then App passwords (if your "
        "account allows them)",
    },
    "icloud": {
        "name": "iCloud Mail",
        "imap": ("imap.mail.me.com", 993),
        "smtp": ("smtp.mail.me.com", 587, "starttls"),
        "help": "account.apple.com, Sign-In and Security, App-Specific Passwords",
    },
    "zoho": {
        "name": "Zoho Mail",
        "imap": ("imap.zoho.com", 993),
        "smtp": ("smtp.zoho.com", 465, "ssl"),
        "help": "accounts.zoho.com, Security, App Passwords",
    },
    "other": {
        "name": "Other (IMAP and SMTP)",
        "imap": ("", 993),
        "smtp": ("", 465, "ssl"),
        "help": "your email provider's settings page",
    },
}


class MailError(RuntimeError):
    """Something went wrong with the mailbox; the message is for people."""


@dataclass
class Account:
    provider: str
    address: str
    password: str
    imap_host: str = ""
    imap_port: int = 993
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_security: str = "ssl"  # "ssl" or "starttls"

    @classmethod
    def build(
        cls,
        provider: str,
        address: str,
        password: str,
        imap_host: str = "",
        imap_port: int = 0,
        smtp_host: str = "",
        smtp_port: int = 0,
        smtp_security: str = "",
    ) -> "Account":
        preset = PRESETS.get(provider)
        if preset is None:
            raise MailError("Choose your email provider.")
        address = (address or "").strip()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", address):
            raise MailError("That isn't an email address.")
        password = re.sub(r"\s+", "", password or "")  # Google shows it in groups
        ih, ip = preset["imap"]
        sh, sp, ss = preset["smtp"]
        if provider == "other":
            ih, sh = (imap_host or "").strip(), (smtp_host or "").strip()
            if not ih or not sh:
                raise MailError("Add your provider's IMAP and SMTP server names.")
            ip, sp = int(imap_port or ip), int(smtp_port or sp)
            ss = smtp_security or ss
            if ss not in ("ssl", "starttls"):
                raise MailError("SMTP security must be SSL or STARTTLS.")
        return cls(provider, address, password, ih, ip, sh, sp, ss)


def _imap(host: str, port: int) -> imaplib.IMAP4:
    return imaplib.IMAP4_SSL(
        host, port, ssl_context=ssl.create_default_context(), timeout=TIMEOUT
    )


def _smtp(host: str, port: int, security: str) -> smtplib.SMTP:
    ctx = ssl.create_default_context()
    if security == "ssl":
        return smtplib.SMTP_SSL(host, port, context=ctx, timeout=TIMEOUT)
    conn = smtplib.SMTP(host, port, timeout=TIMEOUT)
    conn.starttls(context=ctx)
    return conn


def _check_public(account: Account) -> None:
    """For a custom server: only public hosts (never this PC or the LAN)."""
    if account.provider != "other":
        return
    from openjarvis.connectors.imap import validate_imap_endpoint

    try:
        validate_imap_endpoint(account.imap_host, account.imap_port)
        validate_imap_endpoint(account.smtp_host, account.smtp_port)
    except ValueError as exc:
        raise MailError(f"That mail server can't be used: {exc}.") from exc


def _login_error(exc: Exception, provider: str) -> MailError:
    text = str(exc)
    name = PRESETS.get(provider, {}).get("name", "The mail server")
    if re.search(r"auth|credential|password|login|535|534", text, re.I):
        hint = PRESETS.get(provider, {}).get("help", "")
        return MailError(
            f"{name} refused the email or app password (invalid login). Use an "
            f"app password, not your normal password: {hint}."
        )
    return MailError(f"Couldn't reach {name} ({text[:160]}).")


class Mailbox:
    def __init__(
        self,
        account: Account,
        imap_factory: Callable[[str, int], Any] = _imap,
        smtp_factory: Callable[[str, int, str], Any] = _smtp,
        check_hosts: bool = True,
    ) -> None:
        self.account = account
        self.imap_factory = imap_factory
        self.smtp_factory = smtp_factory
        self.check_hosts = check_hosts

    # -- connections ----------------------------------------------------------

    def _open_imap(self):
        a = self.account
        if self.check_hosts:
            _check_public(a)
        try:
            conn = self.imap_factory(a.imap_host, a.imap_port)
        except (OSError, imaplib.IMAP4.error) as exc:
            raise _login_error(exc, a.provider) from exc
        try:
            conn.login(a.address, a.password)
        except (imaplib.IMAP4.error, OSError) as exc:
            _close(conn)
            raise _login_error(exc, a.provider) from exc
        return conn

    def _open_smtp(self):
        a = self.account
        if self.check_hosts:
            _check_public(a)
        try:
            conn = self.smtp_factory(a.smtp_host, a.smtp_port, a.smtp_security)
            conn.login(a.address, a.password)
        except (smtplib.SMTPException, OSError) as exc:
            raise _login_error(exc, a.provider) from exc
        return conn

    def check(self) -> None:
        """Sign in to both servers (raises MailError)."""
        _close(self._open_imap())
        conn = self._open_smtp()
        try:
            conn.quit()
        except (smtplib.SMTPException, OSError):
            pass

    # -- reading --------------------------------------------------------------

    def fetch(self, since: datetime, limit: int = 300) -> list[dict]:
        """Inbox and sent mail since ``since``, newest ``limit`` of each."""
        conn = self._open_imap()
        try:
            out = self._folder(conn, "INBOX", "inbox", since, limit)
            sent = _sent_folder(conn)
            if sent:
                out += self._folder(conn, sent, "sent", since, limit)
            return out
        finally:
            _close(conn)

    def _folder(self, conn, name: str, box: str, since: datetime, limit: int):
        typ, _ = conn.select(_quote(name), readonly=True)
        if typ != "OK":
            return []
        day = since.astimezone(timezone.utc).strftime("%d-%b-%Y")
        typ, data = conn.uid("SEARCH", None, "SINCE", day)
        if typ != "OK" or not data or not data[0]:
            return []
        uids = data[0].split()[-limit:]
        out: list[dict] = []
        for i in range(0, len(uids), BATCH):
            chunk = b",".join(uids[i : i + BATCH]).decode()
            typ, resp = conn.uid("FETCH", chunk, "(BODY.PEEK[])")
            if typ != "OK":
                continue
            for part in resp or []:
                if isinstance(part, tuple) and len(part) >= 2:
                    msg = parse(part[1], box)
                    if msg and msg["ts"] >= since.timestamp() - 86400:
                        out.append(msg)
        return out

    # -- sending --------------------------------------------------------------

    def send(
        self,
        to: str,
        subject: str,
        body: str,
        in_reply_to: str = "",
        references: str = "",
    ) -> str:
        """Send one plain-text email; returns its Message-ID."""
        msg = EmailMessage()
        msg["From"] = self.account.address
        msg["To"] = to
        msg["Subject"] = subject
        msg["Date"] = format_datetime(datetime.now(timezone.utc))
        domain = self.account.address.rsplit("@", 1)[-1]
        mid = make_msgid(domain=domain)
        msg["Message-ID"] = mid
        if in_reply_to:
            msg["In-Reply-To"] = in_reply_to
            msg["References"] = (references + " " + in_reply_to).strip()
        msg.set_content(body)
        conn = self._open_smtp()
        try:
            conn.send_message(msg)
        except (smtplib.SMTPException, OSError) as exc:
            raise MailError(f"The email wasn't sent ({str(exc)[:160]}).") from exc
        finally:
            try:
                conn.quit()
            except (smtplib.SMTPException, OSError):
                pass
        return mid


# -- helpers -------------------------------------------------------------------


def _close(conn) -> None:
    try:
        conn.logout()
    except Exception:  # noqa: BLE001 - already closed
        pass


def _quote(name: str) -> str:
    return name if name == "INBOX" else '"' + name.replace('"', '\\"') + '"'


def _sent_folder(conn) -> str:
    """The folder flagged \\Sent (Gmail: "[Gmail]/Sent Mail")."""
    try:
        typ, data = conn.list()
    except imaplib.IMAP4.error:
        return ""
    if typ != "OK":
        return ""
    fallback = ""
    for line in data or []:
        text = line.decode(errors="replace") if isinstance(line, bytes) else str(line)
        m = re.match(r'\((?P<flags>[^)]*)\)\s+(?:"[^"]*"|NIL)\s+(?P<name>.+)$', text)
        if not m:
            continue
        name = m.group("name").strip().strip('"')
        if "\\sent" in m.group("flags").lower():
            return name
        if name.lower() in ("sent", "sent items", "sent messages", "inbox.sent"):
            fallback = name
    return fallback


def _addr(value: str) -> tuple[str, str]:
    pairs = getaddresses([value or ""])
    if not pairs:
        return "", ""
    name, addr = pairs[0]
    return name.strip(), addr.strip().lower()


def _addrs(value: str) -> list[str]:
    return [a.strip().lower() for _, a in getaddresses([value or ""]) if a.strip()]


def message_key(message_id: str) -> str:
    return hashlib.sha1(message_id.encode("utf-8", "replace")).hexdigest()[:20]


def parse(raw: bytes, box: str = "inbox") -> Optional[dict]:
    """One raw email -> a plain dict (no attachments' contents)."""
    try:
        msg = email.message_from_bytes(raw, policy=email.policy.default)
    except Exception:  # noqa: BLE001 - malformed mail
        return None
    date = msg.get("Date", "")
    try:
        when = parsedate_to_datetime(str(date))
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        ts = when.timestamp()
    except (TypeError, ValueError, IndexError):
        ts = 0.0
    from_name, from_addr = _addr(str(msg.get("From", "")))
    _, reply_to = _addr(str(msg.get("Reply-To", "")))
    subject = str(msg.get("Subject", "") or "").strip()
    mid = str(msg.get("Message-ID", "") or "").strip()
    if not mid:
        mid = "<" + hashlib.sha1(f"{from_addr}|{date}|{subject}".encode()).hexdigest()
        mid += "@alfred.local>"
    text, html = "", ""
    try:
        part = msg.get_body(preferencelist=("plain",))
        if part is not None:
            text = part.get_content()
        hpart = msg.get_body(preferencelist=("html",))
        if hpart is not None:
            html = hpart.get_content()
    except Exception:  # noqa: BLE001 - odd encodings
        pass
    if not text and html:
        from openjarvis.connectors.gmail import _html_to_text

        text = _html_to_text(html)
    links = re.findall(r"""href\s*=\s*["']([^"']+)["']""", html or "", re.I)
    links += re.findall(r"https?://[^\s<>\")]+", text or "")
    attachments = [
        p.get_filename() or "file"
        for p in msg.iter_attachments()
        if p.get_content_disposition() == "attachment"
    ]
    return {
        "key": message_key(mid),
        "message_id": mid,
        "in_reply_to": str(msg.get("In-Reply-To", "") or "").strip(),
        "references": " ".join(str(msg.get("References", "") or "").split()),
        "box": box,
        "ts": ts,
        "from_name": from_name[:120],
        "from": from_addr,
        "reply_to": reply_to,
        "to": _addrs(str(msg.get("To", ""))),
        "cc": _addrs(str(msg.get("Cc", ""))),
        "subject": subject[:300],
        "text": (text or "").replace("\r\n", "\n")[:MAX_BODY],
        "links": list(dict.fromkeys(links))[:40],
        "attachments": attachments[:20],
        "auth": str(msg.get("Authentication-Results", "") or "")[:500],
        # Newsletters, receipts and robots: no one is waiting for a reply.
        "bulk": bool(
            msg.get("List-Unsubscribe")
            or str(msg.get("Precedence", "")).lower() in ("bulk", "list", "junk")
            or str(msg.get("Auto-Submitted", "no")).lower() not in ("", "no")
            or re.match(
                r"(no-?reply|do-?not-?reply|mailer-daemon|notifications?)@", from_addr
            )
        ),
    }
