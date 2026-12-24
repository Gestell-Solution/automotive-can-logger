"""Tests for Stage 2 analysis: comparison, bit-level stats, timing/missing detection, and filters."""

from app.analysis import compare_frames, matches_advanced_filter
from app.dbc_engine import DbcEngine
from app.models import CanFrame
from app.state import DashboardState


def test_bit_level_stats_and_timing_violation_detection() -> None:
    dbc = DbcEngine(load_demo=True)  # 0x123 EngineStatus has GenMsgCycleTime = 10 ms
    state = DashboardState()
    state.set_dbc_summary(dbc.summary())

    f1 = CanFrame(timestamp_us=100_000, can_id=0x123, dlc=8, data=bytes([0x00, 0x00, 45, 2, 0, 0, 0, 0]))
    f2 = CanFrame(timestamp_us=110_000, can_id=0x123, dlc=8, data=bytes([0x03, 0x00, 45, 2, 0, 0, 0, 0]))
    # 50 ms gap instead of 10 ms -> timing violation + est. 4 missed frames
    f3 = CanFrame(timestamp_us=160_000, can_id=0x123, dlc=8, data=bytes([0x03, 0x01, 45, 2, 0, 0, 0, 0]))

    for f in (f1, f2, f3):
        state.apply_frame(f, decoded=dbc.decode_frame(f))

    snap = state.snapshot()
    assert snap["timing"]["total_violations"] == 1
    assert snap["timing"]["total_missed"] == 4
    assert snap["timing"]["recent_violations"][0]["expected_ms"] == 10.0
    assert snap["timing"]["recent_violations"][0]["actual_ms"] == 50.0

    per_123 = next(p for p in snap["per_id"] if p["can_id"] == "0x123")
    analysis = per_123["analysis"]
    assert analysis["status"] == "TIMING_VIOLATION"
    assert analysis["byte_change_counts"][0] == 1
    assert analysis["byte_change_counts"][1] == 1
    assert analysis["bit_change_counts"][0][0] == 1
    assert analysis["bit_change_counts"][0][1] == 1
    assert analysis["bit_change_counts"][1][0] == 1

    # Frame comparison between f1 (seq 1) and f3 (seq 3)
    cmp_res = state.compare_seqs(1, 3)
    assert cmp_res["delta_ms"] == 60.0
    assert cmp_res["changed_byte_count"] == 2
    assert cmp_res["changed_bit_count"] == 3


def test_learned_period_and_missing_silence_detection() -> None:
    state = DashboardState()
    # 20 frames at strict 20 ms period without DBC
    for i in range(20):
        f = CanFrame(timestamp_us=100_000 + i * 20_000, can_id=0x321, dlc=2, data=bytes([i & 0xFF, 0]))
        state.apply_frame(f)

    # Another ID keeps advancing stream clock to +100 ms silence for 0x321
    other = CanFrame(timestamp_us=600_000, can_id=0x777, dlc=1, data=b"\x01")
    state.apply_frame(other)

    detail = state.get_id_detail("0x321")
    assert detail["analysis"]["period_source"] == "LEARNED"
    assert detail["analysis"]["expected_ms"] == 20.0
    assert detail["analysis"]["status"] == "MISSING"


def test_advanced_filter_combined_conditions() -> None:
    dbc = DbcEngine(load_demo=True)
    state = DashboardState()
    # EngineRPM=2500 (raw 10000 -> 0x2710), CoolantTemp=85 (raw 45=0x2D)
    f_high = CanFrame(
        timestamp_us=15_000_000,
        can_id=0x123,
        dlc=8,
        data=(10000).to_bytes(2, "little") + bytes([45, 2, 100, 0, 50, 0]),
    )
    f_low = CanFrame(
        timestamp_us=15_010_000,
        can_id=0x123,
        dlc=8,
        data=(4000).to_bytes(2, "little") + bytes([45, 2, 100, 0, 50, 0]),
    )
    state.apply_frame(f_high, decoded=dbc.decode_frame(f_high))
    state.apply_frame(f_low, decoded=dbc.decode_frame(f_low))

    frames = state.snapshot()["frames"]
    high_dict = next(f for f in frames if f["seq"] == 1)
    low_dict = next(f for f in frames if f["seq"] == 2)

    criteria = {
        "can_id": "123",
        "id_type": "STD",
        "payload_pattern": "10 ?? 2D",
        "signal_name": "EngineRPM",
        "signal_op": ">",
        "signal_value": "2000",
        "time_min_ms": 14000,
        "time_max_ms": 16000,
    }
    assert matches_advanced_filter(high_dict, criteria) is True
    assert matches_advanced_filter(low_dict, criteria) is False

    # Unchanged vs Changed filter
    assert matches_advanced_filter(low_dict, {"change_mode": "CHANGED"}) is True
    assert matches_advanced_filter(low_dict, {"change_mode": "UNCHANGED"}) is False

    # Direct compare sanity
    cmp_direct = compare_frames(high_dict, low_dict)
    assert any(sd["name"] == "EngineRPM" and sd["changed"] for sd in cmp_direct["signal_diffs"])
