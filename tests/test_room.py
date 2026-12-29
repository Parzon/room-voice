"""The whole program: threads, HTTP to a pretend orchestrator, and a room in which the test moves the time."""

import io
import threading
import time

import pytest
from link import Link
from pretend import Answer, Pretend
from scenes import MarkedEars, block
from stage import Running, Stage, wait_for

from room_voice.conversation import Conversation, Manner
from room_voice.orchestrator import Orchestrator
from room_voice.room import Room
from room_voice.screen import Screen
from room_voice.sound import BLOCK_BYTES, BLOCK_SECONDS, RATE, Sound, to_wav
from room_voice.switch import MuteSwitch
from room_voice.troubles import SENTENCES, TONES, recording, tone
from room_voice.wavroom import WavRoom

WAKE = ("wake", BLOCK_SECONDS)
QUESTION = (("silence", 1), WAKE, ("silence", 0.5), ("speech", 1.5), ("silence", 1.2))


@pytest.fixture(autouse=True)
def waits(monkeypatch):
    """Time stands still between two steps of a test, so a silent microphone is no broken one."""
    monkeypatch.setattr("room_voice.room.GONE_SECONDS", 1000)
    for name in ("LOOK_AGAIN_SECONDS", "SERVER_AGAIN_SECONDS"):
        monkeypatch.setattr(f"room_voice.room.{name}", 0.05)
    monkeypatch.setattr("room_voice.answering.RETRY_SECONDS", (0.05, 0.05, 0.1, 0.1))


def as_wav(sound):
    return to_wav(sound), "audio/wav"


class House:
    """Everything that belongs to one running room."""

    def __init__(self, pretend, folder, manner=None, packed=as_wav):
        self.pretend = pretend
        self.stage = Stage()
        self.switch = MuteSwitch(folder)
        self.screen = io.StringIO()
        self.looks = []
        self.conversation = Conversation(MarkedEars(), manner or Manner())
        orchestrator = Orchestrator(pretend.address, "room", "room")
        self.room = Room(
            self.stage,
            self.conversation,
            orchestrator,
            Screen(self.screen, shows_words=True),
            self.switch,
            packed=packed,
            lights=self.light,
        )

    def light(self, look):
        if self.looks[-1:] != [look]:
            self.looks.append(look)

    def ask(self):
        self.stage.hear(*QUESTION)
        wait_for(lambda: self.conversation.state != "listening", "the end of the recording")

    def wait_until(self, state):
        wait_for(lambda: self.conversation.state == state, state)

    def wait_for_line(self, text):
        wait_for(lambda: text in self.screen.getvalue(), text)

    def tones(self):
        names = {tone(name).samples: name for name in TONES if name != "thinking"}
        return [names[sound.samples] for sound, _ in self.stage.played if sound.samples in names]

    def voice(self):
        """What was said: names of recorded sentences, "answer" for all else, and whether to the end."""
        names = {recording(name).samples: name for name in SENTENCES}
        tones = {tone(name).samples for name in TONES}
        return [
            (names.get(s.samples, "answer"), whole)
            for s, whole in self.stage.played
            if s.samples not in tones
        ]


def test_a_question_its_answer_and_a_second_question_without_the_wake_word(tmp_path):
    with Pretend([Answer(("It is ten.",)), Answer(("It is warm.",))]) as pretend:
        house = House(pretend, tmp_path)
        with Running(house.room):
            house.ask()
            house.wait_until("listening")
            house.stage.hear(("silence", 0.5), ("speech", 1), ("silence", 1.2))
            house.wait_for_line("It is warm.")
            house.wait_until("listening")
            house.stage.hear(("silence", 6.5))
            house.wait_until("asleep")
            wait_for(lambda: house.tones()[-1] == "closed")
        assert len(pretend.recordings) == 2
        assert house.tones() == ["listening", "sent", "again", "sent", "again", "closed"]
        assert "You:   what time is it" in house.screen.getvalue()


def test_a_mistake_in_the_program_does_not_leave_the_room_deaf(tmp_path):
    def broken(_):
        raise KeyError("a mistake")

    with Pretend() as pretend:
        house = House(pretend, tmp_path, packed=broken)
        with Running(house.room):
            house.ask()
            house.wait_for_line("Unexpected mistake")
            house.wait_until("asleep")
            house.stage.hear(WAKE)
            house.wait_until("listening")


