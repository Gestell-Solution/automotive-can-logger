"""Tests for Stage 4: CSV Capture Session Manager, CSV Playback, and Offline Analysis."""

import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.playback import inspect_csv_file, load_csv_frames
from app.server import create_app


SAMPLE_CSV = """host_time_utc,esp_timestamp_us,can_id,id_type,frame_type,dlc,data_hex
2026-12-24T10:00:00.000000Z,100000,0x123,STD,DATA,8,10 27 2D 02 64 00 32 00
2026-12-24T10:00:00.010000Z,110000,0x123,STD,DATA,8,20 4E 2D 02 64 00 32 00
2026-12-24T10:00:00.020000Z,120000,0x18DAF110,EXT,DATA,2,7E 00
2026-12-24T10:00:00.030000Z,130000,0x456,STD,RTR,4,
"""


def test_load_csv_frames_and_inspect(tmp_path: Path) -> None:
    csv_path = tmp_path / "sample.csv"
    csv_path.write_text(SAMPLE_CSV, encoding="utf-8")

    frames = load_csv_frames(csv_path)
    assert len(frames) == 4
    assert frames[0].source_type == "CSV"
    assert frames[0].can_id == 0x123
    assert frames[0].is_extended is False
    assert frames[0].data == bytes.fromhex("10 27 2D 02 64 00 32 00")
    assert frames[2].is_extended is True
    assert frames[2].can_id == 0x18DAF110
    assert frames[3].is_remote is True
    assert frames[3].data == b""

    info = inspect_csv_file(csv_path)
    assert info.frame_count == 4
    assert info.duration_ms == 30.0


def test_offline_analysis_and_playback_through_unified_pipeline(tmp_path: Path) -> None:
    app = create_app(captures_dir=tmp_path, auto_connect_sim=False)
    with TestClient(app) as client:
        # Import CSV
        imp = client.post(
            "/api/captures/import",
            json={"filename": "bench_run.csv", "content": SAMPLE_CSV},
        ).json()
        assert imp["filename"] == "bench_run.csv"
        assert imp["frame_count"] == 4

        caps = client.get("/api/captures").json()["captures"]
        assert len(caps) == 1
        assert caps[0]["duration_ms"] == 30.0

        # Offline instant analysis runs through DBC + Analysis + Telemetry
        off = client.post(
            "/api/playback/start",
            json={"filename": "bench_run.csv", "offline_instant": True},
        ).json()
        assert off["source_type"] == "CSV"
        assert off["stats"]["total_frames"] == 4
        assert len(off["signals"]) > 0  # Decoded DBC signals from CSV!
        assert off["playback"]["offline_instant"] is True

        # Timed playback + pause/resume/speed/seek controls
        pb = client.post(
            "/api/playback/start",
            json={"filename": "bench_run.csv", "speed": 5.0, "offline_instant": False},
        ).json()
        assert pb["playback"]["active"] is True
        assert pb["playback"]["speed"] == 5.0

        time.sleep(0.15)
        ctrl = client.post(
            "/api/playback/control",
            json={"action": "pause", "speed": 2.0, "seek_index": 1},
        ).json()
        assert ctrl["playback"]["paused"] is True
        assert ctrl["playback"]["speed"] == 2.0
        assert ctrl["playback"]["cursor"] == 1

        # Stop & delete
        client.post("/api/disconnect")
        del_res = client.delete("/api/captures/bench_run.csv").json()
        assert del_res["deleted"] is True
