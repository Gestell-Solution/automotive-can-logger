# 🧱 Unit Tests

[⬅️ Back to main README](../../../README.md)

PC-based tests for the APP layer, using the Unity framework.

---

## 🎯 Scope

| Component | Examples |
|---|---|
| `app_filter` | Accept all, ID list, range, mask, Standard vs Extended |
| `app_stats` | Counting, rate window, per-ID counters |
| `app_errmon` | State interpretation from raw status values |
| `app_record` | Output matches [Data Formats](../../../docs/data-formats.md) exactly |

---

## 📐 Rules

| Rule | Description |
|---|---|
| No hardware | Tests build and run on the PC |
| No ESP-IDF | APP code compiles without ESP-IDF headers. That is the point of the layering rules. |
| Mocks | Hardware dependencies come from [mocks](../mocks/README.md) |

> 💡 Build output goes to ignored folders. See `.gitignore`.
