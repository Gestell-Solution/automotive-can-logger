# 🖥️ Dashboard

[⬅️ Back to main README](../README.md)

Laptop-side tool for the CAN logger: live view and CSV logging.

> ⚠️ **Status:** Planned. No code exists yet. This README describes the intended scope.

---

## 📑 Table of Contents

- [Purpose](#-purpose)
- [Planned Features](#-planned-features)
- [Input](#-input)
- [Output](#-output)
- [Planned Structure](#-planned-structure)
- [Open Decisions](#-open-decisions)

---

## 🎯 Purpose

The ESP32 receives and timestamps CAN frames and streams them to the laptop. The dashboard reads that stream, shows it live, and stores it as CSV.

---

## ✨ Planned Features

| Feature | Description |
|---|---|
| Serial reader | Select port and baud rate, parse records |
| Live frame view | Scrolling list of frames: timestamp, ID, DLC, data |
| ID filter view | Show or hide IDs in the display |
| Per-ID table | Count, last data, and last-seen time for each ID |
| Statistics view | Totals, rate, drops, and filtered counts from the firmware |
| Error view | Bus state and error counters |
| CSV logging | One row per frame, written to disk |

---

## 📥 Input

Serial stream defined in [Data Formats](../docs/data-formats.md). Unknown protocol versions are rejected.

---

## 📤 Output

| Output | Description |
|---|---|
| Live view | On screen |
| CSV file | Columns defined in [Data Formats](../docs/data-formats.md) |

> 💡 Capture files can contain sensitive vehicle data. `.gitignore` excludes them from Git.

---

## 🗂️ Planned Structure

| Item | Purpose |
|---|---|
| Serial reader module | Port handling and line reading |
| Parser module | Record parsing and validation |
| CSV writer module | CSV output |
| UI module | Live display |
| Tests | Parser and CSV tests using recorded sample lines |

---

## ❓ Open Decisions

| Question | Options |
|---|---|
| Technology | Python desktop tool or web UI |
| Packaging | Script, packaged app, or both |
| Plotting | Needed or not in the first version |

> 💡 Any numbers shown in a demo of this dashboard must be labeled as demo data unless they come from a real capture.
