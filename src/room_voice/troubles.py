"""Troubles in plain words: a line for the screen, and a recorded sentence, because without the server there is no
voice."""

from pathlib import Path

from room_voice.orchestrator import OrchestratorError, UnreachableError, UnsureError
from room_voice.sound import Sound, from_wav

FOLDER = Path(__file__).parent / "sounds"
SENTENCES = {
    "unreachable": "I cannot reach the server at the moment.",
    "later": "I cannot reach the server. I will send it as soon as I can.",
    "unsure": "The connection broke. I am not sure whether that arrived.",
    "check": "Hello. This is how I will sound in this room.",
    "problem": "Something is wrong. The details are on the screen.",
}
"""What the recordings say. They are made with evaluation/make_sounds.sh."""

NO_SOUND = (
    "The microphone gives no sound at all. On a Mac: System Settings, Privacy & Security, Microphone, switch on "
    "Terminal, then close and open this window. Or the microphone has a mute button of its own."
)
MICROPHONE_GONE = "The microphone is gone. Plug it in again; I look for it all the time."


def recorded(error: OrchestratorError) -> str:
    """Which sentence fits."""
    if isinstance(error, UnreachableError):
        return "unreachable"
    return "unsure" if isinstance(error, UnsureError) else "problem"


TONES = ("listening", "again", "sent", "thinking", "closed", "news", "trouble", "muted", "unmuted")
"""The soft tones, the same as in the app: sounds/tones/NAME.wav."""


def tone(name: str) -> Sound:
    """One of TONES."""
    return from_wav((FOLDER / "tones" / f"{name}.wav").read_bytes())


def recording(name: str) -> Sound:
    """The recorded sentence."""
    return from_wav((FOLDER / f"{name}.wav").read_bytes())
