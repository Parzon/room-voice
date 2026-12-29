"""What the room does next: a small machine of states that decides, and touches nothing.

It is given one block of the microphone after the other, and what else happened. It answers with orders (play this
tone, send this recording). Nothing is an order to send sound before the wake word was heard or the key was pressed:
`Ask` is made in one place, from a recording that began in `_listen`.
"""

from collections import deque
from dataclasses import dataclass, field
from datetime import time
from typing import Protocol

from room_voice.quiet import QuietHours
from room_voice.sound import BLOCK_SECONDS, level
from room_voice.utterance import SPEECH_FROM, Rules, Utterance

OWN_ECHO_SECONDS = 0.25
"""The room goes on sounding for a moment after the loudspeaker has stopped."""
TONE_ECHO_SECONDS = 0.1
MOST_QUESTIONS = 2
"""After so many questions of the agent in a row, it waits for the wake word again."""
MOST_UNCLEAR = 2
LONGEST_WAIT_SECONDS = 30.0
"""An agent that asked something, like the Tutor, gives time to think; the microphone stays open no longer than this."""
WAKE_WORD_SECONDS = 0.8


class Ears(Protocol):
    """The two detectors. Both run on this machine."""

    def wakes(self, samples: bytes) -> bool:
        """Whether the wake word ended in this block or just before it."""

    def speech(self, samples: bytes) -> float:
        """The probability that this block is somebody speaking."""

    def forget(self) -> None:
        """Forget what was heard, because the next block does not follow the last one."""


@dataclass(frozen=True)
class Manner:
    """How the room behaves. From the settings."""

    rules: Rules = field(default_factory=Rules)
    follow_up_seconds: float = 6.0
    most_follow_ups: int = 4
    interrupt_by_voice: bool = False
    quiet_hours: QuietHours | None = None
    news_after_silence_seconds: float = 20.0


@dataclass(frozen=True)
class Outcome:
    """How an answer ended.

    asked        the agent's last words were a question
    confirms     it waits for a yes or no
    unclear      nothing that was said could be understood
    silent       nothing was spoken, or the owner stopped it
    expects_seconds   an agent waits so long for the owner's next words
    """

    asked: bool = False
    confirms: bool = False
    unclear: bool = False
    silent: bool = False
    expects_seconds: float = 0.0


@dataclass(frozen=True)
class Tone:
    """Play a short sound: "listening", "again", "sent", "closed" or "trouble"."""

    name: str


@dataclass(frozen=True)
class Ask:
    """Send this recording to the orchestrator.

    last_try    if it is unclear again, say nothing
    may_wait    it may be sent later when the server cannot be reached now. Not so for the answer to a question: a
                yes that arrives ten minutes later may mean something else
    """

    recording: bytes
    started_seconds_ago: float
    last_try: bool = False
    may_wait: bool = True


@dataclass(frozen=True)
class StopTalking:
    """Stop the answer or the news that is being spoken or prepared."""


@dataclass(frozen=True)
class TellNews:
    """Speak what is new."""


type Order = Tone | Ask | StopTalking | TellNews


