# 🎛️ main

[⬅️ Back to main README](../../../README.md)

The composition root of the firmware.

---

## 🎯 Responsibilities

| Responsibility | Description |
|---|---|
| Initialization | Initialize HAL components in the correct order with settings from `config` |
| Wiring | Connect HAL callbacks to queues and APP processing |
| OS primitives | Create and own tasks and queues (APP never touches them) |
| Orchestration | Run the receive, process, and status flows |

---

## 📐 Rules

| Rule | Description |
|---|---|
| No business logic | Logic belongs in APP |
| No direct driver access | Use HAL, not MCAL or ESP-IDF drivers, for peripherals |
| Settings injection | Passes configuration values to APP through init parameters |

> ⚠️ Currently an empty entry point. Real content arrives in Phase 1.

Flow description: [Architecture](../../../docs/architecture.md)
