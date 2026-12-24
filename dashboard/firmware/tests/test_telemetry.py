"""Tests for Stage 3 telemetry: Estimated Bus Load, Min/Max/Avg stats, ID frequency, and timeseries."""

from app.dbc_engine import DbcEngine
from app.models import CanFrame
from app.state import DashboardState
from app.telemetry import TelemetryEngine, estimate_frame_wire_bits


def test_wire_bit_estimation_accounts_for_std_ext_rtr_and_stuffing() -> None:
    std_8 = CanFrame(timestamp_us=0, can_id=0x123, is_extended=False, dlc=8, data=bytes(8))
    ext_8 = CanFrame(timestamp_us=0, can_id=0x18DAF110, is_extended=True, dlc=8, data=bytes(8))
    std_0 = CanFrame(timestamp_us=0, can_id=0x123, is_extended=False, dlc=0, data=b"")
    std_rtr = CanFrame(timestamp_us=0, can_id=0x123, is_extended=False, is_remote=True, dlc=8)

    b_std8 = estimate_frame_wire_bits(std_8)
    b_ext8 = estimate_frame_wire_bits(ext_8)
    b_std0 = estimate_frame_wire_bits(std_0)
    b_rtr = estimate_frame_wire_bits(std_rtr)

    # 34+64=98 stuffable -> 98 + 19 + 13 = 130 bits
    assert b_std8 == 130
    # 54+64=118 stuffable -> 118 + 23 + 13 = 154 bits
    assert b_ext8 == 154
    assert b_ext8 > b_std8 > b_std0
    assert b_rtr == b_std0  # RTR carries no data bytes


def test_telemetry_tracks_min_max_avg_bus_load_and_frequency() -> None:
    dbc = DbcEngine(load_demo=True)
    telem = TelemetryEngine()

    rpms = [1000, 2000, 3000]  # physical -> raw = rpm / 0.25
    for idx, rpm in enumerate(rpms):
        raw = int(rpm / 0.25)
        f = CanFrame(
            timestamp_us=1_000_000 + idx * 250_000,
            can_id=0x123,
            dlc=8,
            data=raw.to_bytes(2, "little") + bytes([45, 2, 100, 0, 50, 0]),
        )
        telem.record_frame(f, dbc.decode_frame(f), bitrate_bps=500_000)

    q = telem.query_timeseries(signal_keys=["EngineStatus.EngineRPM"], window_s=30.0)
    rpm_stats = q["series"]["EngineStatus.EngineRPM"]
    assert rpm_stats["min_seen"] == 1000.0
    assert rpm_stats["max_seen"] == 3000.0
    assert rpm_stats["avg_seen"] == 2000.0
    assert rpm_stats["count"] == 3
    assert len(rpm_stats["points"]) == 3
    assert len(q["bus_load"]) >= 2
    assert q["id_frequencies"][0]["can_id"] == "0x123"


def test_state_flags_partial_bus_load_when_filtered_or_dropped() -> None:
    state = DashboardState()
    state.apply_config({"ftype": "LIST", "fval": "123", "bitrate": 500000})
    f = CanFrame(timestamp_us=100_000, can_id=0x123, dlc=8, data=bytes(8))
    state.apply_frame(f)
    g = state.query_graphs()
    assert g["bus_load_summary"]["is_partial"] is True
    assert "filters or drops active" in g["bus_load_summary"]["note"]
