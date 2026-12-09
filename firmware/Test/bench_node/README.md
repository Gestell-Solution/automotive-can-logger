# 📡 Bench Node

[⬅️ Back to main README](../../../README.md)

A second CAN node that sends periodic frames so the logger has known traffic to receive.

> ⚠️ **Status:** Planned. No code exists yet.

---

## 🎯 Purpose

| Purpose | Description |
|---|---|
| Known traffic | Frames with known ID, DLC, data, and period |
| Exact counting | Compare frames sent with frames logged |
| Error scenarios | Wrong bitrate, missing termination, increasing rate |

---

## 🧩 Planned Traffic

| Frame | Type | DLC | Period |
|---|---|---|---|
| ID 0x123 | Standard | 8 | Fixed, to be defined |
| ID 0x456 | Standard | 4 | Fixed, to be defined |
| ID 0x18DAF110 | Extended | 2 | Fixed, to be defined |

> 💡 A USB-CAN adapter can replace this node. See [BOM](../../../hardware/bom.md).

Test cases that use this node: [Testing Plan](../../../docs/testing-plan.md).
