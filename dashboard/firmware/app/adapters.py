"""Source adapters converting transport-specific inputs into the Unified Data Contract."""

from __future__ import annotations

import math
import random
import threading
import time
from typing import Callable, Protocol

import serial
import serial.tools.list_ports

from .dbc_engine import DbcEngine
from .models import CanFrame, DeviceInfo, DeviceStats, DeviceStatus
from .protocol import (
    ErrorRecord,
    FrameRecord,
    InfoRecord,
    ProtocolError,
    StatsRecord,
    UnsupportedProtocolVersionError,
    parse_record,
)

EventCallback = Callable[[CanFrame | DeviceStatus | DeviceInfo | DeviceStats], None]
ProtocolErrorCallback = Callable[[str, bool], None]  # (message, fatal)
DisconnectCallback = Callable[[str], None]


class SourceAdapter(Protocol):
    source_type: str

    def start(self) -> None: ...
    def stop(self) -> None: ...
    def send_command(self, command: str) -> None: ...
    def update_config(self, config: dict) -> None: ...


def list_serial_ports() -> list[dict[str, str]]:
    """Return available serial ports on the host."""
    ports: list[dict[str, str]] = []
    for port in sorted(serial.tools.list_ports.comports(), key=lambda p: p.device):
        ports.append(
            {
                "device": port.device,
                "description": port.description or port.device,
                "hwid": port.hwid or "",
            }
        )
    return ports


def accept_can_id(can_id: int, ftype: str, fval: str) -> bool:
    """Evaluate a CAN ID against the firmware/simulator software filter specification."""
    val = fval.strip()
    if ftype == "ALL" or not val:
        return True
    if ftype == "LIST":
        return any(int(item.strip(), 16) == can_id for item in val.split(",") if item.strip())
    if ftype == "RANGE":
        lo_s, hi_s = val.split("-", 1)
        return int(lo_s.strip(), 16) <= can_id <= int(hi_s.strip(), 16)
    if ftype == "MASK":
        code_s, mask_s = val.split("/", 1)
        code = int(code_s.strip(), 16)
        mask = int(mask_s.strip(), 16)
        return (can_id & mask) == (code & mask)
    return True


def record_to_unified(line: str, source_type: str = "ESP32") -> CanFrame | DeviceStatus | DeviceInfo | DeviceStats:
    """Parse an ESP32 ASCII serial line and map it to the Unified Data Contract."""
    rec = parse_record(line)
    if isinstance(rec, FrameRecord):
        return CanFrame(
            timestamp_us=rec.timestamp_us,
            can_id=rec.can_id_int,
            is_extended=(rec.id_type == "EXT"),
            is_remote=(rec.frame_type == "RTR"),
            is_error=False,
            dlc=rec.dlc,
            data=bytes(rec.data_bytes),
            source_type=source_type,  # type: ignore[arg-type]
        )
    if isinstance(rec, ErrorRecord):
        return DeviceStatus(
            timestamp_us=rec.timestamp_us,
            bus_state=rec.bus_state,
            tx_error_counter=rec.tx_error_counter,
            rx_error_counter=rec.rx_error_counter,
            bus_errors=rec.bus_errors,
            rx_missed=rec.rx_missed,
            rx_overrun=rec.rx_overrun,
            source_type=source_type,  # type: ignore[arg-type]
        )
    if isinstance(rec, InfoRecord):
        return DeviceInfo(
            protocol_version=rec.protocol_version,
            firmware_version=rec.firmware_version,
            bitrate_bps=rec.bitrate_bps,
            mode=rec.mode,
            source_type=source_type,  # type: ignore[arg-type]
        )
    if isinstance(rec, StatsRecord):
        return DeviceStats(
            timestamp_us=rec.timestamp_us,
            total_frames=rec.total_frames,
            std_frames=rec.std_frames,
            ext_frames=rec.ext_frames,
            frames_per_second=rec.frames_per_second,
            filtered_out=rec.filtered_out,
            dropped=rec.dropped,
            source_type=source_type,  # type: ignore[arg-type]
        )
    raise ProtocolError(f"Unhandled record type: {type(rec)}")


