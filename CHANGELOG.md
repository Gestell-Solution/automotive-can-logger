# 📝 Changelog

All notable changes to this project are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project aims to follow [Semantic Versioning](https://semver.org/).

---

## [Unreleased]

### Added
- **Project & Firmware Scaffold:**
  - Repository structure, documentation (`docs/`, `hardware/`), and Markdown style.
  - ESP-IDF project skeleton (`firmware/`) with `config`, MCAL, HAL, and APP component folders plus `unit`, `mocks`, `on_target`, and `bench_node` test folders.
  - Repository files: `.gitignore`, `.gitattributes`, `.editorconfig`, `LICENSE`, and GitHub issue/PR templates.
- **Dashboard — Core CAN Analyzer (`dashboard/firmware/`):**
  - Isolated Python virtual environment (`dashboard/firmware/.venv`), FastAPI + WebSocket backend, and Gestell-themed Web UI.
  - Unified Data Contract (`CanFrame`, `DeviceStatus`, `DeviceInfo`, `DeviceStats`) and `SourceAdapter` architecture (`Esp32SerialAdapter`, `DbcSimulatorAdapter`, `CapturePlaybackAdapter`).
  - DBC Engine (`cantools`): `.dbc` import, signal decoding, `factor`/`offset` physical scaling, enums/value tables, multiplexed signals, and `Physical / Raw / Both` display modes.
  - Interactive Graphs: Live & multi-signal plots with Zoom/Pan/Cursor, Min/Avg/Max stats, CAN ID frequency chart, and Estimated Bus Load (wire-bit & bit-stuffing model).
  - Advanced Frame Analysis: 3-tab Frame Inspector (`Overview`, `Bytes & Bits`, `Timing`), Frame A vs B comparison, bit-change heatmap, same-ID history, timing violation & missing-frame detection, and combined search filters with saved presets.
  - CSV Capture Session Manager, timeline playback, and instant offline analysis.
- **Dashboard — Professional Analysis & Testing (`dashboard/firmware/`):**
  - `.blf` and `.asc` capture import/export (`python-can`), advanced replay controls (`step`, `loop`, `jump ms`), and Session A vs Session B comparison.
  - Automation Rule Engine (`SIGNAL_THRESHOLD`, `SIGNAL_TIMEOUT`, `ID_TIMEOUT`, `UNEXPECTED_ID`, `BUS_SILENCE`), manual Event Markers, periodic/aperiodic cadence classification, Error History (`TEC`/`REC`) timeline, and Per-ID Bus Contribution %.
  - Report Generator (HTML, pure-Python PDF 1.4, and custom templates) plus Automated Test Case Manager with pass/fail assertions and evidence tracking.
  - Developer lifecycle scripts (`start_dashboard.sh`, `stop_dashboard.sh`, `restart_dashboard.sh`) and 39 passing `pytest` tests.

### Notes
- ESP32 firmware (`firmware/`) is still at the Phase 0 skeleton stage and has not been implemented or built against ESP-IDF yet.
- Dashboard Release Candidate verification (Stage 4: high-load performance validation, `PyInstaller` packaging, and Product V1 Feature Freeze Gate) is deferred until after ESP32 firmware implementation.
