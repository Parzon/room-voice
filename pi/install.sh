#!/bin/sh
# Make a Raspberry Pi into a room microphone, or bring it up to date. May be run as often as you like.
#
#   curl -LsSf https://raw.githubusercontent.com/Parzon/room-voice/main/pi/install.sh | sh -s -- https://SERVER.TAILNET.ts.net
#   ... | sh -s -- remove          take everything away again (Tailscale stays)
#
# The page for beginners: docs/raspberry-pi.md. Nothing here updates by itself: run it again when you want a new version.
set -eu
SOURCE=${ROOM_VOICE_SOURCE:-https://github.com/Parzon/room-voice/archive/refs/heads/main.tar.gz}
PATH="$HOME/.local/bin:$PATH"
me=$(id -un)

say() { printf '\n%s\n' "$1"; }
stop() { printf '\n%s\n' "$1" >&2; exit 1; }
as_root() { sudo tee "$1" >/dev/null; }                    # the file named in $1, from standard input

remove() {
  sudo systemctl disable --now room-voice 2>/dev/null || true
  sudo rm -f /etc/systemd/system/room-voice.service /etc/udev/rules.d/60-room-voice.rules \
    /etc/systemd/journald.conf.d/room-voice.conf /etc/systemd/system.conf.d/room-voice.conf \
    /etc/rpi/swap.conf.d/room-voice.conf /var/lib/room-voice/muted /var/lib/room-voice/running
  sudo rmdir /var/lib/room-voice 2>/dev/null || true
  sudo systemctl daemon-reload
  room-voice remove || true
  say "Room Voice is gone. Tailscale is still there: sudo apt remove tailscale. Restart with: sudo reboot"
}

packages() {
  say "Getting the sound library ..."
  sudo apt-get update -qq
  sudo apt-get install -y -qq libportaudio2 curl ca-certificates
}

program() {
  if ! command -v uv >/dev/null 2>&1; then
    say "Getting uv, which installs Python programs ..."
    curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh
  fi
  say "Installing Room Voice. On a small Pi this takes some minutes ..."
  uv tool install --quiet --force --python 3.13 "room-voice @ $SOURCE"
  uv cache clean --quiet || true                            # 150 MB that the small card can use
  room-voice fetch
}

quiet_card() {
  say "Keeping the memory card still ..."
  # logs only in memory, and few of them
  sudo mkdir -p /etc/systemd/journald.conf.d /etc/systemd/system.conf.d
  printf '[Journal]\nStorage=volatile\nRuntimeMaxUse=16M\n' | as_root /etc/systemd/journald.conf.d/room-voice.conf
  # the Pi restarts by itself if it hangs as a whole
  printf '[Manager]\nRuntimeWatchdogSec=15s\n' | as_root /etc/systemd/system.conf.d/room-voice.conf
  # swap only in memory, never on the card (Raspberry Pi OS 13)
  if [ -d /etc/rpi ]; then
    sudo mkdir -p /etc/rpi/swap.conf.d
    printf '[Main]\nMechanism=zram\n' | as_root /etc/rpi/swap.conf.d/room-voice.conf
  fi
  # nothing is updated or tidied up behind your back
  for timer in apt-daily.timer apt-daily-upgrade.timer man-db.timer; do
    sudo systemctl disable --now "$timer" 2>/dev/null || true
  done
}

board() {
  # the lights and the mute button of the reSpeaker XVF3800
  printf 'SUBSYSTEM=="usb", ATTR{idVendor}=="2886", ATTR{idProduct}=="001a", MODE="0660", GROUP="plugdev"\n' |
    as_root /etc/udev/rules.d/60-room-voice.rules
  sudo usermod -aG audio,plugdev "$me"
  sudo udevadm control --reload 2>/dev/null || true
  sudo udevadm trigger --subsystem-match=usb 2>/dev/null || true
}

tailnet() {
  if ! command -v tailscale >/dev/null 2>&1; then
    say "Getting Tailscale, the private way to your server ..."
    curl -fsSL https://tailscale.com/install.sh | sh
  fi
  if ! grep -q '^TS_NO_LOGS_NO_SUPPORT=true' /etc/default/tailscaled 2>/dev/null; then
    { cat /etc/default/tailscaled 2>/dev/null || true; echo 'TS_NO_LOGS_NO_SUPPORT=true'; } > /tmp/tailscaled.$$
    as_root /etc/default/tailscaled < /tmp/tailscaled.$$    # its logs would go to the card and to the company
    rm -f /tmp/tailscaled.$$
    sudo systemctl restart tailscaled
  fi
  sudo tailscale status >/dev/null 2>&1 && return
  printf '\nPaste the auth key from Tailscale (nothing is shown), or press Enter to log in with a web page: '
  stty -echo </dev/tty 2>/dev/null || true
  read -r key </dev/tty || key=""
  stty echo </dev/tty 2>/dev/null || true
  echo
  if [ -n "$key" ]; then
    printf '%s' "$key" | (umask 077; sudo sh -c 'umask 077; cat > /run/room-voice-key')
    sudo tailscale up --auth-key=file:/run/room-voice-key || say "Tailscale did not take the key."
    sudo rm -f /run/room-voice-key
  else
    sudo tailscale up
  fi
}

service() {
  here=$(mktemp -d)
  room-voice service-file > "$here/unit"
  sudo install -m 644 "$here/unit" /etc/systemd/system/room-voice.service
  rm -f "$here/unit" && rmdir "$here"
  sudo systemctl daemon-reload
  sudo systemctl enable --quiet room-voice
  sudo systemctl restart room-voice || say "It does not start yet. See: journalctl -u room-voice -e"
}

[ "$me" != root ] || stop "Please run this as your normal user, not as root. It asks for sudo where it needs it."
[ "${1:-}" != remove ] || { remove; exit 0; }
[ "$(uname -s)" = Linux ] || stop "This is for a Raspberry Pi. For a Mac: install.sh in the folder above."
[ "$(uname -m)" = aarch64 ] || stop "This needs the 64-bit system: Raspberry Pi OS Lite (64-bit), on a Pi 3, 4, 5 or Zero 2."
address=${1:-}
[ -n "$address" ] || [ -f "$HOME/.config/room-voice/settings.toml" ] ||
  stop "Please add the address of your server at the end of the line, like: -- https://server.my-tailnet.ts.net"

packages
program
[ -z "$address" ] || room-voice setup --board "$address"
quiet_card
board
tailnet
sudo systemctl stop room-voice 2>/dev/null || true
room-voice check || say "Something above is not good yet. The page docs/raspberry-pi.md says what to do."
service
say "Done. Say \"Hey Jarvis\". The first time, and after a new board: sudo reboot, then: room-voice try"
