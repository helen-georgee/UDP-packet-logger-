"""Send test UDP packets from the terminal to a running UDP Packet Logger server."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from udp_logger.cli import run_sender_cli  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(run_sender_cli())
