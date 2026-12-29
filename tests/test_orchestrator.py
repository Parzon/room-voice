"""Addresses, and what comes back over the network."""

import pytest

from room_voice.orchestrator import Orchestrator, OrchestratorError, check_address, read_turn


@pytest.mark.parametrize(
    "address",
    [
        "https://server.tail1234.ts.net",
        "http://server.tail1234.ts.net:9960",
        "http://127.0.0.1:9960/",
        "http://localhost:9960",
        "http://100.101.102.103:9960",
    ],
)
def test_addresses_that_keep_the_voice_private(address):
    assert check_address(address) == address.rstrip("/")


@pytest.mark.parametrize(
    "address",
    ["", "server", "http://192.168.1.5:9960", "http://example.com", "ftp://x.ts.net", "https://a.ts.net/api",
     "http://ts.net.example.com", "http://100.200.1.1"],
)  # fmt: skip
def test_other_addresses_are_refused(address):
    with pytest.raises(ValueError, match='"'):
        check_address(address)


GOOD = {"id": "20261229-1a", "version": 3, "state": "done", "heard": "hi", "text": "Hello.", "sounds": []}


@pytest.mark.parametrize(
    "change",
    [
        {"id": "../../x"},
        {"id": 5},
        {"version": "3"},
        {"heard": None},
        {"sounds": [{"n": "0", "text": "a"}]},
        {"sounds": ["a"]},
        {"sounds": 5},
        {"confirm": "yes"},
    ],
)
def test_a_turn_with_a_mistake_is_refused(change):
    assert read_turn(GOOD).id == "20261229-1a"
    with pytest.raises(OrchestratorError):
        read_turn({**GOOD, **change})


def test_a_question_needs_a_tap_unless_it_says_that_it_does_not():
    assert read_turn({**GOOD, "confirm": {"text": "Open?"}}).needs_tap
    assert not read_turn({**GOOD, "confirm": {"text": "Open?", "tap": False}}).needs_tap


@pytest.mark.parametrize("items", [5, ["a"], [{}], [{"n": "1", "turn": "a"}], [None]])
def test_news_with_a_mistake_is_an_error_in_words(items, monkeypatch):
    orchestrator = Orchestrator("http://127.0.0.1:1", "room", "room")
    monkeypatch.setattr(orchestrator, "_json", lambda *_, **__: {"items": items})
    with pytest.raises(OrchestratorError, match="understand"):
        orchestrator.news(0)
