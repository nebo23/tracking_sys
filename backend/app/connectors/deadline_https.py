"""HTTPS requests bounded by one deadline (B1.2 merge review R053-01).

http.client gives a connection one timeout, and a socket timeout bounds each wait on its own:
connecting, the TLS handshake and every read of the status line, the headers and a chunked
answer's framing and trailer could each wait that long again. A server that sends a byte just
before each wait ends would hold a request far beyond its limit. A DeadlineConnection takes
instead a function that returns the seconds left of the request's deadline, raising once none
are, and waits at most that long at every step. The WooCommerce and Salla clients use it.
"""

import functools
import http.client
import io
import socket
import ssl
from collections.abc import Callable
from typing import Any


class DeadlineReader(io.RawIOBase):
    """The bytes of an answer, each read waiting at most for what is left of the deadline.

    http.client reads the status line, the headers and a chunked answer's framing and trailer
    a line at a time, each line in as many reads as its bytes take, so the socket's timeout is
    set again before every read.
    """

    def __init__(self, raw: io.RawIOBase, sock: socket.socket, left: Callable[[], float]) -> None:
        super().__init__()
        self._raw, self._sock, self._left = raw, sock, left

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int | None:
        self._sock.settimeout(self._left())
        return self._raw.readinto(buffer)

    def close(self) -> None:
        if not self.closed:
            self._raw.close()
        super().close()


class DeadlineResponse(http.client.HTTPResponse):
    def __init__(self, sock: Any, *args: Any, left: Callable[[], float], **kwargs: Any) -> None:
        super().__init__(sock, *args, **kwargs)
        # Nothing has been read yet: the socket's reader moves under the deadline as it is.
        self.fp = io.BufferedReader(DeadlineReader(self.fp.detach(), sock, left))


class DeadlineConnection(http.client.HTTPSConnection):
    """An HTTPS connection verified against host, whose every step waits only for the time left.

    address is where the connection goes: an address checked beforehand (WooCommerce), a
    loopback address in tests, or host itself when it is None. left gives the seconds left of
    the request's deadline: connecting, the TLS handshake and each read of the answer wait at
    most that long. Sending the request waits at most for what the handshake left, since
    sendall's timeout bounds the whole send.
    """

    def __init__(
        self,
        host: str,
        port: int,
        left: Callable[[], float],
        context: ssl.SSLContext,
        *,
        address: str | None = None,
    ) -> None:
        super().__init__(host, port, timeout=left(), context=context)
        self._address, self._left = address or host, left
        self.response_class = functools.partial(DeadlineResponse, left=left)

    def connect(self) -> None:
        raw = socket.create_connection((self._address, self.port), self._left())
        try:
            raw.settimeout(self._left())
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
            self.sock.settimeout(self._left())
        except BaseException:
            raw.close()
            raise
