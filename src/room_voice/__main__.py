"""Command line: run the room, and everything around it."""

import argparse
import contextlib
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

from room_voice import __version__, login
from room_voice.agent import serve
from room_voice.audio import Audio, AudioError
from room_voice.conversation import Conversation, Manner
from room_voice.models import ModelError, fetch, model_file, require
from room_voice.orchestrator import Orchestrator, OrchestratorError, check_address
from room_voice.quiet import QuietHours
from room_voice.settings import Settings, SettingsError, read_settings, settings_file, state_folder
from room_voice.sound import BLOCK_SECONDS, SoundError, from_wav, level
from room_voice.switch import MuteSwitch, only_one
from room_voice.troubles import NO_SOUND, recording

CHECK_SECONDS = 3.0


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the arguments, run the command, return the exit code."""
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
    command("fetch", _fetch, "download the wake word model (7 MB)")
    setup = command("setup", _setup, "write the settings")
    setup.add_argument("address", help="where the orchestrator is, like https://server.my-tailnet.ts.net")
    for name, muted in (("mute", True), ("unmute", False)):
        switch = command(name, _mute, f"switch the microphone {'off' if muted else 'on'}")
        switch.set_defaults(muted=muted)
    at_login = command("login", _login, "start with the login on a Mac, or not any more")
    at_login.add_argument("wish", choices=("on", "off"))
    command("agent", _agent, "answer one request of the orchestrator from standard input")
    return parser


def _settings() -> Settings:
    file = settings_file()
    return read_settings(file.read_text(encoding="utf-8")) if file.exists() else Settings()


def _sound_card(settings: Settings) -> Audio:
    from room_voice.soundcard import SoundCard

    return SoundCard(settings.microphone, settings.speaker)


def _run(arguments: argparse.Namespace) -> int:
    from room_voice.ears import LocalEars
    from room_voice.room import Room
    from room_voice.screen import Keys, Screen
    from room_voice.utterance import Rules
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
        interrupt_by_voice=settings.interrupt_by_voice,
        quiet_hours=QuietHours(settings.quiet_from, settings.quiet_to),
        news_after_silence_seconds=settings.news_after_silence_seconds,
    )
    room = Room(
        scene or _sound_card(settings),
        Conversation(ears, manner),
        Orchestrator(settings.orchestrator, settings.device, settings.device),
        Screen(sys.stdout),
        MuteSwitch(state_folder()),
        settings.volume,
        settings.news,
    )
    for number in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(number, lambda *_: room.stop())
    if scene:
        threading.Thread(target=_stop_after, args=(scene, room), daemon=True).start()
    with lock, Keys(room.press):
        room.run()
    return 0


def _stop_after(scene: object, room: object) -> None:
    while not scene.is_over():  # type: ignore[attr-defined]
        time.sleep(0.1)
    room.stop()  # type: ignore[attr-defined]


def _check(_: argparse.Namespace) -> int:
    settings = _settings()
    good = True
    try:
        audio = _sound_card(settings)
        print("Loudspeaker: you should hear one sentence now.")
        audio.play(recording("unreachable"), threading.Event())
        print(f"Microphone: say something, for {CHECK_SECONDS:.0f} seconds.")
        good = _check_microphone(audio)
    except AudioError as error:
        good = False
        print(f"  NOT GOOD. {error}")
    print(f"Server: {settings.orchestrator}")
    try:
        Orchestrator(settings.orchestrator, settings.device, settings.device).is_well()
        print("  good")
    except OrchestratorError as error:
        good = False
        print(f"  NOT GOOD. {error}")
    try:
        require(model_file())
        print("Wake word model: good")
    except ModelError as error:
        good = False
        print(f"Wake word model: NOT GOOD. {error}")
    return 0 if good else 1


def _check_microphone(audio: Audio) -> bool:
    microphone = audio.open_microphone()
    try:
        levels = [
            level(samples)
            for _ in range(int(CHECK_SECONDS / BLOCK_SECONDS))
            if (samples := microphone.read(1.0)) is not None
        ]
    finally:
        microphone.close()
    loudest = max(levels, default=-96.0)
    if loudest <= -95:
        print(f"  NOT GOOD. {NO_SOUND}")
        return False
    print(
        f"  {'good' if loudest > -45 else 'very quiet: come closer or speak up'} (loudest {loudest:.0f} dB)"
    )
    return True


def _fetch(_: argparse.Namespace) -> int:
    print(
        "The wake word model is here now." if fetch(model_file()) else "The wake word model was here already."
    )
    return 0


def _setup(arguments: argparse.Namespace) -> int:
    address = check_address(
        arguments.address if "://" in arguments.address else f"https://{arguments.address}"
    )
    file = settings_file()
    lines = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
    kept = [line for line in lines if not line.replace(" ", "").startswith("orchestrator=")]
    content = "\n".join([f'orchestrator = "{address}"', *kept]) + "\n"
    read_settings(content)
    file.parent.mkdir(parents=True, exist_ok=True)
    part = file.with_suffix(".part")
    part.write_text(content, encoding="utf-8")
    part.replace(file)
    print(f"Written to {file}")
    return 0


def _mute(arguments: argparse.Namespace) -> int:
    MuteSwitch(state_folder()).set(arguments.muted)
    print("The microphone is off." if arguments.muted else "The microphone is on again.")
    return 0


def _login(arguments: argparse.Namespace) -> int:
    if platform.system() != "Darwin":
        print("This is for a Mac. On Linux, see docs/room-voice.service.", file=sys.stderr)
        return 1

    def run(command: Sequence[str]) -> int:
        return subprocess.run(command, capture_output=True, check=False).returncode

    if arguments.wish == "off":
        login.switch_off(Path.home(), os.getuid(), run)
        print("It does not start at login any more. Close its window to end it now.")
        return 0
    program = shutil.which("room-voice") or sys.argv[0]
    if not login.switch_on(Path.home(), str(Path(program).absolute()), os.getuid(), run):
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
