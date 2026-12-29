"""Microphone and loudspeaker through PortAudio. Not yet tried with a real device: see docs/untested.md.

On a Raspberry Pi without a desktop nothing stands between this and the device, and the device takes only its own rate and
its own number of channels. So sound is brought to that here.
"""

import queue
import threading
from typing import Any

from room_voice.audio import AudioError
from room_voice.resample import resample
from room_voice.sound import BLOCK_SAMPLES, RATE, Sound, fading

MOST_WAITING_BLOCKS = 300
FADE_SECONDS = 0.08
PLAY_SECONDS = 0.05
"""Sound goes to the loudspeaker in pieces of this length, so that it can be stopped quickly."""


class SoundCard:
    """The sound devices of this computer.

    `microphone` and `speaker` are a part of the device's name; empty means the one the system uses. `channel` is the
    channel of the microphone that is heard, 1 for the first.
    """

    def __init__(self, microphone: str = "", speaker: str = "", channel: int = 1) -> None:
        try:
            import sounddevice
        except OSError as error:  # on Linux the library is not part of the package
            raise AudioError("PortAudio is missing. On Ubuntu: sudo apt install libportaudio2") from error
        self._library: Any = sounddevice
        self._names = {"input": microphone, "output": speaker}
        self._channel = channel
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
            return CardMicrophone(self._library, device, self._channel)
        except (self._library.PortAudioError, ValueError) as error:
            raise AudioError(f"The microphone cannot be opened ({error}).") from error

    def play(self, sound: Sound, stop: threading.Event) -> bool:
        """Play a sound; one at a time. When it is stopped it fades out."""
        if stop.is_set():
            return False
        with self._playing:
            try:
                device = self._find("output")
                rate, channels = self._what_it_takes(device, sound.rate)
                samples = resample(sound, rate).samples
                with self._library.RawOutputStream(
                    samplerate=rate, channels=channels, dtype="int16", device=device
                ) as stream:
                    piece = int(rate * PLAY_SECONDS) * 2
                    for start in range(0, len(samples), piece):
                        if stop.is_set():
                            rest = samples[start : start + int(rate * FADE_SECONDS) * 2]
                            stream.write(_on_all(fading(rest), channels))
                            return False
                        stream.write(_on_all(samples[start : start + piece], channels))
            except (self._library.PortAudioError, ValueError) as error:
                raise AudioError(f"The loudspeaker cannot be used ({error}).") from error
        return True

    def _what_it_takes(self, device: int | None, rate: int) -> tuple[int, int]:
        """The rate and the number of channels to play with. Both channels carry the sound: the echo canceller of the
        reSpeaker listens to the left one, and which one its loudspeaker plays is not documented."""
        facts = self._library.query_devices(device, "output")
        channels = min(2, facts["max_output_channels"])
        try:
            self._library.check_output_settings(device, channels, "int16", samplerate=rate)
        except self._library.PortAudioError:
            return int(facts["default_samplerate"]), channels
        return rate, channels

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

    def __init__(self, library: Any, device: int | None, channel: int) -> None:
        self._blocks: queue.Queue[bytes] = queue.Queue(MOST_WAITING_BLOCKS)
        self._channel = channel
        self._stream = library.RawInputStream(
            samplerate=RATE,
            channels=channel,
            dtype="int16",
            blocksize=BLOCK_SAMPLES,
            device=device,
            callback=self._take,
        )
        self._stream.start()

    def _take(self, samples: Any, _frames: int, _time: Any, _status: Any) -> None:
        if not self._blocks.full():
            self._blocks.put_nowait(
                memoryview(samples).cast("h")[self._channel - 1 :: self._channel].tobytes()
            )

    def read(self, seconds: float) -> bytes | None:
        """The next block."""
        try:
            return self._blocks.get(timeout=seconds)
        except queue.Empty:
            return None

    def close(self) -> None:
        """Close the input; errors of a device that is gone do not matter any more."""
        self._stream.close(ignore_errors=True)


def _on_all(samples: bytes, channels: int) -> bytes:
    """The same sound on every channel."""
    if channels == 1:
        return samples
    return b"".join(samples[i : i + 2] * channels for i in range(0, len(samples), 2))
