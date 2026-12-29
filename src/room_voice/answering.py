"""Follow one answer from the recording to the last spoken sentence. Runs in a thread of its own."""

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from room_voice.conversation import Outcome
from room_voice.orchestrator import (
    News,
    Orchestrator,
    OrchestratorError,
    RefusedError,
    Turn,
    UnreachableError,
    UnsureError,
)
from room_voice.sound import RATE, Sound, SoundError, from_wav, to_wav

PATIENCE_SECONDS = 30.0
"""How long a broken connection may last in the middle of an answer."""
RETRY_SECONDS = (0.5, 1.0, 2.0, 4.0)
LEAST_SECONDS_BETWEEN_QUESTIONS = 0.2
"""In case the orchestrator does not hold a waiting request."""


class Interruption(threading.Event):
    """Set when the owner does not want to hear more. Then something can be done at once, although the thread that
    follows the answer may be waiting for the network for another 20 seconds."""

    def __init__(self) -> None:
        super().__init__()
        self._then: Callable[[], None] | None = None
        self._changing = threading.Lock()

    def set(self) -> None:
        """Interrupt. Only the first time counts."""
        with self._changing:
            then = None if self.is_set() else self._then
            super().set()
        if then is not None:
            then()

    def when_set(self, then: Callable[[], None]) -> None:
        """Do `then` at the interruption, or now if it has been."""
        with self._changing:
            self._then = then
            late = self.is_set()
        if late:
            then()


@dataclass(frozen=True)
class Mouth:
    """What speaking needs from outside.

    play(sound, text, stop)   returns when the sound is over, False if `stop` was set before that
    report(call)              does a small message in the background, in order, and forgets its errors
    show(who, text)           puts a line on the screen; who is "you" or "answer"
    """

    play: Callable[[Sound, str, threading.Event], bool]
    report: Callable[[Callable[[], None]], None]
    show: Callable[[str, str], None]


class Answering:
    """Asks the orchestrator and speaks what comes. `pause(seconds)` sleeps, `clock()` counts seconds."""

    def __init__(
        self,
        orchestrator: Orchestrator,
        mouth: Mouth,
        pause: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._orchestrator = orchestrator
        self._mouth = mouth
        self._pause = pause
        self._clock = clock

    def ask(
        self, recording: bytes, started_seconds_ago: float, last_try: bool, stop: Interruption
    ) -> Outcome:
        """Send a recording and speak the answer. Raises OrchestratorError when there is none.

        A recording is sent again only if it certainly did not arrive. `last_try`: do not say again that nothing was
        understood.
        """
        ready_at = self._clock()
        wav = to_wav(Sound(RATE, recording))
        for number in range(len(RETRY_SECONDS) + 1):
            ago = started_seconds_ago + self._clock() - ready_at
            try:
                turn = self._orchestrator.hear(wav, round(ago * 1000))
                break
            except UnreachableError:
                if number == len(RETRY_SECONDS) - 2 or stop.is_set():
                    raise
                self._pause(RETRY_SECONDS[number])
        return self._follow(turn, stop, last_try, self._orchestrator.played)

    def tell(self, news: News, stop: Interruption) -> Outcome:
        """Speak a piece of news that this device has claimed."""

        def played(_: str, n: int, event: str) -> None:
            self._orchestrator.news_played(news.n, n, event)

        return self._follow(news.turn, stop, False, played)

    def _follow(
        self, turn: Turn, stop: Interruption, last_try: bool, played: Callable[[str, int, str], None]
    ) -> Outcome:
        spoken = 0
        shown = False

        def stop_turn() -> None:
            if not turn.is_over:
                self._mouth.report(lambda: self._orchestrator.stop(turn.id))

        stop.when_set(stop_turn)
        while not stop.is_set():
            if turn.heard and not shown:
                self._mouth.show("you", turn.heard)
                shown = True
            if last_try and _is_unclear(turn):
                return Outcome(unclear=True, silent=True)
            if spoken < len(turn.sounds):
                sentence = turn.sounds[spoken]
                self._mouth.show("answer", sentence.text)
                self._say(turn.id, sentence.n, sentence.text, stop, played)
                spoken += 1
                continue
            if turn.is_over:
                return _outcome(turn)
            turn = self._newer(turn, stop)
        return Outcome(silent=True)

    def _say(
        self,
        turn_id: str,
        n: int,
        text: str,
        stop: threading.Event,
        played: Callable[[str, int, str], None],
    ) -> None:
        sound = self._patiently(lambda: self._orchestrator.sound(turn_id, n), stop)
        if sound is None:
            return
        try:
            ready = from_wav(sound)
        except SoundError as error:
            raise OrchestratorError("The orchestrator sent a sound that I cannot play.") from error
        self._mouth.report(lambda: played(turn_id, n, "started"))
        if self._mouth.play(ready, text, stop):
            self._mouth.report(lambda: played(turn_id, n, "ended"))

    def _newer(self, turn: Turn, stop: threading.Event) -> Turn:
        asked_at = self._clock()
        newer = self._patiently(lambda: self._orchestrator.turn(turn.id, turn.version), stop) or turn
        if newer.version == turn.version:
            self._pause(max(0.0, LEAST_SECONDS_BETWEEN_QUESTIONS - (self._clock() - asked_at)))
        return newer

    def _patiently[T](self, question: Callable[[], T], stop: threading.Event) -> T | None:
        """Ask something that may be asked twice, through a short loss of the connection. None when stopped."""
        end = self._clock() + PATIENCE_SECONDS
        number = 0
        while not stop.is_set():
            try:
                return question()
            except (UnreachableError, UnsureError) as error:
                if self._clock() >= end:
                    raise error
            except RefusedError as error:
                if error.status < 500 or self._clock() >= end:
                    raise error
            self._pause(RETRY_SECONDS[min(number, len(RETRY_SECONDS) - 1)])
            number += 1
        return None


def _is_unclear(turn: Turn) -> bool:
    return not turn.heard and (turn.state == "failed" or bool(turn.sounds) or turn.state == "done")


def _outcome(turn: Turn) -> Outcome:
    last = turn.sounds[-1].text if turn.sounds else ""
    return Outcome(
        asked=last.rstrip().endswith("?"),
        confirms=turn.state == "confirm",
        unclear=_is_unclear(turn),
        silent=not turn.sounds,
    )
