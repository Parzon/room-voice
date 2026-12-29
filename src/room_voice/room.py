"""Run the room: feed the microphone to the conversation and carry out what it orders.

One thread reads the microphone and decides. Answers, tones, small reports and the wait for news each have a thread of
their own and give their results back through a queue, so that the ears never wait for the network.
"""

import queue
import secrets
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from room_voice.answering import Answering, Interruption, Mouth
from room_voice.audio import Audio, AudioError, Microphone
from room_voice.conversation import Ask, Conversation, Order, StopTalking, TellNews, Tone
from room_voice.kept import Kept, Recording
from room_voice.orchestrator import (
    NEWS_WAIT_SECONDS,
    Orchestrator,
    OrchestratorError,
    UnreachableError,
    UnsureError,
)
from room_voice.packing import pack
from room_voice.screen import GREEN, GREY, RED, YELLOW, Screen
from room_voice.sound import BLOCK_SECONDS, SILENCE_LEVEL, Sound, at_volume, level
from room_voice.switch import MuteSwitch
from room_voice.troubles import MICROPHONE_GONE, NO_SOUND, TONES, recorded, recording, tone

READ_SECONDS = 0.25
GONE_SECONDS = 2.0
ZEROS_SECONDS = 3.0
LOOK_AGAIN_SECONDS = 2.0
REOPEN_SECONDS = 15.0
"""How often a microphone that only gives zeros is opened anew: the permission may have come."""
THINKING_FROM_SECONDS = 1.2
"""When the soft sound begins that says "I am still at it"."""
ALIVE_EVERY_SECONDS = 5.0
NEWS_AGAIN_SECONDS = 60.0
SERVER_AGAIN_SECONDS = 5.0
REPORT_AGAIN_SECONDS = (0.5, 2.0, 5.0)