class Esp32SerialAdapter:
    """Adapter for the real ESP32 UART-over-USB serial stream."""

    source_type = "ESP32"

    def __init__(
        self,
        port: str,
        baudrate: int,
        on_event: EventCallback,
        on_protocol_error: ProtocolErrorCallback,
        on_disconnect: DisconnectCallback,
    ) -> None:
        self._port = port
        self._baudrate = baudrate
        self._on_event = on_event
        self._on_protocol_error = on_protocol_error
        self._on_disconnect = on_disconnect
        self._serial: serial.Serial | None = None
        self._stop_event = threading.Event()
        self._write_lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._serial = serial.Serial(
            port=self._port,
            baudrate=self._baudrate,
            timeout=0.1,
        )
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._read_loop,
            name=f"esp32-serial-{self._port}",
            daemon=True,
        )
        self._thread.start()

    def _read_loop(self) -> None:
        assert self._serial is not None
        try:
            while not self._stop_event.is_set():
                raw = self._serial.readline()
                if not raw:
                    continue
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    model = record_to_unified(line, source_type=self.source_type)
                except UnsupportedProtocolVersionError as exc:
                    self._on_protocol_error(str(exc), True)
                    return
                except ProtocolError as exc:
                    self._on_protocol_error(str(exc), False)
                    continue
                self._on_event(model)
        except serial.SerialException as exc:
            if not self._stop_event.is_set():
                self._on_disconnect(f"Serial link lost: {exc}")
        except Exception as exc:  # pragma: no cover
            if not self._stop_event.is_set():
                self._on_disconnect(f"Reader error: {exc}")

    def send_command(self, command: str) -> None:
        payload = (command.strip() + "\n").encode("utf-8")
        with self._write_lock:
            if self._serial is not None and self._serial.is_open:
                self._serial.write(payload)
                self._serial.flush()

    def update_config(self, config: dict) -> None:
        new_baud = int(config.get("baud", self._baudrate))
        if new_baud != self._baudrate and self._serial is not None and self._serial.is_open:
            self._baudrate = new_baud
            self._serial.baudrate = new_baud

    def stop(self) -> None:
        self._stop_event.set()
        if self._serial is not None:
            try:
                self._serial.close()
            except OSError:
                pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._serial = None


