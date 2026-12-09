# 🧠 Firmware

[⬅️ Back to main README](../README.md)

ESP-IDF firmware (C) for the CAN logger, structured as MCAL / HAL / APP layers.

> ⚠️ **Status:** Skeleton only. The component folders and build files exist, but no functionality is implemented. The skeleton has not been built against ESP-IDF yet.

---

## 📑 Table of Contents

- [Layout](#-layout)
- [Layers](#-layers)
- [Dependency Rules](#-dependency-rules)
- [Build Notes](#-build-notes)
- [Testing](#-testing)

---

## 📁 Layout

```
firmware/
├── CMakeLists.txt           Project file, registers component folders
├── sdkconfig.defaults       Project defaults
├── Src/
│   ├── main/                Composition root
│   └── components/
│       ├── config/          Pins and tunables
│       ├── mcal/            mcal_twai · mcal_uart · mcal_timer · mcal_gpio
│       ├── hal/             hal_can · hal_serial · hal_led
│       └── app/             app_filter · app_stats · app_errmon · app_record
└── Test/                    unit · mocks · on_target · bench_node
```

---

## 🧱 Layers

| Folder | Layer | README |
|---|---|---|
| `Src/main` | Composition root | [main](Src/main/README.md) |
| `Src/components/config` | Configuration | [config](Src/components/config/README.md) |
| `Src/components/mcal` | MCAL | [mcal](Src/components/mcal/README.md) |
| `Src/components/hal` | HAL | [hal](Src/components/hal/README.md) |
| `Src/components/app` | APP | [app](Src/components/app/README.md) |
| `Test` | Tests | [Test](Test/README.md) |

Overview of the whole source tree: [Src README](Src/README.md)

---

## 📐 Dependency Rules

Direction: `main → APP → HAL → MCAL → ESP-IDF`.

APP never includes ESP-IDF headers. Lower layers report upward through callbacks or queues. Pins live only in `config`. Full rules: [Architecture](../docs/architecture.md).

---

## 🛠️ Build Notes

| Item | Note |
|---|---|
| Framework | ESP-IDF v5.x. Exact release to be pinned after first bring-up. |
| Target | ESP32 |
| Components | Each folder under `Src/components` is an ESP-IDF component with its own `CMakeLists.txt` and explicit `REQUIRES` |
| Placeholders | Components have no source files yet. Add them to each component's `CMakeLists.txt` as they are written. |

> ⚠️ Verify the skeleton builds with your ESP-IDF version at the start of Phase 1.

---

## 🧪 Testing

See [Test README](Test/README.md) and the [Testing Plan](../docs/testing-plan.md).
