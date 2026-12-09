# 🔧 Hardware

[⬅️ Back to main README](../README.md)

This folder describes the bench hardware for the CAN logger.

---

## 📑 Contents

| File | Description |
|---|---|
| [bom.md](bom.md) | Bill of materials |
| [wiring.md](wiring.md) | Pin mapping, bus wiring, termination, checklist |

---

## 🧱 Overview

| Part | Role |
|---|---|
| ESP32 | CAN controller (TWAI) and firmware host |
| SN65HVD230 (or equivalent 3.3 V transceiver) | Physical CAN interface |
| Twisted-pair bus cable | CAN-H and CAN-L |
| 2 × 120 Ω | Bus termination |
| Second CAN node | Bench traffic source |

> 💡 The ESP32 TWAI controller needs an external transceiver. It supports Classical CAN only, not CAN FD.

> ⚠️ Read [Bus Safety](../docs/bus-safety.md) before wiring.