class DbcSimulatorAdapter:
    """DBC-driven CAN simulator generating realistic signals, jitter, drops, and errors."""

    source_type = "SIMULATOR"

    _FALLBACK_FRAMES = (
        (0x123, False, 8),
        (0x456, False, 4),
        (0x18DAF110, True, 2),
    )

    def __init__(
        self,
        config: dict,
        dbc_engine: DbcEngine,
        on_event: EventCallback,
    ) -> None:
        self._config = dict(config)
        self._dbc = dbc_engine
        self._on_event = on_event
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

        self._timestamp_us = 125_430_000
        self._seq = 0
        self._total = 0
        self._std_count = 0
        self._ext_count = 0
        self._filtered = 0
        self._dropped = 0
        self._bus_errors = 0
        self._fallback_payloads: dict[int, list[int]] = {
            cid: [0] * dlc for cid, _, dlc in self._FALLBACK_FRAMES
        }

    def start(self) -> None:
        self._stop_event.clear()
        self._emit_info()
        self._thread = threading.Thread(
            target=self._run_loop,
            name="dbc-simulator",
            daemon=True,
        )
        self._thread.start()

    def _emit_info(self) -> None:
        with self._lock:
            bitrate = int(self._config.get("bitrate", 500000))
            mode = str(self._config.get("mode", "NORMAL"))
        self._on_event(
            DeviceInfo(
                protocol_version=1,
                firmware_version="0.1.0-dbc-sim",
                bitrate_bps=bitrate,
                mode=mode,
                source_type="SIMULATOR",
            )
        )

    def update_config(self, config: dict) -> None:
        with self._lock:
            old_bitrate = self._config.get("bitrate")
            old_mode = self._config.get("mode")
            self._config.update(config)
            changed_info = (
                self._config.get("bitrate") != old_bitrate
                or self._config.get("mode") != old_mode
            )
        if changed_info:
            self._emit_info()

    def send_command(self, command: str) -> None:
        _ = command

    def _encode_dbc_message(self, msg, seq: int, sim_time_s: float) -> bytes:
        """Synthesize smooth physical signal values respecting DBC min/max, choices, and mux."""
        values: dict[str, int | float] = {}
        mux_sigs = [s for s in msg.signals if s.is_multiplexer]
        active_mux: int | None = None

        if mux_sigs:
            mux_choices: list[int] = []
            for s in msg.signals:
                if s.multiplexer_ids:
                    mux_choices.extend(int(m) for m in s.multiplexer_ids)
            unique_mux = sorted(set(mux_choices)) or [0]
            active_mux = unique_mux[seq % len(unique_mux)]
            values[mux_sigs[0].name] = active_mux

        for idx, sig in enumerate(msg.signals):
            if sig.is_multiplexer:
                continue
            if sig.multiplexer_ids and active_mux not in sig.multiplexer_ids:
                continue

            if sig.choices:
                keys = sorted(int(k) for k in sig.choices.keys())
                chosen = keys[(seq // 15 + idx) % len(keys)]
                values[sig.name] = sig.raw_to_physical(chosen) if hasattr(sig, "raw_to_physical") else chosen
                continue

            lo = float(sig.minimum) if sig.minimum is not None else 0.0
            hi = float(sig.maximum) if sig.maximum is not None else float((1 << min(sig.length, 16)) - 1) * float(sig.scale) + float(sig.offset)
            if hi <= lo:
                hi = lo + 100.0

            phase = sim_time_s * (0.6 + 0.35 * idx) + idx * 1.1
            norm = 0.5 + 0.5 * math.sin(phase)
            val = lo + norm * (hi - lo)
            # Snap to valid signal resolution when possible
            if sig.scale == 1 and sig.offset == int(sig.offset):
                val = round(val)
            values[sig.name] = val

        try:
            encoded = msg.encode(values, padding=True)
            return bytes(encoded)
        except Exception:
            return bytes(msg.length)

    def _run_loop(self) -> None:
        tick_hz = 10
        tick_period = 1.0 / tick_hz
        rng = random.Random(42)

        while not self._stop_event.is_set():
            started = time.monotonic()
            with self._lock:
                rate = max(10, int(self._config.get("demo_rate", 300)))
                baud = max(9600, int(self._config.get("baud", 921600)))
                ftype = str(self._config.get("ftype", "ALL"))
                fval = str(self._config.get("fval", ""))
                mode = str(self._config.get("mode", "NORMAL"))
                jitter_ms = max(0.0, float(self._config.get("sim_jitter_ms", 0.0)))
                missing_pct = max(0.0, min(90.0, float(self._config.get("sim_missing_pct", 0.0))))
                sim_bus_errors = bool(self._config.get("sim_bus_errors", False))

            db = self._dbc.get_database()
            dbc_msgs = list(db.messages) if db and db.messages else []

            cap_per_sec = baud / 10.0 / 52.0
            cap_per_tick = cap_per_sec / tick_hz
            frames_this_tick = max(1, round(rate / tick_hz))
            base_step_us = max(100, round(1_000_000 / rate))

            sent_this_tick = 0
            for _ in range(frames_this_tick):
                if self._stop_event.is_set():
                    break

                jitter_us = int(rng.uniform(-jitter_ms, jitter_ms) * 1000.0) if jitter_ms > 0 else 0
                step_us = max(50, base_step_us + jitter_us)
                self._timestamp_us += step_us
                self._seq += 1

                if missing_pct > 0 and rng.random() * 100.0 < missing_pct:
                    continue

                self._total += 1

                if dbc_msgs:
                    msg = dbc_msgs[self._seq % len(dbc_msgs)]
                    cid = int(msg.frame_id)
                    is_ext = bool(msg.is_extended_frame)
                    dlc = int(msg.length)
                else:
                    cid, is_ext, dlc = self._FALLBACK_FRAMES[self._seq % len(self._FALLBACK_FRAMES)]
                    msg = None

                if not accept_can_id(cid, ftype, fval):
                    self._filtered += 1
                    continue

                if sent_this_tick >= cap_per_tick:
                    self._dropped += 1
                    continue

                sent_this_tick += 1
                if is_ext:
                    self._ext_count += 1
                else:
                    self._std_count += 1

                if msg is not None:
                    data = self._encode_dbc_message(msg, self._seq, self._timestamp_us / 1_000_000.0)
                else:
                    buf = self._fallback_payloads[cid]
                    buf[0] = (self._seq >> 4) & 0xFF
                    if dlc > 1 and rng.random() < 0.12:
                        buf[1] = rng.randint(0, 255)
                    data = bytes(buf)

                self._on_event(
                    CanFrame(
                        timestamp_us=self._timestamp_us,
                        can_id=cid,
                        is_extended=is_ext,
                        is_remote=False,
                        is_error=False,
                        dlc=dlc,
                        data=data,
                        source_type="SIMULATOR",
                    )
                )

            fps = sent_this_tick * tick_hz
            self._on_event(
                DeviceStats(
                    timestamp_us=self._timestamp_us,
                    total_frames=self._total,
                    std_frames=self._std_count,
                    ext_frames=self._ext_count,
                    frames_per_second=fps,
                    filtered_out=self._filtered,
                    dropped=self._dropped,
                    source_type="SIMULATOR",
                )
            )

            if mode == "LISTEN_ONLY" or sim_bus_errors:
                if self._seq % 50 == 0:
                    self._bus_errors += 1
                bus_state = "RECOVERING" if (sim_bus_errors and (self._seq // 50) % 7 == 5) else "RUNNING"
                tec = min(127, self._bus_errors * 2) if sim_bus_errors else 0
                rec = min(96, self._bus_errors) if (sim_bus_errors or mode == "LISTEN_ONLY") else 0
            else:
                bus_state = "RUNNING"
                tec = 0
                rec = 0

            self._on_event(
                DeviceStatus(
                    timestamp_us=self._timestamp_us,
                    bus_state=bus_state,
                    tx_error_counter=tec,
                    rx_error_counter=rec,
                    bus_errors=self._bus_errors,
                    rx_missed=0,
                    rx_overrun=0,
                    source_type="SIMULATOR",
                )
            )

            elapsed = time.monotonic() - started
            sleep_for = tick_period - elapsed
            if sleep_for > 0:
                self._stop_event.wait(sleep_for)

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)
