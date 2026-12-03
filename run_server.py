"""Launch the UDP Packet Logger server in the terminal (CLI mode)."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from udp_logger.cli import run_server_cli  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(run_server_cli())
