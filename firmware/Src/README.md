# 📦 Src

[⬅️ Back to main README](../../README.md)

Source tree of the firmware.

---

## 🧩 Components and Dependencies

| Component | Layer | REQUIRES (project components) |
|---|---|---|
| `main` | main | all APP and HAL components, `config` |
| `app_filter` | APP | `hal_can` (frame type only) |
| `app_stats` | APP | `hal_can` (frame type only) |
| `app_errmon` | APP | `hal_can` (status type only) |
| `app_record` | APP | `hal_can` (types only) |
| `hal_can` | HAL | `mcal_twai`, `mcal_timer`, `config` |
| `hal_serial` | HAL | `mcal_uart`, `config` |
| `hal_led` | HAL | `mcal_gpio`, `config` |
| `mcal_twai` | MCAL | ESP-IDF driver components |
| `mcal_uart` | MCAL | ESP-IDF driver components |
| `mcal_timer` | MCAL | ESP-IDF timer component |
| `mcal_gpio` | MCAL | ESP-IDF driver components |
| `config` | config | none |

> 💡 APP components depend on HAL only for plain data types. Those HAL headers contain no ESP-IDF includes.

---

## 🔗 Navigation

| Folder | README |
|---|---|
| main | [main/README.md](main/README.md) |
| config | [components/config/README.md](components/config/README.md) |
| MCAL | [components/mcal/README.md](components/mcal/README.md) |
| HAL | [components/hal/README.md](components/hal/README.md) |
| APP | [components/app/README.md](components/app/README.md) |
