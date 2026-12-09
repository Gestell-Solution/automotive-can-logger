# ⚙️ config

[⬅️ Back to main README](../../../../README.md)

Single place for hardware mapping and tunable values.

---

## 📋 Planned Contents

| Item | Description |
|---|---|
| TWAI TX and RX pins | Proposed defaults in [Wiring](../../../../hardware/wiring.md) |
| Status LED pin | Board dependent |
| CAN bitrate | Must match the bus |
| CAN mode | Normal or listen-only |
| Hardware filter defaults | Accept all by default |
| Queue depths and task priorities | Tuned during bench testing |
| Serial baud rate | Must match the dashboard |

---

## 📐 Rules

| Rule | Description |
|---|---|
| Pins only here | No other component defines a pin number |
| Secrets | None belong here. Local overrides go in files ignored by Git. |
| APP access | APP does not include this component. `main` passes values in. |
