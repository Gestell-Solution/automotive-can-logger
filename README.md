<div align="center">

# 🚗 ESP32 Automotive CAN Logger

**Receive, timestamp, filter and log CAN bus traffic with an ESP32 — ESP-IDF firmware with a layered MCAL / HAL / APP architecture.**

![ESP-IDF](https://img.shields.io/badge/ESP--IDF-v5.x-E7352C?logo=espressif&logoColor=white)
![Target](https://img.shields.io/badge/Target-ESP32%20(TWAI)-blue)
![CAN](https://img.shields.io/badge/CAN-2.0A%20%7C%202.0B-green)
![Status](https://img.shields.io/badge/Status-Scaffold-orange)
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
- [Roadmap](#-roadmap)
- [Potential Services](#-potential-services)
- [Safety Notice](#-safety-notice)
- [Documentation](#-documentation)
- [Team](#-team)
- [License](#-license)

---

## 🎯 Overview

The **ESP32 Automotive CAN Logger** is a receive-only CAN bus logger built around the ESP32 TWAI controller and an external CAN transceiver. It captures Standard and Extended CAN frames, timestamps them, applies ID filters, monitors bus errors, keeps basic frame statistics, and streams the result to a laptop where it is displayed live and saved as CSV.

The project is intended as a **foundation** for Gestell's Automotive Embedded work: ECU debugging, CAN communication analysis, and test bench development.

> 💡 **Note:** The first demo is bench-only. A second CAN node sends periodic frames, and no real vehicle is involved.

---

## ✨ Features

| Feature | Description | Status |
|---|---|---|
| Standard frames | Receive 11-bit identifier CAN frames | 📋 Planned |
| Extended frames | Receive 29-bit identifier CAN frames | 📋 Planned |
| Timestamping | Microsecond timestamp taken at reception | 📋 Planned |
| ID filtering | Hardware acceptance filter plus software filter | 📋 Planned |
| DLC and payload | Show DLC and data bytes for every frame | 📋 Planned |
| Error monitoring | Bus state and error counters reported periodically | 📋 Planned |
| CSV logging | Host tool writes every received frame to a CSV file | 📋 Planned |
| Frame statistics | Total count, rate, and per-ID counters | 📋 Planned |

> ⚠️ **Status:** This repository currently contains the project scaffold only. No feature above is implemented or tested yet.

---

## 🚫 Scope

This project is a **core logger**, not a complete CAN analyzer or a finished product.

| In scope | Out of scope (for now) |
|---|---|
| Classical CAN (CAN 2.0A / 2.0B) | CAN FD |
| Receive only | Frame transmission to the bus |
| Bench testing with a second node | Connection to a real vehicle |
| Raw frames, ID, DLC, payload | DBC decoding, signal decoding |
| Basic statistics | Bus load analysis, OBD-II / UDS / J1939 protocols |

> 💡 The ESP32 TWAI controller supports Classical CAN only. CAN FD would require different hardware.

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

| Component | Usage |
|---|---|
| ESP32 (TWAI supported) | CAN controller |
| SN65HVD230 or equivalent 3.3 V transceiver | Physical CAN interface |
| CAN bus cable (twisted pair) | Bus wiring |
| 120 Ω resistors (two) | Bus termination |
| Laptop | Logging and visualization |
| Second CAN node (bench) | Periodic test traffic |

Details: [Hardware README](hardware/README.md) · [BOM](hardware/bom.md) · [Wiring](hardware/wiring.md)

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
├── dashboard/               Laptop-side live view and CSV logger
├── hardware/                BOM and wiring
└── docs/                    Architecture, formats, testing, safety, roadmap
```

---

## 🚀 Getting Started

1. Install ESP-IDF v5.x and set up the toolchain.
2. Build the bench: ESP32, transceiver, bus cable, two 120 Ω terminators, and a second CAN node. See [Wiring](hardware/wiring.md).
3. Adjust bitrate and pins in the `config` component if needed.
4. Build and flash the `firmware/` project with the standard ESP-IDF workflow.
5. Start the dashboard on the laptop to view frames and write the CSV log.

Full instructions: [User Guide](docs/user-guide.md)

> ⚠️ The firmware and dashboard are not implemented yet, so steps 4 and 5 become available after Phase 1 and Phase 3 of the [Roadmap](docs/roadmap.md).

---

## 🧪 Testing

Testing runs on three levels: unit tests on the PC, on-target tests on the ESP32, and bench tests against a second CAN node.

> ⚠️ No accuracy, throughput, or frame-loss figures will be published until they are measured on the bench.

Details: [Testing Plan](docs/testing-plan.md) · [Firmware Test README](firmware/Test/README.md)

---

## 🗺️ Roadmap

| Phase | Goal | Status |
|---|---|---|
| 0 | Project scaffold and documentation | ✅ Done |
| 1 | Bring-up: Standard frame reception | ⬜ Not started |
| 2 | Extended frames, filters, statistics, error monitoring | ⬜ Not started |
| 3 | Dashboard and CSV logging | ⬜ Not started |
| 4 | Bench validation and results report | ⬜ Not started |
| 5 | Extensions (binary protocol, SD logging, DBC decoding) | ⬜ Not started |

Details: [Roadmap](docs/roadmap.md)

---

## 💼 Potential Services

| Service | How this project helps |
|---|---|
| Automotive ECU Debugging | Observe what an ECU sends on the bus |
| CAN Communication Analysis | Timing, ID usage, and frame statistics |
| CAN Gateway Development | Reception layer that a gateway can build on |
| Embedded Diagnostics | Error counters and bus-state visibility |
| Test Bench Development | Reusable bench logger and traffic generator |

> 💡 These are possible directions. This repository is a foundation, not a finished product for any of them.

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
