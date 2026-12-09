# 🏗️ Architecture

[⬅️ Back to main README](../README.md)

This document describes the firmware layers, their components, and the data flow.

---

## 📑 Table of Contents

- [Layer Model](#-layer-model)
- [Dependency Rules](#-dependency-rules)
- [Components](#-components)
- [Data Flow](#-data-flow)
- [Tasks and Queues](#-tasks-and-queues)
- [Filtering](#-filtering)
- [Error Monitoring](#-error-monitoring)
- [Statistics](#-statistics)
- [Optional Service Layer](#-optional-service-layer)

---

## 🧱 Layer Model

| Layer | Responsibility | Knows about ESP-IDF? |
|---|---|---|
| `main` | Composition root: initialization, task and queue creation, wiring | Yes |
| APP | Application logic: filtering, statistics, error monitoring, record formatting | **No** |
| HAL | Hardware abstraction: CAN, serial link, LED, with IDF-free public headers | Only through MCAL |
| MCAL | Thin wrappers over ESP-IDF drivers: TWAI, UART, timer, GPIO | Yes |
| ESP-IDF | Drivers and FreeRTOS | n/a |

---

## 📐 Dependency Rules

| # | Rule |
|---|---|
| 1 | Direction is `main → APP → HAL → MCAL → ESP-IDF`. Never upward. |
| 2 | Each layer is an ESP-IDF component with explicit `REQUIRES`, so the build rejects violations. |
| 3 | APP never includes ESP-IDF headers (this includes FreeRTOS). |
| 4 | Public headers of HAL and MCAL contain no ESP-IDF includes, so APP and unit tests stay portable. |
| 5 | Lower layers notify upward only through callbacks or queues. |
| 6 | Pins, bitrate, and queue sizes live only in the `config` component. |
| 7 | APP receives its settings as init parameters from `main`, not by including `config`. |
| 8 | Operating-system primitives (tasks, queues) are owned by `main`. |

> 💡 Rules 3, 4, and 8 are what make the APP layer testable on a PC without the ESP32.

---

## 🧩 Components

| Layer | Component | Purpose |
|---|---|---|
| config | `config` | Pin map, bitrate, buffer sizes, serial baud rate |
| MCAL | `mcal_twai` | Wraps the ESP-IDF TWAI driver (start, stop, receive, filter, status) |
| MCAL | `mcal_uart` | Wraps the UART driver for the link to the laptop |
| MCAL | `mcal_timer` | Microsecond time base since boot |
| MCAL | `mcal_gpio` | GPIO output for the status LED |
| HAL | `hal_can` | CAN frame type, init, receive with timestamp, filter setup, bus status |
| HAL | `hal_serial` | Byte and line output to the host |
| HAL | `hal_led` | Status indication |
| APP | `app_filter` | Software ID filtering (list, range, mask) |
| APP | `app_stats` | Frame counters and rate |
| APP | `app_errmon` | Interprets bus status and counters |
| APP | `app_record` | Formats frames, statistics, and errors into output records |

---

## 🔄 Data Flow

```
 CAN bus
   │
   ▼
 TWAI controller (hardware acceptance filter)
   │
   ▼
 mcal_twai ──► hal_can (adds timestamp, converts to the HAL frame type)
   │
   ▼
 RX queue (owned by main)
   │
   ▼
 app_filter ──► reject: counted, dropped
   │ accept
   ▼
 app_stats  (update counters)
   │
   ▼
 app_record (format record)
   │
   ▼
 hal_serial ──► mcal_uart ──► USB ──► Laptop dashboard ──► CSV
```

Periodic side path: `hal_can` bus status → `app_errmon` → `app_record` → serial.

> ⚠️ **Timestamp accuracy:** The TWAI controller does not timestamp frames in hardware. The timestamp is taken in software when the frame is read, so it includes driver and queue latency. This limit is measured and documented during bench validation.

---

## 🧵 Tasks and Queues

| Item | Owner | Description |
|---|---|---|
| RX task | `main` | Reads frames from `hal_can`, adds them to the RX queue |
| Processing task | `main` | Takes frames from the queue, runs APP processing, writes to the serial link |
| Status timer or task | `main` | Periodically requests bus status and statistics records |
| RX queue | `main` | Decouples reception from output. Overflow is counted, never silent. |

> 💡 Queue depths and task priorities are set from the `config` component and tuned during bench testing.

---

## 🔍 Filtering

| Stage | Where | Purpose |
|---|---|---|
| Hardware acceptance filter | TWAI controller | Coarse filtering by code and mask. Reduces load before software. |
| Software filter | `app_filter` | Fine-grained: ID list, ID range, mask, Standard / Extended selection |

> 💡 The default configuration accepts all frames.

---

## 🚨 Error Monitoring

The firmware reports the controller state and counters at a fixed interval and on state change.

| Item | Meaning |
|---|---|
| Bus state | Running, bus-off, recovering, or stopped |
| TX / RX error counters | CAN error counters (TEC, REC) |
| Bus error count | Errors detected on the bus |
| RX missed | Frames missed by the controller |
| RX overrun | Frames lost to the controller's receive buffer overflow |
| Arbitration lost | Reported by the driver for completeness |
| Software drops | Frames dropped by the firmware queue (counted separately) |

---

## 📊 Statistics

Basic statistics only: total frames, Standard vs Extended count, frame rate, and per-ID counters with last-seen time.

> ⚠️ Rates and counts are reported by the firmware at run time. No rate capability is claimed until validated on the bench.

---

## 🧰 Optional Service Layer

A Service layer between HAL and APP (for example for storage or Wi-Fi/MQTT) is **not included** in this version. It stays undecided until a feature needs it, such as on-device SD logging. See [Design Decisions](design-decisions.md).
