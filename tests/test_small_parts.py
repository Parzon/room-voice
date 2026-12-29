"""Settings, sound, quiet hours, the switch, the model file, the login item, the agent."""

import hashlib
import io
import json
import os
import plistlib
import socket
import subprocess
import sys
import termios
import threading
import time as clock
from datetime import time
from pathlib import Path

import pytest
from pretend import Pretend
from stage import wait_for

import room_voice
from room_voice import login, models
from room_voice.__main__ import main
from room_voice.agent import NOT_HERE, serve
from room_voice.orchestrator import Orchestrator
from room_voice.quiet import QuietHours
from room_voice.screen import Keys, Screen
from room_voice.service import tell_systemd
from room_voice.settings import Settings, SettingsError, read_settings
from room_voice.sound import RATE, Sound, SoundError, at_volume, from_wav, level, to_wav, tones
from room_voice.switch import MuteSwitch, only_one
from room_voice.troubles import SENTENCES, recording
from room_voice.upkeep import check, remove, service_file, write_address
from room_voice.wavroom import WavRoom


def test_settings_have_defaults_and_can_be_changed():
    assert read_settings("") == Settings()
    changed = read_settings('quiet_from = "23:30"\nnews = false\nvolume = 1\ndevice = "study"')
    assert (changed.quiet_from, changed.news, changed.volume, changed.device) == (
        time(23, 30),
        False,
        1.0,
        "study",
    )


@pytest.mark.parametrize(
    ("content", "word"),
    [
        ("silence_seconds = 0", "silence_seconds"),
        ("silence_seconds = true", "silence_seconds"),
        ('news = "no"', "news"),
        ('quiet_from = "25:00"', "quiet_from"),
        ("quiet_to = 8", "quiet_to"),
        ('orchestrator = "http://example.com"', "unprotected"),
        ('device = "my room"', "device"),
        ("most_follow_ups = 2.5", "most_follow_ups"),
        ("wakeword = 1", "wakeword"),
        ("news = ", "TOML"),
    ],
)
def test_a_mistake_in_the_settings_is_named(content, word):
    with pytest.raises(SettingsError, match=word):
        read_settings(content)


@pytest.mark.parametrize(
    ("start", "end", "now", "quiet"),
    [
        (22, 8, 23, True), (22, 8, 0, True), (22, 8, 8, False), (22, 8, 21, False), (22, 8, 22, True),
        (13, 15, 14, True), (13, 15, 15, False), (9, 9, 9, False),
    ],
)  # fmt: skip
def test_quiet_hours(start, end, now, quiet):
    assert QuietHours(time(start), time(end)).include(time(now)) is quiet


def test_wav_there_and_back():
    sound = tones([(440, 0.1)])
    assert from_wav(to_wav(sound)) == sound
    assert sound.seconds == pytest.approx(0.1)


@pytest.mark.parametrize("data", [b"", b"RIFF", b"<html></html>", to_wav(tones([(440, 0.1)]))[:20]])
def test_what_is_no_wav_file_is_refused(data):
    with pytest.raises(SoundError):
        from_wav(data)


def test_levels():
    assert level(bytes(100)) == level(b"") == -96.0
    assert level(b"\xff\x7f" * 100) == pytest.approx(0, abs=0.01)
    half = at_volume(Sound(RATE, b"\xff\x7f" * 100), 0.5)
    assert level(half.samples) == pytest.approx(-6, abs=0.1)


def test_the_switch_stays_as_it_is(tmp_path):
    folder = tmp_path / "state"
    assert not MuteSwitch(folder).is_muted()
    for _ in range(2):
        MuteSwitch(folder).set(True)
        assert MuteSwitch(folder).is_muted()
    for _ in range(2):
        MuteSwitch(folder).set(False)
        assert not MuteSwitch(folder).is_muted()


def test_only_one_program_at_a_time_and_a_killed_one_does_not_block(tmp_path):
    code = f"import pathlib,time;from room_voice.switch import only_one;x=only_one(pathlib.Path({str(tmp_path)!r}));print('locked',flush=True);time.sleep(60)"
    with subprocess.Popen(
        [sys.executable, "-c", code],
        stdout=subprocess.PIPE,
        text=True,
        env={"PYTHONPATH": ":".join(sys.path)},
    ) as other:
        assert other.stdout.readline() == "locked\n"
        assert only_one(tmp_path) is None
        other.kill()
        other.wait()
    lock = only_one(tmp_path)
    assert lock is not None
    lock.close()


