"""What the owner does with the program besides running it: write the settings, try everything out, remove it."""

import threading
from collections.abc import Callable, Iterable
from pathlib import Path

from room_voice.audio import Audio, AudioError
from room_voice.models import ModelError, require
from room_voice.orchestrator import Orchestrator, OrchestratorError, check_address
from room_voice.settings import read_settings
from room_voice.sound import BLOCK_SECONDS, SILENCE_LEVEL, level
from room_voice.troubles import NO_SOUND, recording

LISTEN_SECONDS = 4.0
BOARD_NAME = "reSpeaker"
"""Part of the name under which the XVF3800 board shows itself as a sound device."""
FAINT_LEVEL = -45.0

type Say = Callable[[str], None]


def write_address(file: Path, address: str, with_board: bool = False) -> None:
    """Put the address of the server into the settings and leave the other lines as they are. Raises ValueError.

    `with_board`: hear and speak through the reSpeaker, unless the settings already say what to use.
    """
    whole = check_address(address if "://" in address else f"https://{address}")
    lines = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
    kept = [line for line in lines if not line.replace(" ", "").startswith("orchestrator=")]
    names = [line.split("=")[0].strip() for line in kept]
    if with_board:
        kept += [f'{name} = "{BOARD_NAME}"' for name in ("microphone", "speaker") if name not in names]
    content = "\n".join([f'orchestrator = "{whole}"', *kept]) + "\n"
    read_settings(content)
    file.parent.mkdir(parents=True, exist_ok=True)
    part = file.with_suffix(".part")
    part.write_text(content, encoding="utf-8")
    part.replace(file)


def service_file(template: str, user: str, home: Path) -> str:
    """The systemd unit for this user."""
    return template.replace("@USER@", user).replace("@HOME@", str(home))


def check(open_audio: Callable[[], Audio], orchestrator: Orchestrator, model: Path, say: Say) -> bool:
    """Try the loudspeaker, the microphone, the server and the model. True when all are good."""
    good = True
    for test in (_check_loudspeaker, _check_microphone):
        try:
            good = test(open_audio(), say) and good
        except AudioError as error:
            good = False
            say(f"  NOT GOOD. {error}")
    try:
        orchestrator.is_well()
        say("Server: good")
    except OrchestratorError as error:
        good = False
        say(f"Server: NOT GOOD. {error}")
    try:
        require(model)
        say("Wake word: good")
    except ModelError as error:
        good = False
        say(f"Wake word: NOT GOOD. {error}")
    return good


def _check_loudspeaker(audio: Audio, say: Say) -> bool:
    say("Loudspeaker: now it says a sentence.")
    return audio.play(recording("check"), threading.Event())


def _check_microphone(audio: Audio, say: Say) -> bool:
    say(f"Microphone: please speak for {LISTEN_SECONDS:.0f} seconds.")
    microphone = audio.open_microphone()
    try:
        heard = (microphone.read(1.0) for _ in range(int(LISTEN_SECONDS / BLOCK_SECONDS)))
        loudest = max((level(samples) for samples in heard if samples is not None), default=SILENCE_LEVEL)
    finally:
        microphone.close()
    if loudest <= SILENCE_LEVEL:
        say(f"  NOT GOOD. {NO_SOUND}")
        return False
    if loudest < FAINT_LEVEL:
        say(
            f"  It hears very little ({loudest:.0f} dB). Come closer, or look at the input level of the system."
        )
        return False
    say(f"  good ({loudest:.0f} dB)")
    return True


def remove(files: Iterable[Path]) -> None:
    """Delete these files, and the folders they were in if nothing else is there. May be repeated."""
    for file in files:
        file.unlink(missing_ok=True)
        if file.parent.is_dir() and not any(file.parent.iterdir()):
            file.parent.rmdir()
