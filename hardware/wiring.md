# 🔌 Wiring

[⬅️ Back to main README](../README.md)

This document defines the bench wiring. Pin numbers are **proposed defaults** and are changed only in the `config` component.

> ⚠️ Read [Bus Safety](../docs/bus-safety.md) first. Power down before changing wiring.

---

## 📑 Table of Contents

- [Connection Diagram](#-connection-diagram)
- [ESP32 to Transceiver](#-esp32-to-transceiver)
- [Transceiver Pins](#-transceiver-pins)
- [Bus and Termination](#-bus-and-termination)
- [Other ESP32 Pins](#-other-esp32-pins)
- [Checklist](#-checklist)

---

## 🗺️ Connection Diagram

```
  Logger node                                              Test node
  ESP32 ─TX/RX─ SN65HVD230                    SN65HVD230 ─TX/RX─ ESP32

     CAN-H ─────────────┬──────────────────────────┬───────────── CAN-H
                      [120 Ω]                    [120 Ω]
     CAN-L ─────────────┴──────────────────────────┴───────────── CAN-L

     GND ──────────────────────────────────────────────────────── GND
```

> 💡 The two 120 Ω resistors sit at the two physical ends of the bus. If a module already has one, count it.

---

## 🔗 ESP32 to Transceiver

| ESP32 signal | Proposed GPIO | Transceiver pin | Notes |
|---|---|---|---|
| TWAI TX | GPIO 21 | TXD (D) | Proposed. Confirm at bring-up. |
| TWAI RX | GPIO 22 | RXD (R) | Proposed. Confirm at bring-up. |
| 3.3 V | 3V3 | VCC | The transceiver must be 3.3 V |
| Ground | GND | GND | Common ground with every node |

---

## 🔩 Transceiver Pins

SN65HVD230 (8-pin package):

| Pin | Name | Connection |
|---|---|---|
| 1 | D (TXD) | ESP32 TWAI TX |
| 2 | GND | Ground |
| 3 | VCC | 3.3 V |
| 4 | R (RXD) | ESP32 TWAI RX |
| 5 | Vref | Not connected |
| 6 | CANL | Bus CAN-L |
| 7 | CANH | Bus CAN-H |
| 8 | Rs | Ground for high-speed mode |

> 💡 Breakout modules wire some of these pins for you. Check the module's own documentation.

---

## 🚌 Bus and Termination

| Item | Requirement |
|---|---|
| Cable | Twisted pair for CAN-H and CAN-L |
| Termination | One 120 Ω resistor between CAN-H and CAN-L at each end of the bus |
| Count | Exactly two terminations |
| Verification | About 60 Ω between CAN-H and CAN-L with power off |
| Bitrate | Identical on every node |

> ⚠️ Some transceiver modules already include a 120 Ω resistor or a jumper. Count it as one of the two.

---

## 📍 Other ESP32 Pins

| Function | Proposed GPIO | Notes |
|---|---|---|
| Status / CAN RX LED | GPIO 2 | Onboard LED on many DevKits; CAN RX activity indicator |
| Error LED | GPIO 4 | Bus error / drop indicator |
| Serial link | UART0 (USB bridge) | Uses the board's USB-UART bridge |

---

## 🔌 DB9 (`CiA 102`) User Connector Mapping

For enclosed bench units, the external DB9-M CAN connector follows the standard **CiA 102** pinout:

| DB9 Pin | Signal | Notes |
|---|---|---|
| `Pin 2` | `CAN-L` | Dominant low |
| `Pin 7` | `CAN-H` | Dominant high |
| `Pin 3` | `GND` | Common signal ground |

---

## ✅ Checklist

| # | Check | Done |
|---|---|---|
| 1 | Transceiver is 3.3 V and powered from 3V3 | ⬜ |
| 2 | TXD and RXD go to the configured GPIOs | ⬜ |
| 3 | Common ground between ESP32, transceiver, and test node | ⬜ |
| 4 | CAN-H to CAN-H and CAN-L to CAN-L on every node | ⬜ |
| 5 | Two terminations, measured about 60 Ω with power off | ⬜ |
| 6 | Same bitrate configured on all nodes | ⬜ |
| 7 | No vehicle connected | ⬜ |
