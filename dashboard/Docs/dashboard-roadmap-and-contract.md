# 📐 Dashboard Approved Roadmap & Unified Data Contract

[⬅️ Back to Dashboard README](../README.md) · [Project Roadmap](../../docs/roadmap.md)

This document is the official engineering specification for the **Gestell CAN Logger Dashboard (Product V1)** — covering both the **Core CAN Analyzer** and **Professional Analysis & Testing** feature sets prior to **ESP32 Hardware Integration**, followed by **Dashboard Feature Freeze**.

---

## 1. Core Architectural Principle: Unified Data Contract

Analysis, decoding, visualization, capture, and testing engines must never couple directly to the ESP32 ASCII serial format. Every data source passes through a **Source Adapter** that produces the unified internal models:

```mermaid
flowchart TB
    A["ESP32 Serial Stream"] --> D["Source Adapter"]
    B["DBC-Driven CAN Simulator"] --> D
    C["CSV / ASC / BLF Files"] --> D

    D --> E["Unified CanFrame & DeviceStatus Models"]
    E --> F["DBC Decoder"]
    E --> G["Analysis Engine"]
    E --> H["Capture Engine"]
    F --> I["Signal Engine"]
    G --> J["Testing Engine"]
    I --> J
    H --> J
    J --> K["Dashboard UI"]
    G --> K
    I --> K
    H --> K
```

### Unified Models

- **`CanFrame`**:
  - `timestamp_us: int`
  - `can_id: int`
  - `is_extended: bool`
  - `is_remote: bool`
  - `is_error: bool`
  - `dlc: int`
  - `data: bytes`
  - `source_type: str` (`"SIMULATOR" | "ESP32" | "CSV" | "BLF" | "ASC"`)
- **`DeviceStatus`**:
  - `bus_state: str` (`"RUNNING" | "BUS_OFF" | "RECOVERING" | "STOPPED"`)
  - `tx_error_counter: int`
  - `rx_error_counter: int`
  - `bus_errors: int`
  - `rx_missed: int`
  - `rx_overrun: int`
  - `source_type: str`

### Mandatory Engineering Rules

1. **Playback uses the exact same pipeline as Live Data** — no separate decoder or analysis path.
2. **Estimated Bus Load** accounts for frame format (`STD` vs `EXT`), `DLC`, arbitration/control/CRC/ACK/EOF overhead, estimated bit stuffing, inter-frame spacing, and configured bitrate — and explicitly flags when hardware filters or dropped frames limit visibility.
3. **Error Events vs. Raw Error Frames** — ESP32 TWAI provides bus state and error counters (`DeviceStatus`), not raw CAN error frames on the wire.
4. **DBC-Driven Simulator** — supports loading a DBC, generating valid signal values (with ramps/cycles), configurable cycle times, timing jitter, missing frame injection, and clearly labeled simulated bus errors.

---

## 2. Product V1 Dashboard Feature Matrix

### Core CAN Analyzer (Milestone 1) — ✅ Done (22 / 22)

| ID | Feature | Priority | Stage | Status |
|---|---|---|---|---|
| V1-01 | DBC File Import | P0 | Stage 1 | ✅ Done |
| V1-02 | Signal Decoding | P0 | Stage 1 | ✅ Done |
| V1-03 | Physical Value Conversion | P0 | Stage 1 | ✅ Done |
| V1-04 | Signal Details (Start bit, Length, Endianness, Signed) | P0 | Stage 1 | ✅ Done |
| V1-05 | Multiplexed Signals | P1 | Stage 1 | ✅ Done |
| V1-06 | Enum / Value Tables | P0 | Stage 1 | ✅ Done |
| V1-07 | Raw / Physical Toggle (+ Both mode) | P0 | Stage 1 | ✅ Done |
| V1-08 | Live Signal Plot | P0 | Stage 3 | ✅ Done |
| V1-09 | Multi-Signal Plot | P0 | Stage 3 | ✅ Done |
| V1-10 | CAN ID Frequency Graph | P0 | Stage 3 | ✅ Done |
| V1-11 | Estimated Bus Load | P1 | Stage 3 | ✅ Done |
| V1-12 | Min / Max / Average | P0 | Stage 3 | ✅ Done |
| V1-13 | Zoom / Pan / Cursor | P0 | Stage 3 | ✅ Done |
| V1-14 | Frame Comparison | P0 | Stage 2 | ✅ Done |
| V1-15 | Bit-Level Analysis | P1 | Stage 2 | ✅ Done |
| V1-16 | Same ID History | P0 | Stage 2 | ✅ Done |
| V1-17 | Timing Analysis | P0 | Stage 2 | ✅ Done |
| V1-18 | Missing Frame Detection | P0 | Stage 2 | ✅ Done |
| V1-19 | Advanced Filtering | P0 | Stage 2 | ✅ Done |
| V1-20 | CSV Capture Manager | P0 | Stage 4 | ✅ Done |
| V1-21 | CSV Playback | P0 | Stage 4 | ✅ Done |
| V1-22 | Offline Analysis | P0 | Stage 4 | ✅ Done |

