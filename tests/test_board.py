"""The lights and the mute button, against a stand-in that answers as the maker's documents say."""

import ctypes
import struct

import pytest

from room_voice.board import (
    CONTROL,
    CYAN,
    GREEN,
    IN,
    LIGHTS,
    OUT,
    Board,
    BoardError,
    UsbFile,
    _ControlRequest,
    usb_path,
)
from room_voice.switch import MuteSwitch
from room_voice.watch import BoardWatch


class StandIn:
    """Knows the commands of host_control/README.md. It is slow, as the real one may be: "not yet" at first."""

    def __init__(self) -> None:
        self.values = {(48, 0): bytes([2, 1, 1]), (33, 3): struct.pack("<i", 1)}
        self.pins = {11: 0, 30: 0, 31: 0, 33: 1, 39: 0}
        self.not_yet = 1
        self.is_gone = False
        self.writes = 0

    def __call__(self, kind, value, index, data):
        if self.is_gone:
            raise BoardError("the board does not answer: No such device")
        if kind == OUT:
            self.writes += 1
            if (index, value) == (20, 1):
                self.pins[data[0]] = data[1]
            else:
                self.values[index, value] = data
            return b""
        assert kind == IN
        assert value & 0x80
        if self.not_yet:
            self.not_yet -= 1
            return bytes([64]) + bytes(data - 1)
        answer = (
            bytes(self.pins.values()) if (index, value) == (20, 0x80) else self.values[index, value & 0x7F]
        )
        assert data == len(answer) + 1
        return b"\0" + answer

    @property
    def effect(self):
        return self.values[20, 12][0]

    @property
    def colour(self):
        return struct.unpack("<I", self.values[20, 16])[0]


def board(stand_in):
    return Board(stand_in, pause=lambda _: None)


def test_version_after_a_not_yet():
    assert board(StandIn()).version() == "2.1.1"


def test_each_look():
    stand_in = StandIn()
    lights = board(stand_in)
    seen = set()
    for look in ("off", "listening", "thinking", "speaking", "muted", "error", "news", "trouble"):
        lights.show(look)
        ring = stand_in.values.get((20, 19), b"") if stand_in.effect == 5 else b""
        seen.add((stand_in.effect, 0 if look in ("off", "news", "trouble") else stand_in.colour, ring))
    assert len(seen) == 8
    lights.show("listening")
    assert (stand_in.effect, stand_in.colour) == (3, CYAN)
    lights.show("news")
    assert len(stand_in.values[20, 19]) == 4 * LIGHTS
    with pytest.raises(KeyError):
        lights.show("purple")


def test_mute_is_the_pin_of_the_mute_circuit():
    stand_in = StandIn()
    lights = board(stand_in)
    assert not lights.is_muted()
    lights.mute(True)
    assert stand_in.pins[30] == 1
    assert lights.is_muted()


def test_a_board_that_refuses_or_never_finishes():
    with pytest.raises(BoardError, match="refused"):
        Board(lambda *_: b"\3").version()
    with pytest.raises(BoardError, match="finish"):
        Board(lambda *_: bytes([64, 0, 0, 0]), pause=lambda _: None).version()


def test_the_request_has_the_form_that_linux_wants():
    assert ctypes.sizeof(_ControlRequest) == 24
    assert CONTROL == 0xC0185500


def test_a_file_that_is_no_usb_device_is_an_error_in_words(tmp_path):
    (tmp_path / "file").touch()
    device = UsbFile(tmp_path / "file")
    with pytest.raises(BoardError, match="does not answer"):
        device(IN, 0x80, 48, 4)
    device.close()


def test_the_board_is_found_among_other_devices(tmp_path):
    for name, vendor, product in (("usb1", "1d6b", "0002"), ("1-1", "2886", "001a"), ("1-2", "2886", "0018")):
        (tmp_path / name).mkdir()
        for file, text in (("idVendor", vendor), ("idProduct", product), ("busnum", "1"), ("devnum", "7")):
            (tmp_path / name / file).write_text(text + "\n")
    (tmp_path / "1-1:1.0").mkdir()
    assert str(usb_path(tmp_path)) == "/dev/bus/usb/001/007"
    assert usb_path(tmp_path / "1-1") is None


class Watched:
    """A watch whose time moves only by hand."""

    def __init__(self, folder):
        self.stand_in = StandIn()
        self.stand_in.not_yet = 0
        self.is_there = True
        self.now = 100.0
        self.complaints = []
        self.switch = MuteSwitch(folder)
        find = lambda: board(self.stand_in) if self.is_there else None  # noqa: E731
        self.watch = BoardWatch(find, self.switch, self.complaints.append, lambda: self.now)


def test_the_lights_follow_and_are_not_set_again_and_again(tmp_path):
    house = Watched(tmp_path)
    house.watch.look = "speaking"
    house.watch.step()
    assert house.stand_in.colour == GREEN
    writes = house.stand_in.writes
    for _ in range(5):
        house.watch.step()
    assert house.stand_in.writes == writes


def test_the_button_mutes_the_program_and_the_program_mutes_the_board(tmp_path):
    house = Watched(tmp_path)
    house.watch.step()
    for pressed in (1, 0, 1):
        house.stand_in.pins[30] = pressed
        house.watch.step()
        assert house.switch.is_muted() is bool(pressed)
    house.switch.set(False)
    house.watch.step()
    assert house.stand_in.pins[30] == 0
    assert not house.switch.is_muted()
    house.switch.set(True)
    house.watch.step()
    assert house.stand_in.pins[30] == 1


def test_after_a_power_cut_it_is_muted_as_before(tmp_path):
    MuteSwitch(tmp_path).set(True)
    house = Watched(tmp_path)
    house.watch.step()
    house.watch.step()
    assert house.stand_in.pins[30] == 1
    assert house.switch.is_muted()


def test_a_board_that_was_muted_first_mutes_the_program(tmp_path):
    house = Watched(tmp_path)
    house.stand_in.pins[30] = 1
    house.watch.step()
    assert house.switch.is_muted()


def test_a_board_that_goes_and_comes_back_gets_its_lights_again(tmp_path):
    house = Watched(tmp_path)
    house.watch.look = "listening"
    house.watch.step()
    house.stand_in.is_gone = True
    for _ in range(3):
        house.watch.step()
        house.now += 10
    assert len(house.complaints) == 1
    house.stand_in.is_gone = False
    house.stand_in.values[20, 12] = bytes([4])  # as it comes out of the box: showing directions
    house.now += 10
    house.watch.step()
    assert house.stand_in.effect == 3


def test_without_a_board_nothing_happens(tmp_path):
    house = Watched(tmp_path)
    house.is_there = False
    for _ in range(3):
        house.watch.step()
        house.now += 10
    assert house.complaints == []