def test_muting_closes_the_microphone_and_survives_a_restart(tmp_path):
    with Pretend() as pretend:
        house = House(pretend, tmp_path)
        with Running(house.room) as room:
            house.stage.hear(("silence", 1), WAKE, ("speech", 1))
            assert house.stage.is_open
            room.press("mute")
            wait_for(lambda: not house.stage.is_open)
            house.wait_for_line("MUTED")
        again = House(pretend, tmp_path)
        with Running(again.room) as room:
            again.wait_for_line("MUTED")
            assert not again.stage.is_open
            room.press("mute")
            again.stage.hear(("silence", 2))
            assert again.stage.is_open
        assert pretend.recordings == []


def test_a_microphone_that_is_unplugged_and_comes_back(tmp_path, monkeypatch):
    with Pretend() as pretend:
        house = House(pretend, tmp_path)
        with Running(house.room):
            house.stage.hear(("silence", 1), WAKE, ("speech", 1))
            monkeypatch.setattr("room_voice.room.GONE_SECONDS", 0.05)
            house.stage.is_plugged_in = False
            house.wait_for_line("The microphone is gone")
            house.wait_for_line("There is no microphone")
            monkeypatch.setattr("room_voice.room.GONE_SECONDS", 1000)
            house.stage.is_plugged_in = True
            house.ask()
            house.wait_for_line("The microphone works")
            wait_for(lambda: len(pretend.recordings) == 1)


def test_zeros_instead_of_sound_are_explained_and_the_permission_is_noticed(tmp_path):
    with Pretend() as pretend:
        house = House(pretend, tmp_path)
        with Running(house.room):
            house.stage.hear((bytes(BLOCK_BYTES), 4))
            house.wait_for_line("Privacy & Security")
            house.stage.hear(("silence", 1))
            house.wait_for_line("The microphone works")


def test_what_was_said_while_the_link_was_down_is_sent_later_and_once(tmp_path):
    with Pretend([Answer(("Noted.",))]) as pretend, Link(pretend.port, delay=0.02) as link:
        pretend.address = link.address
        house = House(pretend, tmp_path, Manner(follow_up_seconds=0))
        link.go_down()
        with Running(house.room):
            house.ask()
            wait_for(lambda: house.voice() == [("later", True)])
            house.wait_for_line("waiting to be sent")
            link.come_back()
            house.wait_for_line("Noted.")
            house.wait_until("asleep")
        assert house.voice() == [("later", True), ("answer", True)]
        assert len(pretend.recordings) == 1


def test_muting_throws_away_what_waits_to_be_sent(tmp_path):
    with Pretend() as pretend, Link(pretend.port) as link:
        pretend.address = link.address
        house = House(pretend, tmp_path)
        link.go_down()
        with Running(house.room) as room:
            house.ask()
            house.wait_for_line("waiting to be sent")
            room.press("mute")
            house.wait_for_line("MUTED")
            room.press("mute")
            house.wait_for_line("on again")
            link.come_back()
            wait_for(lambda: pretend.requests.count("GET /api/news") > 0)
            house.stage.hear(("silence", 1))
        assert pretend.recordings == []


def test_news_is_spoken_when_the_room_is_still_and_only_once(tmp_path):
    news = {7: Answer(("The video is ready.",)), 8: Answer(("Not for me.",))}
    with Pretend(news=news) as pretend:
        pretend.claimed_elsewhere = {8}
        house = House(pretend, tmp_path, Manner(news_after_silence_seconds=5))
        with Running(house.room):
            wait_for(lambda: house.conversation.news_waiting)
            house.stage.hear(("speech", 3), ("silence", 4))
            assert house.voice() == []
            house.stage.hear(("silence", 1.5))
            wait_for(lambda: len(pretend.played) == 2)
            house.wait_until("asleep")
        assert pretend.played == [("7", 0, "started"), ("7", 0, "ended")]
        assert house.voice() == [("answer", True)]
        assert pretend.recordings == []


