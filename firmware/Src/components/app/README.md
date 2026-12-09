# 🧮 APP

[⬅️ Back to main README](../../../../README.md)

Application layer: the logic of the CAN logger. It is portable and testable on a PC.

---

## 🧩 Components

| Component | Purpose |
|---|---|
| `app_filter` | Software ID filtering: list, range, mask, Standard or Extended |
| `app_stats` | Totals, Standard vs Extended counts, rate, per-ID counters |
| `app_errmon` | Interprets bus status and counters into reportable states |
| `app_record` | Formats frames, statistics, and errors as defined in [Data Formats](../../../../docs/data-formats.md) |

---

## 📐 Rules

| Rule | Description |
|---|---|
| No ESP-IDF includes | This includes FreeRTOS |
| No OS primitives | Tasks and queues belong to `main` |
| Hardware access | Only through HAL types and interfaces |
| Settings | Received as init parameters from `main` |
| Testing | Covered by PC unit tests in [Test/unit](../../../Test/unit/README.md) |
