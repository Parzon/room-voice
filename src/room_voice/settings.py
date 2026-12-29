"""Read settings.toml. Every setting but the address has a default, and a mistake is reported in words."""

import os
import re
import tomllib
from dataclasses import dataclass, fields
from datetime import time
from pathlib import Path
from typing import Any

from room_voice.orchestrator import check_address

NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")
LIMITS = {
    "wake_threshold": (0.1, 1.0),
    "silence_seconds": (0.3, 5.0),
    "follow_up_seconds": (0.0, 30.0),
    "volume": (0.0, 1.0),
    "news_after_silence_seconds": (0.0, 3600.0),
}
SERVICE_FOLDER = Path("/var/lib/room-voice")
WHOLE_LIMITS = {"most_follow_ups": (0, 50), "microphone_channel": (1, 8)}


class SettingsError(ValueError):
    """The file has a mistake. str() says which setting and what is expected."""


@dataclass(frozen=True)
class Settings:
    """All settings; docs/settings.toml explains each one."""

    orchestrator: str = "http://127.0.0.1:9960"
    device: str = "room"
    microphone: str = ""
    microphone_channel: int = 1
    speaker: str = ""
    volume: float = 1.0
    wake_threshold: float = 0.5
    silence_seconds: float = 1.0
    follow_up_seconds: float = 6.0
    most_follow_ups: int = 4
    interrupt_by_voice: bool = False
    news: bool = True
    news_after_silence_seconds: float = 20.0
    quiet_from: time = time(22, 0)
    quiet_to: time = time(8, 0)


def settings_file() -> Path:
    """Where the settings are."""
    folder = os.environ.get("XDG_CONFIG_HOME") or "~/.config"
    return Path(folder).expanduser() / "room-voice" / "settings.toml"


def state_folder() -> Path:
    """Where the program notes that it is muted, and that it runs. No sound is ever kept.

    As a service it has a folder of the system. The commands must look there too, or they would turn another switch.
    """
    if SERVICE_FOLDER.is_dir():
        return SERVICE_FOLDER
    folder = os.environ.get("XDG_STATE_HOME") or "~/.local/state"
    return Path(folder).expanduser() / "room-voice"


def read_settings(content: str) -> Settings:
    """The settings in the text of a file. Raises SettingsError for the first mistake."""
    try:
        data = tomllib.loads(content)
    except tomllib.TOMLDecodeError as error:
        raise SettingsError(f"not valid TOML: {error}") from error
    defaults = {field.name: field.default for field in fields(Settings)}
    unknown = sorted(set(data) - set(defaults))
    if unknown:
        raise SettingsError(f"unknown setting: {', '.join(unknown)}")
    return Settings(**{name: _checked(name, value, defaults[name]) for name, value in data.items()})


def _checked(name: str, value: Any, default: Any) -> Any:
    if isinstance(default, time):
        return _time(name, value)
    if isinstance(default, float):
        least, most = LIMITS[name]
        if isinstance(value, bool) or not isinstance(value, int | float) or not least <= value <= most:
            raise SettingsError(f"{name} must be a number from {least:g} to {most:g}")
        return float(value)
    if name in WHOLE_LIMITS:
        least_whole, most_whole = WHOLE_LIMITS[name]
        if type(value) is not int or not least_whole <= value <= most_whole:
            raise SettingsError(f"{name} must be a whole number from {least_whole} to {most_whole}")
        return value
    if type(value) is not type(default):
        raise SettingsError(f"{name} must be {'true or false' if isinstance(default, bool) else 'a text'}")
    if name == "device" and not NAME.fullmatch(value):
        raise SettingsError("device must be 1 to 64 letters, digits, - or _")
    if name == "orchestrator":
        try:
            return check_address(value)
        except ValueError as error:
            raise SettingsError(f"orchestrator: {error}") from error
    return value


def _time(name: str, value: Any) -> time:
    try:
        return time.fromisoformat(value) if isinstance(value, str) else _wrong_time(name)
    except ValueError as error:
        raise SettingsError(f'{name} must be a time like "22:30"') from error


def _wrong_time(name: str) -> time:
    raise SettingsError(f'{name} must be a time like "22:30", with the quotes')
