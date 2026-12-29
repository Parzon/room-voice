"""Score hours of free recorded speech with every engine. Run again after a stop: finished files are not repeated.

usage: false_alarms.py ENGINE SOUND_FOLDER RESULT_FOLDER     score everything
       false_alarms.py report RESULT_FOLDER                  count the alarms at several thresholds

SOUND_FOLDER holds one folder for each kind of sound (books, films, meetings); any format that ffmpeg reads.
"""

import os
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from engines import ENGINES, RATE, STEP, Sound, scores

LEVEL = -26.0
"""Every file is brought to this level (dBFS, whole file), about what a room microphone with automatic gain gives."""
QUIET_AFTER_ALARM = 25
"""Steps (2 s) after an alarm in which another one is the same alarm."""
THRESHOLDS = (0.3, 0.5, 0.7, 0.8, 0.9, 0.95, 0.97, 0.99, 0.995)


def read(path: Path) -> Sound:
    """The file as 16 kHz mono at LEVEL."""
    command = ["ffmpeg", "-v", "error", "-i", str(path), "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-"]
    sound = np.frombuffer(subprocess.run(command, capture_output=True, check=True).stdout, np.int16)
    loud = sound.astype(np.float32) / 32768
    gain = 10 ** (LEVEL / 20) / max(float(np.sqrt(np.mean(loud**2))), 1e-6)
    return (np.clip(loud * gain, -1, 1) * 32767).astype(np.int16)


def alarms(found: np.ndarray, threshold: float) -> int:
    """How often the engine would have woken up."""
    count, last = 0, -QUIET_AFTER_ALARM
    for step in np.flatnonzero(found >= threshold):
        if step - last >= QUIET_AFTER_ALARM:
            count, last = count + 1, step
    return count


def score_all(engine: str, sounds: Path, results: Path) -> None:
    for path in sorted(p for p in sounds.rglob("*") if p.is_file()):
        kind = path.relative_to(sounds).parts[0]
        target = results / engine / f"{kind}--{path.stem}.npy"
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(".part")
        with part.open("wb") as file:
            np.save(file, scores(engine, read(path)))
        os.replace(part, target)


def report(results: Path) -> None:
    print("alarms per hour at each threshold")
    print(f"{'engine':13}{'kind':10}{'hours':>6}  " + "".join(f"{t:>8}" for t in THRESHOLDS))
    for engine in ENGINES:
        kinds: dict[str, list[np.ndarray]] = defaultdict(list)
        for path in sorted((results / engine).glob("*.npy")):
            kinds[path.name.split("--")[0]].append(np.load(path))
        everything = [found for group in kinds.values() for found in group]
        for kind, group in [*kinds.items(), ("all", everything)]:
            hours = sum(map(len, group)) * STEP / RATE / 3600
            rates = [sum(alarms(found, t) for found in group) / max(hours, 1e-9) for t in THRESHOLDS]
            print(f"{engine:13}{kind:10}{hours:6.1f}  " + "".join(f"{rate:8.2f}" for rate in rates))


if __name__ == "__main__":
    if sys.argv[1] == "report":
        report(Path(sys.argv[2]))
    else:
        score_all(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
