# 📋 Gestell CAN Logger Dashboard — Implementation Summary

[⬅️ Back to Dashboard README](../README.md) · [Approved Roadmap & Data Contract](dashboard-roadmap-and-contract.md)

This document summarizes the implementation of the **Gestell ESP32 Automotive CAN Logger Dashboard (Product V1)** — covering both the **Core CAN Analyzer (`V1-01`–`V1-22`)** and **Professional Analysis Stages 1–3 (`V2-01`–`V2-20`)** feature sets. Final Release Candidate packaging and performance benchmarking (Stage 4 / Freeze Gate) are scheduled after ESP32 firmware implementation.

---

## ✅ 1. Architecture & Data Contract (`D-13`)

- **Backend (Python):** FastAPI + WebSocket + `pyserial` + `cantools` + `python-can`, isolated inside `dashboard/firmware/.venv/`.
- **Unified Data Contract (`app/models.py`, `app/adapters.py`):** Every source (`Esp32SerialAdapter`, `DbcSimulatorAdapter`, `CapturePlaybackAdapter`) outputs `CanFrame`, `DeviceStatus`, `DeviceInfo`, and `DeviceStats` with explicit `source_type` (`SIMULATOR | ESP32 | CSV | ASC | BLF`).
- **Delivery Packaging (`package.py`):** Configured for `PyInstaller` single-file executable delivery (to be built in Stage 4 after ESP32 integration).

---

## 🧱 2. Dashboard Modules (`dashboard/firmware/`)

| Path | Responsibility |
|---|---|
| `app/models.py` | Unified `CanFrame`, `DeviceStatus`, `DeviceInfo`, `DeviceStats`, `DecodedSignal`, `DecodedMessage` |
| `app/adapters.py` | `Esp32SerialAdapter` and DBC-driven `DbcSimulatorAdapter` (jitter, missing frames, bus errors) |
| `app/protocol.py` | Parses/validates ESP32 ASCII lines (`I`, `F`, `S`, `E`) and rejects unknown `protocol_version` |
| `app/dbc_engine.py` | `.dbc` loader/decoder (`cantools`), physical factor/offset, enums, multiplexing, built-in demo DBC |
| `app/analysis.py` | Frame A vs B diff, byte/bit change heatmaps, cadence/timing violations, combined search filters |
| `app/telemetry.py` | Signal time-series, Min/Avg/Max, Estimated Bus Load (wire bits + stuffing), error timeline, bus share % |
| `app/playback.py` | CSV/ASC/BLF importer, filtered frame exporter, and `CapturePlaybackAdapter` (step, loop, jump, seek) |
| `app/session_compare.py` | Session A vs Session B comparison across counts, bus load, ID cadence, and signal deltas |
| `app/rules.py` | Rule engine (`SIGNAL_THRESHOLD`, `SIGNAL_TIMEOUT`, `ID_TIMEOUT`, `UNEXPECTED_ID`, `BUS_SILENCE`) & markers |
| `app/reports.py` | Interactive HTML and pure-Python PDF 1.4 report generator with executive/engineering/QA templates |
| `app/test_runner.py` | Automated Test Case Manager & assertion evidence evaluator |
| `app/csv_writer.py` | Thread-safe direct-to-disk CSV writer (`docs/data-formats.md` schema) |
| `app/state.py` | Thread-safe live state store, buffers, and query APIs |
| `app/manager.py` | Session coordinator wiring adapters, DBC, rules, test runner, CSV logging, and WebSockets |
| `app/server.py` | FastAPI REST + `/ws` WebSocket server |
| `app/static/` | Gestell Web UI (`index.html`, `styles.css`, `app.js`, `gestell-logo.png`) |
| `run.py` & `*.sh` | Entry point (`run.py`) + `start_dashboard.sh`, `stop_dashboard.sh`, `restart_dashboard.sh` |
| `package.py` | `PyInstaller` standalone build script |
| `tests/` | `pytest` unit and integration suite (`39 / 39` passing) |

---

## 🎨 3. Web UI Views (`app/static/`)

1. **`Live frames`:** Real-time frame stream, **Physical / Raw / Both** display toggle, **3-tab Frame Inspector** (`Overview` | `Bytes & Bits` | `Timing`) with `Prev`/`Next`, `Follow`, `Set A` / `Compare w/ A`, **Advanced Filters + Presets**, **CSV / ASC / BLF Export**, and **Playback Transport Bar**.
2. **`By ID`:** Per-ID byte diff highlights, cadence classification (`PERIODIC` / `APERIODIC`), expected vs avg period, jitter, bus %, and timing violation log.
3. **`Signals & DBC`:** `.dbc` file import, live decoded signals table, and full bit-layout/scaling catalog.
4. **`Graphs`:** Interactive HTML5 Canvas multi-signal plot (Zoom, Pan, Cursor), Min/Avg/Max table, Estimated Bus Load curve, and CAN ID frequency chart.
5. **`Rules & Events`:** Rule builder, active rule toggles, manual Event Markers, and consolidated alerts timeline.
6. **`Bus health`:** Bus state, `TEC`/`REC`/error counters, `TEC`/`REC`/error timeline plot, state transition history, and Per-ID Bus Contribution %.
7. **`Reports & Tests`:** HTML & PDF report generation with custom section templates, plus Automated Test Case Manager & Evidence table.
8. **`Settings`:** CAN/serial configuration, simulator controls, Display Preferences (`Physical / Raw / Both`), Capture Session Manager, and Session Comparison.

---

## 🧪 4. Verification

- **Automated tests (`pytest -v`):** **39 / 39 passing** across protocol, CSV writer, DBC engine, adapters, analysis, telemetry, playback/BLF/ASC, session comparison, rules/diagnostics, and HTML/PDF reports + test runner.
- **Frontend syntax (`node --check app/static/app.js`):** Passing.
