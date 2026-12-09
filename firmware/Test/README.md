# 🧪 Test

[⬅️ Back to main README](../../README.md)

Test structure of the firmware.

---

## 📑 Contents

| Folder | Purpose | README |
|---|---|---|
| `unit/` | PC tests for APP logic using Unity | [unit](unit/README.md) |
| `mocks/` | Mocks of HAL and MCAL interfaces | [mocks](mocks/README.md) |
| `on_target/` | Tests running on the ESP32 | [on_target](on_target/README.md) |
| `bench_node/` | Second CAN node used as a traffic generator | [bench_node](bench_node/README.md) |

---

## 📐 Strategy

| Level | Runs on | Needs hardware |
|---|---|---|
| Unit | PC | No |
| On-target | ESP32 | ESP32 only |
| Bench | ESP32 + transceiver + second node | Full bench |

> ⚠️ All test results must be recorded before any performance or accuracy claim is made. See the [Testing Plan](../../docs/testing-plan.md).
