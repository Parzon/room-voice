"""The first ten minutes with a new microphone board: one test after the other, each with what its result means.

`room-voice try` runs it; docs/first-ten-minutes.md is the page that goes with it.
"""

import threading
from collections.abc import Callable
from dataclasses import dataclass

from room_voice.audio import Audio, AudioError
from room_voice.board import Board, BoardError
from room_voice.conversation import Ears
from room_voice.sound import BLOCK_SECONDS, SILENCE_LEVEL, Sound, level
from room_voice.troubles import recording
from room_voice.utterance import SPEECH_FROM

LOOKS = {
    "listening": "steady blue-green: it listens",
    "thinking": "purple that breathes: it thinks",
    "speaking": "steady green: it speaks",
    "muted": "faint red all around: the microphone is off",
    "error": "orange that breathes: it hears nothing",
    "news": "one faint white light: a result waits to be read out",
    "trouble": "one faint orange light: the server cannot be reached",
}
QUIET_SECONDS, SPEAK_SECONDS, WAKE_SECONDS = 3.0, 5.0, 60.0
BUTTON_SECONDS = 20.0
CALLS = 10
LEARNING_SECONDS = 4.0
"""The echo canceller needs a moment to learn how the loudspeaker sounds in the room."""
GOOD_DISTANCE = 15.0
"""Speech should be that much louder than the quiet room (dB)."""
ECHO_GONE, ECHO_FAINT = 6.0, 15.0
"""How much louder than the quiet room the microphone may be while the loudspeaker speaks (dB)."""


@dataclass(frozen=True)
class Heard:
    """What the microphone gave: how loud its loud moments were, how often it was speech, how often the wake word."""

    loudness: float
    speech_share: float
    calls: int


