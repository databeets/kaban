"""A clock on a whole exchange, not on each read.

A socket timeout restarts at every byte, so a server that sends one byte a
second would never time out. The watchdog shuts the socket down when the time
is up, which ends any read in progress; callers then check `expired`.
"""

import contextlib
import socket
import threading


class Watchdog:
    def __init__(self, sock: socket.socket, seconds: float) -> None:
        self.expired = False
        self._sock = sock
        self._timer = threading.Timer(max(seconds, 0.001), self._fire)
        self._timer.daemon = True
        self._timer.start()

    def _fire(self) -> None:
        self.expired = True
        with contextlib.suppress(OSError):  # already closed: nothing to end
            self._sock.shutdown(socket.SHUT_RDWR)

    def cancel(self) -> None:
        self._timer.cancel()
