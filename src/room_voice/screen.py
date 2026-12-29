"""What the owner sees and presses: one line that always says whether the room listens, and three keys."""

import os
import select
import shutil
import sys
import termios
import threading
import tty
from collections.abc import Callable
from types import TracebackType
from typing import IO, Any

GREEN, YELLOW, RED, GREY, PLAIN = "\033[30;42m", "\033[30;43m", "\033[97;41m", "\033[2m", "\033[0m"
CLEAR_LINE = "\r\033[2K"
KEYS = {" ": "talk", "\n": "talk", "\r": "talk", "m": "mute", "M": "mute", "q": "quit", "Q": "quit"}


class Screen:
    """Lines that stay, and below them the state, which changes in place. Without a terminal, one line per change.

    What was said is only shown in a terminal, or with `shows_words`: a service must not write it into its log.
    """

    def __init__(self, out: IO[str], shows_words: bool = False) -> None:
        self._out = out
        self._lively = out.isatty()
        self._shows_words = shows_words or self._lively
        self._state = ""
        self._lock = threading.Lock()

    def state(self, text: str, colour: str = PLAIN) -> None:
        """Show the state."""
        room = shutil.get_terminal_size().columns - 3  # a line that wraps cannot be replaced
        shown = f"{colour} {text[:room]} {PLAIN}" if self._lively else f"[{text}]"
        with self._lock:
            if shown == self._state:
                return
            self._state = shown
            self._write(CLEAR_LINE + shown if self._lively else shown + "\n")

    def line(self, text: str) -> None:
        """Add a line that stays. Control characters from outside are not printed."""
        clean = "".join(letter if letter.isprintable() else " " for letter in text)
        with self._lock:
            self._write(f"{CLEAR_LINE}{clean}\n{self._state}" if self._lively else f"{clean}\n")

    def words(self, text: str) -> None:
        """Add a line with something that was said in the room."""
        if self._shows_words:
            self.line(text)

    def end(self) -> None:
        """Leave the terminal in order."""
        if self._lively:
            self._write(CLEAR_LINE)

    def _write(self, text: str) -> None:
        self._out.write(text)
        self._out.flush()


class Keys:
    """Calls `pressed` with "talk", "mute" or "quit", from a thread of its own. Does nothing without a terminal."""

    def __init__(self, pressed: Callable[[str], None]) -> None:
        self._pressed = pressed
        self._over = threading.Event()
        self._before: Any = None

    def __enter__(self) -> "Keys":
        if sys.stdin.isatty():
            self._before = termios.tcgetattr(sys.stdin)
            tty.setcbreak(sys.stdin)
            self._thread = threading.Thread(target=self._read, name="keys", daemon=True)
            self._thread.start()
        return self

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        self._over.set()
        if self._before is not None:
            self._thread.join(1)
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, self._before)

    def _read(self) -> None:
        while not self._over.is_set():
            if select.select([sys.stdin], [], [], 0.2)[0]:
                keys = os.read(sys.stdin.fileno(), 64)
                if not keys:
                    return
                for key in keys.decode("ascii", "ignore"):
                    if key in KEYS:
                        self._pressed(KEYS[key])
