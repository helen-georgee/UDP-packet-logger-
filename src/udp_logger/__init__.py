"""UDP Packet Logger package.

Provides a lightweight, pure-Python UDP server that listens for incoming
datagrams, records source address and payload metadata to disk, optionally
returns acknowledgements, and exposes both a CLI and a Tkinter GUI.
"""

from .config import ServerConfig, ConfigValidationError
from .logger_io import PacketRecord, PacketLogWriter
from .server import UDPPacketLoggerServer, ServerStats
from .client import send_udp_packet, SendResult

__all__ = [
    "ServerConfig",
    "ConfigValidationError",
    "PacketRecord",
    "PacketLogWriter",
    "UDPPacketLoggerServer",
    "ServerStats",
    "send_udp_packet",
    "SendResult",
]