class Trial:
    """The tests. `open_audio(channel)` gives the sound card heard on one channel; `say` prints a line; `ready(text)`
    prints it and waits for the Enter key; `pause` sleeps."""

    def __init__(
        self,
        open_audio: Callable[[int], Audio],
        ears: Ears,
        board: Board | None,
        say: Callable[[str], None],
        ready: Callable[[str], None],
        pause: Callable[[float], None],
    ) -> None:
        self._open_audio = open_audio
        self._ears = ears
        self._board = board
        self._say = say
        self._ready = ready
        self._pause = pause

    def run(self) -> None:
        """Everything, in the order in which one thing needs the other. A test that fails does not stop the rest."""
        steps = (
            ("1. The board", self.board),
            ("2. The lights", self.lights),
            ("3. The mute button", self.button),
            ("4. The loudspeaker", self.loudspeaker),
            ("5. The two channels of the microphone", self.channels),
            ("6. The echo", self.echo),
            ("7. The wake word", self.wake_word),
        )
        for title, step in steps:
            self._say(f"\n{title}")
            try:
                step()
            except (AudioError, BoardError) as error:
                self._say(f"   NOT GOOD: {error}")

    def board(self) -> None:
        """Is it there, and is its firmware new enough?"""
        if self._board is None:
            self._say(
                "   There is no reSpeaker XVF3800. Is the cable in the USB-C socket beside the headphone socket?"
            )
            return
        version = self._board.version()
        new_enough = tuple(map(int, version.split("."))) >= (2, 0, 7)
        self._say(
            f"   Firmware {version}: {'good' if new_enough else 'too old for the lights, see the page'}"
        )

    def lights(self) -> None:
        """Does the ring show what it is told?"""
        if self._board is None:
            return
        for look, meaning in LOOKS.items():
            self._board.show(look)
            self._ready(f"   Now it should be {meaning}. Enter for the next one")
        self._board.show("off")
        self._say("   Now it should be dark: it waits for its name.")

    def button(self) -> None:
        """Does the program notice the button?"""
        if self._board is None:
            return
        for wanted, words in ((True, "Press the mute button"), (False, "Press it again")):
            self._say(f"   {words}.")
            for _ in range(int(BUTTON_SECONDS / 0.2)):
                if self._board.is_muted() is wanted:
                    self._say("   Noticed.")
                    break
                self._pause(0.2)
            else:
                self._say("   NOT GOOD: nothing noticed. Mute then only works with `room-voice mute`.")
                return

    def loudspeaker(self) -> None:
        """Can it be heard?"""
        self._open_audio(1).play(recording("check"), threading.Event())
        self._say(
            "   You should have heard a sentence. If not: is the loudspeaker at the board, not at the Pi?"
        )

    def channels(self) -> None:
        """Which channel hears speech best above the quiet room?"""
        self._ready("   Sit where you usually sit. Enter, then be quiet for a moment")
        quiet = [self._listen(self._open_audio(channel), QUIET_SECONDS).loudness for channel in (1, 2)]
        gains = []
        for channel in (1, 2):
            self._ready(f"   Channel {channel}: Enter, then talk for five seconds in your usual voice")
            gain = self._listen(self._open_audio(channel), SPEAK_SECONDS).loudness - quiet[channel - 1]
            gains.append(gain)
            self._say(f"   Speech is {gain:.0f} dB above the quiet room ({quiet[channel - 1]:.0f} dB).")
        better = 2 if gains[1] > gains[0] + 3 else 1
        good = max(gains) >= GOOD_DISTANCE
        self._say(
            f"   {'Good' if good else 'NOT GOOD: too faint'}. In the settings: microphone_channel = {better}"
        )

    def echo(self) -> None:
        """Does the board remove its own voice?"""
        self._ready("   Enter, then be quiet while it talks for about fifteen seconds")
        for channel in (1, 2):
            audio = self._open_audio(channel)
            quiet = self._listen(audio, QUIET_SECONDS)
            while_it_speaks = self._listen_while_speaking(audio)
            rest = while_it_speaks.loudness - quiet.loudness
            self._say(f"   Channel {channel}: {rest:.0f} dB of its own voice are left, " + _echo_words(rest))
        if self._board is not None and not self._board.has_learned_echo():
            self._say("   The board says that it has not learned the echo. Is the loudspeaker at the board?")

    def wake_word(self) -> None:
        """How often is it heard?"""
        self._ready(f'   Enter, then say "Hey Jarvis" {CALLS} times, with a breath between, within a minute')
        calls = self._listen(self._open_audio(1), WAKE_SECONDS, CALLS).calls
        verdict = "good" if calls >= CALLS - 1 else "lower wake_threshold to 0.3 and try again"
        self._say(f"   Heard {calls} of {CALLS}: {verdict}. Now the same from the far end of the room.")

    def _listen(self, audio: Audio, seconds: float, enough_calls: int = 0) -> Heard:
        microphone = audio.open_microphone()
        self._ears.forget()
        levels, speech, calls = [], 0, 0
        try:
            for _ in range(int(seconds / BLOCK_SECONDS)):
                samples = microphone.read(1.0)
                if samples is None:
                    continue
                levels.append(level(samples))
                speech += self._ears.speech(samples) >= SPEECH_FROM
                if self._ears.wakes(samples):
                    calls += 1
                    self._ears.forget()
                    self._say(f"   {calls}")
                    if calls == enough_calls:
                        break
        finally:
            microphone.close()
        levels.sort()
        loud = levels[len(levels) * 9 // 10] if levels else SILENCE_LEVEL
        return Heard(loud, speech / max(1, len(levels)), calls)

    def _listen_while_speaking(self, audio: Audio) -> Heard:
        sentence = recording("later")
        rounds = 1 + int((LEARNING_SECONDS + SPEAK_SECONDS) / sentence.seconds)
        long_talk = Sound(sentence.rate, sentence.samples * rounds)
        stop = threading.Event()
        voice = threading.Thread(target=audio.play, args=(long_talk, stop), daemon=True)
        voice.start()
        self._pause(LEARNING_SECONDS)
        try:
            return self._listen(audio, SPEAK_SECONDS)
        finally:
            stop.set()
            voice.join(5)


def _echo_words(rest: float) -> str:
    if rest <= ECHO_GONE:
        return "gone. interrupt_by_voice = true is worth a try."
    if rest <= ECHO_FAINT:
        return "faint. Try AUDIO_MGR_SYS_DELAY (see the page) before interrupt_by_voice."
    return "not removed. Leave interrupt_by_voice = false."
