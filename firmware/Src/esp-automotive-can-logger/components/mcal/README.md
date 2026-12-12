# 🔩 MCAL

[⬅️ Back to main README](../../../../README.md)

Microcontroller Abstraction Layer: thin wrappers over ESP-IDF drivers.

---

## 🧩 Components

| Component | Wraps | Purpose |
|---|---|---|
| `mcal_twai` | TWAI driver | Start, stop, receive, acceptance filter, controller status |
| `mcal_uart` | UART driver | Byte transfer to the host |
| `mcal_timer` | High-resolution timer | Microsecond time since boot |
| `mcal_gpio` | GPIO driver | Digital output for the LED |

---

## 📐 Rules

| Rule | Description |
|---|---|
| ESP-IDF access | Only MCAL includes ESP-IDF driver headers, and only in source files |
| Public headers | Free of ESP-IDF includes |
| No logic | No application decisions. Configure, transfer, report. |
| Upward reporting | Through callbacks or queues, never by calling higher layers |
