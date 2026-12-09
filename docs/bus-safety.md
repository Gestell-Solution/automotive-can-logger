# ⚠️ Bus Safety

[⬅️ Back to main README](../README.md)

This document lists electrical and vehicle safety notes for working with this project.

---

## 📑 Table of Contents

- [Current Policy](#-current-policy)
- [Electrical Notes](#-electrical-notes)
- [Bus Wiring Notes](#-bus-wiring-notes)
- [Before Any Vehicle Connection](#-before-any-vehicle-connection)

---

## 🚦 Current Policy

| Item | Policy |
|---|---|
| Real vehicle | **Not allowed** at this stage |
| Transmission on the bus | Not implemented |
| Test environment | Bench with a second CAN node only |

---

## ⚡ Electrical Notes

| Topic | Note |
|---|---|
| Logic level | The ESP32 is 3.3 V only. Use a 3.3 V transceiver such as the SN65HVD230. |
| Common ground | All nodes on the bench need a shared ground reference. |
| USB power | A laptop USB port can introduce ground loops. Consider isolation for longer-term setups. |
| Wiring changes | Power down before changing bus wiring. |
| Static | Handle boards with normal ESD precautions. |

---

## 🔌 Bus Wiring Notes

| Topic | Note |
|---|---|
| Termination | Two 120 Ω resistors, one at each end of the bus, and no more |
| Check | With power off, a correctly terminated bus measures about 60 Ω between CAN-H and CAN-L |
| Breakout boards | Some boards include a termination resistor or a jumper. Check before adding more. |
| Cable | Twisted pair, kept short for the bench |
| Bitrate | All nodes on the bus must use the same bitrate |

---

## 🚗 Before Any Vehicle Connection

A vehicle connection is a separate decision and needs its own review. At minimum:

| # | Requirement |
|---|---|
| 1 | Only on vehicles you are authorized to work on |
| 2 | Listen-only mode, so the logger does not acknowledge or drive the bus |
| 3 | Proper input protection and, preferably, isolation between the vehicle and the laptop |
| 4 | A written procedure and a rollback plan |
| 5 | No transmission onto the vehicle bus |
| 6 | Treat captured data as sensitive. It is excluded from Git by `.gitignore`. |

> ⚠️ Even receive-only tools can disturb a bus if wired wrongly. No guarantee of harmlessness is made for any vehicle.
