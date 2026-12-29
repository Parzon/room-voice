"""Hours in which the room does not begin to speak by itself."""

from dataclasses import dataclass
from datetime import time


@dataclass(frozen=True)
class QuietHours:
    """From `start` until just before `end`, by the clock on the wall. May go past midnight. Equal times: never."""

    start: time
    end: time

    def include(self, now: time) -> bool:
        """Whether `now` lies in the quiet hours."""
        if self.start <= self.end:
            return self.start <= now < self.end
        return now >= self.start or now < self.end
