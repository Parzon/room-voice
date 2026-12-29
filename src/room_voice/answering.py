"""Follow one answer from the recording to the last spoken sentence.

One thread collects the sentences as soon as they exist, another one speaks them: a link that is slow or gone for a
moment is not heard as long as there is something to say.
"""

import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from room_voice.conversation import Outcome
from room_voice.kept import Recording
from room_voice.orchestrator import (
    News,
    Orchestrator,
    OrchestratorError,
    RefusedError,
    Turn,
    UnreachableError,
    UnsureError,
)
from room_voice.packing import pack, unpack
from room_voice.sound import RATE, Sound, SoundError

PATIENCE_SECONDS = 30.0
"""How long the connection may be gone in the middle of an answer."""
RETRY_SECONDS = (0.5, 1.0, 2.0, 4.0)
SEND_TRIES = 3
"""After so many tries the owner is told that the server cannot be reached."""
LEAST_SECONDS_BETWEEN_QUESTIONS = 0.2
"""In case the orchestrator does not hold a waiting request."""

LATE_SECONDS = 20.0
"""A recording that is sent so much later cannot be somebody's yes any more."""

type Collected = Turn | tuple[str, int, Sound] | OrchestratorError | None
"""What the collecting thread gives to the speaking one: how the turn stands, a sentence with its number, an error, or
None at the end."""


