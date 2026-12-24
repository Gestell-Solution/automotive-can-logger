# 🗺️ Roadmap (Product V1)

[⬅️ Back to main README](../README.md)

This document defines the roadmap for **Product V1** — a **bench & lab, receive-only Classical CAN (2.0A / 2.0B)** analyzer built around the ESP32 TWAI controller and the laptop Dashboard.

---

## 📑 Table of Contents

- [Project Phases](#-project-phases)
- [Dashboard Capabilities (Product V1)](#-dashboard-capabilities-product-v1)
- [Capability Boundaries](#-capability-boundaries)
- [Dashboard Freeze Gate](#-dashboard-freeze-gate)
- [V1 Optimization Candidates](#-v1-optimization-candidates)
- [Potential Applications (V1)](#-potential-applications-v1)

---

## 🪜 Project Phases

| Phase | Goal | Deliverables | Status |
|---|---|---|---|
| 0 | Scaffold | Repository, docs, firmware and test skeleton | ✅ Done |
| 1 | Dashboard — Core Analyzer | Unified Data Contract, DBC decoding, graphs, advanced frame analysis, filtering, CSV playback | ✅ Done |
| 2 | Dashboard — Professional Analysis & Testing | BLF/ASC import & replay, rule engine, diagnostics timeline, HTML/PDF reports, test case manager | ✅ Done |
| 3 | Dashboard Feature Freeze & RC | Packaging (`PyInstaller`), performance validation, regression suite, frozen Data Contract | ⏸️ Deferred (after ESP32) |
| 4 | ESP32 Firmware Bring-up & Core | TWAI init, Standard/Extended reception, filters, stats, error monitoring, serial output | ⬜ Next |
| 5 | Hardware Integration & V1 Release | Connect ESP32 to Dashboard via `Esp32SerialAdapter`, execute bench test plan, document limits | ⬜ Not started |

> 💡 Full Dashboard specification, Data Contract diagram, and feature IDs live in [Dashboard Roadmap & Data Contract](../dashboard/Docs/dashboard-roadmap-and-contract.md).

---

## 🚀 Dashboard Capabilities (Product V1)

### Core CAN Analyzer (Phase 1)
All core decoding, visualization, frame/timing inspection, filtering, and CSV capture/playback are implemented and verified offline before ESP32 hardware integration:
- **CAN Data Analysis:** DBC import, signal decoding, physical value conversion (`factor`/`offset`), signal metadata, multiplexed signals, enum/value tables, Raw/Physical toggle (`V1-01` – `V1-07`).
- **Graphs & Visualization:** Live signal plot, multi-signal plot, CAN ID frequency graph, **Estimated Bus Load**, Min/Max/Avg stats, Zoom/Pan/Cursor (`V1-08` – `V1-13`).
- **Advanced Frame Analysis:** Frame comparison, bit-level analysis, same-ID history, timing analysis, missing frame detection (`V1-14` – `V1-18`).
- **Advanced Filtering:** Multi-condition search by ID, payload, signal, changed-only, time range, presets (`V1-19`).
- **Capture & Offline Playback:** CSV capture session manager, CSV playback through the same live pipeline, offline analysis (`V1-20` – `V1-22`).

### Professional Analysis & Testing (Phase 2)
- **Extended Formats & Replay:** BLF/ASC import, advanced replay controls, session comparison, export selected frames (`V2-01` – `V2-05`).
- **Automation & Events:** Rule engine, threshold alerts, signal timeout, unexpected ID, periodic detection, bus silence, event markers (`V2-06` – `V2-12`).
- **Diagnostics History:** Error history & timeline, per-ID bus contribution (`V2-13` – `V2-14`).
- **Reporting & Test Runner:** HTML/PDF reports, custom templates, test case manager, automated test execution & evidence (`V2-15` – `V2-20`).

### Hardware Integration (Phases 4–5)
- **ESP32 TWAI Integration:** Real hardware serial streaming via `Esp32SerialAdapter`, live device diagnostics (`I`, `S`, `E` records), and hardware bus health validation (`FW-01` – `FW-03`).

---

## 🔒 Capability Boundaries (Product V1)

| Category | Scope | Examples |
|---|---|---|
| **Dashboard Only** | Completed & tested before ESP32 | DBC decoding, physical conversion, multiplexing, enums, graphs, frame comparison, bit analysis, filtering, CSV/ASC/BLF playback, rule engine, HTML/PDF reports |
| **Dashboard + ESP32 Data Contract** | Built in Dashboard now; accuracy verified on ESP32 in Phase 5 | Timestamps, **Estimated Bus Load**, error rate monitoring, bus-off history, recovery tracking, RX missed/overrun, live timing violations |
| **Out of Scope for V1** | Excluded from V1 hardware & firmware | CAN transmission (TX), CAN FD, direct real-vehicle connection, on-device SD/Wi-Fi logging, active diagnostic protocols |

> ⚠️ **Technical Note:** ESP32 TWAI reports bus state and error counters (`TEC`, `REC`, `bus_errors`, `rx_missed`, `rx_overrun`) via `E` records, not raw CAN error frames. Bus load in the dashboard is labeled **Estimated Bus Load** and accounts for frame overhead and bit-stuffing, noting when hardware filters or dropped frames affect visibility.

---

## 🚦 Dashboard Freeze Gate

1. **Core Analyzer Complete** — ✅ Done (verified via DBC simulator & CSV files).
2. **Professional Analysis Complete (Features)** — ✅ Done (BLF/ASC, replay, rules, diagnostics timeline, HTML/PDF reports, and test manager verified offline).
3. **Integration Contract Approved** — Unified `CanFrame`, `DeviceStatus`, `SourceAdapter`, and ESP32 serial protocol locked.
4. **Dashboard Release Candidate** — Packaging (`PyInstaller`), load/performance tests, and regression tests passing.
5. **Dashboard Feature Freeze** — No new dashboard features (bug/compatibility fixes only during ESP32 integration).
6. **ESP32 Integration** — Connect real hardware through `Esp32SerialAdapter` and validate against simulator baselines.

---

## 🔧 V1 Optimization Candidates

| Item | Notes |
|---|---|
| Binary serial protocol (`protocol_version = 2`) | Optional V1 throughput optimization if ASCII over 921600 baud UART drops frames under heavy bench load |
| Live `C,SET,...` command acknowledgment | Formalize device ACK/NACK for runtime bitrate, mode, and filter changes from the UI |

---

## 💼 Potential Applications (V1)

| Use Case | Builds on |
|---|---|
| Automotive ECU Bench Debugging | DBC decoding, logger, filters |
| CAN Communication Analysis | Statistics, timing, graphs, reporting |
| Passive Bus Diagnostics | Error counters (`TEC`/`REC`), bus-state monitoring, rule alerts |
| Test Bench Development | DBC-driven simulator, bench node, and automated test runner |
