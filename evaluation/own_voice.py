"""How well does the wake word hear one real person? For recordings of the owner, before and after any training.

usage: own_voice.py FOLDER

FOLDER/calls/   recordings in which "Hey Jarvis" is said several times with a pause of two seconds or more. The name
                says how often and how: 10-from-3-metres.m4a, 10-whispered.m4a, 20-while-the-tv-runs.m4a
FOLDER/talk/    ordinary talk of the same person without the wake word, the longer the better
Any format that ffmpeg reads. Nothing is changed, copied or sent; keep the folder outside of every repository.
"""

import re
import sys
from pathlib import Path

import numpy as np
from engines import RATE, STEP, scores
from false_alarms import alarms, read

THRESHOLDS = (0.2, 0.3, 0.4, 0.5, 0.6, 0.7)
USED = 0.5


def recordings(folder: Path) -> list[Path]:
    return sorted(path for path in folder.glob("*") if path.is_file() and not path.name.startswith("."))


def main(folder: Path) -> int:
    calls, talk = recordings(folder / "calls"), recordings(folder / "talk")
    unnamed = [path.name for path in calls if not re.match(r"\d+", path.name)]
    if not calls or unnamed:
        print(
            f"Each file in {folder / 'calls'} must begin with the number of calls in it. Not so: {unnamed or 'no file'}"
        )
        return 2
    heading = "".join(f"{threshold:>7}" for threshold in THRESHOLDS)
    print(f"{'heard, at each threshold':42}{heading}   (used: {USED})")
    totals, wanted = np.zeros(len(THRESHOLDS), int), 0
    for path in calls:
        said = int(re.match(r"\d+", path.name)[0])  # type: ignore[index]
        found = scores("room_voice", read(path))
        heard = [min(alarms(found, threshold), said) for threshold in THRESHOLDS]
        totals += heard
        wanted += said
        print(f"{path.stem[:36]:36} of {said:2} " + "".join(f"{count:7}" for count in heard))
    print(f"{'all':36} of {wanted:2} " + "".join(f"{count:7}" for count in totals))
    hours, woke = 0.0, np.zeros(len(THRESHOLDS), int)
    for path in talk:
        found = scores("room_voice", read(path))
        hours += len(found) * STEP / RATE / 3600
        woke += [alarms(found, threshold) for threshold in THRESHOLDS]
    if talk:
        print(f"{f'false alarms in {hours:.1f} h of talk':42}" + "".join(f"{count:7}" for count in woke))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])) if len(sys.argv) == 2 else __doc__)