### Professional CAN Analysis & Testing (Milestone 2) — ✅ Done (20 / 20)

| ID | Feature | Priority | Stage | Status |
|---|---|---|---|---|
| V2-01 | BLF Import | P0 | Stage 1 | ✅ Done |
| V2-02 | ASC Import | P0 | Stage 1 | ✅ Done |
| V2-03 | Advanced Replay Controls | P0 | Stage 1 | ✅ Done |
| V2-04 | Session Comparison | P0 | Stage 1 | ✅ Done |
| V2-05 | Export Selected Frames | P1 | Stage 1 | ✅ Done |
| V2-06 | Rule Engine | P0 | Stage 2 | ✅ Done |
| V2-07 | Threshold Alerts | P0 | Stage 2 | ✅ Done |
| V2-08 | Signal Timeout | P0 | Stage 2 | ✅ Done |
| V2-09 | Unexpected ID Detection | P0 | Stage 2 | ✅ Done |
| V2-10 | Periodic Message Detection | P0 | Stage 2 | ✅ Done |
| V2-11 | Bus Silence Detection | P0 | Stage 2 | ✅ Done |
| V2-12 | Event Markers | P1 | Stage 2 | ✅ Done |
| V2-13 | Error History & Timeline | P0 | Stage 2 | ✅ Done |
| V2-14 | Per-ID Bus Contribution | P1 | Stage 2 | ✅ Done |
| V2-15 | HTML Reports | P0 | Stage 3 | ✅ Done |
| V2-16 | PDF Reports | P1 | Stage 3 | ✅ Done |
| V2-17 | Custom Report Templates | P2 | Stage 3 | ✅ Done |
| V2-18 | Test Case Manager | P0 | Stage 3 | ✅ Done |
| V2-19 | Automated Test Execution | P0 | Stage 3 | ✅ Done |
| V2-20 | Test Results & Evidence | P0 | Stage 3 | ✅ Done |

### Hardware Integration (Phases 4–5) — ⬜ Next

| ID | Feature | Dependency |
|---|---|---|
| FW-01 | ESP32 TWAI Integration (`Esp32SerialAdapter`) | Firmware |
| FW-02 | Live Device Diagnostics (`I`, `S`, `E` records) | Firmware |
| FW-03 | Hardware Bus Health & Bench Validation | Firmware |

---

## 3. Dashboard Feature Freeze Gate

1. **Core CAN Analyzer Complete** — ✅ Done (verified with DBC simulator & CSV files).
2. **Professional Analysis Complete (Features)** — ✅ Done (BLF/ASC, replay, rules, diagnostics timeline, HTML/PDF reports, and test manager implemented & unit-tested).
3. **Integration Contract Approved** — Serial protocol (`docs/data-formats.md`) + `CanFrame` + `DeviceStatus` defined.
4. **ESP32 Firmware Implementation** — ⬜ Next (per project decision: Stage 4 Freeze Gate runs after ESP32 firmware bring-up).
5. **Dashboard Release Candidate & Feature Freeze** — ⏸️ Deferred until after ESP32 firmware (`PyInstaller` packaging, load/performance benchmarks, regression check).
6. **ESP32 Integration** — Connect real hardware via `Esp32SerialAdapter` and validate against simulator baselines.
