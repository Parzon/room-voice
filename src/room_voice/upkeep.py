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
FAINT_LEVEL = -45.0

type Say = Callable[[str], None]


def write_address(file: Path, address: str) -> None:
    """Put the address of the server into the settings and leave the other lines as they are. Raises ValueError."""
    whole = check_address(address if "://" in address else f"https://{address}")
    lines = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
    kept = [line for line in lines if not line.replace(" ", "").startswith("orchestrator=")]
    content = "\n".join([f'orchestrator = "{whole}"', *kept]) + "\n"
    read_settings(content)
    file.parent.mkdir(parents=True, exist_ok=True)
    part = file.with_suffix(".part")
    part.write_text(content, encoding="utf-8")
    part.replace(file)


def check(open_audio: Callable[[], Audio], orchestrator: Orchestrator, model: Path, say: Say) -> bool:
    """Try the loudspeaker, the microphone, the server and the model. True when all are good."""
    good = True
    try:
        audio = open_audio()
        say("Loudspeaker: now it says a sentence.")
        audio.play(recording("check"), threading.Event())
        say(f"Microphone: please speak for {LISTEN_SECONDS:.0f} seconds.")
        good = _check_microphone(audio, say)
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


def _check_microphone(audio: Audio, say: Say) -> bool:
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
