"""A pretend orchestrator: the HTTP interface of the contract, with answers written by the test."""

import json
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from room_voice.sound import RATE, Sound, to_wav, tones


@dataclass
class Answer:
    """What the orchestrator does with one recording. `sentences` become sounds of `sound_seconds` each."""

    sentences: tuple[str, ...] = ("It is ten.",)
    heard: str = "what time is it"
    state: str = "done"
    confirm: dict | None = None
    first_after: float = 0.0
    between: float = 0.0
    sound_seconds: float = 0.5
    sound: bytes | None = None
    kind: str = "turn"
    kinds: tuple[str, ...] = ()
    expects: float | None = None


@dataclass
class Pretend:
    """Everything that was asked, in order, and how to answer it."""

    answers: list[Answer] = field(default_factory=lambda: [Answer()])
    news: dict[int, Answer] = field(default_factory=dict)
    claimed_elsewhere: set[int] = field(default_factory=set)
    break_after_sending: bool = False
    fail_sounds: int = 0
    fail_turns: int = 0
    port: int = 0
    remembers_keys: bool = True
    keys: dict[str, str] = field(default_factory=dict)
    requests: list[str] = field(default_factory=list)
    recordings: list[bytes] = field(default_factory=list)
    queries: list[dict[str, str]] = field(default_factory=list)
    played: list[tuple[str, int, str]] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)
    turns: dict[str, tuple[Answer, float]] = field(default_factory=dict)
    heard_news: set[int] = field(default_factory=set)

    def __enter__(self) -> "Pretend":
        handler = type("Handler", (_Handler,), {"box": self})
        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), handler)
        self.server.daemon_threads = True
        self.port = self.server.server_port
        self.address = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        return self

    def __exit__(self, *_: object) -> None:
        self.server.shutdown()
        self.server.server_close()

    def view(self, turn_id: str) -> dict:
        answer, began = self.turns[turn_id]
        passed = time.monotonic() - began
        ready = [n for n in range(len(answer.sentences)) if passed >= answer.first_after + n * answer.between]
        whole = len(ready) == len(answer.sentences) and passed >= answer.first_after
        return {
            "id": turn_id,
            "version": 1 + len(ready) + whole,
            "state": answer.state if whole and answer.kind == "turn" else "working",
            "kind": answer.kind,
            "heard": answer.heard,
            "text": " ".join(answer.sentences[n] for n in ready),
            "sounds": [
                {
                    "n": n,
                    "seconds": answer.sound_seconds,
                    "text": answer.sentences[n],
                    "kind": (answer.kinds or ("answer",) * 99)[n],
                }
                for n in ready
            ],
            "sounds_complete": whole and answer.kind == "turn",
            "confirm": answer.confirm if whole else None,
            "expects": answer.expects if whole else None,
        }


class _Handler(BaseHTTPRequestHandler):
    box: Pretend
    protocol_version = "HTTP/1.1"

    def log_message(self, *_: object) -> None:
        pass

    def _send(self, value: object, status: int = 200) -> None:
        body = value if isinstance(value, bytes) else json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        box, path = self.box, urlsplit(self.path).path
        query = {key: values[0] for key, values in parse_qs(urlsplit(self.path).query).items()}
        box.requests.append(f"GET {path}")
        parts = path.strip("/").split("/")
        if path == "/health":
            self._send({"ok": True, "remembers_keys": box.remembers_keys})
        elif path == "/api/news":
            self._news(int(query["after"]), float(query["wait"]))
        elif len(parts) == 5 and parts[3] == "sounds":
            if box.fail_sounds:
                box.fail_sounds -= 1
                self._send({"error": "no voice"}, 503)
                return
            answer = box.turns[parts[2]][0]
            silent = tones([(300, answer.sound_seconds)])
            self._send(answer.sound or to_wav(Sound(RATE, silent.samples)))
        else:
            if box.fail_turns:
                box.fail_turns -= 1
                self.close_connection = True
                self.connection.shutdown(2)
                return
            end = time.monotonic() + float(query["wait"])
            while box.view(parts[2])["version"] <= int(query["after"]) and time.monotonic() < end:
                time.sleep(0.01)
            self._send(box.view(parts[2]))

    def _news(self, after: int, wait: float) -> None:
        box, end = self.box, time.monotonic() + wait
        while not (found := [n for n in sorted(box.news) if n > after and n not in box.heard_news]):
            if time.monotonic() >= end or box.server._BaseServer__shutdown_request:  # type: ignore[attr-defined]
                break
            time.sleep(0.01)
        items = []
        for n in found:
            turn_id = f"news-{n}"
            box.turns.setdefault(turn_id, (box.news[n], 0.0))
            items.append({**box.view(turn_id), "n": n, "turn": turn_id})
        self._send({"items": items, "last": found[-1] if found else after})

    def do_POST(self) -> None:
        box, split = self.box, urlsplit(self.path)
        body = self.rfile.read(int(self.headers["Content-Length"]))
        box.requests.append(f"POST {split.path}")
        if self.headers["Origin"] != box.address or self.headers["X-Orchestrator"] != "1":
            box.refused.append(split.path)
            self._send({"error": "refused"}, 403)
            return
        parts = split.path.strip("/").split("/")
        if split.path == "/api/hear":
            self._hear(body, split.query)
            return
        values = json.loads(body)
        assert values["device"]
        if parts[-1] == "played":
            box.played.append((parts[2], values["n"], values["event"]))
            if parts[1] == "news":
                box.heard_news.add(int(parts[2]))
        elif parts[-1] == "claim" and int(parts[2]) in box.claimed_elsewhere:
            self._send({"error": "another device reads this out"}, 409)
            return
        self._send({"claimed": True})

    def _hear(self, body: bytes, query: str) -> None:
        box = self.box
        assert self.headers["Content-Type"] in ("audio/wav", "audio/ogg")
        if len(body) < int(self.headers["Content-Length"]):
            return  # half a recording is no recording
        values = {key: values[0] for key, values in parse_qs(query).items()}
        if box.remembers_keys and values["key"] in box.keys:
            self._send(box.view(box.keys[values["key"]]))
            return
        box.recordings.append(body)
        box.queries.append(values)
        box.keys[values["key"]] = f"turn-{len(box.recordings)}"
        turn_id = f"turn-{len(box.recordings)}"
        answer = box.answers[min(len(box.recordings), len(box.answers)) - 1]
        box.turns[turn_id] = (answer, time.monotonic())
        if box.break_after_sending:
            self.close_connection = True
            self.connection.shutdown(2)
            return
        self._send(box.view(turn_id), 201)
