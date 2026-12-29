"""One question and its answer against a pretend orchestrator over HTTP."""

import secrets
import socket
import time
from dataclasses import replace

import pytest
from link import Link
from pretend import Answer, Pretend

from room_voice.answering import Answering, Interruption, Mouth
from room_voice.conversation import Ask, Outcome
from room_voice.kept import Recording
from room_voice.orchestrator import Orchestrator, OrchestratorError, UnreachableError, UnsureError
from room_voice.sound import to_wav


class Body:
    """A mouth that plays in no time, and writes down what it did."""

    def __init__(self, stop_at: int | None = None) -> None:
        self.said: list[str] = []
        self.shown: list[tuple[str, str]] = []
        self.stop_at = stop_at

    def play(self, sound, text, stop) -> bool:
        assert sound.seconds > 0
        self.said.append(text)
        if len(self.said) == self.stop_at:
            stop.set()
            return False
        return True

    def mouth(self) -> Mouth:
        return Mouth(self.play, lambda call: call(), lambda who, text: self.shown.append((who, text)))


def as_wav(sound):
    return to_wav(sound), "audio/wav"


def spoken(seconds=1.0, last_try=False, started=1.5):
    return Recording(
        Ask(b"\1\0" * int(16000 * seconds), started, last_try), secrets.token_hex(16), time.monotonic()
    )


def answering(address, body, pause=time.sleep):
    return Answering(Orchestrator(address, "room", "room"), body.mouth(), pause, packed=as_wav)


def ask(pretend, body, last_try=False):
    return answering(pretend.address, body).ask(spoken(last_try=last_try), Interruption())


def test_the_sentences_are_spoken_in_order_and_reported():
    with Pretend([Answer(("One.", "Two.", "Three."), between=0.05)]) as pretend:
        body = Body()
        assert ask(pretend, body) == Outcome()
        assert body.said == ["One.", "Two.", "Three."]
        assert body.shown[0] == ("you", "what time is it")
        expected = [("turn-1", n, event) for n in range(3) for event in ("started", "ended")]
        assert pretend.played == expected
        assert pretend.refused == []


def test_the_first_sentence_does_not_wait_for_the_last():
    with Pretend([Answer(("One.", "Two."), between=1.0)]) as pretend:
        times = []
        body = Body()
        mouth = Mouth(
            lambda *_: (times.append(time.monotonic()), True)[1], lambda call: call(), lambda *_: None
        )
        began = time.monotonic()
        Answering(Orchestrator(pretend.address, "room", "room"), mouth, packed=as_wav).ask(
            spoken(), Interruption()
        )
        assert times[0] - began < 0.5 < times[1] - began
        assert body.said == []


def test_when_the_speech_began_and_which_device_are_sent():
    with Pretend() as pretend:
        ask(pretend, Body())
        query = pretend.queries[0]
        assert query["device"] == query["session"] == "room"
        assert 1500 <= int(query["started_ms_ago"]) < 2500


@pytest.mark.parametrize(
    ("answer", "outcome"),
    [
        (Answer(("Which door?",)), Outcome(asked=True)),
        (Answer(("Shall I?",), state="confirm", confirm={"id": "a", "text": "Shall I?", "tap": False}), Outcome(asked=True, confirms=True)),
        (Answer(("I did not hear anything.",), heard=""), Outcome(unclear=True)),
        (Answer(()), Outcome(silent=True)),
    ],
)  # fmt: skip
def test_how_the_answer_ended(answer, outcome):
    with Pretend([answer]) as pretend:
        assert ask(pretend, Body()) == outcome


def test_the_second_time_that_nothing_is_understood_it_says_nothing():
    with Pretend([Answer(("I did not hear anything.",), heard="")]) as pretend:
        body = Body()
        assert ask(pretend, body, last_try=True) == Outcome(unclear=True, silent=True)
        assert body.said == []


def test_stopping_in_the_middle_stops_the_turn_and_reports_no_end():
    with Pretend([Answer(("One.", "Two.", "Three."), between=0.3)]) as pretend:
        body = Body(stop_at=1)
        assert ask(pretend, body).silent
        assert body.said == ["One."]
        assert pretend.played == [("turn-1", 0, "started")]
        assert "POST /api/turns/turn-1/stop" in pretend.requests


