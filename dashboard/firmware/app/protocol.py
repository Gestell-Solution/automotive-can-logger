"""Serial stream protocol parser and validator for the ESP32 CAN Logger.

Implements the ASCII line protocol defined in docs/data-formats.md:
- I,<protocol_version>,<firmware_version>,<bitrate_bps>,<mode>
- F,<timestamp_us>,<can_id>,<id_type>,<frame_type>,<dlc>,<data>
- S,<timestamp_us>,<total_frames>,<std_frames>,<ext_frames>,<frames_per_second>,<filtered_out>,<dropped>
- E,<timestamp_us>,<bus_state>,<tx_error_counter>,<rx_error_counter>,<bus_errors>,<rx_missed>,<rx_overrun>
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Union

SUPPORTED_PROTOCOL_VERSIONS = frozenset({1})
VALID_MODES = frozenset({"NORMAL", "LISTEN_ONLY"})
VALID_ID_TYPES = frozenset({"STD", "EXT"})
VALID_FRAME_TYPES = frozenset({"DATA", "RTR"})
VALID_BUS_STATES = frozenset({"RUNNING", "BUS_OFF", "RECOVERING", "STOPPED"})


class ProtocolError(ValueError):
    """Raised when a serial record is malformed or violates protocol constraints."""


class UnsupportedProtocolVersionError(ProtocolError):
    """Raised when an Info record reports an unknown protocol_version."""

    def __init__(self, version: int) -> None:
        self.version = version
        super().__init__(f"Unsupported protocol_version: {version}")


@dataclass(frozen=True, slots=True)
class InfoRecord:
    protocol_version: int
    firmware_version: str
    bitrate_bps: int
    mode: str


@dataclass(frozen=True, slots=True)
class FrameRecord:
    timestamp_us: int
    can_id: str
    can_id_int: int
    id_type: str
    frame_type: str
    dlc: int
    data_bytes: tuple[int, ...]
    data_hex: str


@dataclass(frozen=True, slots=True)
class StatsRecord:
    timestamp_us: int
    total_frames: int
    std_frames: int
    ext_frames: int
    frames_per_second: int
    filtered_out: int
    dropped: int


@dataclass(frozen=True, slots=True)
class ErrorRecord:
    timestamp_us: int
    bus_state: str
    tx_error_counter: int
    rx_error_counter: int
    bus_errors: int
    rx_missed: int
    rx_overrun: int


ParsedRecord = Union[InfoRecord, FrameRecord, StatsRecord, ErrorRecord]


def _parse_non_neg_int(raw: str, field_name: str) -> int:
    try:
        value = int(raw, 10)
    except ValueError as exc:
        raise ProtocolError(f"Invalid integer for {field_name}: {raw!r}") from exc
    if value < 0:
        raise ProtocolError(f"Negative integer for {field_name}: {value}")
    return value


def _parse_can_id(raw: str, id_type: str) -> tuple[str, int]:
    text = raw.strip()
    if not text.lower().startswith("0x"):
        raise ProtocolError(f"CAN ID must start with 0x: {raw!r}")
    try:
        value = int(text, 16)
    except ValueError as exc:
        raise ProtocolError(f"Invalid hexadecimal CAN ID: {raw!r}") from exc
    max_id = 0x7FF if id_type == "STD" else 0x1FFFFFFF
    if value < 0 or value > max_id:
        raise ProtocolError(f"CAN ID {raw!r} out of range for {id_type}")
    width = 3 if id_type == "STD" else 8
    normalized = f"0x{value:0{width}X}"
    return normalized, value


def _parse_data_bytes(raw: str, frame_type: str, dlc: int) -> tuple[tuple[int, ...], str]:
    text = raw.strip()
    if frame_type == "RTR":
        if text:
            raise ProtocolError(f"RTR frame must have empty payload, got {raw!r}")
        return (), ""
    if dlc == 0:
        if text:
            raise ProtocolError(f"DLC 0 frame must have empty payload, got {raw!r}")
        return (), ""
    tokens = text.split()
    if len(tokens) != dlc:
        raise ProtocolError(f"Payload byte count {len(tokens)} does not match DLC {dlc}")
    parsed: list[int] = []
    for tok in tokens:
        if len(tok) != 2:
            raise ProtocolError(f"Payload byte must be 2 hex chars, got {tok!r}")
        try:
            byte_val = int(tok, 16)
        except ValueError as exc:
            raise ProtocolError(f"Invalid hex payload byte: {tok!r}") from exc
        parsed.append(byte_val)
    normalized_hex = " ".join(f"{b:02X}" for b in parsed)
    return tuple(parsed), normalized_hex


def parse_record(line: str) -> ParsedRecord:
    """Parse and validate a single line from the ESP32 CAN logger serial stream."""
    stripped = line.strip()
    if not stripped:
        raise ProtocolError("Empty record line")

    parts = stripped.split(",")
    record_type = parts[0]

    if record_type == "I":
        if len(parts) != 5:
            raise ProtocolError(f"Info record expects 5 fields, got {len(parts)}")
        protocol_version = _parse_non_neg_int(parts[1], "protocol_version")
        if protocol_version not in SUPPORTED_PROTOCOL_VERSIONS:
            raise UnsupportedProtocolVersionError(protocol_version)
        firmware_version = parts[2].strip()
        if not firmware_version:
            raise ProtocolError("Empty firmware_version")
        bitrate_bps = _parse_non_neg_int(parts[3], "bitrate_bps")
        if bitrate_bps == 0:
            raise ProtocolError("bitrate_bps must be positive")
        mode = parts[4].strip()
        if mode not in VALID_MODES:
            raise ProtocolError(f"Invalid CAN mode: {mode!r}")
        return InfoRecord(
            protocol_version=protocol_version,
            firmware_version=firmware_version,
            bitrate_bps=bitrate_bps,
            mode=mode,
        )

    if record_type == "F":
        if len(parts) != 7:
            raise ProtocolError(f"Frame record expects 7 fields, got {len(parts)}")
        timestamp_us = _parse_non_neg_int(parts[1], "timestamp_us")
        id_type = parts[3].strip()
        if id_type not in VALID_ID_TYPES:
            raise ProtocolError(f"Invalid id_type: {id_type!r}")
        can_id, can_id_int = _parse_can_id(parts[2], id_type)
        frame_type = parts[4].strip()
        if frame_type not in VALID_FRAME_TYPES:
            raise ProtocolError(f"Invalid frame_type: {frame_type!r}")
        dlc = _parse_non_neg_int(parts[5], "dlc")
        if dlc > 8:
            raise ProtocolError(f"Invalid DLC {dlc}: must be 0..8")
        data_bytes, data_hex = _parse_data_bytes(parts[6], frame_type, dlc)
        return FrameRecord(
            timestamp_us=timestamp_us,
            can_id=can_id,
            can_id_int=can_id_int,
            id_type=id_type,
            frame_type=frame_type,
            dlc=dlc,
            data_bytes=data_bytes,
            data_hex=data_hex,
        )

    if record_type == "S":
        if len(parts) != 8:
            raise ProtocolError(f"Stats record expects 8 fields, got {len(parts)}")
        return StatsRecord(
            timestamp_us=_parse_non_neg_int(parts[1], "timestamp_us"),
            total_frames=_parse_non_neg_int(parts[2], "total_frames"),
            std_frames=_parse_non_neg_int(parts[3], "std_frames"),
            ext_frames=_parse_non_neg_int(parts[4], "ext_frames"),
            frames_per_second=_parse_non_neg_int(parts[5], "frames_per_second"),
            filtered_out=_parse_non_neg_int(parts[6], "filtered_out"),
            dropped=_parse_non_neg_int(parts[7], "dropped"),
        )

    if record_type == "E":
        if len(parts) != 8:
            raise ProtocolError(f"Error record expects 8 fields, got {len(parts)}")
        bus_state = parts[2].strip()
        if bus_state not in VALID_BUS_STATES:
            raise ProtocolError(f"Invalid bus_state: {bus_state!r}")
        return ErrorRecord(
            timestamp_us=_parse_non_neg_int(parts[1], "timestamp_us"),
            bus_state=bus_state,
            tx_error_counter=_parse_non_neg_int(parts[3], "tx_error_counter"),
            rx_error_counter=_parse_non_neg_int(parts[4], "rx_error_counter"),
            bus_errors=_parse_non_neg_int(parts[5], "bus_errors"),
            rx_missed=_parse_non_neg_int(parts[6], "rx_missed"),
            rx_overrun=_parse_non_neg_int(parts[7], "rx_overrun"),
        )

    raise ProtocolError(f"Unknown record type: {record_type!r}")
