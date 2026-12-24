<div align="center">

# 🚗 ESP32 Automotive CAN Logger

**Receive, timestamp, filter and log CAN bus traffic with an ESP32 — ESP-IDF firmware with a layered MCAL / HAL / APP architecture.**

![ESP-IDF](https://img.shields.io/badge/ESP--IDF-v6.1.1-E7352C?logo=espressif&logoColor=white)
![Target](https://img.shields.io/badge/Target-ESP32%20(TWAI)-blue)
![CAN](https://img.shields.io/badge/CAN-2.0A%20%7C%202.0B-green)
![Status](https://img.shields.io/badge/Status-Product%20V1%20%7C%20Dashboard%20Ready%20%7C%20Firmware%20Scaffold-blue)
![License](https://img.shields.io/badge/License-Proprietary-lightgrey)

**Gestell — Professional Embedded Solutions**

</div>

---

## 📑 Table of Contents

- [Overview](#-overview)
- [Features](#-features)
- [Scope](#-scope)
- [Architecture](#-architecture)
- [Hardware](#-hardware)
- [Example Output](#-example-output)
- [Project Structure](#-project-structure)
- [Getting Started](#-getting-started)
- [Testing](#-testing)
- [Roadmap (Product V1)](#-roadmap-product-v1)
- [Potential Applications (V1)](#-potential-applications-v1)
- [Safety Notice](#-safety-notice)
- [Documentation](#-documentation)
- [Team](#-team)
- [License](#-license)

---

## 🎯 Overview

The **ESP32 Automotive CAN Logger (Product V1)** is a **bench & lab, receive-only Classical CAN (2.0A / 2.0B)** analyzer built around the ESP32 TWAI controller and an external 3.3 V CAN transceiver. It captures Standard and Extended CAN frames, timestamps them, applies ID filters, monitors bus errors, keeps frame statistics, and streams the result over USB serial to a laptop dashboard where signals are decoded with `.dbc` files, plotted live, analyzed, and saved as CSV/ASC/BLF.

The project is intended as a **reliable V1 bench foundation** for Gestell's Automotive Embedded work: ECU debugging, CAN communication analysis, and test bench development.

> 💡 **V1 Scope Note:** Product V1 is strictly **bench/testing, receive-only, and Classical CAN 2.0** (tethered via USB to the laptop dashboard). No real vehicle connection or bus transmission is included in V1.

---

## ✨ Features

| Feature | Description | Status |
|---|---|---|
| Standard frames | Receive 11-bit identifier CAN frames | 📋 Planned |
| Extended frames | Receive 29-bit identifier CAN frames | 📋 Planned |
| Timestamping | Microsecond timestamp taken at reception | 📋 Planned |
| ID filtering | Hardware acceptance filter plus software filter | 📋 Planned |
| DLC and payload | Show DLC and data bytes for every frame | 📋 Planned |
| Error monitoring | Bus state and error counters reported periodically | 📋 Planned (ESP32) · ✅ UI Ready |
| CSV logging & Playback | Host tool writes CSV and replays CSV / ASC / BLF | ✅ Dashboard Ready |
| DBC & Signal Analysis | `.dbc` import, decoding, physical values, mux, enums | ✅ Dashboard Ready |
| Graphs, Rules & Reports | Live plots, estimated bus load, rule alerts, HTML/PDF reports, automated test runner | ✅ Dashboard Ready |
| Frame statistics | Total count, rate, and per-ID counters | 📋 Planned (ESP32) · ✅ UI Ready |

> 💡 **Current Status:** The **Laptop Dashboard (`dashboard/firmware/`)** is implemented and verified offline (39/39 tests passing). The **ESP32 firmware (`firmware/`)** is still in Phase 0 scaffold and will be built next before running the final Product V1 Release Candidate / Freeze Gate.

---

## 🚫 Scope (Product V1)

Product V1 is a **bench-only, receive-only Classical CAN analyzer**, focused on deterministic reception and signal analysis.

| In scope (V1) | Out of scope (V1) |
|---|---|
| Classical CAN (CAN 2.0A / 2.0B) | CAN FD |
| Receive-only monitoring (`NORMAL` bench / `LISTEN_ONLY`) | Frame transmission (TX) / ECU simulation |
| Bench testing with a second CAN node | Direct connection to a real vehicle |
| USB-tethered live streaming to Laptop Dashboard | Standalone on-device SD card / Wi-Fi logging |
| Raw frames, DBC signal decoding, graphs, rules & reports | Diagnostic stacks (OBD-II / UDS / J1939) |

> 💡 The ESP32 TWAI controller supports Classical CAN 2.0 only.

---

## 🏗️ Architecture

```
  CAN Bus / Test Node
        │  CAN-H / CAN-L  (120 Ω termination at both bus ends)
        ▼
  ┌───────────────────┐
  │ CAN Transceiver   │   SN65HVD230 (3.3 V)
  └─────────┬─────────┘
            │  TX / RX
            ▼
  ┌──────────────────────────────────────────────┐
  │ ESP32                                        │
  │                                              │
  │   main  (composition root, tasks, queues)    │
  │     │                                        │
  │     ▼                                        │
  │   APP   filter · stats · error monitor ·    │
  │         record formatting                    │
  │     │                                        │
  │     ▼                                        │
  │   HAL   can · serial · led                   │
  │     │                                        │
  │     ▼                                        │
  │   MCAL  twai · uart · timer · gpio           │
  │     │                                        │
  │     ▼                                        │
  │   ESP-IDF drivers                            │
  └─────────┬────────────────────────────────────┘
            │  UART over USB
            ▼
  ┌──────────────────────────────────────────────┐
  │ Laptop: live view + CSV logging (dashboard)  │
  └──────────────────────────────────────────────┘
```

**Layer rules**

| Rule | Description |
|---|---|
| Direction | `main → APP → HAL → MCAL → ESP-IDF` |
| Enforcement | Each layer is an ESP-IDF component with `REQUIRES`, so the build blocks violations |
| APP isolation | APP never includes ESP-IDF headers |
| Upward notification | Lower layers report upward through callbacks or queues |
| Pins | Defined only in the `config` component |

Details: [Architecture](docs/architecture.md) · [Design Decisions](docs/design-decisions.md)

---

## 🧰 Hardware

![Gestell CAN Logger V1 on Test Bench](hardware/v1-in-situ-bench.png)

| Component | Usage |
|---|---|
| ESP32 (TWAI supported) | Classical CAN 2.0 controller |
| 3.3 V CAN Transceiver (`SN65HVD230` or equivalent) | Physical CAN bus interface |
| `DB9-M` (`CiA 102`) & twisted-pair cable | Bus wiring with `120 Ω` termination |
| `USB-C` serial link | Telemetry stream to laptop dashboard |
| Second CAN node (bench) | Periodic test traffic generator |

Details: [Hardware Overview](hardware/README.md) · [BOM](hardware/bom.md) · [Wiring](hardware/wiring.md)

---

## 📟 Example Output

> 💡 Illustrative format only. These are not measured results.

```
Timestamp: 125430 ms
CAN ID:    0x123
DLC:       8
DATA:      11 22 33 44 55 66 77 88

Timestamp: 125440 ms
CAN ID:    0x456
DLC:       4
DATA:      AA BB CC DD
```

The wire format and CSV columns are defined in [Data Formats](docs/data-formats.md).

---

## 📁 Project Structure

```
esp32-automotive-can-logger/
├── README.md
├── LICENSE
├── CHANGELOG.md
├── .gitignore  .gitattributes  .editorconfig
├── .github/                 Issue and PR templates
├── firmware/                ESP-IDF project
│   ├── Src/
│   │   ├── main/            Composition root
│   │   └── components/
│   │       ├── config/      Pins and tunables
│   │       ├── mcal/        twai · uart · timer · gpio
│   │       ├── hal/         can · serial · led
│   │       └── app/         filter · stats · errmon · record
│   └── Test/
│       ├── unit/            PC tests (Unity)
│       ├── mocks/           HAL / MCAL mocks
│       ├── on_target/       Tests running on the ESP32
│       └── bench_node/      Second CAN node (traffic generator)
├── dashboard/               Laptop-side CAN analyzer, DBC decoder, graphs, reports, and logger
│   ├── Docs/                Approved Data Contract & implementation summary
│   └── firmware/            Isolated Python backend (.venv), FastAPI + WebSocket, Web UI, pytest
├── hardware/                Bench hardware setup, BOM, wiring, and product overview
└── docs/                    Architecture, formats, testing, safety, roadmap
```

---

## 🚀 Getting Started

1. Install **ESP-IDF v6.1.1** and set up the toolchain.
2. Build the bench: ESP32, transceiver, bus cable, two 120 Ω terminators, and a second CAN node. See [Wiring](hardware/wiring.md).
3. Adjust bitrate and pins in the `config` component if needed.
4. Build and flash the `firmware/` project with the standard ESP-IDF workflow.
5. Start the dashboard on the laptop (`cd dashboard/firmware && ./start_dashboard.sh`) to run offline DBC simulation, capture analysis, or connect to the ESP32 once flashed.

Full instructions: [User Guide](docs/user-guide.md) · [Dashboard README](dashboard/README.md)

> 💡 The dashboard is ready and testable today via its DBC-driven simulator and CSV/ASC/BLF playback; Step 4 (`firmware/` build & flash) becomes available as ESP32 firmware phases are implemented.

---

## 🧪 Testing

Testing runs on three levels: unit tests on the PC, on-target tests on the ESP32, and bench tests against a second CAN node.

> ⚠️ No accuracy, throughput, or frame-loss figures will be published until they are measured on the bench.

Details: [Testing Plan](docs/testing-plan.md) · [Firmware Test README](firmware/Test/README.md)

---

## 🗺️ Roadmap (Product V1)

| Phase | Goal | Status |
|---|---|---|
| 0 | Project scaffold and documentation | ✅ Done |
| 1 | Dashboard — Core CAN Analyzer (DBC, graphs, frame inspector, filters, CSV) | ✅ Done |
| 2 | Dashboard — Professional Analysis (BLF/ASC, rules, diagnostics timeline, reports, test runner) | ✅ Done |
| 3 | Dashboard Freeze Gate (Performance & `PyInstaller` packaging) | ⏸️ Deferred (after ESP32) |
| 4 | ESP32 Firmware Bring-up & Core (TWAI, filters, stats, error monitor) | ⬜ Next |
| 5 | Hardware Integration, Bench Validation & V1 Release | ⬜ Not started |

Details: [Roadmap](docs/roadmap.md)

---

## 💼 Potential Applications (V1)

| Use Case | How Product V1 helps |
|---|---|
| Automotive ECU Bench Debugging | Observe and decode what an ECU sends on a test bench |
| CAN Communication Analysis | Timing, jitter, ID usage, bus load estimation, and frame statistics |
| Embedded Diagnostics (Passive) | Error counters (`TEC`/`REC`), bus-state visibility, and rule alerts |
| Test Bench Development | Reusable bench logger, DBC-driven simulator, and automated test reports |

> 💡 Product V1 delivers a complete Classical CAN bench & lab receive-only toolset.

---

## ⚠️ Safety Notice

Do **not** connect this prototype to a real vehicle at this stage. Read [Bus Safety](docs/bus-safety.md) before any wiring.

---

## 📚 Documentation

| Document | Description |
|---|---|
| [Architecture](docs/architecture.md) | Layers, components, data flow |
| [Design Decisions](docs/design-decisions.md) | Decisions, rationale, open questions |
| [Data Formats](docs/data-formats.md) | Serial stream and CSV format |
| [Testing Plan](docs/testing-plan.md) | Test levels, bench setup, test cases |
| [Bus Safety](docs/bus-safety.md) | Electrical and vehicle safety notes |
| [User Guide](docs/user-guide.md) | Setup and operation |
| [Roadmap](docs/roadmap.md) | Phases and future work |

---

## 👥 Team

**Gestell — Professional Embedded Solutions**

| Name | Role |
|---|---|
| Hesham | Embedded Systems Engineer |

---

## 📄 License

Proprietary. Copyright © 2026 Gestell. All rights reserved. See [LICENSE](LICENSE).
