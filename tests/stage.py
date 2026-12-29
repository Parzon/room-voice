"""A room for tests in which time only passes when the test says so, however busy the computer is."""

import queue
import threading
import time

from scenes import block

from room_voice.audio import AudioError
from room_voice.sound import BLOCK_SECONDS

PATIENCE_SECONDS = 30.0


def wait_for(condition, what="something"):
    """Wait until the condition holds; fail when it takes far too long."""
    end = time.monotonic() + PATIENCE_SECONDS
    while not condition():
        assert time.monotonic() < end, f"waited too long for {what}"
        time.sleep(0.005)


class Stage:
    """Microphone and loudspeaker. The microphone hears what `hear` puts in, and nothing in between."""

    def __init__(self):
        self.played = []
        self.is_plugged_in = True
        self.long_sounds = False
        self.is_open = False
        self._blocks = queue.Queue()

    def hear(self, *parts):
        """Pairs of what is heard and for how many seconds; returns when the room has heard all of it."""
        for kind, seconds in parts:
            for _ in range(max(1, round(seconds / BLOCK_SECONDS))):
                self._blocks.put(block(kind) if isinstance(kind, str) else kind)
        wait_for(self._blocks.empty, "the room to listen")

    def open_microphone(self):
        if not self.is_plugged_in:
            raise AudioError("There is no microphone.")
        self.is_open = True
        return self

    def read(self, seconds):
        if not self.is_plugged_in:
            time.sleep(0.01)
            return None
        try:
            return self._blocks.get(timeout=0.02)
        except queue.Empty:
            return None

    def close(self):
        self.is_open = False

    def play(self, sound, stop):
        """Takes no time, or with `long_sounds` until it is stopped."""
        whole = not (self.long_sounds and sound.seconds > 0.45 and stop.wait(PATIENCE_SECONDS))
        self.played.append((sound, whole and not stop.is_set()))
        return self.played[-1][1]


class Running:
    """Runs a room in a thread while the test goes on."""

    def __init__(self, room):
        self.room = room
        self._thread = threading.Thread(target=room.run, daemon=True)

    def __enter__(self):
        self._thread.start()
        return self.room

    def __exit__(self, *_):
        self.room.stop()
        self._thread.join(PATIENCE_SECONDS)
        assert not self._thread.is_alive()
