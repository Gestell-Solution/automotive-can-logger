"""Tests for Version 2 Stage 1: BLF/ASC import, export, advanced replay, and session comparison."""

import base64
from pathlib import Path

from fastapi.testclient import TestClient

from app.dbc_engine import DbcEngine
from app.models import CanFrame
from app.playback import export_frames_bytes, load_capture_bytes
from app.server import create_app
from app.session_compare import compare_sessions


def test_blf_and_asc_roundtrip_and_export() -> None:
    frames = [
        CanFrame(
            timestamp_us=100_000,
            can_id=0x123,
            is_extended=False,
            dlc=8,
            data=(10000).to_bytes(2, "little") + bytes([45, 2, 100, 0, 50, 0]),
        ),
        CanFrame(
            timestamp_us=120_000,
            can_id=0x18DAF110,
            is_extended=True,
            dlc=2,
            data=bytes([0xAA, 0xBB]),
        ),
    ]

    for fmt, ext in (("csv", ".csv"), ("asc", ".asc"), ("blf", ".blf")):
        raw = export_frames_bytes(frames, fmt)  # type: ignore[arg-type]
        assert len(raw) > 0
        parsed = load_capture_bytes(f"roundtrip{ext}", raw)
        assert len(parsed) == 2
        assert parsed[0].can_id == 0x123
        assert parsed[0].is_extended is False
        assert parsed[0].data == frames[0].data
        assert parsed[1].can_id == 0x18DAF110
        assert parsed[1].is_extended is True
        assert parsed[1].data == b"\xAA\xBB"


def test_session_comparison_identifies_ids_cadence_and_signal_deltas() -> None:
    dbc = DbcEngine(load_demo=True)
    frames_a = [
        CanFrame(timestamp_us=i * 10_000, can_id=0x123, dlc=8, data=(4000).to_bytes(2, "little") + bytes([40, 2, 50, 0, 50, 0]))
        for i in range(5)
    ]
    frames_b = [
        CanFrame(timestamp_us=i * 20_000, can_id=0x123, dlc=8, data=(8000).to_bytes(2, "little") + bytes([50, 2, 50, 0, 50, 0]))
        for i in range(5)
    ] + [
        CanFrame(timestamp_us=10_000, can_id=0x456, dlc=4, data=bytes([1, 2, 3, 4]))
    ]

    diff = compare_sessions(
        name_a="run_a.csv",
        frames_a=frames_a,
        name_b="run_b.blf",
        frames_b=frames_b,
        dbc=dbc,
    )
    assert diff["session_a"]["frame_count"] == 5
    assert diff["session_b"]["frame_count"] == 6
    assert diff["only_in_a"] == []
    assert diff["only_in_b"] == ["0x456"]

    id_123 = next(d for d in diff["id_diffs"] if d["can_id"] == "0x123")
    assert id_123["presence"] == "BOTH"
    assert id_123["period_a_ms"] == 10.0
    assert id_123["period_b_ms"] == 20.0
    assert id_123["period_delta_ms"] == 10.0

    rpm_diff = next(s for s in diff["signal_diffs"] if s["key"] == "EngineStatus.EngineRPM")
    assert rpm_diff["avg_a"] == 1000.0
    assert rpm_diff["avg_b"] == 2000.0
    assert rpm_diff["avg_delta"] == 1000.0


def test_v2_stage1_api_import_blf_asc_export_replay_and_compare(tmp_path: Path) -> None:
    frames_a = [
        CanFrame(timestamp_us=100_000 + i * 10_000, can_id=0x123, dlc=8, data=(4000).to_bytes(2, "little") + bytes([40, 2, 50, 0, 50, 0]))
        for i in range(4)
    ]
    frames_b = [
        CanFrame(timestamp_us=100_000 + i * 10_000, can_id=0x123, dlc=8, data=(8000).to_bytes(2, "little") + bytes([40, 2, 50, 0, 50, 0]))
        for i in range(4)
    ]

    asc_text = export_frames_bytes(frames_a, "asc").decode("utf-8")
    blf_b64 = base64.b64encode(export_frames_bytes(frames_b, "blf")).decode("ascii")

    app = create_app(captures_dir=tmp_path, auto_connect_sim=False)
    with TestClient(app) as client:
        r_asc = client.post("/api/captures/import", json={"filename": "run_a.asc", "content": asc_text}).json()
        assert r_asc["format"] == "ASC"
        assert r_asc["frame_count"] == 4

        r_blf = client.post("/api/captures/import", json={"filename": "run_b.blf", "content_b64": blf_b64}).json()
        assert r_blf["format"] == "BLF"
        assert r_blf["frame_count"] == 4

        # Offline BLF load + Export filtered frames as ASC
        off = client.post("/api/playback/start", json={"filename": "run_b.blf", "offline_instant": True}).json()
        assert off["source_type"] == "BLF"
        assert off["stats"]["total_frames"] == 4

        exp = client.post("/api/frames/export", json={"format": "asc", "can_id": "123"})
        assert exp.status_code == 200
        assert exp.headers["X-Exported-Count"] == "4"

        # Advanced replay controls: step_next, step_back, loop, seek_time_ms
        pb = client.post("/api/playback/start", json={"filename": "run_a.asc", "offline_instant": False, "loop": True}).json()
        assert pb["playback"]["loop"] is True
        ctrl1 = client.post("/api/playback/control", json={"action": "pause", "seek_time_ms": 20.0}).json()
        assert ctrl1["playback"]["paused"] is True
        ctrl2 = client.post("/api/playback/control", json={"action": "step_next"}).json()
        assert ctrl2["playback"]["cursor"] >= 1

        # Compare two sessions
        cmp_res = client.get("/api/captures/compare?file_a=run_a.asc&file_b=run_b.blf").json()
        assert cmp_res["session_a"]["frame_count"] == 4
        assert cmp_res["session_b"]["frame_count"] == 4
        rpm = next(s for s in cmp_res["signal_diffs"] if s["key"] == "EngineStatus.EngineRPM")
        assert rpm["avg_delta"] == 1000.0
