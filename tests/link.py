"""A bad link between the room and the server: a proxy that delays, narrows and cuts."""

import contextlib
import socket
import threading
import time


class Link:
    """Passes connections on to `port`.

    delay            seconds that everything needs, each way
    bytes_a_second   how much fits from the room to the server; 0 is no limit
    cut_after        the connection breaks when so many bytes went to the server, once
    """

    def __init__(
        self, port: int, delay: float = 0.0, bytes_a_second: int = 0, cut_after: int | None = None
    ) -> None:
        self.delay, self.bytes_a_second, self.cut_after = delay, bytes_a_second, cut_after
        self._target = port
        self._pairs: list[tuple[socket.socket, socket.socket]] = []
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.port = self._listener.getsockname()[1]
        self.address = f"http://127.0.0.1:{self.port}"
        self.connections = 0
        threading.Thread(target=self._accept, args=(self._listener,), daemon=True).start()

    def __enter__(self) -> "Link":
        return self

    def __exit__(self, *_: object) -> None:
        self.go_down()

    def break_all(self) -> None:
        """Every open connection breaks."""
        pairs, self._pairs = self._pairs, []
        for pair in pairs:
            for end in pair:
                with contextlib.suppress(OSError):
                    end.shutdown(socket.SHUT_RDWR)

    def go_down(self) -> None:
        """No connection any more, until `come_back`."""
        with contextlib.suppress(OSError):
            self._listener.shutdown(socket.SHUT_RDWR)
        self._listener.close()
        self.break_all()

    def come_back(self) -> None:
        """The link is there again."""
        self._listener = socket.create_server(("127.0.0.1", self.port))
        threading.Thread(target=self._accept, args=(self._listener,), daemon=True).start()

    def _accept(self, listener: socket.socket) -> None:
        while True:
            try:
                room, _ = listener.accept()
            except OSError:
                return
            self.connections += 1
            try:
                server = socket.create_connection(("127.0.0.1", self._target))
            except OSError:
                room.close()
                continue
            self._pairs.append((room, server))
            threading.Thread(target=self._pass_on, args=(room, server, True), daemon=True).start()
            threading.Thread(target=self._pass_on, args=(server, room, False), daemon=True).start()

    def _pass_on(self, start: socket.socket, end: socket.socket, is_upload: bool) -> None:
        """Reads at once and hands on after the delay, so that a long delay does not narrow the link."""
        waiting: list[tuple[float, bytes]] = []
        ready = threading.Condition()

        def hand_on() -> None:
            while True:
                with ready:
                    while not waiting:
                        ready.wait()
                    due, data = waiting.pop(0)
                time.sleep(max(0.0, due - time.monotonic()))
                with contextlib.suppress(OSError):
                    if not data:
                        end.shutdown(socket.SHUT_WR)
                        return
                    end.sendall(data)

        threading.Thread(target=hand_on, daemon=True).start()
        data = b"-"
        while data:
            try:
                data = start.recv(1400)
            except OSError:
                data = b""
            if is_upload and self._is_cut(len(data)):
                self.break_all()
                return
            if is_upload and self.bytes_a_second:
                time.sleep(len(data) / self.bytes_a_second)
            with ready:
                waiting.append((time.monotonic() + self.delay, data))
                ready.notify()

    def _is_cut(self, count: int) -> bool:
        if self.cut_after is None:
            return False
        self.cut_after -= count
        if self.cut_after > 0:
            return False
        self.cut_after = None
        return True
