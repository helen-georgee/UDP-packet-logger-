"""Configuration management and input validation for UDP Packet Logger."""

from __future__ import annotations

import ipaddress
import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any

# Maximum theoretical IPv4 UDP payload size: 65,535 - 20 (IP header) - 8 (UDP header)
MAX_UDP_PAYLOAD_BYTES = 65507
VALID_LOG_FORMATS = ("csv", "jsonl", "text", "all")


class ConfigValidationError(ValueError):
    """Raised when a user-supplied server configuration value is invalid."""


def validate_ip_address(host: str) -> str:
    """Validate an IPv4 address string (including '0.0.0.0' or '127.0.0.1').

    Also resolves 'localhost' to '127.0.0.1' for convenience.
    """
    if not isinstance(host, str) or not host.strip():
        raise ConfigValidationError("Host IP address cannot be empty.")

    cleaned = host.strip()
    if cleaned.lower() == "localhost":
        return "127.0.0.1"

    try:
        ip_obj = ipaddress.ip_address(cleaned)
    except ValueError as exc:
        raise ConfigValidationError(
            f"Invalid IP address '{cleaned}'. Enter a valid IPv4 address such as 127.0.0.1 or 0.0.0.0."
        ) from exc

    if ip_obj.version != 4:
        raise ConfigValidationError(
            f"Only IPv4 addresses are supported in this version (got IPv{ip_obj.version}: '{cleaned}')."
        )
    return str(ip_obj)


def validate_port(port: Any) -> int:
    """Validate that a UDP port is an integer between 1 and 65535."""
    if isinstance(port, bool):
        raise ConfigValidationError("Port must be a number between 1 and 65535.")
    try:
        port_num = int(port)
    except (TypeError, ValueError) as exc:
        raise ConfigValidationError(f"Invalid port '{port}'. Port must be an integer between 1 and 65535.") from exc

    if not (1 <= port_num <= 65535):
        raise ConfigValidationError(f"Port {port_num} is out of range. Choose a port from 1 to 65535.")
    return port_num


def validate_buffer_size(buffer_size: Any) -> int:
    """Validate the UDP receive buffer size (1 to 65507 bytes)."""
    if isinstance(buffer_size, bool):
        raise ConfigValidationError("Buffer size must be a positive integer.")
    try:
        size = int(buffer_size)
    except (TypeError, ValueError) as exc:
        raise ConfigValidationError(
            f"Invalid buffer size '{buffer_size}'. Enter a whole number between 1 and {MAX_UDP_PAYLOAD_BYTES}."
        ) from exc

    if not (1 <= size <= MAX_UDP_PAYLOAD_BYTES):
        raise ConfigValidationError(
            f"Buffer size {size} is out of range. Valid range is 1 to {MAX_UDP_PAYLOAD_BYTES} bytes."
        )
    return size


def validate_log_format(log_format: str) -> str:
    """Validate the requested log output format."""
    if not isinstance(log_format, str):
        raise ConfigValidationError(f"Log format must be one of: {', '.join(VALID_LOG_FORMATS)}.")
    cleaned = log_format.strip().lower()
    if cleaned not in VALID_LOG_FORMATS:
        raise ConfigValidationError(
            f"Unsupported log format '{log_format}'. Choose one of: {', '.join(VALID_LOG_FORMATS)}."
        )
    return cleaned


def validate_ack_message(ack_message: str) -> str:
    """Validate the ACK template string and ensure it fits in a UDP packet."""
    if not isinstance(ack_message, str):
        raise ConfigValidationError("ACK message must be text.")
    if not ack_message.strip():
        raise ConfigValidationError("ACK message cannot be empty when acknowledgements are enabled.")
    encoded_len = len(ack_message.encode("utf-8"))
    if encoded_len > 1024:
        raise ConfigValidationError(
            f"ACK message is too long ({encoded_len} bytes). Keep it under 1024 bytes."
        )
    return ack_message


@dataclass
class ServerConfig:
    """Validated runtime settings for the UDP Packet Logger server."""

    host: str = "127.0.0.1"
    port: int = 9999
    buffer_size: int = 4096
    ack_enabled: bool = True
    ack_message: str = "ACK #{seq} ({bytes} bytes received)"
    log_dir: str = "logs"
    log_format: str = "all"
    session_name: str = "udp_packets"

    def validate(self) -> "ServerConfig":
        """Validate and normalize all configuration fields in place."""
        self.host = validate_ip_address(self.host)
        self.port = validate_port(self.port)
        self.buffer_size = validate_buffer_size(self.buffer_size)
        self.log_format = validate_log_format(self.log_format)

        if not isinstance(self.ack_enabled, bool):
            raise ConfigValidationError("ack_enabled must be true or false.")
        if self.ack_enabled:
            self.ack_message = validate_ack_message(self.ack_message)

        if not isinstance(self.log_dir, str) or not self.log_dir.strip():
            raise ConfigValidationError("Log directory path cannot be empty.")
        self.log_dir = self.log_dir.strip()

        if not isinstance(self.session_name, str) or not self.session_name.strip():
            raise ConfigValidationError("Session name cannot be empty.")
        # Keep filenames safe across Windows, macOS, and Linux
        safe_chars = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")
        cleaned_name = "".join(ch if ch in safe_chars else "_" for ch in self.session_name.strip())
        if not cleaned_name:
            raise ConfigValidationError("Session name must contain letters or numbers.")
        self.session_name = cleaned_name
        return self

    def format_ack_payload(self, seq: int, payload_length: int) -> bytes:
        """Render the ACK template safely using packet sequence and byte length."""
        try:
            text = self.ack_message.format(seq=seq, bytes=payload_length)
        except (KeyError, ValueError, IndexError):
            # Fall back to literal template if the user typed stray braces
            text = self.ack_message
        return text.encode("utf-8", errors="replace")

    def to_dict(self) -> dict[str, Any]:
        """Serialize configuration to a plain dictionary."""
        return asdict(self)

    @classmethod
    def from_json_file(cls, path: str | Path) -> "ServerConfig":
        """Load and validate a ServerConfig from a JSON file."""
        file_path = Path(path)
        if not file_path.exists():
            raise FileNotFoundError(f"Configuration file not found: {file_path}")
        try:
            raw = json.loads(file_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ConfigValidationError(f"Malformed JSON in '{file_path}': {exc}") from exc

        if not isinstance(raw, dict):
            raise ConfigValidationError("Configuration JSON root must be an object.")

        allowed_fields = set(cls.__dataclass_fields__.keys())
        filtered = {k: v for k, v in raw.items() if k in allowed_fields}
        return cls(**filtered).validate()

    def save_json_file(self, path: str | Path) -> Path:
        """Validate and save configuration to a JSON file."""
        self.validate()
        file_path = Path(path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        return file_path
