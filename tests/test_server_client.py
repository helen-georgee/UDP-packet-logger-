"""Integration tests using real OS UDP sockets over localhost."""

from __future__ import annotations

import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from udp_logger.client import send_udp_packet
from udp_logger.config import ServerConfig
from udp_logger.server import UDPPacketLoggerServer


def _find_free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class TestUDPServerAndClient(unittest.TestCase):
    def test_logs_packets_and_sends_ack(self) -> None:
        port = _find_free_udp_port()
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ServerConfig(
                host="127.0.0.1",
                port=port,
                ack_enabled=True,
                ack_message="ACK #{seq} ({bytes}B)",
                log_dir=tmp,
                log_format="all",
            )
            server = UDPPacketLoggerServer(cfg)
            server.start()
            try:
                res1 = send_udp_packet("127.0.0.1", port, "Hello World", wait_for_ack=True, timeout_sec=1.0)
                self.assertEqual(res1.bytes_sent, 11)
                self.assertTrue(res1.ack_received)
                self.assertEqual(res1.ack_payload, "ACK #1 (11B)")

                # Edge case: 0-byte empty UDP datagram + UTF-8 multibyte datagram
                res2 = send_udp_packet("127.0.0.1", port, b"", wait_for_ack=True, timeout_sec=1.0)
                self.assertEqual(res2.bytes_sent, 0)
                self.assertEqual(res2.ack_payload, "ACK #2 (0B)")

                res3 = send_udp_packet("127.0.0.1", port, "Café 20°C", wait_for_ack=True, timeout_sec=1.0)
                self.assertTrue(res3.ack_received)

                time.sleep(0.05)
                stats = server.get_stats()
                self.assertEqual(stats.packets_received, 3)
                self.assertEqual(stats.acks_sent, 3)
                self.assertEqual(stats.total_bytes, 11 + 0 + len("Café 20°C".encode("utf-8")))

                records = server.get_records()
                self.assertEqual(len(records), 3)
                self.assertEqual(records[0].source_ip, "127.0.0.1")
                self.assertEqual(records[0].payload_length, 11)
                self.assertEqual(records[1].payload_preview, "<empty packet>")
            finally:
                server.stop()

            self.assertTrue(server.log_files["csv"].exists())
            self.assertIn("Hello World", server.log_files["csv"].read_text(encoding="utf-8"))

    def test_no_ack_mode_and_runtime_toggle(self) -> None:
        port = _find_free_udp_port()
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ServerConfig(host="127.0.0.1", port=port, ack_enabled=False, log_dir=tmp, log_format="csv")
            server = UDPPacketLoggerServer(cfg)
            server.start()
            try:
                res1 = send_udp_packet("127.0.0.1", port, "Ping", wait_for_ack=True, timeout_sec=0.25)
                self.assertFalse(res1.ack_received)

                # Toggle ACK ON live while server is running
                server.update_ack_settings(True, "LIVE_ACK_{seq}")
                res2 = send_udp_packet("127.0.0.1", port, "Ping2", wait_for_ack=True, timeout_sec=1.0)
                self.assertTrue(res2.ack_received)
                self.assertEqual(res2.ack_payload, "LIVE_ACK_2")
            finally:
                server.stop()

    def test_port_already_in_use_gives_clear_error(self) -> None:
        port = _find_free_udp_port()
        with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
            s1 = UDPPacketLoggerServer(ServerConfig(host="127.0.0.1", port=port, log_dir=tmp1, log_format="text"))
            s2 = UDPPacketLoggerServer(ServerConfig(host="127.0.0.1", port=port, log_dir=tmp2, log_format="text"))
            s1.start()
            try:
                with self.assertRaises(OSError) as ctx:
                    s2.start()
                self.assertIn("already in use", str(ctx.exception).lower())
            finally:
                s2.stop()
                s1.stop()


if __name__ == "__main__":
    unittest.main()
