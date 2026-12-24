"""Integration tests for FastAPI REST endpoints and WebSocket stream."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.server import create_app


def test_rest_and_websocket_lifecycle(tmp_path: Path) -> None:
    app = create_app(captures_dir=tmp_path, auto_connect_sim=False)
    with TestClient(app) as client:
        res = client.get("/")
        assert res.status_code == 200
        assert "Gestell CAN Logger Dashboard" in res.text

        ports = client.get("/api/ports").json()
        assert "ports" in ports

        # Connect simulator
        state = client.post(
            "/api/connect",
            json={"source": "sim", "baud": 921600, "demo_rate": 300},
        ).json()
        assert state["connected"] is True
        assert state["is_demo"] is True

        # Start and stop CSV recording while injecting a frame
        rec = client.post("/api/record/start", json={"filename": "api_test.csv"}).json()
        assert rec["active"] is True
        assert rec["filename"] == "api_test.csv"

        app.state.manager.handle_line("F,100000,0x123,STD,DATA,4,AA BB CC DD")
        stop = client.post("/api/record/stop").json()
        assert stop["stopped"] is True
        assert stop["rows"] >= 1

        dl = client.get("/api/captures/api_test.csv")
        assert dl.status_code == 200
        assert "host_time_utc,esp_timestamp_us,can_id" in dl.text
        assert "0x123" in dl.text

        # Settings update generates commands
        settings_res = client.post(
            "/api/settings",
            json={"mode": "LISTEN_ONLY", "ftype": "LIST", "fval": "123"},
        ).json()
        assert "C,SET,MODE,LISTEN_ONLY" in settings_res["commands"]

        # Reject unknown protocol version
        app.state.manager.handle_line("I,42,1.0.0,500000,NORMAL")
        bad_state = client.get("/api/state").json()
        assert bad_state["connected"] is False
        assert "42" in (bad_state["protocol_error"] or "")

        # WebSocket initial snapshot
        with client.websocket_connect("/ws") as ws:
            snap = ws.receive_json()
            assert "stats" in snap
            assert "bus_health" in snap
            assert "dbc" in snap

        # DBC endpoints (built-in demo -> clear -> upload custom -> restore demo)
        dbc_info = client.get("/api/dbc").json()
        assert dbc_info["loaded"] is True
        assert dbc_info["message_count"] == 3

        cleared = client.post("/api/dbc/clear").json()
        assert cleared["loaded"] is False

        custom_dbc = """VERSION ""
NS_ :
BS_:
BU_: TEST
BO_ 291 CustomMsg: 4 TEST
 SG_ TestSig : 0|8@1+ (1,0) [0|255] "units" TEST
"""
        uploaded = client.post(
            "/api/dbc/upload",
            json={"filename": "custom.dbc", "content": custom_dbc},
        ).json()
        assert uploaded["loaded"] is True
        assert uploaded["filename"] == "custom.dbc"
        assert uploaded["messages"][0]["name"] == "CustomMsg"

        restored = client.post("/api/dbc/demo").json()
        assert restored["loaded"] is True
        assert restored["message_count"] == 3

        # Stage 2 endpoints: inject 2 frames -> compare, history, search
        app.state.manager.handle_line("F,200000,0x123,STD,DATA,8,10 27 2D 02 64 00 32 00")
        app.state.manager.handle_line("F,250000,0x123,STD,DATA,8,20 4E 2D 02 64 00 32 00")
        hist = client.get("/api/ids/0x123/history").json()
        assert len(hist["history"]) >= 2
        seq_b = hist["history"][0]["seq"]
        seq_a = hist["history"][1]["seq"]

        cmp_res = client.get(f"/api/frames/compare?seq_a={seq_a}&seq_b={seq_b}").json()
        assert cmp_res["changed_byte_count"] >= 1

        search_res = client.post(
            "/api/frames/search",
            json={"can_id": "123", "signal_name": "EngineRPM", "signal_op": ">", "signal_value": "1000"},
        ).json()
        assert search_res["count"] >= 1

        # Stage 3 endpoints: single-frame lookup + graphs timeseries
        single = client.get(f"/api/frames/{seq_b}").json()
        assert single["seq"] == seq_b

        ts = client.get("/api/graphs/timeseries?window_s=30").json()
        assert "series" in ts
        assert "bus_load" in ts
        assert "id_frequencies" in ts
        assert "bus_load_summary" in ts
