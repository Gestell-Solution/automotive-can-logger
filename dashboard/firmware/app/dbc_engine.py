"""DBC database loader and CAN signal decoder (V1-01 to V1-07).

Supports:
- Standard & Extended DBC messages
- Physical conversion (factor / offset) and raw integer extraction
- Signal metadata (start bit, length, endianness, signedness, min/max, unit)
- Multiplexed signals (selector + mux branches)
- Value tables / enums
"""

from __future__ import annotations

import threading
from typing import Any

import cantools
from cantools.database.can import Database, Message, Signal

from .models import CanFrame, DecodedMessage, DecodedSignal

BUILTIN_DEMO_DBC_NAME = "gestell_bench_demo.dbc"

BUILTIN_DEMO_DBC = """VERSION ""

NS_ :
\tNS_DESC_
\tCM_
\tBA_DEF_
\tBA_
\tVAL_
\tCAT_DEF_
\tCAT_
\tFILTER
\tBA_DEF_DEF_
\tEV_DATA_
\tENVVAR_DATA_
\tSGTYPE_
\tSGTYPE_VAL_
\tBA_DEF_SGTYPE_
\tBA_SGTYPE_
\tSIG_TYPE_REF_
\tVAL_TABLE_
\tSIG_GROUP_
\tSIG_VALTYPE_
\tSIGTYPE_VALTYPE_
\tBO_TX_BU_
\tBA_DEF_REL_
\tBA_REL_
\tBA_DEF_DEF_REL_
\tBU_SG_REL_
\tBU_EV_REL_
\tBU_BO_REL_
\tSG_MUL_VAL_

BS_:

BU_: ECU_ENGINE ECU_CHASSIS DIAG_TOOL

BO_ 291 EngineStatus: 8 ECU_ENGINE
 SG_ EngineRPM : 0|16@1+ (0.25,0) [0|8000] "rpm" DIAG_TOOL
 SG_ CoolantTemp : 16|8@1- (1,40) [-40|215] "C" DIAG_TOOL
 SG_ EngineState : 24|3@1+ (1,0) [0|7] "" DIAG_TOOL
 SG_ ThrottlePos : 32|8@1+ (0.4,0) [0|100] "%" DIAG_TOOL
 SG_ MuxSelector M : 40|4@1+ (1,0) [0|15] "" DIAG_TOOL
 SG_ OilPressure m0 : 48|8@1+ (4,0) [0|1020] "kPa" DIAG_TOOL
 SG_ BoostPressure m1 : 48|8@1+ (2,-100) [-100|410] "kPa" DIAG_TOOL

BO_ 1110 VehicleDynamics: 4 ECU_CHASSIS
 SG_ VehicleSpeed : 0|16@1+ (0.01,0) [0|300] "km/h" DIAG_TOOL
 SG_ BrakePressed : 16|1@1+ (1,0) [0|1] "" DIAG_TOOL
 SG_ GearPosition : 20|4@1+ (1,0) [0|15] "" DIAG_TOOL

BO_ 2564483344 DiagTelemetry: 2 ECU_ENGINE
 SG_ BatteryVoltage : 0|8@1+ (0.1,0) [0|25.5] "V" DIAG_TOOL
 SG_ FaultFlag : 8|2@1+ (1,0) [0|3] "" DIAG_TOOL

BA_DEF_ BO_ "GenMsgCycleTime" INT 0 65535;
BA_DEF_DEF_ "GenMsgCycleTime" 0;
BA_ "GenMsgCycleTime" BO_ 291 10;
BA_ "GenMsgCycleTime" BO_ 1110 10;
BA_ "GenMsgCycleTime" BO_ 2564483344 10;

VAL_ 291 EngineState 0 "OFF" 1 "CRANKING" 2 "RUNNING" 3 "FAULT" ;
VAL_ 1110 BrakePressed 0 "RELEASED" 1 "PRESSED" ;
VAL_ 1110 GearPosition 0 "PARK" 1 "REVERSE" 2 "NEUTRAL" 3 "DRIVE" 4 "SPORT" ;
VAL_ 2564483344 FaultFlag 0 "OK" 1 "WARN" 2 "CRITICAL" ;
"""


def _format_number(value: int | float) -> str:
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return f"{value:.3f}".rstrip("0").rstrip(".")
    return str(value)


