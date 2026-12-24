# 🖥️ Dashboard

[⬅️ Back to main README](../README.md)

Laptop-side CAN bus analyzer, DBC decoder, visualization, and capture tool for the ESP32 CAN Logger.

> ✅ **Status:** **Product V1 Dashboard Implemented** (`39 / 39` pytest passing inside isolated `dashboard/firmware/.venv`). Final Release Candidate packaging & performance freeze (Stage 4) is deferred until after ESP32 firmware bring-up.

---

## 📑 Table of Contents

- [Purpose](#-purpose)
- [Implemented Features](#-implemented-features)
- [Input](#-input)
- [Output](#-output)
- [Architecture](#-architecture)
- [Structure](#-structure)
- [Quick Start (Isolated Environment)](#-quick-start-isolated-environment)
- [Decisions](#-decisions)
- [Documentation](#-documentation)

---

## 🎯 Purpose

The ESP32 receives and timestamps CAN frames and streams them to the laptop. The dashboard reads that stream, shows it live, and stores it as CSV.

---

## ✨ Implemented Features

| Area | Capabilities | Status |
|---|---|---|
| Unified Data Contract | `CanFrame` & `DeviceStatus` models + `SourceAdapter` (`ESP32`, `SIMULATOR`, `CSV`, `ASC`, `BLF`) | ✅ Done |
| DBC & Signal Analysis | `.dbc` import, physical scaling, enums, multiplexing, `Physical / Raw / Both` display | ✅ Done |
| Graphs & Bus Load | Live multi-signal plot (Zoom/Pan/Cursor), Min/Avg/Max, ID frequency, Estimated Bus Load % | ✅ Done |
| Frame Inspector & Timing | 3-tab Inspector, A vs B frame comparison, bit-level heatmap, timing violation & missing detection | ✅ Done |
| Filtering & Search | Combined ID/type/payload/signal/time/changed-only filters, buffer search, saved presets | ✅ Done |
| Capture, Export & Replay | CSV/ASC/BLF import & export, step/loop/speed/seek playback, offline analysis, Session Comparison | ✅ Done |
| Rules & Diagnostics | Threshold/timeout/unexpected-ID/silence rules, event markers, TEC/REC error timeline, per-ID bus % | ✅ Done |
| Reports & Test Runner | HTML & pure-Python PDF reports, custom templates, automated Test Case Manager & evidence | ✅ Done |
| Packaging & Freeze Gate | High-load benchmark & `PyInstaller` standalone release verification | ⏸️ After ESP32 |

---

## 📥 Input

Serial stream defined in [Data Formats](../docs/data-formats.md). Unknown protocol versions are rejected.

---

## 📤 Output

| Output | Description |
|---|---|
| Live view | On screen |
| CSV file | Columns defined in [Data Formats](../docs/data-formats.md) |

> 💡 Capture files can contain sensitive vehicle data. `.gitignore` excludes them from Git.

---

## 🏗️ Architecture

The dashboard uses a **Python Backend + Web UI** architecture:

- **Backend (Python):** FastAPI + WebSocket server using `pyserial` to read the ESP32 serial stream, validate/parse records, write CSV logs directly to disk, and stream live updates to the browser.
- **Frontend (Web UI):** Browser interface (HTML/CSS/JS) displaying live frames, ID filters, per-ID summary, statistics, and bus error status.
- **Delivery Packaging:** Run from source during development, or bundled with `PyInstaller` into a standalone executable that starts the local server and opens the Web UI automatically—so receiving teams need no Python installation or source access.

---

## 🗂️ Structure

| Item | Purpose |
|---|---|
| `firmware/app/models.py` | Unified `CanFrame`, `DeviceStatus`, `DeviceInfo`, `DeviceStats`, and decoded signal models |
| `firmware/app/adapters.py` | `Esp32SerialAdapter` (`pyserial`) and `DbcSimulatorAdapter` (DBC-driven traffic, jitter, drops, errors) |
| `firmware/app/protocol.py` | Record parsing (`I`, `F`, `S`, `E`) and `protocol_version` validation |
| `firmware/app/dbc_engine.py` | DBC database loader, signal decoder, scaling, enums, multiplexing, and built-in bench demo DBC |
| `firmware/app/analysis.py` | Frame A vs B diff, bit/byte mutation heatmaps, cadence/timing violations, and advanced search filters |
| `firmware/app/telemetry.py` | Signal time-series, Min/Avg/Max, Estimated Bus Load (wire bits + stuffing), error timeline, bus share % |
| `firmware/app/playback.py` | Unified CSV/ASC/BLF capture reader, frame exporter, and `CapturePlaybackAdapter` |
| `firmware/app/session_compare.py` | Session A vs Session B comparison (counts, bus load, ID cadence, signal deltas) |
| `firmware/app/rules.py` | Rule engine (threshold, timeout, unexpected ID, bus silence) and manual event markers |
| `firmware/app/reports.py` | Interactive HTML and pure-Python PDF report generator with customizable templates |
| `firmware/app/test_runner.py` | Automated Test Case Manager and assertion evidence evaluator |
| `firmware/app/csv_writer.py` | Direct-to-disk CSV output matching [Data Formats](../docs/data-formats.md) |
| `firmware/app/state.py` | Thread-safe live state store, buffers, and query APIs |
| `firmware/app/manager.py` | Session manager coordinating active adapter, decoder, rules, CSV logging, and WebSockets |
| `firmware/app/server.py` | FastAPI REST + WebSocket server bridging backend engines and Web UI |
| `firmware/app/static/` | Gestell Web UI (`index.html`, `styles.css`, `app.js`, `gestell-logo.png`) |
| `firmware/run.py` | CLI entry point with port check, browser auto-launch, and `--reload` dev mode |
| `firmware/start_dashboard.sh` / `stop_dashboard.sh` / `restart_dashboard.sh` | Developer lifecycle management scripts |
| `firmware/package.py` | `PyInstaller` build script for standalone team/client delivery |
| `firmware/tests/` | `pytest` unit and API/WebSocket suite (`39` tests passing) |

---

## 🚀 Quick Start (Isolated Environment)

All dashboard dependencies stay strictly isolated inside `dashboard/firmware/.venv`:

```bash
cd dashboard/firmware
python3 -m venv .venv
./.venv/bin/pip install -r requirements-dev.txt
```

Run the dashboard (starts in Simulated demo mode by default and opens your browser):

```bash
cd dashboard/firmware
./start_dashboard.sh          # foreground (Ctrl+C to stop)
./start_dashboard.sh --bg     # background daemon (logs to dashboard.log)
./start_dashboard.sh --reload # dev mode with auto-reload
./stop_dashboard.sh           # stop any running instance cleanly
./restart_dashboard.sh --bg   # stop and restart cleanly
```

Run tests:

```bash
./.venv/bin/pytest -v
```

Build standalone executable for team delivery (requires `pyinstaller` from `requirements-dev.txt`):

```bash
./.venv/bin/python package.py
```

---

## ✅ Decisions

| Decision | Choice | Notes |
|---|---|---|
| Technology | Python backend + Web UI | FastAPI + WebSocket + `pyserial` + `cantools` + `python-can` + browser UI (`D-13`) |
| Packaging | Script (dev) + Standalone executable (`PyInstaller`) | Zero-install executable launches local server and opens Web UI for receiving teams |
| Plotting | Native HTML5 Canvas charts | Live/multi-signal plots, zoom/pan/cursor, ID frequency, bus load, error timeline |

---

## 📚 Documentation

- [Approved Dashboard Roadmap & Unified Data Contract](Docs/dashboard-roadmap-and-contract.md)
- [Implementation Summary](Docs/implementation-summary.md)

> 💡 Any numbers shown in a demo of this dashboard are clearly labeled as demo data unless they come from a real capture or device.