class Room:
    """One room. `clock` gives the time on the wall, for the quiet hours; `packed` makes a sound file to be sent.
    `lights` is told how the room stands: a word that `Board.show` understands. `alive` is called every few seconds as
    long as the ears work."""

    def __init__(
        self,
        audio: Audio,
        conversation: Conversation,
        orchestrator: Orchestrator,
        screen: Screen,
        switch: MuteSwitch,
        volume: float = 1.0,
        wants_news: bool = True,
        clock: Callable[[], datetime] = lambda: datetime.now().astimezone(),
        packed: Callable[[Sound], tuple[bytes, str]] = pack,
        lights: Callable[[str], None] = lambda _: None,
        alive: Callable[[], None] = lambda: None,
    ) -> None:
        self._audio = audio
        self._conversation = conversation
        self._orchestrator = orchestrator
        self._screen = screen
        self._switch = switch
        self._volume = volume
        self._wants_news = wants_news
        self._clock = clock
        self._lights = lights
        self._alive = alive
        self._alive_at = 0.0
        self._waits_since = 0.0
        self._thinking = threading.Event()
        self._thinking.set()
        self._tone_sounds = False
        self._sounds = {name: at_volume(tone(name), volume) for name in TONES}
        self._over = threading.Event()
        self._events: queue.Queue[Callable[[], None]] = queue.Queue()
        self._on_air: str | None = None
        self._stop_talking = Interruption()
        self._microphone: Microphone | None = None
        self._look_again_at = 0.0
        self._last_block_at = 0.0
        self._zero_blocks = 0
        self._trouble = ""
        self._server_trouble = ""
        self._tones = ThreadPoolExecutor(1, "tones")
        self._reports = ThreadPoolExecutor(1, "reports")
        self._kept = Kept()
        mouth = Mouth(self._speak, self._report, self._show)
        self._answering = Answering(orchestrator, mouth, packed=packed)

    def press(self, key: str) -> None:
        """A key: "talk", "mute" or "quit". May be called from any thread."""
        if key == "quit":
            self._over.set()
        elif key == "mute":
            self._switch.set(not self._switch.is_muted())
        else:
            self._events.put(lambda: self._carry_out(self._conversation.talk_key()))

    def stop(self) -> None:
        """End `run` soon. May be called from any thread."""
        self._over.set()

    def run(self) -> None:
        """Listen until `stop`, or until the key for it is pressed."""
        threading.Thread(target=self._watch_server, name="server", daemon=True).start()
        try:
            while not self._over.is_set():
                self._step()
        finally:
            self._stop_talking.set()
            self._thinking.set()
            self._close_microphone()
            self._tones.shutdown(wait=False, cancel_futures=True)
            self._reports.shutdown(wait=False, cancel_futures=True)
            self._screen.end()

    def _step(self) -> None:
        while not self._events.empty():
            self._events.get()()
        self._obey_switch()
        self._show_state()
        self._pass_the_time()
        if self._conversation.muted:
            self._over.wait(0.1)
            return
        if self._microphone is None and not self._open_microphone():
            self._over.wait(0.1)
            return
        assert self._microphone is not None
        samples = self._microphone.read(READ_SECONDS)
        now = time.monotonic()
        if samples is None:
            if now - self._last_block_at > GONE_SECONDS:
                self._lose_microphone(MICROPHONE_GONE)
            return
        self._last_block_at = now
        self._notice_zeros(samples)
        self._carry_out(
            self._conversation.hear(samples, self._clock().time(), self._on_air, self._tone_sounds)
        )

    def _pass_the_time(self) -> None:
        """A soft sound while the owner waits for an answer, and a sign of life for whoever watches the program."""
        now = time.monotonic()
        if now - self._alive_at > ALIVE_EVERY_SECONDS:
            self._alive_at = now
            self._alive()
        if self._conversation.state != "answering" or self._on_air is not None:
            self._waits_since = now
            self._thinking.set()
        elif self._thinking.is_set() and now - self._waits_since > THINKING_FROM_SECONDS:
            self._thinking = threading.Event()
            threading.Thread(target=self._think, args=(self._thinking,), name="thinking", daemon=True).start()

    def _think(self, stop: threading.Event) -> None:
        """The soft sound, round and round, until something else is to be heard."""
        try:
            while self._audio.play(self._sounds["thinking"], stop):
                pass
        except AudioError as error:
            self._screen.line(str(error))

    # The microphone

    def _obey_switch(self) -> None:
        muted = self._switch.is_muted()
        if muted == self._conversation.muted:
            return
        self._conversation.set_muted(muted)
        if muted:
            self._close_microphone()
            self._kept.clear()
            self._trouble = ""
        self._tones.submit(self._play_tone, "muted" if muted else "unmuted")
        self._screen.line("The microphone is off." if muted else "The microphone is on again.")

    def _open_microphone(self) -> bool:
        now = time.monotonic()
        if now < self._look_again_at:
            return False
        try:
            self._microphone = self._audio.open_microphone()
        except AudioError as error:
            self._look_again_at = now + LOOK_AGAIN_SECONDS
            self._set_trouble(f"{error} I try again all the time.")
            return False
        self._last_block_at = now
        self._zero_blocks = 0
        self._conversation.interrupted_microphone()
        return True

    def _close_microphone(self) -> None:
        if self._microphone is not None:
            self._microphone.close()
            self._microphone = None

    def _lose_microphone(self, why: str) -> None:
        self._close_microphone()
        self._conversation.interrupted_microphone()
        self._set_trouble(why)

    def _notice_zeros(self, samples: bytes) -> None:
        """A system that does not allow the microphone gives zeros instead of an error."""
        if level(samples) > SILENCE_LEVEL:
            self._zero_blocks = 0
            self._set_trouble("")
            return
        self._zero_blocks += 1
        if self._zero_blocks * BLOCK_SECONDS > REOPEN_SECONDS:
            self._lose_microphone(NO_SOUND)
        elif self._zero_blocks * BLOCK_SECONDS > ZEROS_SECONDS:
            self._set_trouble(NO_SOUND)

    def _set_trouble(self, text: str) -> None:
        if text and text != self._trouble:
            self._screen.line(text)
        elif self._trouble and not text:
            self._screen.line("The microphone works.")
        self._trouble = text

    # What the conversation orders

    def _carry_out(self, orders: list[Order]) -> None:
        for order in orders:
            if isinstance(order, Tone):
                self._tones.submit(self._play_tone, order.name)
                if order.name == "listening":
                    threading.Thread(target=self._orchestrator.get_ready, daemon=True).start()
            elif isinstance(order, StopTalking):
                self._stop_talking.set()
            elif isinstance(order, Ask):
                self._begin(self._ask, Recording(order, secrets.token_hex(16), time.monotonic()))
            elif isinstance(order, TellNews):
                self._begin(self._tell_news)

    def _begin(self, work: Callable[..., None], *values: object) -> None:
        self._stop_talking.set()  # nothing old may go on speaking
        self._stop_talking = Interruption()
        threading.Thread(
            target=work, args=(*values, self._stop_talking), name=work.__name__, daemon=True
        ).start()

    def _ask(self, recording: Recording, stop: Interruption) -> None:
        try:
            outcome = self._answering.ask(recording, stop)
        except (OrchestratorError, AudioError) as error:
            keeps = isinstance(error, UnreachableError) and recording.ask.may_wait
            if keeps:
                self._events.put(lambda: self._keep(recording))
            self._screen.line(str(error))
            if isinstance(error, OrchestratorError):
                self._server_trouble = str(error)
                self._say_recorded("later" if keeps else recorded(error), stop)
            self._later(stop, self._conversation.failed)
        except Exception as error:  # noqa: BLE001  a mistake in here must not leave the room deaf for ever
            self._screen.line(f"Unexpected mistake in the program: {error!r}")
            self._later(stop, self._conversation.failed)
        else:
            self._later(stop, lambda: self._carry_out(self._conversation.answered(outcome)))

    def _keep(self, recording: Recording) -> None:
        if not self._conversation.muted:  # muting throws away what was not sent yet
            self._kept.put_back(recording)

    def _send_kept(self) -> None:
        """The server is there: send the oldest recording that waits, if the room is free."""
        if not self._kept or not self._conversation.sends_kept():
            return
        recording = self._kept.take(time.monotonic())
        if recording is None:
            self._conversation.failed()
            return
        self._screen.line("The server is there again. I send what you said before.")
        self._begin(self._ask, recording)

    def _tell_news(self, stop: Interruption) -> None:
        """Speak everything that is still open: first what waits for an answer of the owner, then the oldest. What is
        not spoken now stays open."""
        try:
            waiting = sorted(
                self._orchestrator.news(0, 0), key=lambda news: (not news.turn.confirm_text, news.n)
            )
            for number, news in enumerate(waiting):
                if stop.is_set() or self._conversation.muted or not self._orchestrator.claim(news.n):
                    continue
                if number == 0:
                    self._play_tone("news")
                self._answering.tell(news, stop)
        except (OrchestratorError, AudioError) as error:
            self._screen.line(str(error))
        except Exception as error:  # noqa: BLE001  as above
            self._screen.line(f"Unexpected mistake in the program: {error!r}")
        self._later(stop, self._conversation.news_told)

    def _later(self, stop: threading.Event, what: Callable[[], object]) -> None:
        """Do something in the thread that decides, unless the work was interrupted in the meantime."""

        def unless_interrupted() -> None:
            if not stop.is_set():
                what()

        self._events.put(unless_interrupted)

    # The loudspeaker and the screen

    def _speak(self, sound: Sound, text: str, stop: threading.Event) -> bool:
        self._on_air = text
        self._thinking.set()
        try:
            return self._audio.play(at_volume(sound, self._volume), stop)
        finally:
            self._on_air = None

    def _play_tone(self, name: str) -> None:
        self._thinking.set()
        self._tone_sounds = True
        try:
            self._audio.play(self._sounds[name], threading.Event())
        except AudioError as error:
            self._screen.line(str(error))
        finally:
            self._tone_sounds = False

    def _say_recorded(self, name: str, stop: threading.Event) -> None:
        if stop.is_set():
            return
        self._play_tone("trouble")
        try:
            self._speak(recording(name), "", stop)
        except AudioError as problem:
            self._screen.line(str(problem))

    def _report(self, call: Callable[[], None]) -> None:
        """Send a small message in the background. It does the same when it arrives twice, so it may be repeated."""

        def insist() -> None:
            for seconds in (0.0, *REPORT_AGAIN_SECONDS):
                if self._over.wait(seconds):
                    return
                try:
                    call()
                except (UnreachableError, UnsureError):
                    continue
                except OrchestratorError as error:
                    self._screen.line(str(error))
                return

        if not self._over.is_set():
            self._reports.submit(insist)

    def _show(self, who: str, text: str) -> None:
        names = {"you": "You:   ", "answer": "Voice: ", "note": "       "}
        self._screen.words(f"{names[who]}{text}")

    def _show_state(self) -> None:
        look = self._look()
        news = "News waits. " if self._conversation.news_waiting else ""
        kept = f"{len(self._kept)} waiting to be sent. " if self._kept else ""
        trouble = (
            "I hear nothing. See above." if self._trouble else f"{kept}{self._server_trouble} I keep trying."
        )
        idle = f'{news}Waiting for "Hey Jarvis". Nothing is sent. Space: talk, m: mute, q: quit'
        lines = {
            "muted": ("MUTED: the microphone is off. Press m to switch it on.", RED),
            "error": (trouble, RED),
            "trouble": (trouble, RED),
            "listening": ("LISTENING. Space: that was all, m: mute", GREEN),
            "speaking": ("Speaking. Space: interrupt, m: mute", YELLOW),
            "thinking": ("Thinking. m: mute", YELLOW),
        }
        self._screen.state(*lines.get(look, (idle, GREY)))
        at_rest = look in ("trouble", "news")
        self._lights("off" if at_rest and self._conversation.is_night(self._clock().time()) else look)

    def _look(self) -> str:
        """One word for how the room stands. The first that is true counts."""
        state = self._conversation.state
        if self._conversation.muted or self._trouble:
            return "muted" if self._conversation.muted else "error"
        if state == "listening":
            return "listening"
        if self._on_air is not None:
            return "speaking"
        if state in ("answering", "news"):
            return "thinking"
        waiting = "news" if self._conversation.news_waiting else "off"
        return "trouble" if self._server_trouble else waiting

    # The server

    def _watch_server(self) -> None:
        """Know whether the server can be reached, and whether there is news. When to speak is decided elsewhere."""
        last, whole_at = 0, 0.0
        while not self._over.is_set():
            asked_at = time.monotonic()
            try:
                if self._server_trouble or whole_at == 0.0:
                    self._orchestrator.is_well()
                    whole_at = asked_at
                    self._server_trouble = ""
                self._events.put(self._send_kept)
                wait_seconds = 0 if self._kept else NEWS_WAIT_SECONDS
                found = self._orchestrator.news(last, wait_seconds) if self._wants_news else []
            except OrchestratorError as error:
                self._server_trouble = str(error)
                self._over.wait(SERVER_AGAIN_SECONDS)
                last = 0
                continue
            if found:
                last = found[-1].n
                self._events.put(self._note_news)
            elif asked_at - whole_at > NEWS_AGAIN_SECONDS:
                last, whole_at = 0, 0.0
            self._over.wait(max(0.0, 1.0 - (time.monotonic() - asked_at)))

    def _note_news(self) -> None:
        self._conversation.news_waiting = True
