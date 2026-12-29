#!/bin/sh
# Install Room Voice, or bring it up to date. Everything goes into your home folder; no password is needed.
#
#   curl -LsSf https://raw.githubusercontent.com/Parzon/room-voice/main/install.sh | sh -s -- https://SERVER.TAILNET.ts.net
#
# Remove it again with:  room-voice remove
set -eu
SOURCE=${ROOM_VOICE_SOURCE:-https://github.com/Parzon/room-voice/archive/refs/heads/main.tar.gz}
PATH="$HOME/.local/bin:$PATH"
address=${1:-}

say() { printf '\n%s\n' "$1"; }
stop() { printf '\n%s\n' "$1" >&2; exit 1; }

if [ "$(uname -s)" = Darwin ]; then
  [ "$(uname -m)" = arm64 ] || stop "This Mac has an Intel processor. The wake word engines only exist for Apple processors (M1 and later)."
  [ "$(sw_vers -productVersion | cut -d. -f1)" -ge 15 ] || stop "This needs macOS 15 or later. Update macOS first: System Settings, General, Software Update."
fi

if ! command -v uv >/dev/null 2>&1; then
  say "Getting uv, which installs Python programs ..."
  curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh
fi

say "Installing Room Voice (about 150 MB with Python) ..."
uv tool install --quiet --force --python 3.13 "room-voice @ $SOURCE"
room-voice fetch

if [ -z "$address" ] && [ ! -f "${XDG_CONFIG_HOME:-$HOME/.config}/room-voice/settings.toml" ]; then
  printf '\nThe address of your server (like https://server.my-tailnet.ts.net): '
  read -r address </dev/tty
fi
[ -z "$address" ] || room-voice setup "$address"

say "Now a test. If the Mac asks whether Terminal may use the microphone, click Allow."
room-voice check || say "Something above is not good yet. Repair it, then type: room-voice check"

if [ "$(uname -s)" = Darwin ]; then
  room-voice login on
  say "Done. In the window that opened: say \"Hey Jarvis\". Key m: mute. Remove it with: room-voice remove"
else
  say "Done. Start it with: room-voice run"
fi
