"""Tell systemd that the program is ready and alive. It starts the program again when it hears nothing for a minute."""

import os
import socket


def tell_systemd(message: str) -> None:
    """Send "READY=1" or "WATCHDOG=1". Does nothing when systemd did not ask for it."""
    address = os.environ.get("NOTIFY_SOCKET", "")
    if not address:
        return
    if address.startswith("@"):
        address = "\0" + address[1:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_CLOEXEC) as channel:
        try:
            channel.sendto(message.encode(), address)
        except OSError:
            return  # systemd is busy or gone; the next sign of life comes soon
