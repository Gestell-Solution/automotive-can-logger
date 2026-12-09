# 🧾 Data Formats

[⬅️ Back to main README](../README.md)

This document defines what the firmware sends over the serial link and what the dashboard writes to CSV.

---

## 📑 Table of Contents

- [Serial Stream](#-serial-stream)
- [Record Types](#-record-types)
- [CSV Log](#-csv-log)
- [Human-Readable Display](#-human-readable-display)
- [Versioning](#-versioning)

---

## 📡 Serial Stream

| Property | Value |
|---|---|
| Transport | UART over USB |
| Encoding | ASCII text |
| Framing | One record per line, ending with a line feed |
| Separator | Comma |
| Baud rate | Set in the `config` component (proposed: 921600) |

> ⚠️ A text line per frame has a throughput limit. See the serial throughput risk in [Design Decisions](design-decisions.md).

---

## 🧱 Record Types

Every line starts with a one-letter record type.

| Type | Name | Sent when |
|---|---|---|
| `I` | Info | At boot and on request |
| `F` | Frame | For each accepted CAN frame |
| `S` | Statistics | Periodically |
| `E` | Error status | Periodically and on bus state change |

### `I` — Info

| Field | Description |
|---|---|
| protocol_version | Serial protocol version |
| firmware_version | Firmware version string |
| bitrate_bps | Configured CAN bitrate |
| mode | `NORMAL` or `LISTEN_ONLY` |

### `F` — Frame

| Field | Description |
|---|---|
| timestamp_us | Microseconds since ESP32 boot |
| can_id | Hexadecimal identifier, prefixed with `0x` |
| id_type | `STD` (11-bit) or `EXT` (29-bit) |
| frame_type | `DATA` or `RTR` |
| dlc | Data length code, 0 to 8 |
| data | Payload bytes in hexadecimal, space separated. Empty for RTR frames. |

### `S` — Statistics

| Field | Description |
|---|---|
| timestamp_us | Microseconds since boot |
| total_frames | Frames received since start |
| std_frames | Standard frames |
| ext_frames | Extended frames |
| frames_per_second | Rate over the last reporting interval |
| filtered_out | Frames rejected by the software filter |
| dropped | Frames dropped by the firmware queue |

### `E` — Error status

| Field | Description |
|---|---|
| timestamp_us | Microseconds since boot |
| bus_state | `RUNNING`, `BUS_OFF`, `RECOVERING`, or `STOPPED` |
| tx_error_counter | CAN TEC |
| rx_error_counter | CAN REC |
| bus_errors | Bus error count |
| rx_missed | Frames missed by the controller |
| rx_overrun | Controller receive overflows |

> 💡 Illustrative lines. These are not measured data.

```
I,1,0.0.0,500000,NORMAL
F,125430000,0x123,STD,DATA,8,11 22 33 44 55 66 77 88
F,125440000,0x456,STD,DATA,4,AA BB CC DD
F,125450000,0x18DAF110,EXT,DATA,2,01 02
```

---

## 📄 CSV Log

The dashboard writes one row per `F` record. Statistics and error records are kept in separate files or views.

| Column | Description |
|---|---|
| host_time_utc | Time the host received the line (ISO 8601). Not the time of the CAN frame. |
| esp_timestamp_us | Timestamp from the ESP32 |
| can_id | Identifier in hexadecimal |
| id_type | `STD` or `EXT` |
| frame_type | `DATA` or `RTR` |
| dlc | 0 to 8 |
| data_hex | Payload in hexadecimal |

> 💡 Use `esp_timestamp_us` for timing between frames. `host_time_utc` is only for aligning a capture with wall-clock time.

---

## 🖥️ Human-Readable Display

The live view shows each frame as follows. Values are converted from the stream.

| Display line | Source |
|---|---|
| Timestamp (ms) | `timestamp_us` divided by 1000 |
| CAN ID | `can_id` |
| DLC | `dlc` |
| DATA | `data` |

---

## 🔢 Versioning

The `I` record carries `protocol_version`. Any change to a record layout increases it, and the dashboard refuses versions it does not know.
