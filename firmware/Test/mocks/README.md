# 🎭 Mocks

[⬅️ Back to main README](../../../README.md)

Test doubles for the HAL and MCAL interfaces.

---

## 🎯 Purpose

Mocks let APP logic and `main` wiring be tested on a PC without the ESP32.

---

## 🧩 Planned Mocks

| Mock | Replaces | Use |
|---|---|---|
| CAN mock | `hal_can` | Feed scripted frames and bus status values |
| Serial mock | `hal_serial` | Capture output lines for comparison |
| Time mock | `mcal_timer` | Control timestamps |

---

## 📐 Rules

| Rule | Description |
|---|---|
| Same interface | Mocks use the real public headers of the layer they replace |
| No logic | Mocks only record calls and return scripted values |
