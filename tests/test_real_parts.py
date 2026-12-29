"""The parts that need the installed packages. They are left out where those are missing, as in the sandbox."""

import subprocess
import sys
from datetime import time
from pathlib import Path

import pytest

from room_voice.conversation import Ask, Conversation, Manner
from room_voice.models import ModelError, model_file, require
from room_voice.sound import BLOCK_BYTES, RATE, Sound, SoundError, from_wav, level, tones

CALL = Path(__file__).parent / "sounds" / "hey-jarvis-what-time-is-it.wav"
"""Spoken by a stock voice of Kokoro 82M (Apache 2.0)."""


def test_packed_sound_is_small_and_comes_back():
    pytest.importorskip("soundfile")
    from room_voice.packing import pack, unpack

    sound = from_wav(CALL.read_bytes())
    data, kind = pack(sound)
    assert kind == "audio/ogg"
    assert len(data) < len(sound.samples) / 4
    again = unpack(data)
    assert again.seconds == pytest.approx(sound.seconds, abs=0.05)
    assert level(again.samples) == pytest.approx(level(sound.samples), abs=1.5)
    assert unpack(CALL.read_bytes()) == sound
    with pytest.raises(SoundError):
        unpack(b"OggS and then nothing")


def test_the_real_ears_hear_the_call_and_nothing_in_a_tone():
    pytest.importorskip("livekit.wakeword")
    pytest.importorskip("pymicro_wakeword")
    from room_voice.ears import LocalEars

    try:
        ears = LocalEars(require(model_file()), 0.5)
    except ModelError:
        pytest.skip("the wake word model is not on this computer")
    call = from_wav(CALL.read_bytes()).samples
    quiet = tones([(300, 2)], 0.001).samples

    def asks(samples):
        conversation = Conversation(ears, Manner())
        ears.forget()
        return [
            order
            for start in range(0, len(samples) - BLOCK_BYTES, BLOCK_BYTES)
            for order in conversation.hear(samples[start : start + BLOCK_BYTES], time(12), None)
            if isinstance(order, Ask)
        ]

    found = asks(quiet + call + quiet)
    assert len(found) == 1
    assert 0.5 < Sound(RATE, found[0].recording).seconds < 2
    assert asks(tones([(500, 1), (900, 1), (200, 1)]).samples) == []


def test_two_opinions_make_one():
    from room_voice.ears import together

    assert together((0.5, 0.5)) == pytest.approx(0.5)
    assert together((1.0, 0.0)) == pytest.approx(0.5)
    assert together((0.9, 0.9)) == pytest.approx(0.9)
    assert together((0.99, 0.2)) > 0.5 > together((0.8, 0.1))


def test_no_library_reports_to_its_maker():
    """ONNX Runtime does unless this is set before it is loaded, so the package sets it when it is loaded itself."""
    code = "import room_voice.__main__, sys, os; print(os.environ['ORT_DISABLE_TELEMETRY'], 'onnxruntime' in sys.modules)"
    done = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env={"PYTHONPATH": ":".join(sys.path)},
        check=True,
    )
    assert done.stdout.split() == ["1", "False"]
