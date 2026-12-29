"""The whole program with a room made of sound, a pretend orchestrator over HTTP, and pretend ears.

The scene is four times faster than real time.
"""

import io
import threading
import time

import pytest
from link import Link
from pretend import Answer, Pretend
from scenes import MarkedEars, block

from room_voice.conversation import Conversation, Manner
from room_voice.orchestrator import Orchestrator
from room_voice.room import TONES, Room
from room_voice.screen import Screen
from room_voice.sound import BLOCK_SECONDS, RATE, Sound, to_wav
from room_voice.switch import MuteSwitch
from room_voice.troubles import recording
from room_voice.wavroom import WavRoom

SPEED = 6.0


@pytest.fixture(autouse=True)
def short_waits(monkeypatch):
    """The waits of the program that do not run with the scene."""
    for name in ("GONE_SECONDS", "LOOK_AGAIN_SECONDS", "SERVER_AGAIN_SECONDS"):
        monkeypatch.setattr(f"room_voice.room.{name}", 0.4)
    monkeypatch.setattr("room_voice.answering.RETRY_SECONDS", (0.1, 0.2, 0.3, 0.4))


def scene(*parts):
    """Pairs of what is heard and for how many seconds, as sound."""
    return Sound(
        RATE, b"".join(block(kind) for kind, seconds in parts for _ in range(round(seconds / BLOCK_SECONDS)))
    )


WAKE = ("wake", BLOCK_SECONDS)
QUESTION = (("silence", 1), WAKE, ("silence", 0.5), ("speech", 1.5))


def as_wav(sound):
    return to_wav(sound), "audio/wav"


class House:
    """A room that is running."""

    def __init__(self, pretend, folder, parts, manner=None, echo=0.0, gaps=(), packed=as_wav):
        self.audio = WavRoom(scene(*parts), echo, SPEED, gaps)
        self.switch = MuteSwitch(folder)
        self.screen = io.StringIO()
        self.room = Room(
            self.audio,
            Conversation(MarkedEars(), manner or Manner()),
            Orchestrator(pretend.address, "room", "room"),
            Screen(self.screen),
            self.switch,
            packed=packed,
        )

    def run(self):
        """Until the scene is over."""
        thread = threading.Thread(target=self.room.run)
        thread.start()
        while not self.audio.is_over():
            time.sleep(0.02)
        self.room.stop()
        thread.join(5)
        assert not thread.is_alive()
        return self

    def tones(self):
        names = {sound.samples: name for name, sound in TONES.items()}
        return [names[p.sound.samples] for p in self.audio.played if p.sound.samples in names]

    def voice(self):
        names = {sound.samples for sound in TONES.values()}
        return [played for played in self.audio.played if played.sound.samples not in names]


def test_a_question_its_answer_and_a_second_question_without_the_wake_word(tmp_path):
    with Pretend([Answer(("It is ten.",)), Answer(("It is warm.",))]) as pretend:
        house = House(pretend, tmp_path, [*QUESTION, ("silence", 5), ("speech", 1), ("silence", 11)]).run()
        assert len(pretend.recordings) == 2
        assert len(house.voice()) == 2
        assert house.tones() == ["listening", "sent", "again", "sent", "again", "closed"]
        assert "You:   what time is it" in house.screen.getvalue()


def test_the_echo_of_its_own_voice_is_no_question(tmp_path):
    """Half of what the loudspeaker says comes back into the microphone, marked as speech."""
    voiced = Answer(("Long answer.",), sound=None, sound_seconds=2)
    with Pretend([voiced]) as pretend:
        House(pretend, tmp_path, [*QUESTION, ("silence", 12)], echo=0.5).run()
        assert len(pretend.recordings) == 1


def test_a_mistake_in_the_program_does_not_leave_the_room_deaf(tmp_path):
    def broken(_):
        raise KeyError("a mistake")

    with Pretend() as pretend:
        parts = [*QUESTION, ("silence", 2), WAKE, ("silence", 2)]
        house = House(pretend, tmp_path, parts, packed=broken).run()
        assert "Unexpected mistake" in house.screen.getvalue()
        assert house.tones() == ["listening", "sent", "listening"]