def test_the_recorded_sentences_are_there():
    for name in SENTENCES:
        assert 1 < recording(name).seconds < 6


def test_fetching_the_model(tmp_path, monkeypatch):
    data = b"a model"
    monkeypatch.setattr(models, "SHA256", hashlib.sha256(data).hexdigest())
    file = tmp_path / "models" / "wake.onnx"
    with pytest.raises(models.ModelError, match="fetch"):
        models.require(file)
    assert models.fetch(file, lambda _: io.BytesIO(data)) is True
    assert models.fetch(file, lambda _: pytest.fail("fetched twice")) is False
    file.write_bytes(b"a mod")  # cut off by a power failure
    assert models.fetch(file, lambda _: io.BytesIO(data)) is True
    assert models.require(file).read_bytes() == data


def test_a_wrong_download_changes_nothing(tmp_path):
    file = tmp_path / "wake.onnx"
    with pytest.raises(models.ModelError, match="not the expected"):
        models.fetch(file, lambda _: io.BytesIO(b"something else"))
    assert list(tmp_path.iterdir()) == []


def test_login_item_on_twice_and_off_twice(tmp_path):
    calls = []

    def run(command):
        calls.append(command[1])
        return 0

    for _ in range(2):
        assert login.switch_on(tmp_path, "/Users/me/.local/bin/room voice", 501, run)
    agent, script = login.places(tmp_path)
    content = plistlib.loads(agent.read_bytes())
    assert content["RunAtLoad"] is True
    assert content["ProgramArguments"] == ["/usr/bin/open", "-a", "Terminal", str(script)]
    assert "'/Users/me/.local/bin/room voice' run" in script.read_text()
    assert script.stat().st_mode & 0o111
    assert calls == ["bootout", "bootstrap"] * 2
    for _ in range(2):
        login.switch_off(tmp_path, 501, run)
    assert not agent.exists()
    assert not script.exists()


def test_the_window_starts_again_after_a_crash_but_not_after_quitting(tmp_path):
    program = tmp_path / "program"
    program.write_text(f'#!/bin/sh\necho x >> {tmp_path}/runs\n[ "$(wc -l < {tmp_path}/runs)" -ge 3 ]\n')
    program.chmod(0o755)
    script = login.window_script(str(program)).replace("caffeinate -s ", "").replace("sleep 5", "sleep 0")
    subprocess.run(["sh", "-c", script], check=True, capture_output=True, timeout=10)
    assert (tmp_path / "runs").read_text() == "x\n" * 3


def agent_reply(folder, **order):
    lines = []
    serve(json.dumps({"request": "", "said": "", **order}), folder, Settings(), lines.append)
    assert len(lines) == 1
    return json.loads(lines[0])["reply"]


def test_the_agent_mutes_but_never_unmutes(tmp_path):
    assert agent_reply(tmp_path, request="is the room listening") == NOT_HERE
    lock = only_one(tmp_path)
    assert "waiting for its wake word" in agent_reply(tmp_path, request="is the room listening")
    assert "off now" in agent_reply(tmp_path, request="mute the room microphone")
    assert MuteSwitch(tmp_path).is_muted()
    assert "cannot" in agent_reply(tmp_path, request="switch the microphone on", said="unmute the room")
    assert MuteSwitch(tmp_path).is_muted()
    assert "22:00" in agent_reply(tmp_path, request="when are the quiet hours")
    lock.close()


@pytest.mark.parametrize("line", ["", "[]", "{"])
def test_the_agent_refuses_what_is_no_request(tmp_path, line):
    with pytest.raises(ValueError, match="did not get a request"):
        serve(line, tmp_path, Settings(), lambda _: None)


