"""Automated smoke tests for the Tkinter GUI wired to the real UDP server."""

from __future__ import annotations

import socket
import sys
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from udp_logger.gui import UDPPacketLoggerApp


def _find_free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class TestGUISmoke(unittest.TestCase):
    def test_gui_start_send_receive_and_stop(self) -> None:
        try:
            root = tk.Tk()
            root.withdraw()
        except tk.TclError as exc:
            self.skipTest(f"Tkinter display unavailable in this environment: {exc}")
            return

        port = _find_free_udp_port()
        with tempfile.TemporaryDirectory() as tmp:
            app = UDPPacketLoggerApp(root, default_config_path="__nonexistent__.json")
            try:
                app.var_host.set("127.0.0.1")
                app.var_port.set(str(port))
                app.var_log_dir.set(tmp)
                app.var_log_format.set("csv")
                app.var_ack_enabled.set(True)

                started = app.start_server()
                self.assertTrue(started)
                self.assertIn("LISTENING", app.var_status_badge.get())

                app.var_test_msg.set("GUI smoke test payload")
                app.send_test_packet()

                # Pump pending Tkinter events so the queue updates the Treeview
                for _ in range(10):
                    root.update()
                    app._drain_events()
                    if app.tree.get_children():
                        break

                rows = app.tree.get_children()
                self.assertEqual(len(rows), 1)
                self.assertEqual(app.var_packets_count.get(), "1")
                self.assertIn("ACK", app.var_test_status.get())

                # Verify invalid port triggers error dialog cleanly without starting
                app.stop_server()
                self.assertEqual(app.var_status_badge.get(), "● STOPPED")
                app.var_port.set("99999")
                with patch("udp_logger.gui.messagebox.showerror") as mock_err:
                    self.assertFalse(app.start_server())
                    mock_err.assert_called_once()
            finally:
                app.on_close()


if __name__ == "__main__":
    unittest.main()
