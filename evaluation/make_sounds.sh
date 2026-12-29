#!/bin/sh
# Make the sentences that the room says when it cannot reach the server. Needs cpu-voice.
set -eu
cd "$(dirname "$0")/.."
PYTHONPATH=src python3 -c 'from room_voice.troubles import SENTENCES
for name, text in SENTENCES.items(): print(name, text)' | while read -r name text; do
  printf '%s' "$text" | cpu-voice speak --out "/tmp/room-voice-$name.wav"
  ffmpeg -v error -y -i "/tmp/room-voice-$name.wav" -ar 16000 -ac 1 "src/room_voice/sounds/$name.wav" </dev/null
done
