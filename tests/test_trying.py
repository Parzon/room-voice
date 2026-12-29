"""The guided trial, with a room that is made up."""

import threading

from scenes import MarkedEars, block
from test_board import StandIn, board

from room_voice.audio import AudioError
from room_voice.trying import Trial


class MadeUpRoom:
    """Quiet at 10, the owner at `voices[channel]`, its own voice at `echo` while the loudspeaker speaks."""

    def __init__(self, voices=(0, 3000, 3000), echo=10, calls=10):
        self.voices, self.echo, self.calls = voices, echo, calls
        self.channel = 1
        self.asked = ""
        self.speaks = threading.Event()

    def open(self, channel):
        self.channel = channel
        return self

    def open_microphone(self):
        return self

    def close(self):
        self.asked = ""

    def read(self, seconds):
        if self.speaks.is_set():
            return block("speech", self.echo)
        if "talk" in self.asked:
            return block("speech", self.voices[self.channel])
        if "Hey Jarvis" in self.asked and self.calls:
            self.calls -= 1
            return block("wake")
        return block("silence")

    def play(self, sound, stop):
        if sound.seconds > 5:
            self.speaks.set()
            stop.wait(20)
            self.speaks.clear()
        return True

    def trial(self, stand_in=None):
        lines = []

        def ready(text):
            self.asked = text
            lines.append(text)

        def pause(seconds):
            if stand_in and seconds == 0.2:
                stand_in.pins[30] ^= 1  # somebody presses the button
            elif seconds > 1:
                self.speaks.wait(5)

        lights = board(stand_in) if stand_in else None
        Trial(self.open, MarkedEars(), lights, lines.append, ready, pause).run()
        return "\n".join(lines)


def test_a_good_board_in_a_good_room():
    text = MadeUpRoom().trial(StandIn())
    assert "NOT GOOD" not in text
    assert "Firmware 2.1.1: good" in text
    assert "microphone_channel = 1" in text
    assert text.count("gone. interrupt_by_voice = true") == 2
    assert "Heard 10 of 10: good" in text


def test_what_is_wrong_is_said_and_the_rest_goes_on():
    text = MadeUpRoom(voices=(0, 30, 2000), echo=2000, calls=4).trial()
    assert "There is no reSpeaker" in text
    assert "microphone_channel = 2" in text
    assert text.count("not removed. Leave interrupt_by_voice = false") == 2
    assert "Heard 4 of 10: lower wake_threshold" in text


def test_a_microphone_that_does_not_open_does_not_end_the_trial():
    room = MadeUpRoom()

    def broken():
        raise AudioError("There is no microphone.")

    room.open_microphone = broken
    text = room.trial()
    assert text.count("NOT GOOD: There is no microphone.") == 3
    assert "7. The wake word" in text
