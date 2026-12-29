"""What was said while the server could not be reached, until it can be sent. In memory only: no sound on the disk."""

from collections import deque
from dataclasses import dataclass

from room_voice.conversation import Ask

LONGEST_SECONDS = 600.0
"""Nobody wants the answer to a question that is older than ten minutes."""
MOST_RECORDINGS = 5


@dataclass(frozen=True)
class Recording:
    """A recording on its way. `key` is its name for ever, `made_at` when it was complete, in seconds of the clock."""

    ask: Ask
    key: str
    made_at: float


class Kept:
    """The recordings that wait, oldest first."""

    def __init__(self) -> None:
        self._waiting: deque[Recording] = deque(maxlen=MOST_RECORDINGS)

    def __len__(self) -> int:
        return len(self._waiting)

    def add(self, recording: Recording) -> None:
        """Keep one. When there are too many, the oldest goes."""
        self._waiting.append(recording)

    def put_back(self, recording: Recording) -> None:
        """It could not be sent this time either; it stays the first."""
        if len(self._waiting) < MOST_RECORDINGS:
            self._waiting.appendleft(recording)

    def take(self, now: float) -> Recording | None:
        """The oldest one that is still worth sending."""
        while self._waiting:
            recording = self._waiting.popleft()
            if now - recording.made_at < LONGEST_SECONDS:
                return recording
        return None

    def clear(self) -> None:
        """Throw everything away."""
        self._waiting.clear()
