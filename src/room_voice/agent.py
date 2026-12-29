"""The room as an agent of the orchestrator: say how it stands, and mute it. For a room device on the same machine.

It reads and writes the same files as the running program. It cannot switch the microphone on again: only somebody in
the room may do that.
"""

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from room_voice.settings import Settings
from room_voice.switch import MuteSwitch, only_one

NOT_HERE = "No room microphone runs on this computer. If it runs on your Mac, press M in its window."
MUTE = re.compile(r"\b(mute|stop listening|do not listen|don't listen|microphone off|switch off)\b")
UNMUTE = re.compile(r"\b(unmute|listen again|start listening|microphone on|switch on)\b")


def answer(order: dict[str, Any], folder: Path, settings: Settings) -> str:
    """The spoken reply to one request."""
    lock = only_one(folder)
    if lock is not None:
        lock.close()
        return NOT_HERE
    switch = MuteSwitch(folder)
    wanted = f"{order.get('request', '')} {order.get('said', '')}".lower()
    if UNMUTE.search(wanted):
        return "I cannot switch the room microphone on from here. Press M in its window."
    if MUTE.search(wanted):
        switch.set(True)
        return "The room microphone is off now. Press M in its window to switch it on again."
    if "quiet" in wanted or "news" in wanted:
        start, end = settings.quiet_from.strftime("%H:%M"), settings.quiet_to.strftime("%H:%M")
        return f"I read no news aloud between {start} and {end}. You can always ask me for it."
    if switch.is_muted():
        return "The room microphone is off."
    return "The room is waiting for its wake word. Nothing is sent before it hears it."


def serve(line: str, folder: Path, settings: Settings, write: Callable[[str], None]) -> None:
    """Speak the agent protocol: one JSON object in, JSON lines out. Raises ValueError for anything else."""
    try:
        order = json.loads(line)
    except (ValueError, RecursionError):
        order = None
    if not isinstance(order, dict):
        raise ValueError("The room microphone did not get a request that it can read.")
    write(json.dumps({"reply": answer(order, folder, settings)}))