def test_news_with_a_question_comes_first(tmp_path):
    question = Answer(("Shall I send it?",), state="confirm", confirm={"id": "a", "text": "?", "tap": True})
    with Pretend(news={7: Answer(("The video is ready.",)), 8: question}) as pretend:
        house = House(pretend, tmp_path, Manner(news_after_silence_seconds=1))
        with Running(house.room):
            wait_for(lambda: house.conversation.news_waiting)
            house.stage.hear(("silence", 1.5))
            wait_for(lambda: len(pretend.played) == 4)
        assert [entry[0] for entry in pretend.played] == ["8", "8", "7", "7"]
        assert "Confirm this on your phone" in house.screen.getvalue()


def test_the_key_interrupts_a_long_answer(tmp_path):
    with Pretend([Answer(("A long story.",))]) as pretend:
        house = House(pretend, tmp_path)
        house.stage.long_sounds = True
        with Running(house.room) as room:
            house.ask()
            wait_for(lambda: pretend.played == [("turn-1", 0, "started")])
            room.press("talk")
            house.wait_until("listening")
            wait_for(lambda: house.voice() == [("answer", False)])
        assert pretend.played == [("turn-1", 0, "started")]


def test_calling_again_while_it_thinks_forgets_the_first_question(tmp_path):
    slow, quick = Answer(("Old.",), first_after=2.0), Answer(("New.",))
    with Pretend([slow, quick]) as pretend:
        house = House(pretend, tmp_path, Manner(follow_up_seconds=0))
        with Running(house.room):
            house.ask()
            wait_for(lambda: "GET /api/turns/turn-1" in pretend.requests)
            house.ask()
            house.wait_for_line("New.")
            wait_for(lambda: "POST /api/turns/turn-1/stop" in pretend.requests)
        assert "Old." not in house.screen.getvalue()


def test_the_room_made_of_a_wav_file_hears_its_own_voice():
    """The echo that `run --scene --echo` makes, and that sound comes in real time."""
    scene = Sound(RATE, block("silence") * 60)
    room = WavRoom(scene, echo=0.5, speed=2)
    microphone = room.open_microphone()
    voice = Sound(RATE, (8000).to_bytes(2, "little") * RATE)
    began = time.monotonic()
    threading.Thread(target=room.play, args=(voice, threading.Event())).start()
    blocks = [microphone.read(1) for _ in range(40)]
    assert time.monotonic() - began >= 40 * BLOCK_SECONDS / 2 * 0.9
    assert any((4010).to_bytes(2, "little") in heard for heard in blocks[5:])


def test_the_lights_say_how_the_room_stands(tmp_path):
    with Pretend([Answer(("It is ten.",))]) as pretend:
        house = House(pretend, tmp_path, Manner(follow_up_seconds=0))
        with Running(house.room) as room:
            house.ask()
            house.wait_for_line("It is ten.")
            house.wait_until("asleep")
            room.press("mute")
            wait_for(lambda: house.looks[-1] == "muted")
        looks = [look for look in house.looks if look != "speaking"]  # it may be over too soon to be seen
        assert looks[-5:] in (
            ["off", "listening", "thinking", "off", "muted"],
            ["listening", "thinking", "thinking", "off", "muted"],
        )


def test_the_waiting_sound_stops_for_the_answer_and_fillers_are_not_spoken(tmp_path, monkeypatch):
    monkeypatch.setattr("room_voice.room.THINKING_FROM_SECONDS", 0.05)
    slow = Answer(("One moment.", "It is ten."), first_after=0.1, between=0.6, kinds=("progress", "answer"))
    with Pretend([slow]) as pretend:
        house = House(pretend, tmp_path, Manner(follow_up_seconds=0))
        house.stage.long_sounds = True
        with Running(house.room) as room:
            house.ask()
            wait_for(lambda: pretend.played == [("turn-1", 1, "started")])
            room.press("talk")
            wait_for(
                lambda: (0.5, False) in [(round(s.seconds, 1), whole) for s, whole in house.stage.played]
            )
        assert (tone("thinking"), False) in house.stage.played
        assert "One moment" not in house.screen.getvalue()


def test_what_was_said_is_not_written_into_a_log():
    log = io.StringIO()
    screen = Screen(log)
    screen.words("You:   my secret")
    screen.state("Waiting")
    assert log.getvalue() == "[Waiting]\n"


@pytest.mark.parametrize("name", sorted(set(TONES) - {"thinking"}))
def test_the_tones_are_short(name):
    assert tone(name).seconds < 0.4
