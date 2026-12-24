# 📖 User Guide

[⬅️ Back to main README](../README.md)

This guide explains how to set up and operate the CAN logger.

> 💡 **Status:** The **Dashboard** is implemented and testable today via its built-in DBC simulator and CSV/ASC/BLF playback. The **ESP32 firmware** is in Phase 0 scaffold and will be built in Phase 4.

---

## 📑 Table of Contents

- [Prerequisites](#-prerequisites)
- [Hardware Setup](#-hardware-setup)
- [Configuration](#-configuration)
- [Build and Flash](#-build-and-flash)
- [Running the Dashboard](#-running-the-dashboard)
- [Reading the Output](#-reading-the-output)
- [Troubleshooting](#-troubleshooting)

---

## ✅ Prerequisites

| Item | Notes |
|---|---|
| ESP-IDF `v6.1.1` | Installed and exported in your shell |
| ESP32 board with TWAI | See [BOM](../hardware/bom.md) |
| 3.3 V CAN transceiver | SN65HVD230 or equivalent |
| Second CAN node | Sends periodic frames for the bench |
| Laptop | Runs the dashboard |

---

## 🔌 Hardware Setup

1. Follow [Wiring](../hardware/wiring.md) to connect the ESP32 to the transceiver.
2. Connect the transceiver to the bus (CAN-H, CAN-L, ground).
3. Verify exactly two 120 Ω terminations at the bus ends.
4. Connect the ESP32 to the laptop by USB.

> ⚠️ Read [Bus Safety](bus-safety.md) first.

---

## ⚙️ Configuration

All hardware settings live in the `config` component.

| Setting | Notes |
|---|---|
| TX and RX pins | Proposed defaults are listed in [Wiring](../hardware/wiring.md) |
| CAN bitrate | Must match every node on the bus |
| CAN mode | Normal (bench) or listen-only (passive monitoring) |
| Serial baud rate | Must match the dashboard setting |
| Filters | Default accepts all frames |

---

## 🛠️ Build and Flash

Use the standard ESP-IDF workflow on the `firmware/` project: set the target to ESP32, build, flash, and open the monitor. See the ESP-IDF documentation for your platform.

---

## 🖥️ Running the Dashboard

Start the dashboard from [dashboard/README.md](../dashboard/README.md) (either via the Python backend script in development, or by launching the standalone packaged executable for end-user/team delivery, which starts the local server and opens the Web UI in your browser). Select the serial port and baud rate. The dashboard shows frames live and writes a CSV file.

---

## 👀 Reading the Output

| Item | Where to read about it |
|---|---|
| Record types and fields | [Data Formats](data-formats.md) |
| CSV columns | [Data Formats](data-formats.md) |
| Error and statistics values | [Architecture](architecture.md) |

---

## 🩺 Troubleshooting

| Symptom | Possible cause | Check |
|---|---|---|
| No frames | Bitrate mismatch | Same bitrate on all nodes |
| No frames | Wiring | TXD / RXD to the right ESP32 pins, common ground |
| No frames | Missing or extra termination | Measure about 60 Ω between CAN-H and CAN-L with power off |
| Sender reports errors | No node acknowledges | Use Normal mode on the bench, not listen-only |
| Many bus errors | Bad cable or termination | Shorten the cable, check the terminators |
| Missing frames in CSV | Serial throughput | Check the drop counters, add a filter, reduce traffic |
| Garbled text | Wrong baud rate | Match the dashboard to the firmware setting |
