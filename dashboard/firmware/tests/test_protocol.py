"""Tests for the ESP32 CAN logger serial protocol parser (docs/data-formats.md)."""

import pytest

from app.protocol import (
    ErrorRecord,
    FrameRecord,
    InfoRecord,
    ProtocolError,
    StatsRecord,
    UnsupportedProtocolVersionError,
    parse_record,
)


def test_parse_info_record_valid() -> None:
    rec = parse_record("I,1,0.1.0,500000,NORMAL")
    assert rec == InfoRecord(
        protocol_version=1,
        firmware_version="0.1.0",
        bitrate_bps=500000,
        mode="NORMAL",
    )


def test_parse_info_rejects_unknown_protocol_version() -> None:
    with pytest.raises(UnsupportedProtocolVersionError) as exc_info:
        parse_record("I,99,0.1.0,500000,LISTEN_ONLY")
    assert exc_info.value.version == 99


def test_parse_frame_standard_and_extended() -> None:
    std = parse_record("F,125430000,0x123,STD,DATA,8,11 22 33 44 55 66 77 88")
    assert isinstance(std, FrameRecord)
    assert std.timestamp_us == 125430000
    assert std.can_id == "0x123"
    assert std.can_id_int == 0x123
    assert std.id_type == "STD"
    assert std.frame_type == "DATA"
    assert std.dlc == 8
    assert std.data_bytes == (0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88)
    assert std.data_hex == "11 22 33 44 55 66 77 88"

    ext = parse_record("F,125450000,0x18daf110,EXT,DATA,2,01 02")
    assert isinstance(ext, FrameRecord)
    assert ext.can_id == "0x18DAF110"
    assert ext.id_type == "EXT"
    assert ext.data_bytes == (0x01, 0x02)


def test_parse_frame_rtr_and_dlc_zero() -> None:
    rtr = parse_record("F,1000,0x456,STD,RTR,4,")
    assert isinstance(rtr, FrameRecord)
    assert rtr.frame_type == "RTR"
    assert rtr.dlc == 4
    assert rtr.data_bytes == ()
    assert rtr.data_hex == ""

    empty = parse_record("F,2000,0x100,STD,DATA,0,")
    assert isinstance(empty, FrameRecord)
    assert empty.dlc == 0
    assert empty.data_hex == ""


@pytest.mark.parametrize(
    "line",
    [
        "",
        "X,1,2,3",
        "F,100,123,STD,DATA,2,01 02",  # missing 0x prefix
        "F,100,0x800,STD,DATA,1,01",  # STD ID > 0x7FF
        "F,100,0x123,STD,DATA,9,01 02 03 04 05 06 07 08 09",  # DLC > 8
        "F,100,0x123,STD,DATA,2,01",  # payload mismatch
        "F,100,0x123,STD,RTR,4,01 02 03 04",  # RTR with payload
        "S,100,10,5,5",  # missing fields
        "E,100,UNKNOWN_STATE,0,0,0,0,0",
    ],
)
def test_parse_rejects_malformed_lines(line: str) -> None:
    with pytest.raises(ProtocolError):
        parse_record(line)


def test_parse_stats_and_error_records() -> None:
    stats = parse_record("S,500000,4440,2960,1480,300,12,1")
    assert stats == StatsRecord(
        timestamp_us=500000,
        total_frames=4440,
        std_frames=2960,
        ext_frames=1480,
        frames_per_second=300,
        filtered_out=12,
        dropped=1,
    )

    err = parse_record("E,600000,BUS_OFF,128,16,3,1,2")
    assert err == ErrorRecord(
        timestamp_us=600000,
        bus_state="BUS_OFF",
        tx_error_counter=128,
        rx_error_counter=16,
        bus_errors=3,
        rx_missed=1,
        rx_overrun=2,
    )
