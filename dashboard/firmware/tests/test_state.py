"""Tests for dashboard state aggregation, per-ID byte change highlights, and filter logic."""

import pytest

from app.protocol import FrameRecord, parse_record
from app.state import DashboardState, accept_frame, build_set_commands, validate_filter


def test_per_id_change_tracking() -> None:
    state = DashboardState()
    f1 = parse_record("F,1000,0x123,STD,DATA,4,10 20 30 40")
    f2 = parse_record("F,2000,0x123,STD,DATA,4,10 FF 30 AA")
    assert isinstance(f1, FrameRecord) and isinstance(f2, FrameRecord)

    state.apply_frame(f1)
    snap1 = state.snapshot()
    assert snap1["per_id"][0]["changed"] == [False, False, False, False]

    state.apply_frame(f2)
    snap2 = state.snapshot()
    assert snap2["per_id"][0]["count"] == 2
    assert snap2["per_id"][0]["bytes"] == ["10", "FF", "30", "AA"]
    assert snap2["per_id"][0]["changed"] == [False, True, False, True]

    latest = snap2["frames"][0]
    first = snap2["frames"][1]
    assert first["delta_us"] is None
    assert latest["delta_us"] == 1000
    assert latest["seq"] > first["seq"]
    assert latest["bytes"] == [0x10, 0xFF, 0x30, 0xAA]


def test_filter_acceptance_and_validation() -> None:
    assert accept_frame(0x123, "ALL", "") is True
    assert accept_frame(0x123, "LIST", "123, 456") is True
    assert accept_frame(0x789, "LIST", "123, 456") is False
    assert accept_frame(0x250, "RANGE", "100-4FF") is True
    assert accept_frame(0x500, "RANGE", "100-4FF") is False
    assert accept_frame(0x125, "MASK", "120/7F0") is True
    assert accept_frame(0x135, "MASK", "120/7F0") is False

    with pytest.raises(ValueError):
        validate_filter("RANGE", "500-100")
    with pytest.raises(ValueError):
        validate_filter("MASK", "bad")


def test_build_set_commands() -> None:
    cur = {"bitrate": 500000, "mode": "NORMAL", "ftype": "ALL", "fval": "", "baud": 921600}
    cmds = build_set_commands(cur, {"mode": "LISTEN_ONLY", "ftype": "LIST", "fval": "123"})
    assert cmds == [
        "C,SET,MODE,LISTEN_ONLY",
        "C,SET,FTYPE,LIST",
        "C,SET,FVAL,123",
    ]
