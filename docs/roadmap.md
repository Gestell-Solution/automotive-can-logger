# 🗺️ Roadmap

[⬅️ Back to main README](../README.md)

This document lists the project phases and possible future work.

---

## 📑 Table of Contents

- [Phases](#-phases)
- [Future Work](#-future-work)
- [Possible Service Directions](#-possible-service-directions)

---

## 🪜 Phases

| Phase | Goal | Deliverables | Status |
|---|---|---|---|
| 0 | Scaffold | Repository, docs, firmware and test skeleton | ✅ Done |
| 1 | Bring-up | TWAI init, Standard frame reception, serial output, bench node sending | ⬜ Not started |
| 2 | Core features | Extended frames, hardware and software filters, statistics, error monitoring | ⬜ Not started |
| 3 | Dashboard | Serial reader, live view, CSV logging | ⬜ Not started |
| 4 | Validation | Run the test plan, record results, document limits | ⬜ Not started |
| 5 | Extensions | See below | ⬜ Not started |

---

## 🔭 Future Work

| Item | Notes |
|---|---|
| Binary serial protocol | Higher throughput than text |
| On-device logging | SD card or flash, through a Service layer |
| DBC decoding | Signal-level view |
| Frame transmission | Needs its own safety review |
| Higher-level protocols | OBD-II, UDS, J1939 |
| CAN FD | Needs different hardware, because TWAI is Classical CAN only |
| Isolation | Isolated transceiver and USB for field use |

---

## 💼 Possible Service Directions

| Direction | Builds on |
|---|---|
| Automotive ECU Debugging | Logger and filters |
| CAN Communication Analysis | Statistics, timing, DBC decoding |
| CAN Gateway Development | HAL CAN layer and a second CAN interface |
| Embedded Diagnostics | Error monitoring and diagnostic protocols |
| Test Bench Development | Bench node and logger together |
