"""The wake word engines that were compared, each behind the same function: 80 ms of sound in, one score out.

They are installed for the comparison only (see evaluation/README.md). The program itself uses one of them.
"""

import os
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray

if TYPE_CHECKING:
    from room_voice.ears import LocalEars

RATE = 16_000
STEP = 1280
MODELS = Path(os.environ.get("ROOM_VOICE_LAB_MODELS", "~/local-ai/models-cpu/room-voice")).expanduser()

Sound = NDArray[np.int16]
Score = Callable[[Sound], float]


def micro() -> Score:
    """microWakeWord "Hey Jarvis" v2 (Apache-2.0), through pymicro-wakeword."""
    from pymicro_wakeword import MicroWakeWord, MicroWakeWordFeatures, Model

    model = MicroWakeWord.from_builtin(Model.HEY_JARVIS)
    features = MicroWakeWordFeatures()

    def score(block: Sound) -> float:
        found = [model.process_streaming_prob(f) or 0.0 for f in features.process_streaming(block.tobytes())]
        return max(found, default=0.0)

    return score


def livekit() -> Score:
    """LiveKit WakeWord 2 "Hey Jarvis", standard model (Apache-2.0)."""
    from livekit.wakeword import WakeWordModel
    from onnxruntime import SessionOptions

    options = SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    model = WakeWordModel([MODELS / "livekit" / "hey_jarvis.onnx"], options)
    return lambda block: next(iter(model.predict(block).values()))


def openwakeword() -> Score:
    """openWakeWord 0.6 "Hey Jarvis" (code Apache-2.0, model CC BY-NC-SA 4.0)."""
    from openwakeword.model import Model

    folder = MODELS / "openwakeword"
    model = Model(
        wakeword_models=[str(folder / "hey_jarvis_v0.1.onnx")],
        inference_framework="onnx",
        melspec_model_path=str(folder / "melspectrogram.onnx"),
        embedding_model_path=str(folder / "embedding_model.onnx"),
    )
    return lambda block: float(next(iter(model.predict(block).values())))


@cache
def _own_ears() -> "LocalEars":
    from room_voice.ears import LocalEars

    return LocalEars(MODELS / "livekit" / "hey_jarvis.onnx", 0.5)


def room_voice() -> Score:
    """What the program uses: the first two together."""
    ears = _own_ears()
    ears.forget()
    return lambda block: ears.score(block.tobytes())


ENGINES = {"micro": micro, "livekit": livekit, "openwakeword": openwakeword, "room_voice": room_voice}


def scores(engine: str, sound: Sound) -> NDArray[np.float32]:
    """One score for each 80 ms of `sound`, from a fresh engine."""
    score = ENGINES[engine]()
    steps = len(sound) // STEP
    return np.array([score(sound[i * STEP : (i + 1) * STEP]) for i in range(steps)], np.float32)
