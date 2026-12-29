"""Microphone and loudspeaker through PortAudio. The part that could not be tried on a Mac: see docs/untested.md."""

import queue
import threading
from typing import Any

from room_voice.audio import AudioError
from room_voice.sound import BLOCK_SAMPLES, RATE, Sound

MOST_WAITING_BLOCKS = 300
PLAY_SECONDS = 0.05
"""Sound goes to the loudspeaker in pieces of this length, so that it can be stopped quickly."""


class SoundCard:
    """The sound devices of this computer.

    `microphone` and `speaker` are a part of the device's name; empty means the one the system uses.
    """

    def __init__(self, microphone: str = "", speaker: str = "") -> None:
        try:
            import sounddevice
        except OSError as error:  # on Linux the library is not part of the package
            raise AudioError("PortAudio is missing. On Ubuntu: sudo apt install libportaudio2") from error
        self._library: Any = sounddevice
        self._names = {"input": microphone, "output": speaker}
        self._playing = threading.Lock()

    def open_microphone(self) -> "CardMicrophone":
        """PortAudio only sees devices that were there when it started, so it is started anew each time."""
        if self._playing.acquire(blocking=False):
            try:
                self._library._terminate()
                self._library._initialize()
            finally:
                self._playing.release()
        device = self._find("input")
        try:
            return CardMicrophone(self._library, device)
        except (self._library.PortAudioError, ValueError) as error:
            raise AudioError(f"The microphone cannot be opened ({error}).") from error

    def play(self, sound: Sound, stop: threading.Event) -> bool:
        """Play a sound; one at a time."""
        with self._playing:
            try:
                with self._library.RawOutputStream(
                    samplerate=sound.rate, channels=1, dtype="int16", device=self._find("output")
                ) as stream:
                    piece = int(sound.rate * PLAY_SECONDS) * 2
                    for start in range(0, len(sound.samples), piece):
                        if stop.is_set():
                            stream.abort()
                            return False
                        stream.write(sound.samples[start : start + piece])
            except (self._library.PortAudioError, ValueError) as error:
                raise AudioError(f"The loudspeaker cannot be used ({error}).") from error
        return True

    def names(self) -> list[str]:
        """The devices, as the system calls them, for the command `check`."""
        return [
            f"{device['name']} ({device['max_input_channels']} in, {device['max_output_channels']} out)"
            for device in self._library.query_devices()
        ]

    def _find(self, kind: str) -> int | None:
        wanted = self._names[kind].lower()
        if not wanted:
            return None
        for number, device in enumerate(self._library.query_devices()):
            if wanted in device["name"].lower() and device[f"max_{kind}_channels"] > 0:
                return number
        what = "microphone" if kind == "input" else "loudspeaker"
        raise AudioError(f'There is no {what} called "{self._names[kind]}". Is it plugged in?')


class CardMicrophone:
    """An open input. PortAudio calls from a thread of its own; blocks wait in a queue."""

    def __init__(self, library: Any, device: int | None) -> None:
        self._blocks: queue.Queue[bytes] = queue.Queue(MOST_WAITING_BLOCKS)
        self._stream = library.RawInputStream(
            samplerate=RATE,
            channels=1,
            dtype="int16",
            blocksize=BLOCK_SAMPLES,
            device=device,
            callback=self._take,
        )
        self._stream.start()

    def _take(self, samples: Any, _frames: int, _time: Any, _status: Any) -> None:
        if not self._blocks.full():
            self._blocks.put_nowait(bytes(samples))

    def read(self, seconds: float) -> bytes | None:
        """The next block."""
        try:
            return self._blocks.get(timeout=seconds)
        except queue.Empty:
            return None

    def close(self) -> None:
        """Close the input; errors of a device that is gone do not matter any more."""
        self._stream.close(ignore_errors=True)
