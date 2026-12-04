"""Command-line interface for running the UDP Packet Logger server or sending test packets."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from .client import send_udp_packet
from .config import ConfigValidationError, ServerConfig
from .logger_io import PacketRecord
from .server import UDPPacketLoggerServer


def _print_packet(record: PacketRecord) -> None:
    """Display a single received UDP packet in a concise terminal line."""
    print(
        f"[#{record.seq:04d}] {record.timestamp} | "
        f"{record.source_ip}:{record.source_port} | "
        f"{record.payload_length} B | ACK={record.ack_status} | {record.payload_preview}",
        flush=True,
    )


def run_server_cli(argv: list[str] | None = None) -> int:
    """Parse CLI arguments and run the UDP Packet Logger until interrupted."""
    parser = argparse.ArgumentParser(
        prog="run_server.py",
        description="Start the UDP Packet Logger server in the terminal.",
    )
    parser.add_argument("--config", type=str, default=None, help="Path to JSON config file (e.g. config/default_config.json)")
    parser.add_argument("--host", type=str, default=None, help="IPv4 address to bind (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="UDP port 1-65535 (default: 9999)")
    parser.add_argument("--buffer-size", type=int, default=None, help="Max packet buffer size in bytes (default: 4096)")
    parser.add_argument("--ack", dest="ack_enabled", action="store_true", default=None, help="Enable ACK replies")
    parser.add_argument("--no-ack", dest="ack_enabled", action="store_false", help="Disable ACK replies")
    parser.add_argument("--ack-message", type=str, default=None, help="Custom ACK reply template")
    parser.add_argument("--log-dir", type=str, default=None, help="Directory to store log files (default: logs)")
    parser.add_argument(
        "--log-format",
        choices=["csv", "jsonl", "text", "all"],
        default=None,
        help="Log output format (default: all)",
    )
    parser.add_argument("--session-name", type=str, default=None, help="Prefix for generated log files")

    args = parser.parse_args(argv)

    try:
        if args.config:
            cfg = ServerConfig.from_json_file(args.config)
        else:
            default_path = Path("config/default_config.json")
            cfg = ServerConfig.from_json_file(default_path) if default_path.exists() else ServerConfig()

        if args.host is not None:
            cfg.host = args.host
        if args.port is not None:
            cfg.port = args.port
        if args.buffer_size is not None:
            cfg.buffer_size = args.buffer_size
        if args.ack_enabled is not None:
            cfg.ack_enabled = args.ack_enabled
        if args.ack_message is not None:
            cfg.ack_message = args.ack_message
        if args.log_dir is not None:
            cfg.log_dir = args.log_dir
        if args.log_format is not None:
            cfg.log_format = args.log_format
        if args.session_name is not None:
            cfg.session_name = args.session_name

        cfg.validate()
    except (FileNotFoundError, ConfigValidationError) as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    server = UDPPacketLoggerServer(
        config=cfg,
        on_packet=_print_packet,
        on_error=lambda msg: print(f"[ERROR] {msg}", file=sys.stderr, flush=True),
    )

    try:
        server.start()
    except OSError as exc:
        print(f"Failed to start server: {exc}", file=sys.stderr)
        return 1

    print("=" * 68)
    print(f"UDP Packet Logger listening on {cfg.host}:{cfg.port}")
    print(f"ACK enabled: {cfg.ack_enabled} | Buffer size: {cfg.buffer_size} bytes")
    for fmt, path in server.log_files.items():
        print(f"Log file ({fmt}): {path}")
    print("Press Ctrl+C to stop.")
    print("=" * 68)

    try:
        while server.is_running:
            time.sleep(0.25)
    except KeyboardInterrupt:
        print("\nStopping UDP Packet Logger...")
    finally:
        server.stop()
        stats = server.get_stats()
        print(
            f"Summary: {stats.packets_received} packets received, "
            f"{stats.total_bytes} total bytes, {stats.acks_sent} ACKs sent."
        )
    return 0


def run_sender_cli(argv: list[str] | None = None) -> int:
    """CLI utility to send one or more UDP test packets."""
    parser = argparse.ArgumentParser(
        prog="run_sender.py",
        description="Send test UDP packets to a UDP Packet Logger server.",
    )
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Target IPv4 address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=9999, help="Target UDP port (default: 9999)")
    parser.add_argument("--message", type=str, default="Hello from UDP test sender!", help="Message payload to send")
    parser.add_argument("--file", type=str, default=None, help="Send each line from a sample file as a packet")
    parser.add_argument("--no-wait", action="store_true", help="Do not wait for an ACK reply")
    parser.add_argument("--timeout", type=float, default=1.0, help="ACK wait timeout in seconds (default: 1.0)")

    args = parser.parse_args(argv)

    messages: list[str]
    if args.file:
        path = Path(args.file)
        if not path.exists():
            print(f"Sample file not found: {path}", file=sys.stderr)
            return 2
        messages = [line.rstrip("\r\n") for line in path.read_text(encoding="utf-8").splitlines()]
    else:
        messages = [args.message]

    try:
        for idx, msg in enumerate(messages, start=1):
            result = send_udp_packet(
                target_ip=args.host,
                target_port=args.port,
                payload=msg,
                wait_for_ack=not args.no_wait,
                timeout_sec=args.timeout,
            )
            ack_info = f"ACK='{result.ack_payload}' ({result.rtt_ms} ms)" if result.ack_received else result.note
            print(f"[{idx}] Sent {result.bytes_sent} B to {result.target_ip}:{result.target_port} -> {ack_info}")
    except (ConfigValidationError, ValueError) as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 2
    return 0
