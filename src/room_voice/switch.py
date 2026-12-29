"""The mute switch and the lock, as files: the switch stays as it is through a crash or a restart, and another window
or program can turn it."""

import fcntl
import os
from pathlib import Path
from typing import IO


class MuteSwitch:
    """Muted while the file exists. Whoever is muted stays muted until somebody switches it on again."""

    def __init__(self, folder: Path) -> None:
        self._file = folder / "muted"

    def is_muted(self) -> bool:
        """Whether the microphone must be off. When in doubt, it is off."""
        try:
            return self._file.exists()
        except OSError:
            return True

    def set(self, muted: bool) -> None:
        """Turn the switch; on disk when this returns."""
        if muted:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            self._file.touch()
            folder = os.open(self._file.parent, os.O_RDONLY)
            try:
                os.fsync(folder)
            finally:
                os.close(folder)
        else:
            self._file.unlink(missing_ok=True)


def only_one(folder: Path) -> IO[str] | None:
    """The lock of the running program, to be kept open; None when it runs already. A crash releases it."""
    folder.mkdir(parents=True, exist_ok=True)
    file = (folder / "running").open("w")
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        file.close()
        return None
    return file
