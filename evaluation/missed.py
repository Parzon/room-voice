"""How often is a spoken "Hey Jarvis" missed, and do similar words wake the engine? Computer voices only.

usage: missed.py ENGINE CLIP_FOLDER NOISE_FOLDER RESULT_FILE     run (finished conditions are not repeated)
       missed.py report RESULT_FILE ENGINE=THRESHOLD...          per cent missed, and the similar words that woke it

CLIP_FOLDER holds WHAT-VOICE-SPEED.wav (see make_clips.py); NOISE_FOLDER holds one long recording per kind of noise.
"""

import json
import sys
import wave
from collections import defaultdict
from pathlib import Path

import numpy as np
from engines import RATE, Sound, scores
from false_alarms import read

WAKES = ("wake", "wakeq", "wakeb", "time", "server")
RATIOS = (10, 5, 0)
"""Speech above noise, in dB. 10 is a television in the next room, 0 is one as loud as the owner."""
SPEECH_LEVEL = -26.0
BEFORE_SECONDS, AFTER_SECONDS = 2.0, 1.0


def room_echo(random: np.random.Generator) -> np.ndarray:
    """An invented room: the straight sound, then an echo that dies away in 0.45 s and is as strong as it."""
    times = np.arange(int(0.45 * RATE)) / RATE
    tail = random.standard_normal(len(times)) * 10 ** (-3 * times / 0.45)
    tail[: int(0.003 * RATE)] = 0
    tail /= np.sqrt(np.sum(tail**2))
    tail[0] = 1.0
    return tail


def clip(path: Path) -> np.ndarray:
    with wave.open(str(path)) as file:
        return np.frombuffer(file.readframes(file.getnframes()), np.int16).astype(np.float64) / 32768


def scene(
    said: np.ndarray, noise: np.ndarray | None, ratio: float, far: bool, random: np.random.Generator
) -> Sound:
    if far:
        said = np.convolve(said, room_echo(random))
    said = said * 10 ** (SPEECH_LEVEL / 20) / np.sqrt(np.mean(said**2))
    before, after = int(BEFORE_SECONDS * RATE), int(AFTER_SECONDS * RATE)
    sound = np.concatenate([np.zeros(before), said, np.zeros(after)])
    if noise is not None:
        while True:  # films have silent places: take one where there is something to hear
            start = random.integers(0, len(noise) - len(sound))
            piece = noise[start : start + len(sound)].astype(np.float64)
            strength = np.sqrt(np.mean(piece**2))
            if strength > 100:
                break
        sound += piece * 10 ** ((SPEECH_LEVEL - ratio) / 20) / strength
    sound += random.standard_normal(len(sound)) * 10 ** (-70 / 20)
    return (np.clip(sound, -1, 1) * 32767).astype(np.int16)


def run(engine: str, clips: Path, noises: Path, target: Path) -> None:
    results = json.loads(target.read_text()) if target.exists() else {}
    recordings = {path.stem: read(path) for path in sorted(noises.iterdir())}
    conditions = [("near", "none", 0, False), ("far", "none", 0, True)]
    conditions += [("far", name, ratio, True) for name in recordings for ratio in RATIOS]
    for number, (place, name, ratio, far) in enumerate(conditions):
        key = f"{engine}|{place}|{name}|{ratio}"
        if key in results:
            continue
        random = np.random.default_rng(number)  # the same scenes for every engine
        found = {}
        for path in sorted(clips.glob("*.wav")):
            if name != "none" and path.name.split("-")[0] not in WAKES:
                continue
            sound = scene(clip(path), recordings.get(name), ratio, far, random)
            found[path.stem] = round(float(scores(engine, sound).max()), 4)
        results[key] = found
        part = target.with_suffix(".part")
        part.write_text(json.dumps(results))
        part.replace(target)


def report(target: Path, thresholds: dict[str, float]) -> None:
    for path in sorted(target.parent.glob(target.name)):
        similar: dict[str, list[bool]] = defaultdict(list)
        for key, found in json.loads(path.read_text()).items():
            engine, place, name, ratio = key.split("|")
            if engine not in thresholds:
                continue
            woke = {clip: score >= thresholds[engine] for clip, score in found.items()}
            wakes = [hit for clip, hit in woke.items() if clip.split("-")[0] in WAKES]
            indian = [
                hit for c, hit in woke.items() if c.split("-")[0] in WAKES and c.split("-")[1].startswith("h")
            ]
            words = f"{engine:13}{place:5}{name:12}{ratio if name != 'none' else '':>3}"
            print(
                f"{words}  missed {100 - 100 * np.mean(wakes):5.1f} % of {len(wakes)}"
                f"   Hindi voices {100 - 100 * np.mean(indian):5.1f} % of {len(indian)}"
            )
            for clip, hit in woke.items():
                if name == "none" and clip.split("-")[0] not in WAKES:
                    similar[f"{engine} {clip.split('-')[0]}"].append(hit)
        for words, hits in similar.items():
            print(f"  similar words: {words:24} woke {sum(hits)} of {len(hits)}")


if __name__ == "__main__":
    if sys.argv[1] == "report":
        chosen = dict(part.split("=") for part in sys.argv[3:])
        report(Path(sys.argv[2]), {name: float(value) for name, value in chosen.items()})
    else:
        run(sys.argv[1], *map(Path, sys.argv[2:5]))
