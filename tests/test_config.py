"""Unit tests for configuration loading and validation."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from udp_logger.config import ConfigValidationError, ServerConfig


class TestServerConfig(unittest.TestCase):
    def test_default_config_is_valid(self) -> None:
        cfg = ServerConfig().validate()
        self.assertEqual(cfg.host, "127.0.0.1")
        self.assertEqual(cfg.port, 9999)
        self.assertTrue(cfg.ack_enabled)

    def test_localhost_normalizes_to_loopback(self) -> None:
        cfg = ServerConfig(host="localhost").validate()
        self.assertEqual(cfg.host, "127.0.0.1")

    def test_invalid_port_raises(self) -> None:
        for bad_port in (0, -5, 65536, "abc", True):
            with self.subTest(port=bad_port):
                with self.assertRaises(ConfigValidationError):
                    ServerConfig(port=bad_port).validate()  # type: ignore[arg-type]

    def test_invalid_ip_raises(self) -> None:
        for bad_ip in ("", "999.999.1.1", "not_an_ip", "::1"):
            with self.subTest(ip=bad_ip):
                with self.assertRaises(ConfigValidationError):
                    ServerConfig(host=bad_ip).validate()

    def test_invalid_buffer_size_raises(self) -> None:
        for bad_buf in (0, -1, 70000, "big"):
            with self.subTest(buffer_size=bad_buf):
                with self.assertRaises(ConfigValidationError):
                    ServerConfig(buffer_size=bad_buf).validate()  # type: ignore[arg-type]

    def test_empty_ack_message_when_ack_enabled_raises(self) -> None:
        with self.assertRaises(ConfigValidationError):
            ServerConfig(ack_enabled=True, ack_message="   ").validate()

    def test_json_round_trip_and_malformed_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "cfg.json"
            original = ServerConfig(host="0.0.0.0", port=10500, ack_enabled=False, log_format="csv")
            original.save_json_file(cfg_path)

            loaded = ServerConfig.from_json_file(cfg_path)
            self.assertEqual(loaded.host, "0.0.0.0")
            self.assertEqual(loaded.port, 10500)
            self.assertFalse(loaded.ack_enabled)
            self.assertEqual(loaded.log_format, "csv")

            bad_path = Path(tmp) / "bad.json"
            bad_path.write_text("{not valid json", encoding="utf-8")
            with self.assertRaises(ConfigValidationError):
                ServerConfig.from_json_file(bad_path)

            missing_path = Path(tmp) / "missing.json"
            with self.assertRaises(FileNotFoundError):
                ServerConfig.from_json_file(missing_path)

            # Verify valid JSON root check
            list_path = Path(tmp) / "list.json"
            list_path.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
            with self.assertRaises(ConfigValidationError):
                ServerConfig.from_json_file(list_path)


if __name__ == "__main__":
    unittest.main()
