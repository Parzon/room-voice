"""Start with the login on a Mac, and stop doing so.

launchd opens a Terminal window that runs the program. In a window the owner sees when it listens and can mute it with
one key, and macOS asks for the microphone in the name of Terminal; a hidden program gets silence instead of a question.
"""

import plistlib
import shlex
from collections.abc import Callable, Sequence
from pathlib import Path

LABEL = "local.room-voice"

type Run = Callable[[Sequence[str]], int]
"""Runs a program and gives its exit code."""


def window_script(program: str) -> str:
    """What runs in the window: the program again after a crash, but not after the key q.

    `caffeinate -s` keeps the Mac awake while it has mains power, for a sleeping Mac hears nothing.
    """
    keep_awake = "caffeinate -s "
    return (
        "#!/bin/sh\n"
        "# Made by: room-voice login on\n"
        "printf '\\033]0;Room Voice\\007'\n"
        f"until {keep_awake}{shlex.quote(program)} run; do\n"
        "  echo 'It stopped unexpectedly and starts again in 5 seconds. Close the window to end it.'\n"
        "  sleep 5\n"
        "done\n"
    )


def launch_agent(script: Path) -> bytes:
    """The launchd file: at every login, open the window."""
    return plistlib.dumps(
        {
            "Label": LABEL,
            "ProgramArguments": ["/usr/bin/open", "-a", "Terminal", str(script)],
            "RunAtLoad": True,
            "ProcessType": "Interactive",
        }
    )


def places(home: Path) -> tuple[Path, Path]:
    """The launchd file and the script for the window."""
    return (
        home / "Library" / "LaunchAgents" / f"{LABEL}.plist",
        home / ".local" / "share" / "room-voice" / "Room Voice.command",
    )


def switch_on(home: Path, program: str, user: int, run: Run) -> bool:
    """Start at every login, and now. May be repeated. False when launchd refuses."""
    agent, script = places(home)
    for file, content in ((script, window_script(program).encode()), (agent, launch_agent(script))):
        file.parent.mkdir(parents=True, exist_ok=True)
        part = file.with_name(file.name + ".part")
        part.write_bytes(content)
        part.replace(file)
    script.chmod(0o755)
    run(["launchctl", "bootout", f"gui/{user}/{LABEL}"])  # an older one, if there is one
    return run(["launchctl", "bootstrap", f"gui/{user}", str(agent)]) == 0


def switch_off(home: Path, user: int, run: Run) -> None:
    """Do not start at login any more. A window that is open stays open. May be repeated."""
    run(["launchctl", "bootout", f"gui/{user}/{LABEL}"])
    for file in places(home):
        file.unlink(missing_ok=True)
