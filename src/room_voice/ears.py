"""The detectors, all on this machine: is this the wake word, and is this somebody speaking?

Two engines listen for "Hey Jarvis", and their opinions are put together. They were made in different ways and are
fooled by different things: together they miss half as much as either alone, with as few false alarms (docs/wake-word.md).
"""

import math
import os
from collections import deque
from pathlib import Path

from room_voice.sound import BLOCK_BYTES, BLOCK_SECONDS, RATE

TOGETHER_SECONDS = 0.55
"""The engines do not notice the word at the same moment: the best score of each in this time counts."""
SUREST = 0.9999
"""No engine is surer than this, or the other one would have no say."""


def together(scores: tuple[float, float]) -> float:
    """One score of two, from 0 to 1: the mean of what each would bet (its log odds)."""
    bets = [math.log(s / (1 - s)) for s in (min(max(score, 1 - SUREST), SUREST) for score in scores)]
    return 1 / (1 + math.exp(-sum(bets) / 2))


class LocalEars:
    """microWakeWord and LiveKit WakeWord for the wake word, Silero for speech. Loads all three at once."""

    def __init__(self, model: Path, threshold: float) -> None:
        """`model` is the file of LiveKit's model; the others come with their packages."""
        os.environ.setdefault("OMP_NUM_THREADS", "1")  # Silero is so small that more threads only burn power
        import numpy
        from livekit.wakeword import WakeWordModel
        from onnxruntime import SessionOptions
        from pymicro_wakeword import MicroWakeWord, MicroWakeWordFeatures, Model
        from pysilero_vad import SileroVoiceActivityDetector

        options = SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        self._numpy = numpy
        self._livekit = WakeWordModel([model], options, RATE)
        self._micro = MicroWakeWord.from_builtin(Model.HEY_JARVIS)
        self._micro_features = MicroWakeWordFeatures()
        self._silero = SileroVoiceActivityDetector()
        self._threshold = threshold
        self._scores: deque[tuple[float, float]] = deque()

    def wakes(self, samples: bytes) -> bool:
        """Whether the wake word ended here or in the last half second."""
        return self.score(samples) >= self._threshold

    def score(self, samples: bytes) -> float:
        """How sure it is that the wake word was just said, 0 to 1."""
        livekit = max(self._livekit.predict(self._numpy.frombuffer(samples, self._numpy.int16)).values())
        found = [
            self._micro.process_streaming_prob(features) or 0.0
            for features in self._micro_features.process_streaming(samples)
        ]
        self._scores.append((max(found, default=0.0), livekit))
        seconds = len(samples) / BLOCK_BYTES * BLOCK_SECONDS
        while len(self._scores) * seconds > TOGETHER_SECONDS + seconds:
            self._scores.popleft()
        return together((max(s[0] for s in self._scores), max(s[1] for s in self._scores)))

    def speech(self, samples: bytes) -> float:
        """The probability of speech in one block."""
        return float(self._silero.process_chunk(samples))

    def forget(self) -> None:
        """Start afresh."""
        self._livekit.reset()
        self._micro.reset()
        self._micro_features.reset()
        self._silero.reset()
        self._scores.clear()
