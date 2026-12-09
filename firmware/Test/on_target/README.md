# 🎯 On-Target Tests

[⬅️ Back to main README](../../../README.md)

Tests that run on the ESP32 itself.

---

## 🧩 Planned Scope

| Area | Examples |
|---|---|
| MCAL | TWAI start and stop, timer monotonicity, UART transfer, GPIO output |
| HAL | CAN receive path with timestamp, status reporting |

---

## 📐 Notes

| Note | Description |
|---|---|
| Hardware needed | ESP32 and, for CAN tests, a transceiver and a second node |
| Relation to bench tests | These test components. End-to-end cases are in the [Testing Plan](../../../docs/testing-plan.md). |
