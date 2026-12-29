"""Does the room record the whole sentence, and how soon does it stop? With the real ears and computer voices.

usage: listening.py COMMAND_FOLDER NOISE_FOLDER [SCENE...]      needs cpu-voice for the words

COMMAND_FOLDER holds wake-VOICE.wav, aN-VOICE.wav and bN-VOICE.wav (the two halves of a sentence), wN-VOICE.wav (the
whole sentence) and otherN.wav (what a bystander says).
"""

import json
import re
import sys
import urllib.request
from collections import Counter
from datetime import time
from pathlib import Path

import numpy as np
from false_alarms import read
from missed import clip, room_echo

from room_voice.conversation import Ask, Conversation, Manner
from room_voice.ears import LocalEars
from room_voice.models import model_file
from room_voice.sound import BLOCK_BYTES, BLOCK_SECONDS, RATE, Sound, to_wav
from room_voice.utterance import Rules

SPEECH = 10 ** (-26 / 20)
VOICES = ("af_heart", "am_michael", "bf_emma", "bm_george", "hm_omega", "hf_alpha")
SENTENCES = 8


def silence(seconds: float) -> np.ndarray:
    return np.zeros(int(seconds * RATE))


def at_level(sound: np.ndarray, decibels: float) -> np.ndarray:
    return sound * SPEECH * 10 ** (decibels / 20) / np.sqrt(np.mean(sound**2))


def words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9 ]", "", text.lower().replace("-", " ")).split()


def transcribe(recording: bytes) -> list[str]:
    request = urllib.request.Request(
        "http://127.0.0.1:9961/transcribe", to_wav(Sound(RATE, recording)), {"Content-Type": "audio/wav"}
    )
    with urllib.request.urlopen(request, timeout=60) as answer:
        return words(json.load(answer)["text"])


def missing(wanted: list[str], heard: list[str]) -> int:
    return sum((Counter(wanted) - Counter(heard)).values())


class Test:
    """One kind of scene, played with every voice and sentence."""

    def __init__(self, commands: Path, noises: Path) -> None:
        self.commands = commands
        self.noises = {path.stem: read(path) / 32768 for path in noises.iterdir()}
        self.ears = LocalEars(model_file(), 0.5)  # this is not about the wake word
        self.texts: dict[str, list[str]] = {}

    def part(self, name: str) -> np.ndarray:
        return clip(self.commands / f"{name}.wav")

    def run(self, name: str, pause: float | None, noise: str, ratio: float, other: float | None) -> None:
        """`pause` between the halves (None: said in one go), `noise` that much below the owner, `other`: a bystander
        speaks from the owner's last word on, that many decibels quieter."""
        cut = lost = silent = extra = 0
        waits: list[float] = []
        random = np.random.default_rng(1)
        for voice in VOICES:
            for number in range(SENTENCES):
                whole = self.part(f"w{number}-{voice}")
                if pause is not None:
                    halves = self.part(f"a{number}-{voice}"), self.part(f"b{number}-{voice}")
                    whole = np.concatenate([halves[0], silence(pause), halves[1]])
                said = np.concatenate([self.part(f"wake-{voice}"), silence(0.35), whole])
                said = at_level(np.convolve(said, room_echo(random)), 0)
                before = silence(2)
                end = (len(before) + len(said)) / RATE - 0.45  # without the echo's tail
                sound = np.concatenate([before, said, silence(9)])
                if other is not None:
                    bystander = at_level(np.concatenate([self.part(f"other{n}") for n in range(3)]), -other)
                    first = int((end + 0.3) * RATE)
                    piece = bystander[: len(sound) - first]
                    sound[first : first + len(piece)] += piece
                if noise:
                    recording = self.noises[noise]
                    start = random.integers(0, len(recording) - len(sound))
                    piece = recording[start : start + len(sound)]
                    sound += at_level(piece, -ratio)
                sound += random.standard_normal(len(sound)) * 10 ** (-65 / 20)
                recording_bytes, at = self.listen(sound)
                if recording_bytes is None:
                    silent += 1
                    continue
                wanted = self.wanted(number)
                heard = transcribe(recording_bytes)
                gone = missing(wanted, heard)
                cut += at < end
                lost += gone > len(wanted) / 4
                extra += len(heard) > len(wanted) + 3
                waits.append(at - end)
        count = len(VOICES) * SENTENCES
        middle, slow = np.percentile(waits, [50, 90]) if waits else (0, 0)
        print(
            f"{name:34} not woken {silent:2}  cut off {cut:2}  words lost {lost:2}  others' words {extra:2}  of {count}"
            f"   stops after {middle:4.1f} s (90 %: {slow:4.1f} s)",
            flush=True,
        )

    def wanted(self, number: int) -> list[str]:
        """What the recogniser makes of the clean sentence, so that only the room's mistakes count."""
        key = f"w{number}-af_heart"
        if key not in self.texts:
            samples = (np.clip(self.part(key), -1, 1) * 32767).astype("<i2").tobytes()
            self.texts[key] = transcribe(samples)
        return self.texts[key]

    def listen(self, sound: np.ndarray) -> tuple[bytes | None, float]:
        samples = (np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes()
        conversation = Conversation(self.ears, Manner(rules=Rules()))
        self.ears.forget()
        for start in range(0, len(samples) - BLOCK_BYTES, BLOCK_BYTES):
            for order in conversation.hear(samples[start : start + BLOCK_BYTES], time(12), None):
                if isinstance(order, Ask):
                    return order.recording, start / BLOCK_BYTES * BLOCK_SECONDS
        return None, 0.0


SCENES: dict[str, tuple[float | None, str, float, float | None]] = {
    "quiet room": (None, "", 0, None),
    "pause of 0.5 s": (0.5, "", 0, None),
    "pause of 0.8 s": (0.8, "", 0, None),
    "pause of 1.2 s": (1.2, "", 0, None),
    "kitchen, 10 dB below": (None, "kitchen", 10, None),
    "kitchen, 10 dB, pause of 0.5 s": (0.5, "kitchen", 10, None),
    "film, 20 dB below": (None, "film", 20, None),
    "film, 15 dB below": (None, "film", 15, None),
    "film, 10 dB below": (None, "film", 10, None),
    "bystander, 18 dB below": (None, "", 0, 18),
    "bystander, 12 dB below": (None, "", 0, 12),
    "bystander, 6 dB below": (None, "", 0, 6),
}

if __name__ == "__main__":
    test = Test(Path(sys.argv[1]), Path(sys.argv[2]))
    for scene in sys.argv[3:] or SCENES:
        test.run(scene, *SCENES[scene])
