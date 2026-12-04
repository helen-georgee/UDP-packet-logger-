"""Core UDP Packet Logger server built directly on OS UDP datagram sockets."""

from __future__ import annotations

import errno
import socket
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .config import ServerConfig
from .logger_io import PacketLogWriter, PacketRecord


@dataclass
class ServerStats:
    """Live runtime counters for the UDP listener."""

    packets_received: int = 0
    total_bytes: int = 0
    acks_sent: int = 0
    ack_failures: int = 0


def format_socket_error(exc: OSError, host: str, port: int) -> str:
    """Convert low-level OS socket errors into clear, helpful messages."""
    err_no = getattr(exc, "errno", None)
    win_err = getattr(exc, "winerror", None)

    if err_no == errno.EADDRINUSE or win_err == 10048:
        return f"Port {port} on {host} is already in use by another program. Choose a different port."
    if err_no == errno.EACCES or win_err in (10013, 10049):
        return (
            f"Permission denied or invalid local address for {host}:{port}. "
            "Try a port above 1024 (e.g., 9999) or use 127.0.0.1."
        )
    if err_no == errno.EADDRNOTAVAIL:
        return f"Cannot bind to {host}: that IP address is not available on this computer."
    return f"Socket error on {host}:{port}: {exc}"


class UDPPacketLoggerServer:
    """Background UDP server that logs incoming packets and optionally sends ACKs.

    Architecture notes:
    - Uses `socket.AF_INET` + `socket.SOCK_DGRAM` (connectionless UDP).
    - Sets a 0.25s socket timeout so the background thread checks `_stop_event`
      regularly and exits cleanly without hanging on `recvfrom()`.
    - Thread-safe statistics and optional live callbacks for CLI / GUI updates.
    """

    def __init__(
        self,
        config: ServerConfig,
        on_packet: Callable[[PacketRecord], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        self.config = config.validate()
        self.on_packet = on_packet
        self.on_error = on_error

        self._socket: socket.socket | None = None
        self._writer: PacketLogWriter | None = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()

        self._stats = ServerStats()
        self._records: list[PacketRecord] = []
        self._bound_address: tuple[str, int] | None = None

    @property
    def is_running(self) -> bool:
        """Return True while the listener thread is active."""
        return self._thread is not None and self._thread.is_alive() and not self._stop_event.is_set()

    @property
    def bound_address(self) -> tuple[str, int] | None:
        """Return the active (ip, port) tuple, or None when stopped."""
        return self._bound_address

    @property
    def log_files(self) -> dict[str, Path]:
        """Return mapping of log format name to created file path."""
        return dict(self._writer.created_files) if self._writer else {}

    def get_stats(self) -> ServerStats:
        """Return a thread-safe snapshot of current packet counters."""
        with self._lock:
            return ServerStats(
                packets_received=self._stats.packets_received,
                total_bytes=self._stats.total_bytes,
                acks_sent=self._stats.acks_sent,
                ack_failures=self._stats.ack_failures,
            )

    def get_records(self) -> list[PacketRecord]:
        """Return a shallow copy of in-memory logged packet records."""
        with self._lock:
            return list(self._records)

    def update_ack_settings(self, ack_enabled: bool, ack_message: str | None = None) -> None:
        """Safely toggle ACK behavior at runtime while the server is running."""
        with self._lock:
            self.config.ack_enabled = bool(ack_enabled)
            if ack_message is not None:
                self.config.ack_message = ack_message
            self.config.validate()

    def start(self) -> None:
        """Open log files, bind the UDP socket, and start the listener thread."""
        if self.is_running:
            raise RuntimeError("Server is already running.")

        self.config.validate()
        self._stop_event.clear()

        # Open log files first so disk permission errors fail immediately before binding
        writer = PacketLogWriter(
            log_dir=self.config.log_dir,
            session_name=self.config.session_name,
            log_format=self.config.log_format,
        )

        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            # On Windows, SO_REUSEADDR lets two UDP sockets bind the same port simultaneously;
            # SO_EXCLUSIVEADDRUSE ensures port conflicts raise a clear error instead.
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((self.config.host, self.config.port))
            sock.settimeout(0.25)
        except OSError as exc:
            sock.close()
            writer.close()
            raise OSError(format_socket_error(exc, self.config.host, self.config.port)) from exc

        with self._lock:
            self._socket = sock
            self._writer = writer
            self._bound_address = sock.getsockname()
            self._stats = ServerStats()
            self._records.clear()

        self._thread = threading.Thread(target=self._listen_loop, name="UDPPacketLoggerLoop", daemon=True)
        self._thread.start()

    def _listen_loop(self) -> None:
        """Receive UDP datagrams until stop() is called."""
        assert self._socket is not None
        sock = self._socket

        while not self._stop_event.is_set():
            try:
                data, addr = sock.recvfrom(self.config.buffer_size)
            except socket.timeout:
                continue
            except OSError as exc:
                if self._stop_event.is_set():
                    break
                if self.on_error:
                    self.on_error(f"Receive error: {exc}")
                break

            with self._lock:
                self._stats.packets_received += 1
                self._stats.total_bytes += len(data)
                seq = self._stats.packets_received
                ack_enabled = self.config.ack_enabled
                ack_bytes = self.config.format_ack_payload(seq, len(data)) if ack_enabled else b""

            ack_sent = False
            ack_status = "Disabled"
            if ack_enabled:
                try:
                    sock.sendto(ack_bytes, addr)
                    ack_sent = True
                    ack_status = "Sent"
                    with self._lock:
                        self._stats.acks_sent += 1
                except OSError as exc:
                    ack_status = f"Failed ({exc})"
                    with self._lock:
                        self._stats.ack_failures += 1

            record = PacketRecord.from_datagram(
                seq=seq,
                data=data,
                addr=addr,
                ack_sent=ack_sent,
                ack_status=ack_status,
            )

            if self._writer is not None:
                try:
                    self._writer.write(record)
                except OSError as exc:
                    if self.on_error:
                        self.on_error(f"Log write error: {exc}")

            with self._lock:
                self._records.append(record)

            if self.on_packet:
                self.on_packet(record)

    def stop(self, timeout: float = 2.0) -> None:
        """Signal the listener thread to exit and release socket + log file handles."""
        self._stop_event.set()
        sock = self._socket
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)

        if self._writer is not None:
            self._writer.close()

        with self._lock:
            self._socket = None
            self._thread = None
            self._bound_address = None