def test_a_recording_that_did_not_arrive_is_sent_again():
    with Pretend() as gone:
        port = gone.port
    later = Pretend(port=port)
    waits = []

    def pause(seconds):
        waits.append(seconds)
        if len(waits) == 2:
            later.__enter__()

    answering(gone.address, Body(), pause).ask(spoken(), Interruption())
    later.__exit__()
    assert len(later.recordings) == 1


def test_nobody_there_is_said_after_a_few_tries():
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))  # bound, but nobody listens
        address = f"http://127.0.0.1:{taken.getsockname()[1]}"
        waits = []
        with pytest.raises(UnreachableError, match="does not run"):
            answering(address, Body(), waits.append).ask(spoken(), Interruption())
        assert waits == [0.5, 1.0]


def test_without_remembered_keys_a_recording_that_may_have_arrived_is_not_sent_again():
    with Pretend(break_after_sending=True, remembers_keys=False) as pretend:
        with pytest.raises(UnsureError):
            ask(pretend, Body())
        assert pretend.requests.count("POST /api/hear") == 1


def test_with_remembered_keys_it_is_sent_again_and_carried_out_once():
    with Pretend(break_after_sending=True) as pretend:
        orchestrator = Orchestrator(pretend.address, "room", "room")
        orchestrator.is_well()
        body = Body()
        Answering(orchestrator, body.mouth(), packed=as_wav).ask(spoken(), Interruption())
        assert pretend.requests.count("POST /api/hear") == 2
        assert len(pretend.recordings) == 1
        assert body.said == ["It is ten."]


def test_a_link_that_breaks_while_the_recording_is_sent():
    with (
        Pretend() as pretend,
        Link(pretend.port, delay=0.05, bytes_a_second=1_000_000, cut_after=200_000) as link,
    ):
        pretend.address = link.address
        orchestrator = Orchestrator(link.address, "room", "room")
        orchestrator.is_well()
        body = Body()
        Answering(orchestrator, body.mouth(), packed=as_wav).ask(spoken(seconds=10), Interruption())
        assert len(pretend.recordings) == 1
        assert len(pretend.recordings[0]) > 320_000
        assert body.said == ["It is ten."]


def test_a_link_that_is_gone_for_a_moment_while_the_answer_plays():
    with (
        Pretend([Answer(("One.", "Two.", "Three."), between=0.4)]) as pretend,
        Link(pretend.port, delay=0.05) as link,
    ):
        pretend.address = link.address
        body = Body()

        def play(sound, text, stop):
            if text == "One.":
                link.go_down()
                time.sleep(0.6)
                link.come_back()
            return body.play(sound, text, stop)

        mouth = replace(body.mouth(), play=play)
        orchestrator = Orchestrator(link.address, "room", "room")
        assert Answering(orchestrator, mouth, packed=as_wav).ask(spoken(), Interruption()) == Outcome()
        assert body.said == ["One.", "Two.", "Three."]


def test_one_connection_serves_many_requests():
    with Pretend([Answer(("One.", "Two.", "Three."))]) as pretend, Link(pretend.port) as link:
        pretend.address = link.address
        answering(link.address, Body()).ask(spoken(), Interruption())
        assert len(pretend.requests) > 5
        assert link.connections <= 2


def test_a_recording_that_waited_long_is_not_taken_for_a_yes():
    with Pretend() as pretend:
        recording = replace(spoken(), made_at=time.monotonic() - 100)
        answering(pretend.address, Body()).ask(recording, Interruption())
        assert "started_ms_ago" not in pretend.queries[0]


def test_a_short_loss_of_the_connection_in_the_middle_of_an_answer_is_survived():
    with Pretend([Answer(("One.", "Two."), between=0.3)], fail_turns=1, fail_sounds=1) as pretend:
        body = Body()
        ask(pretend, body)
        assert body.said == ["One.", "Two."]


def test_a_sound_that_is_no_sound_is_an_error_in_words():
    with (
        Pretend([Answer(sound=b"<html>")]) as pretend,
        pytest.raises(OrchestratorError, match="cannot play"),
    ):
        ask(pretend, Body())


def test_a_question_that_becomes_background_work_is_let_go_and_not_stopped():
    with Pretend([Answer(("I am on it. I will tell you.",), kind="work")]) as pretend:
        body = Body()
        stop = Interruption()
        assert answering(pretend.address, body).ask(spoken(), stop) == Outcome()
        stop.set()
        assert body.said == ["I am on it. I will tell you."]
        assert not any(request.endswith("/stop") for request in pretend.requests)
