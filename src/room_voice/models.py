"""The wake word model: which one, exactly which version, where it is, and how it gets there."""

import hashlib
import os
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

NAME = "hey_jarvis.onnx"
SOURCE = f"https://github.com/livekit/livekit-wakeword/releases/download/v2.2.0/{NAME}"
SHA256 = "8b554c50809888ac14f67fa21acc3bd85e58f5678ee4f2be5d0041f9a2e62843"
MOST_BYTES = 20_000_000
TIMEOUT_SECONDS = 60

type OpenUrl = Callable[[str], BinaryIO]


class ModelError(Exception):
    """The model is not there or cannot be fetched. str() is a sentence for the owner."""


def model_file() -> Path:
    """Where the model is: in $ROOM_VOICE_MODELS, or in the user's data folder."""
    folder = os.environ.get("ROOM_VOICE_MODELS") or "~/.local/share/room-voice"
    return Path(folder).expanduser() / NAME


def require(file: Path) -> Path:
    """The same file, if it is whole. Raises ModelError."""
    if not file.is_file() or hashlib.sha256(file.read_bytes()).hexdigest() != SHA256:
        raise ModelError("The wake word model is missing or damaged. Run: room-voice fetch")
    return file


def open_url(address: str) -> BinaryIO:
    """Open an address of the pinned release."""
    stream: BinaryIO = urllib.request.urlopen(address, timeout=TIMEOUT_SECONDS)
    return stream


def fetch(file: Path, open_address: OpenUrl = open_url) -> bool:
    """Download the model unless it is there. False when nothing had to be done. Raises ModelError."""
    try:
        require(file)
        return False
    except ModelError:
        pass
    try:
        with open_address(SOURCE) as stream:
            data = stream.read(MOST_BYTES)
    except OSError as error:
        raise ModelError(f"The wake word model cannot be downloaded: {error}") from error
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ModelError("The downloaded wake word model is not the expected file; nothing was changed.")
    file.parent.mkdir(parents=True, exist_ok=True)
    part = file.with_suffix(".part")
    with part.open("wb") as target:
        target.write(data)
        target.flush()
        os.fsync(target.fileno())
    os.replace(part, file)
    return True
