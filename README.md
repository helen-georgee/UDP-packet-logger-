# UDP Packet Logger

A simple, lightweight, and user-friendly **UDP Packet Logger** built for System Programming (Semester 5). It listens for incoming UDP datagrams on a configurable IP and port, records each packet's timestamp, source IP/port, payload length in bytes, and payload preview/hex to disk (`CSV`, `JSONL`, and plain `.log`), and optionally sends an acknowledgement (`ACK`) back to the sender.

The project uses **pure Python 3 standard library** (`socket`, `threading`, `tkinter`, `csv`, `json`, `unittest`)—so there are **no external packages to install** and no compilation step required.

---

## Project Structure

```text
project/
├── run_gui.py                  # Launch the user-friendly Graphical User Interface (GUI)
├── run_server.py               # Launch the headless CLI UDP server
├── run_sender.py               # Send test UDP packets from the terminal
├── requirements.txt            # Documents zero-dependency Python stdlib setup
├── config/
│   └── default_config.json     # Default server settings template
├── samples/
│   ├── sample_packets.txt      # Sample payloads for quick testing
│   └── sample_output.csv       # Example CSV log output
├── src/udp_logger/
│   ├── config.py               # Configuration dataclass & strict input validation
│   ├── logger_io.py            # Thread-safe CSV / JSONL / text log writers
│   ├── server.py               # Core OS UDP socket listener + optional ACK sender
│   ├── client.py               # Lightweight UDP packet sender helper
│   ├── cli.py                  # Command-line interface for server & sender
│   └── gui.py                  # Tkinter GUI control panel wired to the real server
├── tests/
│   ├── test_config.py          # Config & validation unit tests
│   ├── test_logger_io.py       # Log formatting & error-handling tests
│   ├── test_server_client.py   # Real localhost UDP integration & edge-case tests
│   └── test_gui_smoke.py       # GUI controller & live packet table smoke tests
├── docs/
│   └── UDP_Packet_Logger_Report.pdf  # Full project report in simple terminology
└── logs/                       # Generated session log files (kept separate from src/)
```

---

## Prerequisites

- **Python 3.10 or newer** (tested on Python 3.11) with **Tkinter** included (standard in Windows/macOS Python installers; on Linux install `python3-tk` if missing).
- No third-party `pip` packages are needed.

Verify Python and Tkinter:
```bash
python --version
python -m tkinter -c "print('ok')"
```

---

## How to Run (Quick Start)

### Option 1: User-Friendly GUI (Recommended)
```bash
python run_gui.py
```
1. Keep the default settings (`127.0.0.1`, port `9999`, `Send ACK Reply` checked) or change them.
2. Click **▶ Start Server**. The status pill turns green (`● LISTENING`).
3. Use the **Quick Test Packet Sender** bar at the bottom to type a message and click **Send Test Packet** (or click **Send Sample Batch**).
4. Watch packets appear live in the table! Click any row to inspect its full text and hex bytes.
5. Click **Open Logs** to view the saved `.csv`, `.jsonl`, and `.log` files in `logs/`.

### Option 2: Terminal / CLI Mode
Start the UDP server in Terminal 1:
```bash
python run_server.py
```
Optional flags:
```bash
python run_server.py --host 0.0.0.0 --port 9999 --ack --log-format all
python run_server.py --port 9000 --no-ack --log-format csv
```

Send test packets from Terminal 2:
```bash
python run_sender.py --host 127.0.0.1 --port 9999 --message "Hello UDP!"
python run_sender.py --host 127.0.0.1 --port 9999 --file samples/sample_packets.txt
```

---

## Configuration (`config/default_config.json`)

| Field | Default | Description |
| :--- | :--- | :--- |
| `host` | `"127.0.0.1"` | IPv4 address to bind (`127.0.0.1` for local, `0.0.0.0` for all interfaces) |
| `port` | `9999` | UDP port (`1`–`65535`; ports `< 1024` may require admin rights) |
| `buffer_size` | `4096` | Max bytes read per datagram (`1`–`65507`) |
| `ack_enabled` | `true` | Whether to reply to the sender with an ACK datagram |
| `ack_message` | `"ACK #{seq} ({bytes} bytes received)"` | Reply template (`{seq}` and `{bytes}` supported) |
| `log_dir` | `"logs"` | Folder where session logs are written |
| `log_format` | `"all"` | `"csv"`, `"jsonl"`, `"text"`, or `"all"` |
| `session_name` | `"udp_packets"` | Prefix for generated timestamped log filenames |

---

## Running the Automated Tests

Run all unit, integration, and GUI smoke tests with:
```bash
python -m unittest discover -s tests -v
```

---

## Known Limitations & Scope Notes

- **IPv4 Only**: Currently supports IPv4 (`AF_INET`) addresses; IPv6 (`AF_INET6`) is out of scope for simplicity.
- **Unreliable Transport (UDP)**: By design, UDP does not guarantee packet delivery or ordering; packets larger than `buffer_size` are truncated by the OS socket (`recvfrom`), so set `buffer_size` up to `65507` if large datagrams are expected.
- **No Encryption / Authentication**: Raw UDP payloads and ACKs are sent in plaintext for clear educational inspection; not intended as a production security monitor on untrusted networks.
- **Privileged Ports**: Binding to ports `1`–`1023` may require administrator/root privileges depending on the OS.
