"""Client for a business system's read-only ALFRED API (contract: docs/ops-api.md).

The business's developer adds the API to their own app. ALFRED holds one
revocable bearer key, makes only GET requests over HTTPS, and never sees a
login or database password. The key is never put in an error message.
"""

from __future__ import annotations

import ipaddress
import socket
from typing import Any, Callable, Optional
from urllib.parse import urlsplit

import httpx

ENDPOINTS = (
    "summary",
    "orders",
    "dispatch",
    "stock",
    "pipeline",
    "inquiries",
    "alerts",
    "money/owed",
    "changes",
)


class OpsError(Exception):
    """Something the owner can act on; ``status`` is the HTTP status if any."""

    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


def normalise_url(url: str) -> str:
    """'example.com/api/alfred/v1/' -> 'https://example.com/api/alfred/v1'."""
    url = (url or "").strip().rstrip("/")
    if not url:
        raise OpsError("Enter the address of the ALFRED API.")
    if "://" not in url:
        url = "https://" + url
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise OpsError("The address must start with https://.")
    if not parts.hostname or parts.username or parts.password:
        raise OpsError("That doesn't look like a web address.")
    if parts.query or parts.fragment:
        raise OpsError("Leave out anything after ? or # in the address.")
    return f"https://{parts.netloc}{parts.path}"


def check_public(url: str) -> None:
    """The key only goes to a public internet address, never inside the network."""
    host = urlsplit(url).hostname or ""
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except OSError as exc:
        raise OpsError(f"Couldn't find {host}. Check the address.") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise OpsError(f"{host} is not a public internet address.")


class OpsClient:
    """GET-only client. ``transport`` lets tests plug in a fake server."""

    def __init__(
        self,
        base_url: str,
        token: str,
        transport: Optional[httpx.BaseTransport] = None,
        timeout: float = 20.0,
    ) -> None:
        self.base_url = normalise_url(base_url)
        self._token = token.strip()
        self._http = httpx.Client(
            transport=transport,
            timeout=timeout,
            follow_redirects=False,  # never carry the key to another address
            headers={"User-Agent": "ALFRED-ops/1", "Accept": "application/json"},
        )

    def get(self, endpoint: str, **params: Any) -> dict:
        if endpoint not in ENDPOINTS:
            raise ValueError(f"Unknown endpoint {endpoint}")
        query = {k: v for k, v in params.items() if v not in (None, "")}
        try:
            r = self._http.get(
                f"{self.base_url}/{endpoint}",
                params=query,
                headers={"Authorization": f"Bearer {self._token}"},
            )
        except httpx.HTTPError as exc:
            raise OpsError(
                f"Couldn't reach the business system ({type(exc).__name__})."
            ) from None
        if r.status_code == 401:
            raise OpsError(
                "The business system refused the key: it needs a new key.", 401
            )
        if r.status_code == 403:
            raise OpsError("The key isn't allowed to read this.", 403)
        if r.status_code == 404:
            raise OpsError("This part of the API isn't there yet.", 404)
        if r.status_code == 429:
            raise OpsError("Too many requests; ALFRED will try again later.", 429)
        if 300 <= r.status_code < 400:
            raise OpsError(
                "The API tried to redirect; check the address.", r.status_code
            )
        if r.status_code >= 400:
            raise OpsError(
                f"The business system answered with an error ({r.status_code}).",
                r.status_code,
            )
        try:
            data = r.json()
        except ValueError:
            raise OpsError("The API didn't answer with JSON.") from None
        if not isinstance(data, dict):
            raise OpsError("The API's answer wasn't in the expected shape.")
        return data

    def close(self) -> None:
        self._http.close()


ClientFactory = Callable[[str, str], OpsClient]
