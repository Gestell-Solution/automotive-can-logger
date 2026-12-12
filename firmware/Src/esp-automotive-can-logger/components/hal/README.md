# 🧰 HAL

[⬅️ Back to main README](../../../../README.md)

Hardware Abstraction Layer: the interface that APP and `main` use for hardware.

---

## 🧩 Components

| Component | Purpose |
|---|---|
| `hal_can` | CAN frame type, init, receive with timestamp, filter setup, bus status |
| `hal_serial` | Line and byte output to the host |
| `hal_led` | Status indication |

---

## 📐 Rules

| Rule | Description |
|---|---|
| Depends on MCAL only | Never on APP or `main` |
| Public headers | Free of ESP-IDF includes, so APP and PC unit tests can use them |
| Types | The CAN frame and bus status types are defined here |
| Notifications | Callbacks or queues, never direct calls upward |

> 💡 Mocks of these interfaces live in [Test/mocks](../../../Test/mocks/README.md).
