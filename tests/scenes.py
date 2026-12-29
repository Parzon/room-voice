"""Pretend ears and blocks for tests: a block says by its first sample what it is."""

from datetime import time

from room_voice.conversation import Conversation, Manner, Order
from room_voice.sound import BLOCK_SAMPLES, BLOCK_SECONDS

NOON = time(12, 0)


def block(kind: str, loudness: int = 3000) -> bytes:
    """One block: "silence", "speech" or "wake"."""
    mark = {"silence": 0, "speech": 1, "wake": 2}[kind]
    strength = 10 if kind == "silence" else loudness
    samples = [mark] + [strength if n % 2 else -strength for n in range(BLOCK_SAMPLES - 1)]
    return b"".join(sample.to_bytes(2, "little", signed=True) for sample in samples)


class MarkedEars:
    """Hears what `block` has written into the first sample."""

    def __init__(self) -> None:
        self.asked_for_speech = 0

    def wakes(self, samples: bytes) -> bool:
        return samples[0] == 2

    def speech(self, samples: bytes) -> float:
        self.asked_for_speech += 1
        return 0.9 if samples[0] in (1, 2) else 0.1

    def forget(self) -> None:
        pass


class Scene:
    """A conversation that is given seconds instead of blocks."""

    def __init__(self, manner: Manner | None = None) -> None:
        self.ears = MarkedEars()
        self.conversation = Conversation(self.ears, manner or Manner())
        self.clock = NOON

    @property
    def state(self) -> str:
        return self.conversation.state

    def hear(
        self,
        kind: str,
        seconds: float = BLOCK_SECONDS,
        loudness: int = 3000,
        on_air: str | None = None,
        tone: bool = False,
    ) -> list[Order]:
        """Let the room hear something, and collect the orders."""
        orders: list[Order] = []
        for _ in range(max(1, round(seconds / BLOCK_SECONDS))):
            orders += self.conversation.hear(block(kind, loudness), self.clock, on_air, tone)
        return orders

    def ask_something(self) -> list[Order]:
        """Wake word, a sentence, silence."""
        return self.hear("wake") + self.hear("speech", 1.5) + self.hear("silence", 1.2)
