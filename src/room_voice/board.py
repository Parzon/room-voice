"""The microphone board reSpeaker XVF3800: its ring of lights and its mute button.

The commands are those of the maker's host_control/README.md and python_control/xvf_host.py (firmware 2.1.1), sent as USB
control requests. Linux lets a program do that through a file, so no USB library is needed. Nothing is saved in the
board: after a power cut it is as it came, and the program sets it again.
"""

import ctypes
import fcntl
import os
import struct
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

VENDOR, PRODUCT = "2886", "001a"
DEVICES = Path("/sys/bus/usb/devices")
OUT, IN = 0x40, 0xC0
"""Requests to and from the device that only its maker defines."""
READ_BIT = 0x80
DONE, NOT_YET = 0, 64
MOST_TRIES = 50
TIMEOUT_MILLISECONDS = 500
MUTE_PIN = 30

VERSION = (48, 0)
PINS_READ, PIN_WRITE = (20, 0), (20, 1)
EFFECT, BRIGHTNESS, SPEED, COLOUR, RING = (20, 12), (20, 13), (20, 15), (20, 16), (20, 19)
ECHO_LEARNED = (33, 3)

DARK, BREATHE, ONE_COLOUR, EACH_LIGHT = 0, 1, 3, 5
LIGHTS = 12
CYAN, MAGENTA, GREEN = 0x00A0A0, 0xA000A0, 0x00A000
"""The colours of the app: cyan listens, magenta thinks, green speaks."""

type Transfer = Callable[[int, int, int, bytes | int], bytes]
"""One control request: kind, value, index, and what is sent or how many bytes are wanted. Gives the bytes read."""


class BoardError(Exception):
    """The board does not answer, or not as expected."""


class Lights(Protocol):
    """What the watch needs of a board."""

    def show(self, look: str) -> None:
        """Set the ring of lights."""

    def is_muted(self) -> bool:
        """Whether the microphones are cut off."""

    def mute(self, muted: bool) -> None:
        """Cut them off, or not."""


class Board:
    """The board behind a way to send control requests."""

    def __init__(self, transfer: Transfer, pause: Callable[[float], None] = time.sleep) -> None:
        self._transfer = transfer
        self._pause = pause

    def version(self) -> str:
        """The firmware, as "2.1.1"."""
        return ".".join(map(str, self._read(VERSION, 3)))

    def show(self, look: str) -> None:
        """Set the ring: "off", "listening", "thinking", "speaking", "muted", "error", "news" or "trouble".

        The last two are one faint light, for things that can wait. Unknown looks are an error.
        """
        if look == "off":
            self._write(EFFECT, bytes([DARK]))
        elif look == "thinking":
            self._breathe(MAGENTA)
        elif look == "error":
            self._breathe(0xC03000)
        elif look in ("news", "trouble"):
            only_one = [0x101010 if look == "news" else 0x180800] + [0] * (LIGHTS - 1)
            self._write(RING, struct.pack(f"<{LIGHTS}I", *only_one))
            self._write(EFFECT, bytes([EACH_LIGHT]))
        else:
            colour = {"listening": CYAN, "speaking": GREEN, "muted": 0x180000}[look]
            self._write(COLOUR, struct.pack("<I", colour))
            self._write(EFFECT, bytes([ONE_COLOUR]))

    def is_muted(self) -> bool:
        """Whether the microphones are cut off: by the button, or by `mute`."""
        return self._read(PINS_READ, 5)[1] == 1

    def mute(self, muted: bool) -> None:
        """Do what the button does. The red light beside it goes with it."""
        self._write(PIN_WRITE, bytes([MUTE_PIN, muted]))

    def has_learned_echo(self) -> bool:
        """Whether the echo canceller has found out how the loudspeaker sounds in this room."""
        return struct.unpack("<i", self._read(ECHO_LEARNED, 4))[0] == 1

    def _breathe(self, colour: int) -> None:
        self._write(COLOUR, struct.pack("<I", colour))
        self._write(BRIGHTNESS, bytes([255]))
        self._write(SPEED, bytes([1]))
        self._write(EFFECT, bytes([BREATHE]))

    def _write(self, command: tuple[int, int], data: bytes) -> None:
        group, number = command
        self._transfer(OUT, number, group, data)

    def _read(self, command: tuple[int, int], length: int) -> bytes:
        group, number = command
        for _ in range(MOST_TRIES):
            answer = self._transfer(IN, READ_BIT | number, group, length + 1)
            if len(answer) == length + 1 and answer[0] == DONE:
                return answer[1:]
            if not answer or answer[0] != NOT_YET:
                raise BoardError(f"the board refused command {command}")
            self._pause(0.01)
        raise BoardError(f"the board does not finish command {command}")


class _ControlRequest(ctypes.Structure):
    """struct usbdevfs_ctrltransfer of the Linux kernel."""

    _fields_ = (
        ("kind", ctypes.c_uint8),
        ("request", ctypes.c_uint8),
        ("value", ctypes.c_uint16),
        ("index", ctypes.c_uint16),
        ("length", ctypes.c_uint16),
        ("timeout", ctypes.c_uint32),
        ("data", ctypes.c_void_p),
    )


CONTROL = 3 << 30 | ctypes.sizeof(_ControlRequest) << 16 | ord("U") << 8
"""USBDEVFS_CONTROL: read and write, the size of the structure, group "U", number 0."""


class UsbFile:
    """Control requests to one USB device through its file below /dev/bus/usb."""

    def __init__(self, path: Path) -> None:
        self._file = os.open(path, os.O_RDWR | os.O_CLOEXEC)

    def __call__(self, kind: int, value: int, index: int, data: bytes | int) -> bytes:
        """Send one request. Raises BoardError when the device is gone or does not answer."""
        length = data if isinstance(data, int) else len(data)
        room = ctypes.create_string_buffer(b"" if isinstance(data, int) else data, max(length, 1))
        request = _ControlRequest(
            kind, 0, value, index, length, TIMEOUT_MILLISECONDS, ctypes.cast(room, ctypes.c_void_p)
        )
        try:
            count = fcntl.ioctl(self._file, CONTROL, request)
        except OSError as error:
            raise BoardError(f"the board does not answer: {error.strerror}") from error
        return room.raw[:count] if kind & READ_BIT else b""

    def close(self) -> None:
        """Give the device back."""
        os.close(self._file)


def usb_path(devices: Path = DEVICES) -> Path | None:
    """The file of the board, None when it is not plugged in."""
    for folder in devices.glob("*"):
        try:
            if [(folder / name).read_text().strip() for name in ("idVendor", "idProduct")] != [
                VENDOR,
                PRODUCT,
            ]:
                continue
            bus, number = (int((folder / name).read_text()) for name in ("busnum", "devnum"))
        except (OSError, ValueError):
            continue  # not a device but one of its parts, or just unplugged
        return Path(f"/dev/bus/usb/{bus:03}/{number:03}")
    return None


def find_board() -> Board | None:
    """The board, if one is plugged in. Raises BoardError when it is there but may not be used."""
    path = usb_path()
    if path is None:
        return None
    try:
        return Board(UsbFile(path))
    except PermissionError as error:
        raise BoardError("The lights of the board may not be used: run pi/install.sh again.") from error
    except OSError as error:
        raise BoardError(f"The board cannot be opened: {error.strerror}") from error
