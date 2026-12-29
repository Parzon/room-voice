"""How long from the end of a recording to the first sound, over a slow link? Against an orchestrator on this machine.

usage: slow_link.py RECORDING.wav [ADDRESS]
"""

import http.client
import secrets
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tests"))

from link import Link

from room_voice.answering import Answering, Interruption, Mouth
from room_voice.conversation import Ask
from room_voice.kept import Recording
from room_voice.orchestrator import Orchestrator
from room_voice.packing import pack
from room_voice.sound import from_wav, to_wav

TIMES = 5
NAME = "room-voice-test"


class ThroughLink(Orchestrator):
    """Speaks to the orchestrator at its own address, but through the slow link."""

    link: Link
    keeps_connections = True

    def _connect(self) -> http.client.HTTPConnection:
        connection = http.client.HTTPConnection("127.0.0.1", self.link.port, timeout=5)
        connection.connect()
        time.sleep(2 * self.link.delay)  # the handshake: the link only delays what is sent after it
        return connection

    def _put_back(self, connection: http.client.HTTPConnection) -> None:
        if self.keeps_connections:
            super()._put_back(connection)
        else:
            connection.close()


def measure(recording: bytes, address: str, delay: float, rate: int, small: bool, keeps: bool) -> list[float]:
    firsts = []
    port = int(address.rsplit(":", 1)[1])
    for _ in range(TIMES):
        with Link(port, delay, rate) as link:
            orchestrator = ThroughLink(address, NAME, f"{NAME}-{secrets.token_hex(4)}")
            orchestrator.link, orchestrator.keeps_connections = link, keeps
            if keeps:
                orchestrator.get_ready()  # as after the wake word
            heard: list[float] = []

            def play(*_: object, heard: list[float] = heard) -> bool:
                heard.append(time.monotonic())
                return True

            mouth = Mouth(play, lambda call: None, lambda *_: None)
            packed = pack if small else lambda sound: (to_wav(sound), "audio/wav")
            began = time.monotonic()
            Answering(orchestrator, mouth, packed=packed).ask(
                Recording(Ask(recording, 1.0), secrets.token_hex(16), began), Interruption()
            )
            firsts.append(heard[0] - began)
    return firsts


if __name__ == "__main__":
    sound = from_wav(Path(sys.argv[1]).read_bytes())
    where = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:9960"
    pack(sound)  # loads the library
    print(f"recording of {sound.seconds:.1f} s; seconds to the first sound, middle of {TIMES} (slowest)")
    for delay, rate in ((0, 0), (0.025, 625_000), (0.075, 625_000), (0.075, 125_000)):
        for small, keeps in ((False, False), (False, True), (True, True)):
            times = measure(sound.samples, where, delay, rate, small, keeps)
            print(
                f"there and back {delay * 2000:3.0f} ms, up {rate * 8 / 1e6:3.0f} Mbit/s, "
                f"{'Vorbis' if small else 'WAV   ':4} {'open connection' if keeps else 'new connections'}: "
                f"{statistics.median(times):.2f} ({max(times):.2f})",
                flush=True,
            )
