"""Unified internal data contract for the Gestell CAN Logger Dashboard.

All data sources (ESP32 serial, DBC-driven simulator, CSV/ASC/BLF playback)
emit `CanFrame`, `DeviceStatus`, `DeviceInfo`, and `DeviceStats` instances so
decoding, analysis, visualization, capture, and testing engines remain completely
source-agnostic.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

SourceType = Literal["SIMULATOR", "ESP32", "CSV", "BLF", "ASC"]


@dataclass(frozen=True, slots=True)
class CanFrame:
    """Unified CAN frame representation shared across all dashboard engines."""

    timestamp_us: int
    can_id: int
    is_extended: bool = False
    is_remote: bool = False
    is_error: bool = False
    dlc: int = 0
    data: bytes = b""
    source_type: SourceType = "SIMULATOR"

    @property
    def id_type(self) -> str:
        return "EXT" if self.is_extended else "STD"

    @property
    def frame_type(self) -> str:
        return "RTR" if self.is_remote else "DATA"

    @property
    def can_id_hex(self) -> str:
        width = 8 if self.is_extended else 3
        return f"0x{self.can_id:0{width}X}"

    @property
    def data_hex(self) -> str:
        if self.is_remote or not self.data:
            return ""
        return " ".join(f"{b:02X}" for b in self.data)


@dataclass(frozen=True, slots=True)
class DeviceStatus:
    """Unified device/bus telemetry model independent of transport framing."""

    timestamp_us: int
    bus_state: str = "STOPPED"
    tx_error_counter: int = 0
    rx_error_counter: int = 0
    bus_errors: int = 0
    rx_missed: int = 0
    rx_overrun: int = 0
    source_type: SourceType = "SIMULATOR"


@dataclass(frozen=True, slots=True)
class DeviceInfo:
    """Connected source/firmware metadata."""

    protocol_version: int
    firmware_version: str
    bitrate_bps: int
    mode: str
    source_type: SourceType = "ESP32"


@dataclass(frozen=True, slots=True)
class DeviceStats:
    """Periodic throughput and drop counters reported by the active source."""

    timestamp_us: int
    total_frames: int
    std_frames: int
    ext_frames: int
    frames_per_second: int
    filtered_out: int
    dropped: int
    source_type: SourceType = "SIMULATOR"


@dataclass(frozen=True, slots=True)
class DecodedSignal:
    """Decoded DBC signal with both raw and physical representations plus metadata."""

    name: str
    raw_value: int | float
    physical_value: int | float
    display_value: str
    enum_label: str | None
    unit: str
    start_bit: int
    length: int
    byte_order: str
    is_signed: bool
    scale: float
    offset: float
    minimum: float | None
    maximum: float | None
    is_multiplexer: bool = False
    multiplexer_ids: tuple[int, ...] = ()

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "raw_value": self.raw_value,
            "physical_value": self.physical_value,
            "display_value": self.display_value,
            "enum_label": self.enum_label,
            "unit": self.unit,
            "start_bit": self.start_bit,
            "length": self.length,
            "byte_order": self.byte_order,
            "is_signed": self.is_signed,
            "scale": self.scale,
            "offset": self.offset,
            "minimum": self.minimum,
            "maximum": self.maximum,
            "is_multiplexer": self.is_multiplexer,
            "multiplexer_ids": list(self.multiplexer_ids),
        }


@dataclass(frozen=True, slots=True)
class DecodedMessage:
    """DBC message decoding result for a single CanFrame."""

    message_name: str
    sender: str
    cycle_time_ms: int | None
    signals: tuple[DecodedSignal, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict:
        return {
            "message_name": self.message_name,
            "sender": self.sender,
            "cycle_time_ms": self.cycle_time_ms,
            "signals": [s.to_dict() for s in self.signals],
        }
