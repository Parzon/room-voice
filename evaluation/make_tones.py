"""Make the soft tones of the room as WAV files. Any other WAV file under the same name does as well."""

from pathlib import Path

from room_voice.sound import to_wav, tones

FOLDER = Path(__file__).parent.parent / "src" / "room_voice" / "sounds" / "tones"
TONES = {
    "listening": tones([(660, 0.07), (880, 0.09)]),
    "again": tones([(880, 0.06)], 0.12),
    "sent": tones([(660, 0.05)], 0.12),
    "thinking": tones([(330, 0.12), (392, 0.16)], 0.06),
    "closed": tones([(440, 0.08)], 0.12),
    "news": tones([(880, 0.09), (660, 0.09), (880, 0.12)]),
    "trouble": tones([(330, 0.12), (262, 0.18)]),
    "muted": tones([(660, 0.07), (440, 0.09)]),
    "unmuted": tones([(440, 0.07), (660, 0.09)]),
}

if __name__ == "__main__":
    for name, sound in TONES.items():
        (FOLDER / f"{name}.wav").write_bytes(to_wav(sound))
