"""User-friendly Tkinter GUI Control Panel for the UDP Packet Logger.

Connects directly to `UDPPacketLoggerServer` and `send_udp_packet` so every
button exercises the real UDP socket implementation while keeping the UI thread
responsive via a thread-safe queue.
"""

from __future__ import annotations

import csv
import os
import queue
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .client import send_udp_packet
from .config import ConfigValidationError, ServerConfig
from .logger_io import PacketRecord
from .server import UDPPacketLoggerServer


class UDPPacketLoggerApp:
    """Main graphical interface for controlling and monitoring the UDP Packet Logger."""

    POLL_INTERVAL_MS = 100

    def __init__(self, root: tk.Tk, default_config_path: str | Path = "config/default_config.json") -> None:
        self.root = root
        self.root.title("UDP Packet Logger")
        self.root.geometry("1080x760")
        self.root.minsize(940, 660)

        self._event_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._server: UDPPacketLoggerServer | None = None
        self._records_by_id: dict[str, PacketRecord] = {}
        self._after_id: str | None = None

        initial_cfg = self._load_initial_config(default_config_path)

        # Form variables
        self.var_host = tk.StringVar(value=initial_cfg.host)
        self.var_port = tk.StringVar(value=str(initial_cfg.port))
        self.var_buffer = tk.StringVar(value=str(initial_cfg.buffer_size))
        self.var_log_format = tk.StringVar(value=initial_cfg.log_format)
        self.var_log_dir = tk.StringVar(value=initial_cfg.log_dir)
        self.var_ack_enabled = tk.BooleanVar(value=initial_cfg.ack_enabled)
        self.var_ack_message = tk.StringVar(value=initial_cfg.ack_message)
        self.var_auto_scroll = tk.BooleanVar(value=True)

        # Quick test sender variables
        self.var_test_ip = tk.StringVar(value="127.0.0.1")
        self.var_test_port = tk.StringVar(value=str(initial_cfg.port))
        self.var_test_msg = tk.StringVar(value="Hello UDP Server!")
        self.var_test_status = tk.StringVar(value="Ready to send a test packet.")

        # Live counter variables
        self.var_status_badge = tk.StringVar(value="● STOPPED")
        self.var_packets_count = tk.StringVar(value="0")
        self.var_bytes_count = tk.StringVar(value="0 B")
        self.var_acks_count = tk.StringVar(value="0")
        self.var_footer = tk.StringVar(value="Ready. Configure settings above and click 'Start Server'.")

        self._configure_styles()
        self._build_ui()
        self._set_running_state(False)
        self._schedule_queue_poll()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    @staticmethod
    def _load_initial_config(path: str | Path) -> ServerConfig:
        cfg_path = Path(path)
        if cfg_path.exists():
            try:
                return ServerConfig.from_json_file(cfg_path)
            except (OSError, ConfigValidationError):
                pass
        return ServerConfig()

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")

        bg = "#F1F5F9"
        card_bg = "#FFFFFF"
        text_dark = "#0F172A"
        muted = "#475569"
        accent = "#2563EB"
        accent_hover = "#1D4ED8"

        self.root.configure(bg=bg)
        style.configure("App.TFrame", background=bg)
        style.configure("Card.TFrame", background=card_bg, relief="solid", borderwidth=1)
        style.configure("Card.TLabelframe", background=card_bg, borderwidth=1, relief="solid")
        style.configure("Card.TLabelframe.Label", background=card_bg, foreground=text_dark, font=("Segoe UI", 10, "bold"))
        style.configure("TLabel", background=card_bg, foreground=text_dark, font=("Segoe UI", 9))
        style.configure("Header.TLabel", background=bg, foreground=text_dark, font=("Segoe UI", 15, "bold"))
        style.configure("SubHeader.TLabel", background=bg, foreground=muted, font=("Segoe UI", 9))
        style.configure("Footer.TLabel", background=bg, foreground=muted, font=("Segoe UI", 8))
        style.configure("StatTitle.TLabel", background=card_bg, foreground=muted, font=("Segoe UI", 8))
        style.configure("StatVal.TLabel", background=card_bg, foreground=text_dark, font=("Segoe UI", 12, "bold"))

        style.configure("Primary.TButton", font=("Segoe UI", 9, "bold"), padding=(12, 6))
        style.map(
            "Primary.TButton",
            background=[("disabled", "#CBD5E1"), ("active", accent_hover), ("!disabled", accent)],
            foreground=[("disabled", "#64748B"), ("!disabled", "#FFFFFF")],
        )

        style.configure("Danger.TButton", font=("Segoe UI", 9, "bold"), padding=(12, 6))
        style.map(
            "Danger.TButton",
            background=[("disabled", "#CBD5E1"), ("active", "#B91C1C"), ("!disabled", "#DC2626")],
            foreground=[("disabled", "#64748B"), ("!disabled", "#FFFFFF")],
        )

        style.configure("Treeview", font=("Consolas", 9), rowheight=24)
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))

    def _build_ui(self) -> None:
        outer = ttk.Frame(self.root, style="App.TFrame", padding=12)
        outer.pack(fill="both", expand=True)

        # 1. Header + Status + Stat cards
        header = ttk.Frame(outer, style="App.TFrame")
        header.pack(fill="x", pady=(0, 10))

        title_box = ttk.Frame(header, style="App.TFrame")
        title_box.pack(side="left", fill="x", expand=True)
        ttk.Label(title_box, text="UDP Packet Logger", style="Header.TLabel").pack(anchor="w")
        ttk.Label(
            title_box,
            text="Listen for incoming UDP packets, record source addresses & payload sizes, and optionally send ACKs.",
            style="SubHeader.TLabel",
        ).pack(anchor="w")

        stats_box = ttk.Frame(header, style="App.TFrame")
        stats_box.pack(side="right")

        self.lbl_status = tk.Label(
            stats_box,
            textvariable=self.var_status_badge,
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=6,
            bg="#E2E8F0",
            fg="#334155",
            relief="solid",
            bd=1,
        )
        self.lbl_status.pack(side="left", padx=(0, 8))

        for title, var in (
            ("Packets", self.var_packets_count),
            ("Total Bytes", self.var_bytes_count),
            ("ACKs Sent", self.var_acks_count),
        ):
            card = ttk.Frame(stats_box, style="Card.TFrame", padding=(10, 4))
            card.pack(side="left", padx=4)
            ttk.Label(card, text=title, style="StatTitle.TLabel").pack(anchor="w")
            ttk.Label(card, textvariable=var, style="StatVal.TLabel").pack(anchor="w")

        # 2. Server Settings Card
        cfg_frame = ttk.LabelFrame(outer, text=" Server Settings & Controls ", style="Card.TLabelframe", padding=10)
        cfg_frame.pack(fill="x", pady=(0, 10))

        row1 = ttk.Frame(cfg_frame, style="Card.TFrame")
        row1.configure(relief="flat", borderwidth=0)
        row1.pack(fill="x", pady=(0, 8))

        ttk.Label(row1, text="Listen IP:").pack(side="left")
        self.cmb_host = ttk.Combobox(
            row1, textvariable=self.var_host, values=["127.0.0.1", "0.0.0.0"], width=14
        )
        self.cmb_host.pack(side="left", padx=(4, 12))

        ttk.Label(row1, text="Port:").pack(side="left")
        self.ent_port = ttk.Entry(row1, textvariable=self.var_port, width=7)
        self.ent_port.pack(side="left", padx=(4, 12))

        ttk.Label(row1, text="Buffer (B):").pack(side="left")
        self.ent_buffer = ttk.Entry(row1, textvariable=self.var_buffer, width=7)
        self.ent_buffer.pack(side="left", padx=(4, 12))

        ttk.Label(row1, text="Log Format:").pack(side="left")
        self.cmb_format = ttk.Combobox(
            row1, textvariable=self.var_log_format, values=["all", "csv", "jsonl", "text"], width=8, state="readonly"
        )
        self.cmb_format.pack(side="left", padx=(4, 12))

        ttk.Label(row1, text="Log Folder:").pack(side="left")
        self.ent_log_dir = ttk.Entry(row1, textvariable=self.var_log_dir, width=20)
        self.ent_log_dir.pack(side="left", padx=(4, 4), fill="x", expand=True)
        self.btn_browse = ttk.Button(row1, text="Browse...", command=self._browse_log_dir)
        self.btn_browse.pack(side="left")

        row2 = ttk.Frame(cfg_frame, style="Card.TFrame")
        row2.configure(relief="flat", borderwidth=0)
        row2.pack(fill="x")

        self.chk_ack = ttk.Checkbutton(
            row2,
            text="Send ACK Reply",
            variable=self.var_ack_enabled,
            command=self._on_ack_toggled,
        )
        self.chk_ack.pack(side="left")

        ttk.Label(row2, text="ACK Text:").pack(side="left", padx=(10, 4))
        self.ent_ack_msg = ttk.Entry(row2, textvariable=self.var_ack_message, width=30)
        self.ent_ack_msg.pack(side="left", padx=(0, 14))

        self.btn_start = ttk.Button(row2, text="▶ Start Server", style="Primary.TButton", command=self.start_server)
        self.btn_start.pack(side="left", padx=(0, 6))

        self.btn_stop = ttk.Button(row2, text="■ Stop Server", style="Danger.TButton", command=self.stop_server)
        self.btn_stop.pack(side="left", padx=(0, 12))

        ttk.Button(row2, text="Clear View", command=self.clear_table).pack(side="left", padx=(0, 6))
        ttk.Button(row2, text="Export CSV...", command=self.export_csv_copy).pack(side="left", padx=(0, 6))
        ttk.Button(row2, text="Open Logs", command=self.open_log_folder).pack(side="left")

        # Pack bottom footer & Quick Test Sender BEFORE the expanding PanedWindow
        # so they remain visible even if the user shrinks the window vertically.
        ttk.Label(outer, textvariable=self.var_footer, style="Footer.TLabel").pack(side="bottom", anchor="w", pady=(4, 0))

        test_card = ttk.LabelFrame(outer, text=" Quick Test Packet Sender (Optional Built-in Tool) ", style="Card.TLabelframe", padding=8)
        test_card.pack(side="bottom", fill="x", pady=(6, 0))

        test_row = ttk.Frame(test_card, style="Card.TFrame")
        test_row.configure(relief="flat", borderwidth=0)
        test_row.pack(fill="x")

        ttk.Label(test_row, text="Target IP:").pack(side="left")
        ttk.Entry(test_row, textvariable=self.var_test_ip, width=13).pack(side="left", padx=(4, 10))

        ttk.Label(test_row, text="Port:").pack(side="left")
        ttk.Entry(test_row, textvariable=self.var_test_port, width=7).pack(side="left", padx=(4, 10))

        ttk.Label(test_row, text="Message:").pack(side="left")
        ent_msg = ttk.Entry(test_row, textvariable=self.var_test_msg, width=32)
        ent_msg.pack(side="left", padx=(4, 10), fill="x", expand=True)
        ent_msg.bind("<Return>", lambda _e: self.send_test_packet())

        ttk.Button(test_row, text="Send Test Packet", style="Primary.TButton", command=self.send_test_packet).pack(
            side="left", padx=(0, 6)
        )
        ttk.Button(test_row, text="Send Sample Batch", command=self.send_sample_batch).pack(side="left")

        ttk.Label(test_card, textvariable=self.var_test_status, style="StatTitle.TLabel").pack(anchor="w", pady=(5, 0))

        # 3. Live Packet Table + Details PanedWindow
        pane = ttk.PanedWindow(outer, orient="vertical")
        pane.pack(fill="both", expand=True, pady=(0, 4))

        table_card = ttk.LabelFrame(pane, text=" Incoming UDP Packets ", style="Card.TLabelframe", padding=8)
        pane.add(table_card, weight=3)

        table_top = ttk.Frame(table_card, style="Card.TFrame")
        table_top.configure(relief="flat", borderwidth=0)
        table_top.pack(fill="x", pady=(0, 4))
        ttk.Label(table_top, text="Click any row below to inspect its full payload and hex bytes.").pack(side="left")
        ttk.Checkbutton(table_top, text="Auto-scroll", variable=self.var_auto_scroll).pack(side="right")

        columns = ("seq", "time", "ip", "port", "length", "ack", "preview")
        self.tree = ttk.Treeview(table_card, columns=columns, show="headings", selectmode="browse")
        headings = {
            "seq": ("#", 50, "center"),
            "time": ("Timestamp", 195, "w"),
            "ip": ("Source IP", 115, "w"),
            "port": ("Src Port", 75, "center"),
            "length": ("Length (B)", 85, "e"),
            "ack": ("ACK", 80, "center"),
            "preview": ("Payload Preview", 380, "w"),
        }
        for col, (title, width, anchor) in headings.items():
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, anchor=anchor, stretch=(col == "preview"))

        y_scroll = ttk.Scrollbar(table_card, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=y_scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        y_scroll.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self._on_row_selected)

        detail_card = ttk.LabelFrame(pane, text=" Selected Packet Details ", style="Card.TLabelframe", padding=8)
        pane.add(detail_card, weight=1)

        self.txt_details = tk.Text(
            detail_card,
            height=4,
            wrap="word",
            font=("Consolas", 9),
            bg="#F8FAFC",
            fg="#0F172A",
            relief="flat",
            state="disabled",
        )
        self.txt_details.pack(fill="both", expand=True)

    def _browse_log_dir(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.var_log_dir.get() or ".")
        if chosen:
            self.var_log_dir.set(chosen)

    def build_config_from_inputs(self) -> ServerConfig:
        """Read and validate current GUI inputs into a ServerConfig."""
        return ServerConfig(
            host=self.var_host.get(),
            port=self.var_port.get(),
            buffer_size=self.var_buffer.get(),
            ack_enabled=self.var_ack_enabled.get(),
            ack_message=self.var_ack_message.get(),
            log_dir=self.var_log_dir.get(),
            log_format=self.var_log_format.get(),
        ).validate()

    def start_server(self) -> bool:
        """Validate settings and start the real UDPPacketLoggerServer."""
        try:
            cfg = self.build_config_from_inputs()
        except ConfigValidationError as exc:
            messagebox.showerror("Invalid Settings", str(exc), parent=self.root)
            self.var_footer.set(f"Validation error: {exc}")
            return False

        server = UDPPacketLoggerServer(
            config=cfg,
            on_packet=lambda rec: self._event_queue.put(("packet", rec)),
            on_error=lambda err: self._event_queue.put(("error", err)),
        )
        try:
            server.start()
        except OSError as exc:
            messagebox.showerror("Could Not Start Server", str(exc), parent=self.root)
            self.var_footer.set(f"Start failed: {exc}")
            return False

        self._server = server
        # Keep the quick test sender port synced with the server port on start
        if cfg.host in ("0.0.0.0", "127.0.0.1"):
            self.var_test_ip.set("127.0.0.1")
        else:
            self.var_test_ip.set(cfg.host)
        self.var_test_port.set(str(cfg.port))

        self._set_running_state(True, f"{cfg.host}:{cfg.port}")
        files_summary = ", ".join(p.name for p in server.log_files.values())
        self.var_footer.set(f"Listening on {cfg.host}:{cfg.port} | Saving logs to: {cfg.log_dir} ({files_summary})")
        return True

    def stop_server(self) -> None:
        """Stop the active UDP server cleanly."""
        if self._server is not None:
            self._server.stop()
            stats = self._server.get_stats()
            self.var_footer.set(
                f"Server stopped. Session total: {stats.packets_received} packets, {stats.total_bytes} bytes."
            )
            self._server = None
        self._set_running_state(False)

    def _on_ack_toggled(self) -> None:
        if self._server and self._server.is_running:
            try:
                self._server.update_ack_settings(
                    ack_enabled=self.var_ack_enabled.get(),
                    ack_message=self.var_ack_message.get(),
                )
                state = "enabled" if self.var_ack_enabled.get() else "disabled"
                self.var_footer.set(f"ACK replies {state} while server is running.")
            except ConfigValidationError as exc:
                self.var_ack_enabled.set(not self.var_ack_enabled.get())
                messagebox.showerror("Invalid ACK Message", str(exc), parent=self.root)

    def _set_running_state(self, running: bool, endpoint: str = "") -> None:
        if running:
            self.var_status_badge.set(f"● LISTENING ({endpoint})")
            self.lbl_status.configure(bg="#DCFCE7", fg="#166534")
            self.btn_start.configure(state="disabled")
            self.btn_stop.configure(state="normal")
            for w in (self.cmb_host, self.ent_port, self.ent_buffer, self.cmb_format, self.ent_log_dir, self.btn_browse):
                w.configure(state="disabled")
        else:
            self.var_status_badge.set("● STOPPED")
            self.lbl_status.configure(bg="#E2E8F0", fg="#334155")
            self.btn_start.configure(state="normal")
            self.btn_stop.configure(state="disabled")
            self.cmb_host.configure(state="normal")
            self.ent_port.configure(state="normal")
            self.ent_buffer.configure(state="normal")
            self.cmb_format.configure(state="readonly")
            self.ent_log_dir.configure(state="normal")
            self.btn_browse.configure(state="normal")

    def send_test_packet(self) -> None:
        """Send one real UDP packet using the built-in test sender."""
        try:
            result = send_udp_packet(
                target_ip=self.var_test_ip.get(),
                target_port=self.var_test_port.get(),
                payload=self.var_test_msg.get(),
                wait_for_ack=True,
                timeout_sec=0.5,
            )
            if result.ack_received:
                self.var_test_status.set(
                    f"Sent {result.bytes_sent} B -> Received '{result.ack_payload}' in {result.rtt_ms} ms"
                )
            else:
                self.var_test_status.set(f"Sent {result.bytes_sent} B -> {result.note}")
        except (ConfigValidationError, ValueError, OSError) as exc:
            messagebox.showerror("Test Send Failed", str(exc), parent=self.root)
            self.var_test_status.set(f"Send failed: {exc}")

    def send_sample_batch(self) -> None:
        """Send all sample payloads from samples/sample_packets.txt (or fallback samples)."""
        sample_file = Path("samples/sample_packets.txt")
        if sample_file.exists():
            lines = [ln.rstrip("\r\n") for ln in sample_file.read_text(encoding="utf-8").splitlines()]
        else:
            lines = [
                "Sensor#1 temp=23.5C",
                '{"event":"heartbeat","status":"ok"}',
                "Alert: door opened",
                "",
            ]

        sent_count = 0
        ack_count = 0
        try:
            for msg in lines:
                res = send_udp_packet(
                    target_ip=self.var_test_ip.get(),
                    target_port=self.var_test_port.get(),
                    payload=msg,
                    wait_for_ack=True,
                    timeout_sec=0.35,
                )
                sent_count += 1
                if res.ack_received:
                    ack_count += 1
            self.var_test_status.set(f"Batch complete: sent {sent_count} packets, received {ack_count} ACKs.")
        except (ConfigValidationError, ValueError, OSError) as exc:
            messagebox.showerror("Batch Send Failed", str(exc), parent=self.root)

    def clear_table(self) -> None:
        """Clear the GUI packet table (does not delete already saved log files)."""
        for item in self.tree.get_children():
            self.tree.delete(item)
        self._records_by_id.clear()
        self._set_details_text("Select a packet row to view its details.")

    def export_csv_copy(self) -> None:
        """Save currently displayed packets to a user-chosen CSV file."""
        if not self._records_by_id:
            messagebox.showinfo("Nothing to Export", "There are no packets in the table yet.", parent=self.root)
            return

        dest = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
            initialfile="udp_packet_export.csv",
        )
        if not dest:
            return

        try:
            with open(dest, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow([
                    "seq", "timestamp", "source_ip", "source_port",
                    "payload_length", "ack_sent", "ack_status", "payload_preview", "payload_hex",
                ])
                for item_id in self.tree.get_children():
                    rec = self._records_by_id[item_id]
                    writer.writerow([
                        rec.seq, rec.timestamp, rec.source_ip, rec.source_port,
                        rec.payload_length, rec.ack_sent, rec.ack_status,
                        rec.payload_preview, rec.payload_hex,
                    ])
            self.var_footer.set(f"Exported {len(self._records_by_id)} packets to {dest}")
        except OSError as exc:
            messagebox.showerror("Export Failed", f"Could not write file: {exc}", parent=self.root)

    def open_log_folder(self) -> None:
        """Open the configured log folder in the OS file explorer."""
        folder = Path(self.var_log_dir.get().strip() or "logs")
        folder.mkdir(parents=True, exist_ok=True)
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(folder.resolve()))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                os.system(f'open "{folder.resolve()}"')
            else:
                os.system(f'xdg-open "{folder.resolve()}"')
        except OSError as exc:
            messagebox.showerror("Cannot Open Folder", str(exc), parent=self.root)

    def _schedule_queue_poll(self) -> None:
        self._drain_events()
        self._after_id = self.root.after(self.POLL_INTERVAL_MS, self._schedule_queue_poll)

    def _drain_events(self) -> None:
        updated = False
        while True:
            try:
                kind, payload = self._event_queue.get_nowait()
            except queue.Empty:
                break

            if kind == "packet":
                assert isinstance(payload, PacketRecord)
                self._append_packet_row(payload)
                updated = True
            elif kind == "error":
                self.var_footer.set(f"Server warning: {payload}")

        if updated and self._server is not None:
            stats = self._server.get_stats()
            self.var_packets_count.set(str(stats.packets_received))
            self.var_bytes_count.set(f"{stats.total_bytes:,} B")
            self.var_acks_count.set(str(stats.acks_sent))

    def _append_packet_row(self, rec: PacketRecord) -> None:
        item_id = self.tree.insert(
            "",
            "end",
            values=(
                rec.seq,
                rec.timestamp,
                rec.source_ip,
                rec.source_port,
                rec.payload_length,
                rec.ack_status,
                rec.payload_preview,
            ),
        )
        self._records_by_id[item_id] = rec
        if self.var_auto_scroll.get():
            self.tree.see(item_id)

    def _on_row_selected(self, _event: object) -> None:
        selection = self.tree.selection()
        if not selection:
            return
        rec = self._records_by_id.get(selection[0])
        if rec is None:
            return

        full_text = rec.raw_bytes.decode("utf-8", errors="replace") if rec.raw_bytes else "<empty packet (0 bytes)>"
        full_hex = rec.raw_bytes.hex(" ") if rec.raw_bytes else "<none>"
        details = (
            f"Packet #{rec.seq}  |  Time: {rec.timestamp}  |  Source: {rec.source_ip}:{rec.source_port}  |  "
            f"Length: {rec.payload_length} bytes  |  ACK: {rec.ack_status}\n"
            f"Text Payload : {full_text}\n"
            f"Hex Bytes    : {full_hex}"
        )
        self._set_details_text(details)

    def _set_details_text(self, content: str) -> None:
        self.txt_details.configure(state="normal")
        self.txt_details.delete("1.0", "end")
        self.txt_details.insert("1.0", content)
        self.txt_details.configure(state="disabled")

    def on_close(self) -> None:
        """Stop polling, stop the UDP server cleanly, and close the window."""
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except tk.TclError:
                pass
        if self._server is not None:
            self._server.stop()
            self._server = None
        self.root.destroy()


def main() -> int:
    """Launch the UDP Packet Logger GUI."""
    root = tk.Tk()
    UDPPacketLoggerApp(root)
    root.mainloop()
    return 0
