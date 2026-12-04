"""Unit tests for PacketRecord decoding and PacketLogWriter file outputs."""

from __future__ import annotations

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from udp_logger.logger_io import PacketLogWriter, PacketRecord, decode_payload_preview


class TestLoggerIO(unittest.TestCase):
    def test_decode_empty_utf8_and_binary_payloads(self) -> None:
        self.assertEqual(decode_payload_preview(b""), ("<empty packet>", ""))

        txt, hx = decode_payload_preview(b"Hi!")
        self.assertEqual(txt, "Hi!")
        self.assertEqual(hx, "48 69 21")

        bin_txt, bin_hx = decode_payload_preview(bytes([0xFF, 0xFE, 0x00, 0x01]))
        self.assertIn("binary data: 4 bytes", bin_txt)
        self.assertEqual(bin_hx, "ff fe 00 01")

    def test_writes_csv_jsonl_and_text_logs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            writer = PacketLogWriter(log_dir=tmp, session_name="unit_test", log_format="all")
            try:
                rec1 = PacketRecord.from_datagram(
                    seq=1,
                    data=b'hello, "world"',
                    addr=("127.0.0.1", 55001),
                    ack_sent=True,
                    ack_status="Sent",
                )
                rec2 = PacketRecord.from_datagram(
                    seq=2,
                    data=b"\xff\x00\xab",
                    addr=("127.0.0.1", 55002),
                    ack_sent=False,
                    ack_status="Disabled",
                )
                writer.write(rec1)
                writer.write(rec2)
            finally:
                writer.close()

            with writer.created_files["csv"].open("r", encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["source_ip"], "127.0.0.1")
            self.assertEqual(rows[0]["payload_length"], "14")
            self.assertEqual(rows[1]["payload_length"], "3")

            jsonl_lines = writer.created_files["jsonl"].read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(jsonl_lines), 2)
            parsed = json.loads(jsonl_lines[0])
            self.assertEqual(parsed["seq"], 1)
            self.assertEqual(parsed["source_port"], 55001)

            log_text = writer.created_files["text"].read_text(encoding="utf-8")
            self.assertIn("[#0001]", log_text)
            self.assertIn("14 bytes", log_text)
            self.assertIn("[#0002]", log_text)

    def test_invalid_log_path_raises_oserror(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Create a regular file, then try to use it as a log directory
            blocker_file = Path(tmp) / "not_a_directory"
            blocker_file.write_text("blocker", encoding="utf-8")
            with self.assertRaises(OSError):
                PacketLogWriter(log_dir=blocker_file, log_format="csv")


if __name__ == "__main__":
    unittest.main()
