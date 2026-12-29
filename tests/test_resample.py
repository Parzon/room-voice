"""Other rates for other devices."""

import math
from array import array

import pytest

from room_voice.sound import Sound, fading, level, tones

pytest.importorskip("numpy")
from room_voice.resample import resample


def sine(hertz, rate):
    return Sound(
        rate,
        array("h", (int(9000 * math.sin(2 * math.pi * hertz * n / rate)) for n in range(rate))).tobytes(),
    )


@pytest.mark.parametrize(("start", "end"), [(24000, 16000), (24000, 48000), (16000, 48000), (48000, 16000)])
def test_the_tone_stays_the_same(start, end):
    heard, wanted = array("h", resample(sine(1000, start), end).samples), array("h", sine(1000, end).samples)
    assert len(heard) == len(wanted)
    middle = slice(end // 10, -end // 10)
    assert max(abs(a - b) for a, b in zip(heard[middle], wanted[middle], strict=True)) < 60


def test_what_the_new_rate_cannot_carry_is_silent():
    assert level(resample(sine(11000, 24000), 16000).samples) < level(sine(11000, 24000).samples) - 30


def test_nothing_and_the_same_rate():
    assert resample(Sound(24000, b""), 16000) == Sound(16000, b"")
    assert resample(sine(500, 16000), 16000) == sine(500, 16000)


def test_fading_ends_in_silence():
    loud = tones([(440, 0.2)]).samples
    assert fading(loud)[:2] == loud[:2]
    assert level(fading(loud)[-64:]) < level(loud) - 20
    assert fading(b"") == b""
