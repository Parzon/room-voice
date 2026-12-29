"""The two detectors, both on this machine: is this the wake word, and is this somebody speaking?"""

from pathlib import Path

from room_voice.sound import RATE


class LocalEars:
    """LiveKit WakeWord with its ready "Hey Jarvis" model, and the Silero speech detector. Loads both at once."""

    def __init__(self, model: Path, threshold: float) -> None:
        import numpy
        from livekit.wakeword import WakeWordModel
        from onnxruntime import SessionOptions
        from pysilero_vad import SileroVoiceActivityDetector

        options = SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        self._numpy = numpy
        self._wake = WakeWordModel([model], options, RATE)
        self._speech = SileroVoiceActivityDetector()
        self._threshold = threshold

    def wakes(self, samples: bytes) -> bool:
        """Whether the wake word ended here. The model looks at the sound every 80 ms."""
        scores = self._wake.predict(self._numpy.frombuffer(samples, self._numpy.int16))
        return max(scores.values()) >= self._threshold

    def speech(self, samples: bytes) -> float:
        """The probability of speech in one block."""
        return self._speech.process_chunk(samples)

    def forget(self) -> None:
        """Start afresh."""
        self._wake.reset()
        self._speech.reset()
