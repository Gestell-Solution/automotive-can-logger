# 🧪 Testing Plan

[⬅️ Back to main README](../README.md)

This document defines how the CAN logger is verified. All statuses are **Not run** until a test is actually executed and its result recorded.

---

## 📑 Table of Contents

- [Principles](#-principles)
- [Test Levels](#-test-levels)
- [Bench Setup](#-bench-setup)
- [Test Cases](#-test-cases)
- [Unit Test Targets](#-unit-test-targets)
- [Recording Results](#-recording-results)

---

## 📏 Principles

| Principle | Description |
|---|---|
| Bench first | Start with reception only against a second node |
| No real vehicle | Out of scope for the first demo. See [Bus Safety](bus-safety.md). |
| Evidence before claims | No accuracy, throughput, or loss figures until measured |
| Known traffic | The sender's frames are known, so counts can be compared exactly |

---

## 🪜 Test Levels

| Level | Where | What |
|---|---|---|
| Unit | PC, Unity, mocks | APP logic: filter, statistics, error interpretation, record formatting |
| On-target | ESP32 | HAL and MCAL behavior with real peripherals |
| Bench | ESP32 + transceiver + second node | End-to-end reception, filtering, errors, logging |

---

## 🔧 Bench Setup

| Item | Description |
|---|---|
| Logger node | ESP32 + SN65HVD230 running this firmware |
| Test node | Second ESP32 + transceiver, or a USB-CAN adapter, sending periodic frames |
| Bus | Twisted pair, two 120 Ω terminations at the two ends |
| Laptop | Runs the dashboard and stores CSV |

Suggested test traffic (illustrative, to be finalized):

| Frame | Type | DLC | Period |
|---|---|---|---|
| ID 0x123 | Standard | 8 | Periodic, fixed |
| ID 0x456 | Standard | 4 | Periodic, fixed |
| ID 0x18DAF110 | Extended | 2 | Periodic, fixed |

> 💡 The test node firmware is a separate small project. See [bench_node README](../firmware/Test/bench_node/README.md).

---

## ✅ Test Cases

| ID | Area | Procedure (summary) | Pass criteria | Status |
|---|---|---|---|---|
| TC-01 | Standard frames | Send Standard frames from the test node | Each frame appears with correct ID, DLC, data | Not run |
| TC-02 | Extended frames | Send Extended frames | Correct 29-bit ID and `EXT` type | Not run |
| TC-03 | DLC sweep | Send frames with DLC 0 to 8 | Data length matches DLC for all values | Not run |
| TC-04 | Remote frames | Send an RTR frame | Reported as `RTR` with no data | Not run |
| TC-05 | Timestamp | Compare receive timestamps to the known sender period | Monotonic. Deviation measured and recorded. | Not run |
| TC-06 | Hardware filter | Configure a hardware filter for one ID | Only that ID is received | Not run |
| TC-07 | Software filter | Configure list, range, and mask filters | Accept and reject results match the configuration | Not run |
| TC-08 | Multiple IDs | Send several IDs at once | All IDs received, no cross-corruption | Not run |
| TC-09 | Statistics | Send a known number of frames | Counters match the known count | Not run |
| TC-10 | Missing termination | Remove one terminator | Error counters and bus errors behave as expected, recorded | Not run |
| TC-11 | Bitrate mismatch | Set a different bitrate on the test node | Bus errors reported, no false frames | Not run |
| TC-12 | Bus disconnect | Disconnect and reconnect the bus | State changes reported, reception resumes | Not run |
| TC-13 | CSV logging | Capture a known number of frames | Rows in the CSV equal frames sent minus reported drops | Not run |
| TC-14 | Load and drops | Increase the sender rate step by step | Drop counters report any loss, loss is never silent | Not run |
| TC-15 | Soak | Run for an extended, defined duration | No crash, no counter inconsistency | Not run |

---

## 🧱 Unit Test Targets

| Component | Examples |
|---|---|
| `app_filter` | Accept all, ID list, range, mask, Standard vs Extended |
| `app_stats` | Counting, rate window, per-ID counters, counter overflow behavior |
| `app_errmon` | State transitions from raw status values |
| `app_record` | Record formats match [Data Formats](data-formats.md) exactly |

---

## 🗂️ Recording Results

For each executed test record: date, firmware commit, ESP-IDF version, board, transceiver, bitrate, mode, result, and notes. Store results in this document or a linked report once Phase 4 starts.
