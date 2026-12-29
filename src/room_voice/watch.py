"""Keep the board and the program of one mind: the lights show the state, and the mute button mutes the program."""

import threading
import time
from collections.abc import Callable

from room_voice.board import BoardError, Lights
from room_voice.switch import MuteSwitch

EVERY_SECONDS = 0.15
"""Often enough that the light seems to come with the tone."""
LOOK_AGAIN_SECONDS = 5.0


class BoardWatch:
    """Follows the state of the room in a thread of its own, because the board may take its time.

    find()         gives the board, None when there is none; may raise BoardError
    complain(text) gets one line when something is wrong, not every time
    """

    def __init__(
        self,
        find: Callable[[], Lights | None],
        switch: MuteSwitch,
        complain: Callable[[str], None],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.look = "off"
        """What the lights should show. The room sets it."""
        self._find = find
        self._switch = switch
        self._complain = complain
        self._clock = clock
        self._board: Lights | None = None
        self._shown = ""
        self._was_muted = False
        self._look_again_at = 0.0
        self._said = ""
        self._over = threading.Event()

    def start(self) -> None:
        """Begin to follow."""
        threading.Thread(target=self._follow, name="board", daemon=True).start()

    def stop(self) -> None:
        """Switch the lights off and end."""
        self._over.set()
        try:
            if self._board is not None:
                self._board.show("off")
        except BoardError as error:
            self._complain(str(error))

    def step(self) -> None:
        """Bring board, lights and switch into line once."""
        try:
            if self._board is None and not self._connect():
                return
            assert self._board is not None
            muted = self._board.is_muted()
            if muted != self._was_muted:  # somebody pressed the button
                self._switch.set(muted)
            elif self._switch.is_muted() != muted:
                self._board.mute(not muted)
                muted = not muted
            self._was_muted = muted
            if self.look != self._shown:
                look = self.look
                self._board.show(look)
                self._shown = look
            self._said = ""
        except BoardError as error:
            self._board = None
            self._look_again_at = self._clock() + LOOK_AGAIN_SECONDS
            if str(error) != self._said:
                self._said = str(error)
                self._complain(self._said)

    def _connect(self) -> bool:
        if self._clock() < self._look_again_at:
            return False
        self._look_again_at = self._clock() + LOOK_AGAIN_SECONDS
        self._board = self._find()
        if self._board is None:
            return False
        self._shown = ""
        self._was_muted = self._board.is_muted()
        if self._was_muted:  # muted before the program came: that counts
            self._switch.set(True)
        return True

    def _follow(self) -> None:
        while not self._over.wait(EVERY_SECONDS):
            self.step()