def test_setup_keeps_the_other_settings(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert main(["setup", "server.tail12.ts.net"]) == 0
    file = tmp_path / "room-voice" / "settings.toml"
    file.write_text(file.read_text() + 'quiet_from = "21:00"\n')
    assert main(["setup", "https://other.tail12.ts.net/"]) == 0
    settings = read_settings(file.read_text())
    assert settings.orchestrator == "https://other.tail12.ts.net"
    assert settings.quiet_from == time(21, 0)
    assert main(["setup", "http://example.com"]) == 1
    assert "unprotected" in capsys.readouterr().err


def test_setup_for_the_board_keeps_what_was_chosen(tmp_path):
    file = tmp_path / "settings.toml"
    write_address(file, "server.tail12.ts.net", with_board=True)
    assert (
        read_settings(file.read_text()).microphone == read_settings(file.read_text()).speaker == "reSpeaker"
    )
    file.write_text('speaker = "Jabra"\n')
    for _ in range(2):
        write_address(file, "server.tail12.ts.net", with_board=True)
    settings = read_settings(file.read_text())
    assert (settings.microphone, settings.speaker) == ("reSpeaker", "Jabra")


def test_the_service_belongs_to_the_user():
    template = (Path(room_voice.__file__).parent / "room-voice.service").read_text()
    text = service_file(template, "ana", Path("/home/ana"))
    assert "User=ana\n" in text
    assert "ExecStart=/home/ana/.local/bin/room-voice run\n" in text
    assert "@" not in text


def test_systemd_is_told_and_its_absence_is_no_error(tmp_path, monkeypatch):
    monkeypatch.delenv("NOTIFY_SOCKET", raising=False)
    tell_systemd("READY=1")
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as listener:
        listener.bind(str(tmp_path / "s"))
        monkeypatch.setenv("NOTIFY_SOCKET", str(tmp_path / "s"))
        tell_systemd("WATCHDOG=1")
        assert listener.recv(100) == b"WATCHDOG=1"
    tell_systemd("WATCHDOG=1")


def test_the_screen_shows_each_state_once_and_no_control_characters():
    out = io.StringIO()
    screen = Screen(out)
    for _ in range(3):
        screen.state("Waiting")
    screen.line("bad \x1b[2J text")
    assert out.getvalue() == "[Waiting]\nbad  [2J text\n"


def test_an_interruption_is_noticed_at_once_and_only_once():
    from room_voice.answering import Interruption

    calls = []
    early, late = Interruption(), Interruption()
    early.when_set(lambda: calls.append("early"))
    began = clock.monotonic()
    threading.Timer(0.05, early.set).start()
    assert early.wait(5)
    assert clock.monotonic() - began < 2
    early.set()
    late.set()
    late.when_set(lambda: calls.append("late"))
    assert calls == ["early", "late"]


def test_removing_leaves_nothing_of_ours_and_everything_else(tmp_path):
    ours, theirs = tmp_path / "a" / "ours", tmp_path / "b" / "theirs"
    for file in (ours, theirs, theirs.with_name("ours")):
        file.parent.mkdir(exist_ok=True)
        file.touch()
    for _ in range(2):
        remove([ours, theirs.with_name("ours"), tmp_path / "never" / "there"])
    assert not ours.parent.exists()
    assert theirs.exists()


def check_lines(tmp_path, scene):
    lines = []
    with Pretend() as pretend:
        orchestrator = Orchestrator(pretend.address, "room", "room")
        good = check(lambda: WavRoom(scene, speed=20), orchestrator, tmp_path / "missing", lines.append)
    assert not good  # the model is missing in every case
    return " ".join(lines)


def test_the_check_names_what_is_wrong(tmp_path):
    loud = Sound(RATE, tones([(440, 20)]).samples)
    assert "Server: good" in check_lines(tmp_path, loud)
    assert "Privacy & Security" not in check_lines(tmp_path, loud)
    assert "Privacy & Security" in check_lines(tmp_path, Sound(RATE, bytes(RATE * 2 * 20)))
    assert "room-voice fetch" in check_lines(tmp_path, loud)


def test_the_page_about_settings_shows_the_real_defaults():
    page = (Path(__file__).parent.parent / "docs" / "settings.toml").read_text()
    assert read_settings(page) == Settings()
    assert all(f"\n{name} = " in page for name in Settings.__dataclass_fields__)


def test_keys_work_at_once_and_the_terminal_is_left_as_it_was(monkeypatch):
    ours, theirs = os.openpty()
    pressed = []
    with os.fdopen(theirs, "r") as terminal:
        monkeypatch.setattr("sys.stdin", terminal)
        before = termios.tcgetattr(terminal)
        with Keys(pressed.append):
            os.write(ours, b"m x\xff")
            os.write(ours, b"q")
            wait_for(lambda: len(pressed) == 3)
        assert pressed == ["mute", "talk", "quit"]
        assert termios.tcgetattr(terminal) == before
    os.close(ours)


def test_without_a_terminal_there_are_no_keys(monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO("m"))
    with Keys(lambda _: pytest.fail("a key without a terminal")):
        clock.sleep(0.05)
