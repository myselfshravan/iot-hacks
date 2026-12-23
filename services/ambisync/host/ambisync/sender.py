"""UDP sender: resolve once, fire and forget, never crash on network errors."""

from __future__ import annotations

import logging
import socket
import time

import numpy as np

from . import WLED_PORT
from .protocol import DEFAULT_TIMEOUT_S, encode

log = logging.getLogger("ambisync.sender")


class UdpSender:
    RESOLVE_RETRY_S = 5.0
    ERROR_LOG_INTERVAL_S = 5.0

    def __init__(self, host: str, port: int = WLED_PORT, timeout: int = DEFAULT_TIMEOUT_S):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addr: tuple[str, int] | None = None
        self._next_resolve = 0.0
        self._last_err_log = 0.0
        self.errors = 0
        self.sent = 0
        self._resolve()

    def _resolve(self) -> None:
        now = time.monotonic()
        if now < self._next_resolve:
            return
        try:
            info = socket.getaddrinfo(self.host, self.port, socket.AF_INET, socket.SOCK_DGRAM)
            self.addr = info[0][4]
            log.info("sending to %s:%d (%s)", self.host, self.port, self.addr[0])
        except OSError as e:
            self.addr = None
            self._next_resolve = now + self.RESOLVE_RETRY_S
            self._error(f"cannot resolve {self.host}: {e}")

    def _error(self, msg: str) -> None:
        self.errors += 1
        now = time.monotonic()
        if now - self._last_err_log >= self.ERROR_LOG_INTERVAL_S:
            self._last_err_log = now
            log.warning("%s (errors so far: %d)", msg, self.errors)

    def send(self, colors: np.ndarray) -> bool:
        if self.addr is None:
            self._resolve()
            if self.addr is None:
                return False
        ok = True
        for pkt in encode(colors, self.timeout):
            try:
                self.sock.sendto(pkt, self.addr)
                self.sent += 1
            except OSError as e:
                ok = False
                self._error(f"send to {self.addr[0]}:{self.port} failed: {e}")
        return ok

    def blackout(self, count: int) -> None:
        """Turn the strip off at once instead of waiting for the firmware timeout."""
        black = np.zeros((count, 3), dtype=np.uint8)
        for _ in range(2):  # UDP may drop one
            self.send(black)

    def close(self) -> None:
        self.sock.close()
