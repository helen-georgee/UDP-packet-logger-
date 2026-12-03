"""Launch the user-friendly UDP Packet Logger graphical interface."""

from pathlib import Path
import sys

# Allow running directly with `python run_gui.py` without installing the package
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from udp_logger.gui import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
