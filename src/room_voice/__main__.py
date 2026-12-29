"""Command line: run the room, and everything around it."""

import argparse
import contextlib
import getpass
import os
import platform
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Sequence
from pathlib import Path

from room_voice import __version__, login, upkeep
from room_voice.agent import serve
from room_voice.audio import Audio, AudioError
from room_voice.conversation import Conversation, Manner
from room_voice.models import ModelError, fetch, model_file, require
from room_voice.orchestrator import Orchestrator, OrchestratorError
from room_voice.quiet import QuietHours
from room_voice.settings import Settings, SettingsError, read_settings, settings_file, state_folder
from room_voice.sound import SoundError, from_wav
from room_voice.switch import MuteSwitch, only_one


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the arguments, run the command, return the exit code."""
    for library in ("OMP", "OPENBLAS"):  # the models are so small that more threads only burn power
        os.environ.setdefault(f"{library}_NUM_THREADS", "1")
    parser = _parser()
    arguments = parser.parse_args(argv)
    if arguments.command is None:
        parser.print_help()
        return 0
    try:
        return int(arguments.work(arguments))
    except (
        SettingsError,
        ModelError,
        AudioError,
        OrchestratorError,
        SoundError,
        OSError,
        ValueError,
    ) as error:
        print(error, file=sys.stderr)
        return 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="room-voice",
        description="A room microphone for a home server: waits for a wake word, listens, and speaks the answer",
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command")

    def command(name: str, work: object, what: str) -> argparse.ArgumentParser:
        made = commands.add_parser(name, help=what, description=what)
        made.set_defaults(work=work)
        return made

    run = command("run", _run, "listen for the wake word, until q is pressed")
    run.add_argument("--scene", type=Path, metavar="WAV", help="hear this file instead of the microphone")
    run.add_argument("--echo", type=float, default=0.0, help="how much of the voice the scene hears (0 to 1)")
    command("check", _check, "try the microphone, the loudspeaker and the server, one after the other")
    command("try", _try, "the first ten minutes with a new microphone board, test by test")
    command("fetch", _fetch, "download the wake word model (7 MB)")
    setup = command("setup", _setup, "write the settings")
    setup.add_argument("--board", action="store_true", help="use the microphone board reSpeaker XVF3800")
    setup.add_argument("address", help="where the orchestrator is, like https://server.my-tailnet.ts.net")
    for name, muted in (("mute", True), ("unmute", False)):
        switch = command(name, _mute, f"switch the microphone {'off' if muted else 'on'}")
        switch.set_defaults(muted=muted)
    at_login = command("login", _login, "start with the login on a Mac, or not any more")
    at_login.add_argument("wish", choices=("on", "off"))
    command("remove", _remove, "remove the program and everything it has written")
    command("service-file", _service_file, "print the systemd service for a Raspberry Pi")
    command("agent", _agent, "answer one request of the orchestrator from standard input")
    return parser


def _settings() -> Settings:
    file = settings_file()
    return read_settings(file.read_text(encoding="utf-8")) if file.exists() else Settings()


def _sound_card(settings: Settings) -> Audio:
    from room_voice.soundcard import SoundCard

    return SoundCard(settings.microphone, settings.speaker, settings.microphone_channel)


def _run(arguments: argparse.Namespace) -> int:
    from room_voice.board import find_board
    from room_voice.ears import LocalEars
    from room_voice.room import Room
    from room_voice.screen import Keys, Screen
    from room_voice.service import tell_systemd
    from room_voice.utterance import Rules
    from room_voice.watch import BoardWatch
    from room_voice.wavroom import WavRoom

    settings = _settings()
    lock = only_one(state_folder())
    if lock is None:
        print("It runs already, in another window.", file=sys.stderr)
        return 0  # not a crash: the window must not start it again and again
    scene: WavRoom | None = None
    ears = LocalEars(require(model_file()), settings.wake_threshold)
    if arguments.scene:
        scene = WavRoom(from_wav(arguments.scene.read_bytes()), arguments.echo)
    manner = Manner(
        rules=Rules(silence_seconds=settings.silence_seconds),
        follow_up_seconds=settings.follow_up_seconds,
        most_follow_ups=settings.most_follow_ups,
        interrupt_by_voice=settings.interrupt_by_voice,
        quiet_hours=QuietHours(settings.quiet_from, settings.quiet_to),
        news_after_silence_seconds=settings.news_after_silence_seconds,
    )
    screen, switch = Screen(sys.stdout, shows_words=scene is not None), MuteSwitch(state_folder())
    board = BoardWatch(find_board if sys.platform.startswith("linux") else lambda: None, switch, screen.line)
    room = Room(
        scene or _sound_card(settings),
        Conversation(ears, manner),
        Orchestrator(settings.orchestrator, settings.device, settings.device),
        screen,
        switch,
        settings.volume,
        settings.news,
        lights=lambda look: setattr(board, "look", look),
        alive=lambda: tell_systemd("WATCHDOG=1"),
    )
    for number in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(number, lambda *_: room.stop())
    if scene:
        threading.Thread(target=_stop_after, args=(scene, room), daemon=True).start()
    if scene is None:
        board.start()
    tell_systemd("READY=1")
    with lock, Keys(room.press):
        room.run()
    board.stop()
    return 0


def _stop_after(scene: object, room: object) -> None:
    while not scene.is_over():  # type: ignore[attr-defined]
        time.sleep(0.1)
    room.stop()  # type: ignore[attr-defined]


def _check(_: argparse.Namespace) -> int:
    settings = _settings()
    orchestrator = Orchestrator(settings.orchestrator, settings.device, settings.device)
    return 0 if upkeep.check(lambda: _sound_card(settings), orchestrator, model_file(), print) else 1


def _try(_: argparse.Namespace) -> int:
    from room_voice.board import BoardError, find_board
    from room_voice.ears import LocalEars
    from room_voice.soundcard import SoundCard
    from room_voice.trying import Trial

    settings = _settings()
    lock = only_one(state_folder())
    if lock is None:
        print(
            "The program is running and holds the microphone. First: sudo systemctl stop room-voice",
            file=sys.stderr,
        )
        return 1
    try:
        board = find_board()
    except BoardError as error:
        print(error, file=sys.stderr)
        board = None
    ears = LocalEars(require(model_file()), settings.wake_threshold)

    def open_audio(channel: int) -> Audio:
        return SoundCard(settings.microphone, settings.speaker, channel)

    def ready(text: str) -> None:
        input(f"{text}: ")

    with lock:
        Trial(open_audio, ears, board, print, ready, time.sleep).run()
    return 0


def _fetch(_: argparse.Namespace) -> int:
    print(
        "The wake word model is here now." if fetch(model_file()) else "The wake word model was here already."
    )
    return 0


def _setup(arguments: argparse.Namespace) -> int:
    upkeep.write_address(settings_file(), arguments.address, arguments.board)
    print(f"Written to {settings_file()}")
    return 0


def _remove(_: argparse.Namespace) -> int:
    login.switch_off(Path.home(), os.getuid(), _run_quietly)
    state = state_folder()
    upkeep.remove((settings_file(), state / "muted", state / "running", model_file()))
    print("The login item, the settings and the wake word model are gone.")
    tool = shutil.which("uv") or str(Path.home() / ".local/bin/uv")
    if _run_quietly([tool, "tool", "uninstall", "room-voice"]) != 0:
        print(
            "The program itself is still there. Remove it with: uv tool uninstall room-voice", file=sys.stderr
        )
        return 1
    print("The program is gone too. Close its window if it is still open.")
    return 0


def _service_file(_: argparse.Namespace) -> int:
    template = (Path(__file__).parent / "room-voice.service").read_text(encoding="utf-8")
    print(upkeep.service_file(template, getpass.getuser(), Path.home()), end="")
    return 0


def _mute(arguments: argparse.Namespace) -> int:
    MuteSwitch(state_folder()).set(arguments.muted)
    print("The microphone is off." if arguments.muted else "The microphone is on again.")
    return 0


def _run_quietly(command: Sequence[str]) -> int:
    try:
        return subprocess.run(command, capture_output=True, check=False).returncode
    except FileNotFoundError:
        return 127


def _login(arguments: argparse.Namespace) -> int:
    if platform.system() != "Darwin":
        print("This is for a Mac. On Linux, see pi/install.sh.", file=sys.stderr)
        return 1

    if arguments.wish == "off":
        login.switch_off(Path.home(), os.getuid(), _run_quietly)
        print("It does not start at login any more. Close its window to end it now.")
        return 0
    program = shutil.which("room-voice") or sys.argv[0]
    if not login.switch_on(Path.home(), str(Path(program).absolute()), os.getuid(), _run_quietly):
        print("macOS did not accept the login item.", file=sys.stderr)
        return 1
    print("It starts at every login, in a window of its own. The first one opens now.")
    return 0


def _agent(_: argparse.Namespace) -> int:
    serve(sys.stdin.read(), state_folder(), _settings(), lambda line: print(line, flush=True))
    return 0


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        sys.exit(main())
