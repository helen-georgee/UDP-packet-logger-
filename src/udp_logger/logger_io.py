"""Structured disk logging for received UDP packets (CSV, JSONL, and plain text)."""

from __future__ import annotations

import csv
import json
import threading
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import TextIO


def decode_payload_preview(data: bytes, max_chars: int = 120) -> tuple[str, str]:
    """Decode raw packet bytes into a safe readable preview and hex string.

    Returns:
        (text_preview, hex_preview)
    """
    if not data:
        return ("<empty packet>", "")

    hex_str = data[:64].hex(" ")
    if len(data) > 64:
        hex_str += " ..."

    try:
        decoded = data.decode("utf-8")
        # Replace control characters so log lines remain single-line and readable
        printable = "".join(ch if ch.isprintable() or ch == " " else f"\\x{ord(ch):02x}" for ch in decoded)
        if len(printable) > max_chars:
            printable = printable[:max_chars] + "..."
        return (printable, hex_str)
    except UnicodeDecodeError:
        return (f"<binary data: {len(data)} bytes>", hex_str)


@dataclass
class PacketRecord:
    """Represents one logged UDP datagram and its acknowledgement outcome."""

    seq: int
    timestamp: str
    source_ip: str
    source_port: int
    payload_length: int
    ack_sent: bool
    ack_status: str
    payload_preview: str
    payload_hex: str
    raw_bytes: bytes

    @classmethod
    def from_datagram(
        cls,
        seq: int,
        data: bytes,
        addr: tuple[str, int],
        ack_sent: bool,
        ack_status: str,
        timestamp: str | None = None,
    ) -> "PacketRecord":
        """Build a PacketRecord from raw socket recvfrom() output."""
        ts = timestamp or datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        preview, hex_preview = decode_payload_preview(data)
        return cls(
            seq=seq,
            timestamp=ts,
            source_ip=addr[0],
            source_port=addr[1],
            payload_length=len(data),
            ack_sent=ack_sent,
            ack_status=ack_status,
            payload_preview=preview,
            payload_hex=hex_preview,
            raw_bytes=data,
        )

    def to_serializable_dict(self) -> dict:
        """Return a JSON/CSV-friendly dict without raw binary objects."""
        data = asdict(self)
        data.pop("raw_bytes", None)
        data["full_hex"] = self.raw_bytes.hex()
        return data


class PacketLogWriter:
    """Thread-safe writer that persists PacketRecord objects to CSV, JSONL, and/or text."""

    CSV_HEADERS = [
        "seq",
        "timestamp",
        "source_ip",
        "source_port",
        "payload_length",
        "ack_sent",
        "ack_status",
        "payload_preview",
        "payload_hex",
    ]

    def __init__(self, log_dir: str | Path, session_name: str = "udp_packets", log_format: str = "all") -> None:
        self.log_dir = Path(log_dir)
        self.session_name = session_name
        self.log_format = log_format.lower()
        self._lock = threading.Lock()

        self._csv_file: TextIO | None = None
        self._csv_writer: csv.writer | None = None
        self._jsonl_file: TextIO | None = None
        self._text_file: TextIO | None = None

        self.created_files: dict[str, Path] = {}
        self._open_files()

    def _open_files(self) -> None:
        """Create the log directory and initialize requested output streams."""
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise OSError(f"Cannot create log directory '{self.log_dir}': {exc}") from exc

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        base = f"{self.session_name}_{stamp}"

        try:
            if self.log_format in ("csv", "all"):
                csv_path = self.log_dir / f"{base}.csv"
                self._csv_file = csv_path.open("w", newline="", encoding="utf-8")
                self._csv_writer = csv.writer(self._csv_file)
                self._csv_writer.writerow(self.CSV_HEADERS)
                self._csv_file.flush()
                self.created_files["csv"] = csv_path

            if self.log_format in ("jsonl", "all"):
                jsonl_path = self.log_dir / f"{base}.jsonl"
                self._jsonl_file = jsonl_path.open("w", encoding="utf-8")
                self.created_files["jsonl"] = jsonl_path

            if self.log_format in ("text", "all"):
                text_path = self.log_dir / f"{base}.log"
                self._text_file = text_path.open("w", encoding="utf-8")
                self._text_file.write(f"# UDP Packet Logger Session started at {datetime.now().isoformat()}\n")
                self._text_file.flush()
                self.created_files["text"] = text_path
        except OSError as exc:
            self.close()
            raise OSError(f"Cannot open log file in '{self.log_dir}': {exc}") from exc

    def write(self, record: PacketRecord) -> None:
        """Append one packet record to all active log files immediately."""
        with self._lock:
            if self._csv_writer and self._csv_file:
                self._csv_writer.writerow([
                    record.seq,
                    record.timestamp,
                    record.source_ip,
                    record.source_port,
                    record.payload_length,
                    record.ack_sent,
                    record.ack_status,
                    record.payload_preview,
                    record.payload_hex,
                ])
                self._csv_file.flush()

            if self._jsonl_file:
                self._jsonl_file.write(json.dumps(record.to_serializable_dict(), ensure_ascii=False) + "\n")
                self._jsonl_file.flush()

            if self._text_file:
                line = (
                    f"[#{record.seq:04d}] {record.timestamp} | "
                    f"from {record.source_ip}:{record.source_port} | "
                    f"{record.payload_length} bytes | "
                    f"ACK={record.ack_status} | "
                    f"data={record.payload_preview}\n"
                )
                self._text_file.write(line)
                self._text_file.flush()

    def close(self) -> None:
        """Flush and close all open log files safely."""
        with self._lock:
            for handle in (self._csv_file, self._jsonl_file, self._text_file):
                if handle is not None:
                    try:
                        handle.flush()
                        handle.close()
                    except OSError:
                        pass
            self._csv_file = None
            self._csv_writer = None
            self._jsonl_file = None
            self._text_file = None
