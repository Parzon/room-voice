"""The orchestrator's HTTP interface, as this device uses it. The only module that sends anything anywhere."""

import http.client
import ipaddress
import json
import ssl
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

CONNECT_SECONDS = 5.0
ANSWER_SECONDS = 40.0
"""Longer than the 20 seconds for which the orchestrator holds a waiting request."""
WAIT_SECONDS = 20
MOST_BYTES = 30_000_000
MAC_CERTIFICATES = Path("/etc/ssl/cert.pem")


class OrchestratorError(Exception):
    """Something went wrong. str() is one sentence for the owner."""


class UnreachableError(OrchestratorError):
    """The request never got there. Asking again does no harm."""


class UnsureError(OrchestratorError):
    """The connection broke after the request was sent: it may have been carried out."""


class RefusedError(OrchestratorError):
    """The orchestrator said no."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Spoken:
    """One sentence of an answer, to be fetched under its number."""

    n: int
    text: str


@dataclass(frozen=True)
class Turn:
    """A turn, as far as this device needs to know it."""

    id: str
    version: int
    state: str
    heard: str
    text: str
    sounds: tuple[Spoken, ...]
    sounds_complete: bool
    confirm_text: str
    needs_tap: bool

    @property
    def is_over(self) -> bool:
        """Nothing more will come."""
        return self.state in ("done", "failed", "stopped", "confirm") and self.sounds_complete


@dataclass(frozen=True)
class News:
    """The result of slow work that nobody has heard yet."""

    n: int
    turn: Turn


def check_address(address: str) -> str:
    """The address without a slash at the end. Raises ValueError with a sentence for the owner.

    Without encryption only this machine and the tailnet are allowed, because recordings go there.
    """
    parts = urlsplit(address)
    host = parts.hostname or ""
    if parts.scheme not in ("http", "https") or not host or parts.path.strip("/") or parts.query:
        raise ValueError(f'"{address}" is not an address like https://server.my-tailnet.ts.net')
    if parts.scheme == "http" and not _is_private(host):
        raise ValueError(f'"{address}" would send your voice unprotected: use https')
    return address.rstrip("/")


def _is_private(host: str) -> bool:
    if host == "localhost" or host.endswith(".ts.net"):
        return True
    try:
        number = ipaddress.ip_address(host)
    except ValueError:
        return False
    return number.is_loopback or number in ipaddress.ip_network("100.64.0.0/10")


class Orchestrator:
    """The orchestrator at one address. May be used by several threads: every request has its own connection."""

    def __init__(
        self, address: str, device: str, session: str, connect_seconds: float = CONNECT_SECONDS
    ) -> None:
        parts = urlsplit(check_address(address))
        self._scheme, self._place = parts.scheme, parts.netloc
        self._device, self._session = device, session
        self._connect_seconds = connect_seconds

    def is_well(self) -> dict[str, Any]:
        """What /health says."""
        return self._json("GET", "/health")

    def hear(self, wav: bytes, started_ms_ago: int) -> Turn:
        """Send a recording. Never repeated here: after an UnsureError it may already be at work."""
        query = {
            "session": self._session,
            "speak": 1,
            "device": self._device,
            "started_ms_ago": started_ms_ago,
        }
        return read_turn(self._json("POST", f"/api/hear?{urlencode(query)}", wav, "audio/wav"))

    def turn(self, turn_id: str, version: int) -> Turn:
        """The turn as soon as it is newer than `version`, or as it is after 20 seconds."""
        query = urlencode({"after": version, "wait": WAIT_SECONDS})
        return read_turn(self._json("GET", f"/api/turns/{turn_id}?{query}"))

    def sound(self, turn_id: str, n: int) -> bytes:
        """One spoken sentence as a WAV file."""
        return self._ask("GET", f"/api/turns/{turn_id}/sounds/{n}", b"", "")

    def played(self, turn_id: str, n: int, event: str) -> None:
        """Report that a sound "started" or "ended"."""
        self._post(f"/api/turns/{turn_id}/played", {"n": n, "event": event})

    def news_played(self, news_n: int, n: int, event: str) -> None:
        """The same for a sound of a piece of news."""
        self._post(f"/api/news/{news_n}/played", {"n": n, "event": event})

    def stop(self, turn_id: str) -> None:
        """Stop a turn that the owner has interrupted."""
        self._post(f"/api/turns/{turn_id}/stop", {})

    def news(self, after: int, wait_seconds: int = WAIT_SECONDS) -> list[News]:
        """News with a number above `after`, oldest first; waits up to `wait_seconds` when there is none."""
        found = self._json("GET", f"/api/news?{urlencode({'after': after, 'wait': wait_seconds})}")
        items = found.get("items", [])
        if not isinstance(items, list):
            raise OrchestratorError("The orchestrator answered something that I do not understand.")
        return [News(_whole(item, "n"), read_turn(item, "turn")) for item in items if isinstance(item, dict)]

    def claim(self, news_n: int) -> bool:
        """Ask to be the one device that speaks this news. False when another one does, or has done."""
        try:
            answer = self._post(f"/api/news/{news_n}/claim", {})
        except RefusedError as error:
            if error.status in (404, 409, 410):
                return False
            raise
        return answer.get("claimed", answer.get("play", True)) is not False

    def _post(self, path: str, values: dict[str, Any]) -> dict[str, Any]:
        body = {**values, "device": self._device, "session": self._session}
        return self._json("POST", path, json.dumps(body).encode(), "application/json")

    def _json(self, method: str, path: str, body: bytes = b"", kind: str = "") -> dict[str, Any]:
        try:
            value = json.loads(self._ask(method, path, body, kind))
        except (ValueError, RecursionError) as error:
            raise OrchestratorError("What answered is not the orchestrator.") from error
        if not isinstance(value, dict):
            raise OrchestratorError("The orchestrator answered something that I do not understand.")
        return value

    def _ask(self, method: str, path: str, body: bytes, kind: str) -> bytes:
        connection = self._connect()
        headers = {"X-Orchestrator": "1", "Origin": f"{self._scheme}://{self._place}"}
        if method == "POST":
            headers |= {"Content-Type": kind, "Content-Length": str(len(body))}
        try:
            connection.request(method, path, body if method == "POST" else None, headers)
            answer = connection.getresponse()
            data = answer.read(MOST_BYTES)
        except (OSError, http.client.HTTPException) as error:
            raise UnsureError("The connection broke before the answer came.") from error
        finally:
            connection.close()
        if answer.status >= 300:
            raise RefusedError(answer.status, _why(answer.status, data))
        return data

    def _connect(self) -> http.client.HTTPConnection:
        connection: http.client.HTTPConnection
        if self._scheme == "https":
            connection = http.client.HTTPSConnection(
                self._place, timeout=self._connect_seconds, context=_trust()
            )
        else:
            connection = http.client.HTTPConnection(self._place, timeout=self._connect_seconds)
        try:
            connection.connect()
        except ssl.SSLError as error:
            raise UnreachableError("The server's certificate is not in order.") from error
        except OSError as error:
            raise UnreachableError(_no_way(error)) from error
        connection.sock.settimeout(ANSWER_SECONDS)
        return connection


def read_turn(data: Mapping[str, Any], id_key: str = "id") -> Turn:
    """Check a turn that came over the network. Raises OrchestratorError."""
    sounds, confirm = data.get("sounds") or [], data.get("confirm") or {}
    try:
        return Turn(
            id=_text(data, id_key),
            version=_whole(data, "version") if "version" in data else 0,
            state=_text(data, "state"),
            heard=_text(data, "heard"),
            text=_text(data, "text"),
            sounds=tuple(Spoken(_whole(sound, "n"), _text(sound, "text")) for sound in sounds),
            sounds_complete=data.get("sounds_complete") is True,
            confirm_text=_text(confirm, "text") if confirm else "",
            needs_tap=bool(confirm) and confirm.get("tap") is not False,
        )
    except (AttributeError, TypeError, ValueError) as error:
        raise OrchestratorError("The orchestrator answered something that I do not understand.") from error


def _text(data: Mapping[str, Any], key: str) -> str:
    value = data.get(key, "")
    if not isinstance(value, str) or (key in ("id", "turn") and not value.replace("-", "").isalnum()):
        raise TypeError(key)
    return value


def _whole(data: Mapping[str, Any], key: str) -> int:
    value = data.get(key)
    if type(value) is not int:
        raise TypeError(key)
    return value


def _why(status: int, data: bytes) -> str:
    if status == 403:
        return "The orchestrator does not accept this address: add its name to extra_hosts in its settings."
    if status in (502, 503, 504):
        return "The server is there, but the orchestrator does not run."
    try:
        error = json.loads(data)["error"]
    except (ValueError, KeyError, TypeError):
        error = f"status {status}"
    return f"The orchestrator refused: {str(error)[:200]}."


def _no_way(error: OSError) -> str:
    if isinstance(error, ConnectionRefusedError):
        return "The server is there, but the orchestrator does not run."
    if isinstance(error, TimeoutError):
        return "The server does not answer. Is it switched on?"
    return "I cannot reach the server. Is Tailscale on, and is there a network?"


def _trust() -> ssl.SSLContext:
    context = ssl.create_default_context()
    if not context.get_ca_certs() and MAC_CERTIFICATES.is_file():
        context.load_verify_locations(MAC_CERTIFICATES)
    return context