class Interruption(threading.Event):
    """Set when the owner does not want to hear more. Then something can be done at once, although a thread may be
    waiting for the network for some seconds more."""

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
    show(who, text)           puts a line on the screen; who is "you", "answer" or "note"
    """

    play: Callable[[Sound, str, threading.Event], bool]
    report: Callable[[Callable[[], None]], None]
    show: Callable[[str, str], None]


class Answering:
    """Asks the orchestrator and speaks what comes. `pause(seconds)` sleeps, `clock()` counts seconds, `packed` makes
    a sound file and names its content type."""

    def __init__(
        self,
        orchestrator: Orchestrator,
        mouth: Mouth,
        pause: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        packed: Callable[[Sound], tuple[bytes, str]] = pack,
    ) -> None:
        self._orchestrator = orchestrator
        self._mouth = mouth
        self._pause = pause
        self._clock = clock
        self._packed = packed

    def ask(self, recording: Recording, stop: Interruption) -> Outcome:
        """Send a recording and speak the answer.

        Raises UnreachableError when it was not sent and may be sent later, under the same key. Raises another
        OrchestratorError when there is no answer and trying again could do harm or would not help.
        """
        sound, kind = self._packed(Sound(RATE, recording.ask.recording))
        for number in range(SEND_TRIES):
            waited = self._clock() - recording.made_at
            ago = None if waited > LATE_SECONDS else recording.ask.started_seconds_ago + waited
            try:
                turn = self._orchestrator.hear(sound, kind, recording.key, ago)
                break
            except UnreachableError:
                if number == SEND_TRIES - 1 or stop.is_set():
                    raise
                self._pause(RETRY_SECONDS[number])
        return self._follow(turn, stop, recording.ask.last_try, True, self._orchestrator.played)

    def tell(self, news: News, stop: Interruption) -> Outcome:
        """Speak a piece of news that this device has claimed."""

        def played(_: str, n: int, event: str) -> None:
            self._orchestrator.news_played(news.n, n, event)

        return self._follow(news.turn, stop, False, False, played)

    def _follow(
        self,
        turn: Turn,
        stop: Interruption,
        last_try: bool,
        lets_go: bool,
        played: Callable[[str, int, str], None],
    ) -> Outcome:
        found: queue.Queue[Collected] = queue.Queue()
        latest = turn
        shown = False

        def stop_turn() -> None:
            if not latest.is_over and not latest.in_background:
                self._mouth.report(lambda: self._orchestrator.stop(turn.id))

        stop.when_set(stop_turn)
        threading.Thread(
            target=self._collect, args=(turn, lets_go, stop, found.put), name="collect", daemon=True
        ).start()
        while not stop.is_set():
            try:
                item = found.get(timeout=0.05)
            except queue.Empty:
                continue
            if item is None:
                if latest.needs_tap:
                    self._mouth.show("note", "Confirm this on your phone; saying yes is not enough.")
                return _outcome(latest)
            if isinstance(item, OrchestratorError):
                raise item
            if isinstance(item, tuple):
                self._say(turn.id, item, stop, played)
                continue
            latest = item
            if latest.heard and not shown:
                self._mouth.show("you", latest.heard)
                shown = True
            if last_try and _is_unclear(latest):
                return Outcome(unclear=True, silent=True)
        return Outcome(silent=True)

    def _say(
        self,
        turn_id: str,
        sentence: tuple[str, int, Sound],
        stop: Interruption,
        played: Callable[[str, int, str], None],
    ) -> None:
        text, n, sound = sentence
        self._mouth.show("answer", text)
        self._mouth.report(lambda: played(turn_id, n, "started"))
        if self._mouth.play(sound, text, stop):
            self._mouth.report(lambda: played(turn_id, n, "ended"))

    def _collect(
        self, turn: Turn, lets_go: bool, stop: Interruption, give: Callable[[Collected], None]
    ) -> None:
        """Give each state of the turn, then its new sentences, and None after the last one.

        With `lets_go`, a question that became work in the background ends here: whoever asked may ask the next thing.
        """
        collected = 0
        try:
            while not stop.is_set():
                give(turn)
                for sentence in turn.sounds[collected:]:
                    collected += 1
                    if sentence.is_filler:
                        continue  # the room has a soft sound for that
                    data = self._patiently(self._fetching(turn.id, sentence.n), stop)
                    if data is None:
                        return
                    give((sentence.text, sentence.n, unpack(data)))
                if turn.is_over or (turn.in_background and lets_go):
                    give(None)
                    return
                turn = self._newer(turn, stop)
        except SoundError:
            give(OrchestratorError("The orchestrator sent a sound that I cannot play."))
        except OrchestratorError as error:
            give(error)
        except Exception as error:  # noqa: BLE001  whoever waits for the next sentence must not wait for ever
            give(OrchestratorError(f"Unexpected mistake in the program: {error!r}"))

    def _fetching(self, turn_id: str, n: int) -> Callable[[], bytes]:
        return lambda: self._orchestrator.sound(turn_id, n)

    def _newer(self, turn: Turn, stop: Interruption) -> Turn:
        asked_at = self._clock()
        newer = self._patiently(lambda: self._orchestrator.turn(turn.id, turn.version), stop) or turn
        if newer.version == turn.version:
            self._pause(max(0.0, LEAST_SECONDS_BETWEEN_QUESTIONS - (self._clock() - asked_at)))
        return newer

    def _patiently[T](self, question: Callable[[], T], stop: Interruption) -> T | None:
        """Ask something that may be asked twice, through a loss of the connection. None when interrupted."""
        end = self._clock() + PATIENCE_SECONDS
        number = 0
        while not stop.is_set():
            try:
                return question()
            except (UnreachableError, UnsureError) as error:
                if self._clock() >= end:
                    raise UnsureError(
                        "The connection was gone for too long; the answer is lost here."
                    ) from error
            except RefusedError as error:
                if error.status < 500 or self._clock() >= end:
                    raise
            self._pause(RETRY_SECONDS[min(number, len(RETRY_SECONDS) - 1)])
            number += 1
        return None


def _is_unclear(turn: Turn) -> bool:
    return not turn.heard and (turn.state == "failed" or bool(turn.sounds) or turn.state == "done")


def _outcome(turn: Turn) -> Outcome:
    spoken = [sound.text for sound in turn.sounds if not sound.is_filler]
    last = spoken[-1] if spoken else ""
    return Outcome(
        asked=last.rstrip().endswith("?"),
        confirms=turn.state == "confirm",
        unclear=_is_unclear(turn),
        silent=not spoken,
        expects_seconds=turn.expects_seconds,
    )