class Conversation:
    """The states: "asleep" waits for the wake word, "listening" records, "answering" waits for and speaks an answer,
    "news" speaks news. `muted` is apart from them, because an answer goes on when the microphone is switched off.
    """

    def __init__(self, ears: Ears, manner: Manner, own_name: str = "jarvis") -> None:
        self.state = "asleep"
        self.muted = False
        self.news_waiting = False
        self._ears = ears
        self._manner = manner
        self._own_name = own_name
        self._levels: deque[float] = deque(maxlen=round(WAKE_WORD_SECONDS / BLOCK_SECONDS))
        self._utterance = Utterance(manner.rules)
        self._owner_level: float | None = None
        self._deaf_blocks = 0
        self._tone_blocks = 0
        self._still_blocks = 0
        self._follow_ups = self._questions = self._unclear = 0
        self._was_asked = False

    def hear(self, samples: bytes, clock: time, on_air: str | None, tone: bool = False) -> list[Order]:
        """The next block of the microphone.

        `clock` is the time on the wall. `on_air` is the text that the loudspeaker says at this moment, None when it is
        silent. While it speaks the room hears nothing, unless the microphone removes the echo itself. `tone`: one of
        the soft tones sounds, which the speech detector would take for a voice.
        """
        if self.muted:
            return []
        if on_air is not None:
            self._deaf_blocks = round(OWN_ECHO_SECONDS / BLOCK_SECONDS)
            self._still_blocks = 0
            return self._hear_while_speaking(samples, on_air)
        if self._deaf_blocks:
            self._deaf_blocks -= 1
            if not self._deaf_blocks:
                self._ears.forget()
            return []
        self._tone_blocks = (
            round(TONE_ECHO_SECONDS / BLOCK_SECONDS) if tone else max(0, self._tone_blocks - 1)
        )
        if self.state == "listening":
            return self._record(samples)
        return self._wait_for_word(samples, clock)

    def is_night(self, clock: time) -> bool:
        """Whether these are quiet hours."""
        hours = self._manner.quiet_hours
        return hours is not None and hours.include(clock)

    def talk_key(self) -> list[Order]:
        """The key that does what the wake word does; while the owner speaks it means "that was all"."""
        if self.muted:
            return []
        if self.state == "listening":
            self._utterance.finish()
            return self._close_recording()
        return self._called(None)

    def set_muted(self, muted: bool) -> list[Order]:
        """Switch the ears off or on. A recording that has begun is thrown away."""
        self.muted = muted
        if self.state == "listening":
            self.state = "asleep"
        self._start_afresh()
        return []

    def interrupted_microphone(self) -> None:
        """The microphone is gone, or came back: what was being recorded is not complete and is thrown away."""
        if self.state == "listening":
            self.state = "asleep"
        self._start_afresh()

    def answered(self, outcome: Outcome) -> list[Order]:
        """The answer has been spoken to its end. Listen again without the wake word, if that makes sense."""
        if self.state != "answering":
            return []
        self.state = "asleep"
        self._start_afresh()
        self._unclear = self._unclear + 1 if outcome.unclear else 0
        self._was_asked = outcome.asked or outcome.confirms or outcome.expects_seconds > 0
        is_awaited = outcome.confirms or outcome.expects_seconds > 0
        self._questions = self._questions + 1 if outcome.asked and not is_awaited else 0
        may_go_on = (
            not self.muted
            and not outcome.silent
            and self._manner.follow_up_seconds > 0
            and self._unclear < MOST_UNCLEAR
            and self._questions < MOST_QUESTIONS
            and (is_awaited or self._follow_ups < self._manner.most_follow_ups)
        )
        if not may_go_on:
            return []
        self._follow_ups += 1
        longest = min(outcome.expects_seconds, LONGEST_WAIT_SECONDS)
        self._listen(max(self._manner.follow_up_seconds, longest))
        return [Tone("again")]

    def failed(self) -> list[Order]:
        """There is no answer. The owner was told why; wait for the wake word."""
        if self.state in ("answering", "news"):
            self.state = "asleep"
            self._start_afresh()
        return []

    def sends_kept(self) -> bool:
        """Whether a recording that waited for the server may be sent now. If so, its answer is what comes next."""
        if self.muted or self.state != "asleep":
            return False
        self._called_afresh()
        self.state = "answering"
        return True

    def news_told(self) -> None:
        """The news is over. It does not open the microphone: nobody has called."""
        if self.state == "news":
            self.state = "asleep"
            self._start_afresh()

    def _hear_while_speaking(self, samples: bytes, on_air: str) -> list[Order]:
        if not self._manner.interrupt_by_voice or self.state not in ("answering", "news"):
            return []
        self._levels.append(level(samples))
        if self._ears.wakes(samples) and self._own_name not in on_air.lower():
            return self._called(max(self._levels))
        return []

    def _wait_for_word(self, samples: bytes, clock: time) -> list[Order]:
        self._levels.append(level(samples))
        if self._ears.wakes(samples):
            return self._called(max(self._levels))
        if self.state != "asleep" or not self.news_waiting or self.is_night(clock):
            self._still_blocks = 0
            return []
        self._still_blocks = 0 if self._ears.speech(samples) >= SPEECH_FROM else self._still_blocks + 1
        if self._still_blocks * BLOCK_SECONDS < self._manner.news_after_silence_seconds:
            return []
        self.state, self.news_waiting = "news", False
        return [TellNews()]

    def _called(self, owner_level: float | None) -> list[Order]:
        orders: list[Order] = [StopTalking()] if self.state in ("answering", "news") else []
        self._called_afresh()
        self._owner_level = owner_level
        self._start_afresh()
        self._listen(self._manner.rules.wait_seconds)
        return [*orders, Tone("listening")]

    def _called_afresh(self) -> None:
        self._follow_ups = self._questions = self._unclear = 0
        self._was_asked = False

    def _listen(self, wait_seconds: float) -> None:
        self.state = "listening"
        rules = self._manner.rules
        self._utterance = Utterance(
            Rules(
                rules.silence_seconds,
                wait_seconds,
                rules.longest_seconds,
                rules.least_speech_seconds,
                rules.quieter_by,
            ),
            self._owner_level,
        )

    def _record(self, samples: bytes) -> list[Order]:
        speech = None if self._tone_blocks else self._ears.speech(samples)
        state = self._utterance.hear(samples, speech, level(samples))
        return self._close_recording() if state in ("ended", "nothing") else []

    def _close_recording(self) -> list[Order]:
        if self._utterance.state == "nothing":
            self.state = "asleep"
            self._start_afresh()
            return [Tone("closed")]
        self.state = "answering"
        ask = Ask(
            self._utterance.recording(),
            self._utterance.started_seconds_ago,
            last_try=self._unclear == MOST_UNCLEAR - 1,
            may_wait=not self._was_asked,
        )
        self._start_afresh()
        return [Tone("sent"), ask]

    def _start_afresh(self) -> None:
        self._ears.forget()
        self._levels.clear()
        self._still_blocks = 0