def test_muting_closes_the_microphone_and_survives_a_restart(tmp_path):
    with Pretend() as pretend:
        house = House(pretend, tmp_path, [("silence", 2), WAKE, ("speech", 2), ("silence", 3)])
        house.room.press("mute")
        house.run()
        assert pretend.recordings == []
        assert house.room._microphone is None
        assert "MUTED" in house.screen.getvalue()
        again = House(pretend, tmp_path, [WAKE, ("speech", 2), ("silence", 3)]).run()
        assert pretend.recordings == []
        assert "MUTED" in again.screen.getvalue()


def test_a_microphone_that_is_unplugged_and_comes_back(tmp_path):
    parts = [("silence", 1), WAKE, ("speech", 1), ("silence", 10), *QUESTION, ("silence", 6)]
    with Pretend() as pretend:
        house = House(pretend, tmp_path, parts, gaps=((1.5, 8),)).run()
        assert len(pretend.recordings) == 1
        shown = house.screen.getvalue()
        assert shown.index("The microphone is gone") < shown.index("The microphone works")


def test_zeros_instead_of_sound_are_explained(tmp_path):
    with Pretend() as pretend:
        house = House(pretend, tmp_path, [("silence", 0.1)])
        house.audio = house.room._audio = WavRoom(Sound(RATE, bytes(RATE * 2 * 16)), speed=SPEED)
        assert "Privacy & Security" in house.run().screen.getvalue()


def test_what_was_said_while_the_link_was_down_is_sent_later_and_once(tmp_path):
    with Pretend([Answer(("Noted.",))]) as pretend, Link(pretend.port, delay=0.05) as link:
        pretend.address = link.address
        house = House(pretend, tmp_path, [*QUESTION, ("silence", 24)], Manner(follow_up_seconds=0))
        link.go_down()
        threading.Timer(2, link.come_back).start()
        house.run()
        assert len(pretend.recordings) == 1
        assert [round(played.sound.seconds, 1) for played in house.voice()] == [
            round(recording("later").seconds, 1),
            0.5,
        ]
        assert "started_ms_ago" in pretend.queries[0]


def test_muting_throws_away_what_waits_to_be_sent(tmp_path):
    with Pretend() as pretend, Link(pretend.port) as link:
        pretend.address = link.address
        house = House(pretend, tmp_path, [*QUESTION, ("silence", 24)])
        link.go_down()
        threading.Timer(2, house.room.press, ["mute"]).start()
        threading.Timer(2.3, link.come_back).start()
        house.run()
        assert pretend.recordings == []


def test_the_server_is_away_and_the_owner_hears_it(tmp_path):
    with Pretend() as gone:
        pass
    house = House(gone, tmp_path, [*QUESTION, ("silence", 14)]).run()
    assert len(house.voice()) == 1
    assert "does not run" in house.screen.getvalue()


def test_news_is_spoken_when_the_room_is_still_and_only_once(tmp_path):
    manner = Manner(news_after_silence_seconds=2)
    with Pretend(news={7: Answer(("The video is ready.",)), 8: Answer(("Not for me.",))}) as pretend:
        pretend.claimed_elsewhere = {8}
        house = House(pretend, tmp_path, [("speech", 3), ("silence", 9)], manner).run()
        assert len(house.voice()) == 1
        assert house.voice()[0].at > 5
        assert pretend.played == [("7", 0, "started"), ("7", 0, "ended")]
        assert pretend.recordings == []


def test_the_key_interrupts_a_long_answer(tmp_path):
    with Pretend([Answer(("A long story.",), sound_seconds=8)]) as pretend:
        house = House(pretend, tmp_path, [*QUESTION, ("silence", 12)])
        threading.Timer(6 / SPEED, house.room.press, ["talk"]).start()
        house.run()
        assert [played.whole for played in house.voice()] == [False]
        assert pretend.played == [("turn-1", 0, "started")]


def test_calling_again_while_it_thinks_forgets_the_first_question(tmp_path):
    slow, quick = Answer(("Old.",), first_after=2.0), Answer(("New.",))
    with Pretend([slow, quick]) as pretend:
        parts = [*QUESTION, ("silence", 2), WAKE, ("speech", 1), ("silence", 8)]
        house = House(pretend, tmp_path, parts, Manner(follow_up_seconds=0)).run()
        assert "New." in house.screen.getvalue()
        assert "Old." not in house.screen.getvalue()
        assert "POST /api/turns/turn-1/stop" in pretend.requests


@pytest.mark.parametrize("name", sorted(TONES))
def test_the_tones_are_short(name):
    assert TONES[name].seconds < 0.4
