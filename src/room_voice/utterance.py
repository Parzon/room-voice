"""Find the beginning and the end of what the owner says, although others may be talking too.

A block belongs to the owner when it is speech and not much quieter than the owner's own voice: the voice that said
the wake word, or the loudest so far. A television in the corner is speech as well, but quieter.
"""

from collections import deque
from dataclasses import dataclass

from room_voice.sound import BLOCK_SECONDS

SPEECH_FROM = 0.5
"""From this probability on, a block is speech."""
SMOOTH_BLOCKS = 5
"""The level is the highest of this many blocks (160 ms), because a voice is quiet between two syllables."""
LONG_SPEECH_SECONDS = 4.0
MORE_SILENCE_SECONDS = 0.6
"""Whoever dictates an idea stops to think; after a short command everybody wants the answer."""
KEPT_BEFORE_SECONDS = 0.3
KEPT_AFTER_SECONDS = 0.3


@dataclass(frozen=True)
class Rules:
    """When something that is said begins, ends, or is not there at all. Seconds and decibels.

    `silence_seconds` ends a short sentence; after LONG_SPEECH_SECONDS of speech it takes MORE_SILENCE_SECONDS more.
    """

    silence_seconds: float = 1.0
    wait_seconds: float = 6.0
    longest_seconds: float = 30.0
    least_speech_seconds: float = 0.2
    quieter_by: float = 12.0


class Utterance:
    """One recording. Give it every block; `state` says how it stands.

    "waiting"  nothing said yet
    "speaking" the owner speaks, or paused for a moment
    "ended"    it is complete
    "nothing"  nobody said anything in time; there is nothing to send
    """

    def __init__(self, rules: Rules, owner_level: float | None = None) -> None:
        """`owner_level` is how loud the owner said the wake word, if they did."""
        self.state = "waiting"
        self._rules = rules
        self._reference = owner_level
        self._levels: deque[float] = deque(maxlen=SMOOTH_BLOCKS)
        self._blocks: list[bytes] = []
        self._unjudged = 0
        self._first: int | None = None
        self._last = 0
        self._spoken = 0

    def hear(self, samples: bytes, speech: float | None, loudness: float) -> str:
        """Take the next block, with the probability that it is speech and its level. Returns the new state.

        `speech` is None while a tone of the room sounds: the detector takes it for a voice, so the block is only
        kept. Should the owner speak right after it, or have spoken already, it belongs to the recording.
        """
        if self.state in ("ended", "nothing"):
            return self.state
        self._blocks.append(samples)
        if speech is None:
            self._unjudged = len(self._blocks)
            return self.state
        self._levels.append(loudness)
        if speech >= SPEECH_FROM and self._is_owner(max(self._levels)):
            self._spoken += 1
            self._last = len(self._blocks)
            if self._first is None:
                self._first = len(self._blocks) - 1
        self.state = self._judge()
        return self.state

    def finish(self) -> str:
        """The owner says that this was all. Returns the last state, "ended" or "nothing"."""
        self.state = "ended" if self._has_words() else "nothing"
        return self.state

    @property
    def started_seconds_ago(self) -> float:
        """How long before the last block the speech began."""
        return (len(self._blocks) - (self._first or 0)) * BLOCK_SECONDS

    def recording(self) -> bytes:
        """What was said, without the long silence before and after it."""
        first = max(0, (self._first or 0) - round(KEPT_BEFORE_SECONDS / BLOCK_SECONDS))
        if first <= self._unjudged:
            first = 0
        return b"".join(self._blocks[first : self._last + round(KEPT_AFTER_SECONDS / BLOCK_SECONDS)])

    def _is_owner(self, loudness: float) -> bool:
        if self._reference is None or loudness > self._reference:
            self._reference = loudness
        return loudness >= self._reference - self._rules.quieter_by

    def _has_words(self) -> bool:
        return self._spoken * BLOCK_SECONDS >= self._rules.least_speech_seconds

    def _judge(self) -> str:
        now = len(self._blocks) * BLOCK_SECONDS
        silent = (len(self._blocks) - self._last) * BLOCK_SECONDS
        if self._first is None:
            return "nothing" if now >= self._rules.wait_seconds else "waiting"
        if now >= self._rules.longest_seconds:
            return "ended"
        is_long = self._spoken * BLOCK_SECONDS > LONG_SPEECH_SECONDS
        if silent < self._rules.silence_seconds + (MORE_SILENCE_SECONDS if is_long else 0):
            return "speaking"
        if self._has_words():
            return "ended"
        self._first, self._spoken = None, 0  # a cough or a click: go on waiting
        return "nothing" if now >= self._rules.wait_seconds else "waiting"