class DbcEngine:
    """Thread-safe DBC database manager and signal decoder."""

    def __init__(self, load_demo: bool = True) -> None:
        self._lock = threading.RLock()
        self._name: str | None = None
        self._db: Database | None = None
        self._by_key: dict[tuple[int, bool], Message] = {}
        if load_demo:
            self.load_dbc_string(BUILTIN_DEMO_DBC, name=BUILTIN_DEMO_DBC_NAME)

    @property
    def is_loaded(self) -> bool:
        with self._lock:
            return self._db is not None

    @property
    def filename(self) -> str | None:
        with self._lock:
            return self._name

    def load_dbc_string(self, content: str, name: str = "uploaded.dbc") -> dict[str, Any]:
        """Parse and activate a DBC file string."""
        db = cantools.database.load_string(content, database_format="dbc", strict=False)
        by_key: dict[tuple[int, bool], Message] = {}
        for msg in db.messages:
            by_key[(msg.frame_id, bool(msg.is_extended_frame))] = msg

        with self._lock:
            self._db = db
            self._name = name
            self._by_key = by_key
        return self.summary()

    def clear(self) -> None:
        with self._lock:
            self._db = None
            self._name = None
            self._by_key.clear()

    def get_database(self) -> Database | None:
        with self._lock:
            return self._db

    def get_message(self, can_id: int, is_extended: bool) -> Message | None:
        with self._lock:
            return self._by_key.get((can_id, is_extended))

    def decode_frame(self, frame: CanFrame) -> DecodedMessage | None:
        """Decode all active signals for a unified CanFrame using the loaded DBC."""
        if frame.is_remote or frame.is_error:
            return None

        with self._lock:
            msg = self._by_key.get((frame.can_id, frame.is_extended))
            if msg is None:
                return None

            payload = frame.data
            if len(payload) < msg.length:
                payload = payload.ljust(msg.length, b"\x00")
            elif len(payload) > msg.length:
                payload = payload[: msg.length]

            try:
                phys_map = msg.decode(payload, decode_choices=False, scaling=True, allow_truncated=True)
                raw_map = msg.decode(payload, decode_choices=False, scaling=False, allow_truncated=True)
            except Exception:
                return None

            sig_lookup: dict[str, Signal] = {sig.name: sig for sig in msg.signals}
            decoded_signals: list[DecodedSignal] = []

            for sig_name, phys_val in phys_map.items():
                sig = sig_lookup.get(sig_name)
                if sig is None:
                    continue
                raw_val = raw_map.get(sig_name, phys_val)
                enum_label: str | None = None
                if sig.choices and isinstance(raw_val, (int, float)):
                    choice = sig.choices.get(int(raw_val))
                    if choice is not None:
                        enum_label = str(choice)

                unit = sig.unit or ""
                if enum_label is not None:
                    display_value = enum_label
                else:
                    num_str = _format_number(phys_val)
                    display_value = f"{num_str} {unit}".strip()

                mux_ids = tuple(int(x) for x in (sig.multiplexer_ids or ()))
                decoded_signals.append(
                    DecodedSignal(
                        name=sig.name,
                        raw_value=raw_val,
                        physical_value=phys_val,
                        display_value=display_value,
                        enum_label=enum_label,
                        unit=unit,
                        start_bit=int(sig.start),
                        length=int(sig.length),
                        byte_order=str(sig.byte_order),
                        is_signed=bool(sig.is_signed),
                        scale=float(sig.scale),
                        offset=float(sig.offset),
                        minimum=float(sig.minimum) if sig.minimum is not None else None,
                        maximum=float(sig.maximum) if sig.maximum is not None else None,
                        is_multiplexer=bool(sig.is_multiplexer),
                        multiplexer_ids=mux_ids,
                    )
                )

            sender = msg.senders[0] if msg.senders else "-"
            return DecodedMessage(
                message_name=msg.name,
                sender=sender,
                cycle_time_ms=int(msg.cycle_time) if msg.cycle_time else None,
                signals=tuple(decoded_signals),
            )

    def summary(self) -> dict[str, Any]:
        """Return loaded DBC catalog metadata and signal definitions for UI/API."""
        with self._lock:
            if self._db is None:
                return {
                    "loaded": False,
                    "filename": None,
                    "message_count": 0,
                    "signal_count": 0,
                    "messages": [],
                }

            messages: list[dict[str, Any]] = []
            total_signals = 0
            for msg in sorted(self._db.messages, key=lambda m: (m.is_extended_frame, m.frame_id)):
                total_signals += len(msg.signals)
                width = 8 if msg.is_extended_frame else 3
                sigs_meta = [
                    {
                        "name": s.name,
                        "start_bit": int(s.start),
                        "length": int(s.length),
                        "byte_order": str(s.byte_order),
                        "is_signed": bool(s.is_signed),
                        "scale": float(s.scale),
                        "offset": float(s.offset),
                        "unit": s.unit or "",
                        "minimum": float(s.minimum) if s.minimum is not None else None,
                        "maximum": float(s.maximum) if s.maximum is not None else None,
                        "is_multiplexer": bool(s.is_multiplexer),
                        "multiplexer_ids": list(s.multiplexer_ids or ()),
                        "choices": {str(k): str(v) for k, v in (s.choices or {}).items()},
                    }
                    for s in msg.signals
                ]
                messages.append(
                    {
                        "can_id": f"0x{msg.frame_id:0{width}X}",
                        "frame_id": msg.frame_id,
                        "is_extended": bool(msg.is_extended_frame),
                        "name": msg.name,
                        "dlc": int(msg.length),
                        "sender": msg.senders[0] if msg.senders else "-",
                        "cycle_time_ms": int(msg.cycle_time) if msg.cycle_time else None,
                        "signals": sigs_meta,
                    }
                )

            return {
                "loaded": True,
                "filename": self._name,
                "message_count": len(messages),
                "signal_count": total_signals,
                "messages": messages,
            }
