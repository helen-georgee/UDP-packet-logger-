"""Lightweight UDP client helper for sending test packets and receiving optional ACKs."""

from __future__ import annotations

import socket
import time
from dataclasses import dataclass

from .config import MAX_UDP_PAYLOAD_BYTES, validate_ip_address, validate_port


@dataclass
class SendResult:
    """Outcome of sending one UDP packet."""

    target_ip: str
    target_port: int
    bytes_sent: int
    ack_received: bool
    ack_payload: str | None
    rtt_ms: float | None
    note: str


def send_udp_packet(
    target_ip: str,
    target_port: int,
    payload: str | bytes,
    wait_for_ack: bool = True,
    timeout_sec: float = 1.0,
) -> SendResult:
    """Send a single UDP datagram and optionally wait for an ACK reply."""
    host = validate_ip_address(target_ip)
    port = validate_port(target_port)

    if isinstance(payload, str):
        data = payload.encode("utf-8")
    elif isinstance(payload, (bytes, bytearray)):
        data = bytes(payload)
    else:
        raise ValueError("Payload must be a text string or bytes.")

    if len(data) > MAX_UDP_PAYLOAD_BYTES:
        raise ValueError(
            f"Payload size ({len(data)} bytes) exceeds max UDP payload ({MAX_UDP_PAYLOAD_BYTES} bytes)."
        )
    if timeout_sec <= 0:
        raise ValueError("Timeout must be greater than 0 seconds.")

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout_sec)
    try:
        start = time.perf_counter()
        sent = sock.sendto(data, (host, port))

        if not wait_for_ack:
            return SendResult(
                target_ip=host,
                target_port=port,
                bytes_sent=sent,
                ack_received=False,
                ack_payload=None,
                rtt_ms=None,
                note="Packet sent (did not wait for ACK).",
            )

        try:
            reply, _ = sock.recvfrom(4096)
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            ack_text = reply.decode("utf-8", errors="replace")
            return SendResult(
                target_ip=host,
                target_port=port,
                bytes_sent=sent,
                ack_received=True,
                ack_payload=ack_text,
                rtt_ms=round(elapsed_ms, 2),
                note=f"ACK received in {elapsed_ms:.2f} ms",
            )
        except socket.timeout:
            return SendResult(
                target_ip=host,
                target_port=port,
                bytes_sent=sent,
                ack_received=False,
                ack_payload=None,
                rtt_ms=None,
                note="Packet sent, but no ACK arrived before timeout (ACK may be disabled or server stopped).",
            )
        except OSError as exc:
            return SendResult(
                target_ip=host,
                target_port=port,
                bytes_sent=sent,
                ack_received=False,
                ack_payload=None,
                rtt_ms=None,
                note=f"Packet sent, no listener responded ({exc}).",
            )
    finally:
        sock.close()
