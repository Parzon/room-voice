"""Bring sound to the rate that a device wants."""

import math
from functools import cache
from typing import TYPE_CHECKING

from room_voice.sound import Sound

if TYPE_CHECKING:
    import numpy
    from numpy.typing import NDArray

ZEROS = 12
"""Zero crossings on each side of the filter: more is sharper, and more work."""


def resample(sound: Sound, rate: int) -> Sound:
    """The same sound with `rate` samples a second. What would become a wrong tone is filtered out."""
    if rate == sound.rate or not sound.samples:
        return Sound(rate, sound.samples)
    import numpy

    divisor = math.gcd(rate, sound.rate)
    up, down = rate // divisor, sound.rate // divisor
    bank = _filters(up, down)
    taps = bank.shape[1]
    samples = numpy.frombuffer(sound.samples, "<i2").astype(numpy.float32)
    padded = numpy.concatenate([numpy.zeros(taps // 2), samples, numpy.zeros(taps)]).astype(numpy.float32)
    windows = numpy.lib.stride_tricks.sliding_window_view(padded, taps)
    count = len(samples) * up // down
    result = numpy.empty(count, numpy.float32)
    for phase in range(up):  # output n lies at input n * down / up
        places = numpy.arange(phase, count, up)
        result[places] = windows[places * down // up] @ bank[phase * down % up]
    return Sound(rate, result.clip(-32768, 32767).round().astype("<i2").tobytes())


@cache
def _filters(up: int, down: int) -> "NDArray[numpy.float32]":
    """For each position between two samples, the weights of the samples around it."""
    import numpy

    width = max(1.0, down / up)
    half = math.ceil(ZEROS * width)
    around = numpy.arange(2 * half) - half
    bank = []
    for step in range(up):
        distance = (around - step / up) / width
        weights = (
            numpy.sinc(distance) * numpy.cos(numpy.pi * numpy.clip(distance / (ZEROS + 1), -0.5, 0.5)) ** 2
        )
        bank.append(weights / weights.sum())
    return numpy.array(bank, numpy.float32)
