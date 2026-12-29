"""Sound as values: 16-bit mono samples, WAV files, how loud a piece is, and the short tones."""

import io
import math
import sys
import wave
from array import array
from collections.abc import Sequence
from dataclasses import dataclass

RATE = 16_000
"""What the wake word, the speech detector and the speech recognition all want."""
BLOCK_SAMPLES = 512
"""The microphone gives sound in blocks of this many samples (32 ms): what the speech detector takes at a time."""
BLOCK_BYTES = BLOCK_SAMPLES * 2
BLOCK_SECONDS = BLOCK_SAMPLES / RATE
SILENCE_LEVEL = -96.0


class SoundError(ValueError):
    """These bytes are not a WAV file that can be played."""


@dataclass(frozen=True)
class Sound:
    """Mono sound: 16-bit little-endian samples."""

    rate: int
    samples: bytes

    @property
    def seconds(self) -> float:
        """How long it lasts."""
        return len(self.samples) / 2 / self.rate


def to_wav(sound: Sound) -> bytes:
    """The sound as a WAV file."""
    file = io.BytesIO()
    with wave.open(file, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(sound.rate)
        writer.writeframes(sound.samples)
    return file.getvalue()


def from_wav(data: bytes) -> Sound:
    """The sound in a WAV file with 16-bit samples; of several channels, the first. Raises SoundError."""
    try:
        with wave.open(io.BytesIO(data)) as reader:
            channels, width, rate = reader.getnchannels(), reader.getsampwidth(), reader.getframerate()
            samples = reader.readframes(reader.getnframes())
    except (wave.Error, EOFError) as error:
        raise SoundError(f"not a WAV file: {error}") from error
    if width != 2 or not 8_000 <= rate <= 192_000:
        raise SoundError(f"a WAV file with {8 * width} bits at {rate} Hz cannot be played")
    if channels > 1:
        samples = _numbers(samples[: len(samples) // (2 * channels) * 2 * channels])[::channels].tobytes()
    return Sound(rate, samples)


def level(samples: bytes) -> float:
    """How loud: the mean strength in decibels below the loudest possible, SILENCE_LEVEL for pure zeros."""
    numbers = _numbers(samples)
    if not numbers:
        return SILENCE_LEVEL
    power = math.sumprod(numbers, numbers) / len(numbers) / 32768**2
    return 10 * math.log10(power) if power > 0 else SILENCE_LEVEL


def at_volume(sound: Sound, volume: float) -> Sound:
    """The sound at `volume` times its strength, 0 to 1."""
    if volume >= 1:
        return sound
    return Sound(sound.rate, array("h", (int(n * volume) for n in _numbers(sound.samples))).tobytes())


def fading(samples: bytes) -> bytes:
    """The samples, becoming silent towards their end: a sound that is cut off without this clicks."""
    numbers = _numbers(samples)
    return array("h", (n * (len(numbers) - i) // len(numbers) for i, n in enumerate(numbers))).tobytes()


def tones(notes: Sequence[tuple[float, float]], volume: float = 0.2) -> Sound:
    """Soft notes one after the other, each as (hertz, seconds)."""
    samples = array("h")
    for hertz, seconds in notes:
        count = int(seconds * RATE)
        edge = max(1, count // 4)  # comes and goes gently: no click
        for n in range(count):
            strength = volume * min(1.0, n / edge, (count - n) / edge)
            samples.append(int(32767 * strength * math.sin(2 * math.pi * hertz * n / RATE)))
    return Sound(RATE, samples.tobytes())


def _numbers(samples: bytes) -> "array[int]":
    numbers = array("h", samples)
    if sys.byteorder == "big":
        numbers.byteswap()
    return numbers
