# 🧾 Bill of Materials

[⬅️ Back to main README](../README.md)

Bench setup for the first demo. Part choices marked *to confirm* are still open.

---

## 📋 Items

| # | Item | Qty | Notes | Status |
|---|---|---|---|---|
| 1 | ESP32 development board with TWAI | 2 | One logger, one bench node. Exact board *to confirm*. | To confirm |
| 2 | SN65HVD230 CAN transceiver module (3.3 V) | 2 | One per ESP32. Check if the module already has a termination resistor. | To confirm |
| 3 | 120 Ω resistor | 2 | One at each end of the bus | To confirm |
| 4 | Twisted-pair bus cable | 1 | Short, for the bench | To confirm |
| 5 | Breadboard and jumper wires | 1 set | Prototype wiring | To confirm |
| 6 | USB cables | 2 | Power and serial link | To confirm |
| 7 | Laptop | 1 | Dashboard and CSV logging | Available |

---

## 🔍 Optional

| Item | Use |
|---|---|
| USB-CAN adapter | Alternative test node or cross-check reference |
| Multimeter | Measure bus termination (about 60 Ω with power off) |
| Oscilloscope or logic analyzer | Inspect bus signals and timing |
| Isolated USB or isolated transceiver | Longer-term setups. See [Bus Safety](../docs/bus-safety.md). |

---

> 💡 Prices and suppliers are intentionally not listed. Add them when the parts are purchased.
