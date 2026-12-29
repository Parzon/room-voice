"""The one door to microphone and loudspeaker. Everything else sees only `Audio` and `Microphone`.

`soundcard` opens the real ones with PortAudio (macOS, Linux); `wavroom` plays a scene from a WAV file instead.
"""

import threading
from typing import Protocol

from room_voice.sound import Sound


class AudioError(Exception):
    """The microphone or the loudspeaker cannot be used. str() is a sentence for the owner."""


class Microphone(Protocol):
    """An open microphone."""

    def read(self, seconds: float) -> bytes | None:
        """The next block of BLOCK_SAMPLES samples, or None when none came within `seconds`."""

    def close(self) -> None:
        """Close it: from then on the computer does not record. May be called twice."""


class Audio(Protocol):
    """Microphone and loudspeaker of a room."""

    def open_microphone(self) -> Microphone:
        """Look for the microphone anew and open it. Raises AudioError."""

    def play(self, sound: Sound, stop: threading.Event) -> bool:
        """Play and wait until it is over. False when `stop` was set before. Raises AudioError."""
