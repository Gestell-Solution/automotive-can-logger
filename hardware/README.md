# 🔧 Hardware — Gestell CAN Logger V1

[⬅️ Back to main README](../README.md)

This folder describes the external bench hardware setup and interface specifications for **Product V1** — a **bench & lab, receive-only Classical CAN 2.0A/2.0B** USB analyzer.

---

## 🖼️ Product Bench Setup

![Gestell CAN Logger V1 on Test Bench](v1-in-situ-bench.png)

---

## 📑 Contents

| File | Description |
|---|---|
| [bom.md](bom.md) | Bench test setup bill of materials |
| [wiring.md](wiring.md) | Pin mapping, bus wiring, DB9 `CiA 102` pinout, termination, and bring-up checklist |

---

## 🧱 Overview

| Subsystem | Specification |
|---|---|
| **Controller** | ESP32 (TWAI Classical CAN 2.0A / 2.0B, up to `1 Mbps`) |
| **Physical Interface** | `3.3 V` CAN transceiver (`SN65HVD230` or equivalent) |
| **Bus Connector** | `DB9-M` (`CiA 102` standard pinout) with switchable `120 Ω` termination |
| **Host Connection** | `USB-C` serial link to laptop dashboard |
| **Status Indicators** | `PWR` (Power), `RX` (CAN Activity), `ERR` (Bus Error) |

> 💡 The ESP32 TWAI controller supports Classical CAN 2.0 only, not CAN FD.

> ⚠️ Read [Bus Safety](../docs/bus-safety.md) before wiring or powering any node.
