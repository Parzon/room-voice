"""A room made of a WAV file: for tests, and to try the program on a computer without a microphone.

The microphone hears the scene in real time. Part of what the loudspeaker says comes back through the microphone, as in a
real room.
"""

import threading
import time
from array import array

from room_voice.audio import AudioError
from room_voice.sound import BLOCK_BYTES, BLOCK_SECONDS, RATE, Sound

SPEAKER_DELAY_SECONDS = 0.05


class WavRoom:
    """`scene`: what the microphone hears. `echo`: how much of the loudspeaker it hears too (0 to 1). `speed`: how
    many times faster than real time.
    """

    def __init__(self, scene: Sound, echo: float = 0.0, speed: float = 1.0) -> None:
        if scene.rate != RATE:
            raise AudioError(f"The scene must have {RATE} samples a second, not {scene.rate}.")
        self._scene = scene
        self._echo = echo
        self._speed = speed
        self._start = time.monotonic()
        self._heard = array("h", scene.samples)
        self._lock = threading.Lock()
        self._playing = threading.Lock()

    def seconds(self) -> float:
        """How far the scene is."""
        return (time.monotonic() - self._start) * self._speed

    def is_over(self) -> bool:
        """Whether the scene has been heard to its end."""
        return self.seconds() > self._scene.seconds

    def open_microphone(self) -> "WavMicrophone":
        """Open the scene at this moment."""
        return WavMicrophone(self)

    def play(self, sound: Sound, stop: threading.Event) -> bool:
        """Play a sound into the room."""
        with self._playing:
            if self._echo:
                self._leak(sound, self.seconds() + SPEAKER_DELAY_SECONDS)
            return not stop.wait(sound.seconds / self._speed)

    def block(self, number: int) -> bytes:
        """Block `number` of what the microphone hears; silence after the end."""
        first = number * BLOCK_BYTES // 2
        with self._lock:
            samples = self._heard[first : first + BLOCK_BYTES // 2].tobytes()
        return samples.ljust(BLOCK_BYTES, b"\0")

    def wait(self, seconds: float) -> None:
        """Sleep `seconds` of the scene."""
        time.sleep(max(0.0, seconds) / self._speed)

    def _leak(self, sound: Sound, at: float) -> None:
        samples = array("h", sound.samples)
        first, count = int(at * RATE), int(sound.seconds * RATE)
        with self._lock:
            for n in range(min(count, len(self._heard) - first)):
                mixed = self._heard[first + n] + int(samples[n * sound.rate // RATE] * self._echo)
                self._heard[first + n] = max(-32768, min(32767, mixed))


class WavMicrophone:
    """The scene, from the moment at which it was opened."""

    def __init__(self, room: WavRoom) -> None:
        self._room = room
        self._next = int(room.seconds() / BLOCK_SECONDS)

    def read(self, seconds: float) -> bytes | None:
        """The next block, when its time has come."""
        self._room.wait((self._next + 1) * BLOCK_SECONDS - self._room.seconds())
        self._next += 1
        return self._room.block(self._next - 1)

    def close(self) -> None:
        """Nothing to close."""
