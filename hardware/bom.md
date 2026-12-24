# 🧾 Bill of Materials (Bench Setup)

[⬅️ Back to main README](../README.md) · [Hardware Overview](README.md)

Bench setup for firmware bring-up and testing against a second CAN node. Part choices marked *to confirm* are still open.

---

## 📋 Items

| # | Item | Qty | Notes | Status |
|---|---|---|---|---|
| 1 | ESP32 development board with TWAI | 2 | One logger, one `bench_node` traffic generator | To confirm |
| 2 | `SN65HVD230` 3.3 V CAN transceiver module | 2 | One per ESP32. Check if the module already has a 120 Ω termination resistor. | To confirm |
| 3 | `120 Ω` resistor | 2 | One at each physical end of the bench bus | To confirm |
| 4 | Twisted-pair bus cable | 1 | Short, for the bench | To confirm |
| 5 | Breadboard and jumper wires | 1 set | Prototype wiring | To confirm |
| 6 | USB cables | 2 | Power and serial link | To confirm |
| 7 | Laptop | 1 | Runs Gestell Dashboard and CSV/ASC/BLF logging | Available |

---

## 🔍 Optional Tools

| Item | Use |
|---|---|
| USB-CAN adapter | Alternative test node or cross-check reference |
| Multimeter | Measure bus termination (about `60 Ω` with power off) |
| Oscilloscope or logic analyzer | Inspect bus signals and timing |
