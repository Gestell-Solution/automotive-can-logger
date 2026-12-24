# 🧭 Design Decisions

[⬅️ Back to main README](../README.md)

This document records the main decisions, why they were made, and what is still open.

---

## 📑 Table of Contents

- [Decisions](#-decisions)
- [Design Risks](#-design-risks)
- [Open Questions](#-open-questions)

---

## ✅ Decisions

| ID | Decision | Rationale | Status |
|---|---|---|---|
| D-01 | Classical CAN only (2.0A / 2.0B) | The ESP32 TWAI controller supports Classical CAN, not CAN FD | Agreed |
| D-02 | ESP-IDF in C, using the TWAI driver | Matches Gestell's firmware stack and gives full control | Agreed |
| D-03 | Receive only in the first version | Lowest risk. Transmission is a separate, later decision. | Agreed |
| D-04 | Bench first, no real vehicle | Safe, repeatable, and enough to prove the concept | Agreed |
| D-05 | Layered MCAL / HAL / APP as ESP-IDF components | Build-time enforcement of dependency rules | Agreed |
| D-06 | Pins only in the `config` component | One place to change hardware mapping | Agreed |
| D-07 | Unit tests on the PC with Unity and mocks | Fast feedback without hardware | Agreed |
| D-08 | CSV is written by the dashboard on the laptop | Simple. Keeps on-device storage and filesystems out of Product V1. | Proposed |
| D-09 | Text serial protocol in Product V1 | Easy to debug by eye. Binary framing remains an optimization option if UART saturates. | Proposed |
| D-10 | Software timestamp from a microsecond timer | TWAI has no hardware timestamp | Proposed |
| D-11 | Normal mode on the bench, listen-only on real buses | See below | Proposed |
| D-12 | No Service layer yet | Nothing needs it in the first version | Open |
| D-13 | Dashboard uses a Python backend + Web UI | Python handles serial reading (`pyserial`), parsing, and direct CSV writing; Web UI handles the live view in the browser; packaged as a standalone executable (`PyInstaller`) for zero-install team delivery | Agreed |

### D-11: CAN mode

| Mode | Acknowledges frames? | Use |
|---|---|---|
| Normal | Yes | Bench with one other node. A sender with no acknowledging node keeps retransmitting and reports errors. |
| Listen-only | No | Passive monitoring on a bus that already has other nodes |

> 💡 The mode is selected in the `config` component. The bench uses Normal mode so that the test node gets its acknowledgment.

---

## ⚠️ Design Risks

| Risk | Detail | Mitigation |
|---|---|---|
| Serial throughput | A busy 500 kbit/s bus can carry on the order of thousands of frames per second. A text line per frame can exceed what a 921600 baud UART link carries. | Hardware and software filters, drop counters, and a binary protocol or on-device logging in the roadmap |
| Timestamp accuracy | Software timestamp includes latency | Measure on the bench and document |
| Frame loss under load | RX queue or controller buffer can overflow | Count and report, never hide. Validate under load. |
| Transceiver modules | Breakout boards may already include a termination resistor | Check the board and measure the bus before use |

> ⚠️ The throughput risk is the main reason the bench test plan includes a stress test with a drop counter.

---

## ❓ Open Questions

| # | Question |
|---|---|
| 1 | Default bitrate for the first demo (125 / 250 / 500 kbit/s)? |
| 2 | Exact ESP32 board and USB-UART bridge to use? |
| 3 | ESP-IDF version | **Resolved:** Pinned to **ESP-IDF `v6.1.1`**. |
| 4 | Should live `C,SET,...` serial commands (bitrate, mode, filter) be enabled in Product V1 or kept compile-time in `config` first? |
