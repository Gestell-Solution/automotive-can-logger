"""Tests for Version 2 Stage 2: Rule Engine, Timeouts, Markers, Periodic Detection, Error Timeline, and Bus Contribution."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.dbc_engine import DbcEngine
from app.models import CanFrame, DeviceStatus
from app.rules import RuleEngine
from app.server import create_app
from app.state import DashboardState


def test_rule_engine_thresholds_timeouts_unexpected_id_and_markers() -> None:
    dbc = DbcEngine(load_demo=True)
    rules = RuleEngine(load_defaults=False)

    r_rpm = rules.add_rule(
        name="RPM > 5000",
        rule_type="SIGNAL_THRESHOLD",
        severity="WARN",
        params={"signal_name": "EngineRPM", "op": ">", "threshold": 5000},
        cooldown_ms=100,
    )
    rules.add_rule(
        name="Unexpected ID",
        rule_type="UNEXPECTED_ID",
        severity="WARN",
        params={},
        cooldown_ms=100,
    )
    rules.add_rule(
        name="ID 0x123 Timeout",
        rule_type="ID_TIMEOUT",
        severity="CRITICAL",
        params={"can_id": "0x123", "timeout_ms": 500},
        cooldown_ms=100,
    )
    rules.add_rule(
        name="Signal EngineRPM Timeout",
        rule_type="SIGNAL_TIMEOUT",
        severity="WARN",
        params={"signal_name": "EngineRPM", "timeout_ms": 500},
        cooldown_ms=100,
    )
    rules.add_rule(
        name="Bus Silence",
        rule_type="BUS_SILENCE",
        severity="CRITICAL",
        params={"timeout_ms": 800},
        cooldown_ms=100,
    )

    # RPM=6000 (raw 24000) -> triggers threshold
    f_high = CanFrame(
        timestamp_us=100_000,
        can_id=0x123,
        dlc=8,
        data=(24000).to_bytes(2, "little") + bytes([45, 2, 100, 0, 50, 0]),
    )
    ev1 = rules.evaluate_frame(f_high, dbc.decode_frame(f_high), dbc, now_wall_ms=1000.0)
    assert len(ev1) == 1
    assert ev1[0]["title"] == "RPM > 5000"

    # Unknown ID 0x7DF -> triggers unexpected ID
    f_unk = CanFrame(timestamp_us=110_000, can_id=0x7DF, dlc=2, data=b"\x01\x02")
    ev2 = rules.evaluate_frame(f_unk, dbc.decode_frame(f_unk), dbc, now_wall_ms=1010.0)
    assert len(ev2) == 1
    assert ev2[0]["can_id"] == "0x7DF"

    # Advance wall clock +900 ms -> triggers ID timeout, Signal timeout, and Bus Silence
    ev3 = rules.evaluate_timeouts(connected=True, stream_time_ms=1000.0, now_wall_ms=1900.0)
    titles = {e["title"] for e in ev3}
    assert {"ID 0x123 Timeout", "Signal EngineRPM Timeout", "Bus Silence"}.issubset(titles)

    # Toggle disable & marker
    toggled = rules.toggle_rule(r_rpm["id"])
    assert toggled["enabled"] is False
    marker = rules.add_marker("Test step 1", stream_time_ms=1000.0)
    assert marker["category"] == "MARKER"
    assert marker["detail"] == "Test step 1"


def test_periodic_vs_aperiodic_error_timeline_and_bus_contribution() -> None:
    state = DashboardState()

    # 16 periodic frames at 10ms on 0x300
    for i in range(16):
        f = CanFrame(timestamp_us=100_000 + i * 10_000, can_id=0x300, dlc=8, data=bytes(8))
        state.apply_frame(f)

    # 16 erratic frames on 0x301 (alternating 2ms and 80ms) -> APERIODIC
    ts = 100_000
    for i in range(16):
        ts += 2_000 if i % 2 == 0 else 80_000
        f = CanFrame(timestamp_us=ts, can_id=0x301, dlc=2, data=bytes(2))
        state.apply_frame(f)

    # Bus state transitions -> RUNNING -> BUS_OFF -> RECOVERING
    state.apply_error(DeviceStatus(timestamp_us=200_000, bus_state="RUNNING", tx_error_counter=0, rx_error_counter=0, bus_errors=0))
    state.apply_error(DeviceStatus(timestamp_us=300_000, bus_state="BUS_OFF", tx_error_counter=255, rx_error_counter=40, bus_errors=5))
    state.apply_error(DeviceStatus(timestamp_us=400_000, bus_state="RECOVERING", tx_error_counter=128, rx_error_counter=20, bus_errors=5))

    snap = state.snapshot()
    per_300 = next(p for p in snap["per_id"] if p["can_id"] == "0x300")
    per_301 = next(p for p in snap["per_id"] if p["can_id"] == "0x301")
    assert per_300["analysis"]["cadence_type"] == "PERIODIC"
    assert per_301["analysis"]["cadence_type"] == "APERIODIC"
    assert per_300["bus_contribution"]["total_share_pct"] > per_301["bus_contribution"]["total_share_pct"]

    diag = state.query_diagnostics()
    assert len(diag["series"]) == 3
    assert len(diag["transitions"]) == 3
    assert diag["transitions"][0]["to_state"] == "RECOVERING"
    assert diag["id_contributions"][0]["can_id"] == "0x300"


def test_v2_stage2_api_rules_markers_and_diagnostics(tmp_path: Path) -> None:
    app = create_app(captures_dir=tmp_path, auto_connect_sim=False)
    with TestClient(app) as client:
        rule = client.post(
            "/api/rules",
            json={
                "name": "Speed > 100",
                "rule_type": "SIGNAL_THRESHOLD",
                "severity": "WARN",
                "params": {"signal_name": "VehicleSpeed", "op": ">", "threshold": 100},
            },
        ).json()
        assert rule["name"] == "Speed > 100"

        # Inject VehicleSpeed = 150 km/h (raw = 15000 = 0x3A98) on 0x456 + BUS_OFF
        app.state.manager.handle_line("F,100000,0x456,STD,DATA,4,98 3A 00 00")
        app.state.manager.handle_line("E,110000,RUNNING,0,0,0,0,0")
        app.state.manager.handle_line("E,120000,BUS_OFF,255,32,4,0,0")

        client.post("/api/events/marker", json={"label": "Brake test point"})

        events = client.get("/api/events").json()["events"]
        titles = [e["title"] for e in events]
        assert "Speed > 100" in titles
        assert "Event Marker" in titles
        assert any("BUS_OFF" in t for t in titles)

        diag = client.get("/api/diagnostics/timeline").json()
        assert len(diag["transitions"]) >= 2
        assert diag["id_contributions"][0]["can_id"] == "0x456"

        client.post(f"/api/rules/{rule['id']}/toggle")
        client.delete(f"/api/rules/{rule['id']}")
        client.post("/api/events/clear")
        assert client.get("/api/events").json()["events"] == []
