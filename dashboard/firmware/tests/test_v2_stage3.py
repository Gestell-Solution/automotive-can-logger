"""Tests for Version 2 Stage 3: HTML/PDF reports, custom templates, and Automated Test Case Manager."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.reports import build_report_context, render_html_report, render_pdf_report
from app.server import create_app


def test_html_and_pdf_report_generation_with_templates() -> None:
    snap = {
        "source_type": "SIMULATOR",
        "source": "sim",
        "dbc": {"filename": "demo.dbc"},
        "config": {"bitrate": 500000, "mode": "NORMAL"},
        "stats": {"total_frames": 120, "std_frames": 80, "ext_frames": 40, "dropped": 0, "filtered_out": 0},
        "bus_health": {"bus_state": "RUNNING", "tx_error_counter": 0, "rx_error_counter": 0, "bus_errors": 0, "rx_missed": 0, "rx_overrun": 0},
        "bus_load": {"estimated_pct": 12.5, "window_fps": 300, "bits_per_sec": 62500, "is_partial": False},
        "timing": {"total_violations": 0, "total_missed": 0},
        "per_id": [{"can_id": "0x123", "count": 40, "decoded": {"message_name": "EngineStatus"}, "analysis": {"cadence_type": "PERIODIC", "avg_delta_ms": 10.0, "status": "OK"}}],
        "signals": [{"message_name": "EngineStatus", "name": "EngineRPM", "display_value": "2500 rpm", "min_seen": 1000, "avg_seen": 2000, "max_seen": 3000, "unit": "rpm", "count": 40}],
        "events": [{"stream_time_ms": 100.0, "category": "MARKER", "severity": "INFO", "title": "Event Marker", "detail": "Bench start"}],
    }
    diag = {"transitions": [], "id_contributions": [{"can_id": "0x123", "total_share_pct": 55.0}]}
    runs = [{"test_id": "TC-AUTO-01", "name": "Core Traffic", "status": "PASS", "summary": "3/3 assertions passed", "evidence": {"total_frames": 120}}]

    ctx_exec = build_report_context(
        title="Executive Check",
        template_id="executive",
        custom_sections=None,
        snapshot=snap,
        diagnostics=diag,
        test_runs=runs,
        notes="Bench verification",
    )
    assert "tests" not in ctx_exec.sections
    html_out = render_html_report(ctx_exec)
    assert "Executive Check" in html_out
    assert "EngineStatus" in html_out

    ctx_custom = build_report_context(
        title="Custom QA PDF",
        template_id="qa_validation",
        custom_sections=["summary", "tests"],
        snapshot=snap,
        diagnostics=diag,
        test_runs=runs,
    )
    pdf_bytes = render_pdf_report(ctx_custom)
    assert pdf_bytes.startswith(b"%PDF-1.4")
    assert b"%%EOF" in pdf_bytes
    assert b"Custom QA PDF" in pdf_bytes
    assert b"TC-AUTO-01" in pdf_bytes


def test_v2_stage3_api_test_runner_and_reports(tmp_path: Path) -> None:
    app = create_app(captures_dir=tmp_path, auto_connect_sim=False)
    with TestClient(app) as client:
        # Inject 12 valid DBC frames across the 3 bench IDs
        for i in range(12):
            ts = 100_000 + i * 10_000
            app.state.manager.handle_line(f"F,{ts},0x123,STD,DATA,8,10 27 2D 02 64 00 32 00")
            app.state.manager.handle_line(f"F,{ts + 1000},0x456,STD,DATA,4,98 3A 00 00")
            app.state.manager.handle_line(f"F,{ts + 2000},0x18DAF110,EXT,DATA,2,7E 00")
        app.state.manager.handle_line("E,250000,RUNNING,0,0,0,0,0")

        # Add custom test case
        tc = client.post(
            "/api/tests",
            json={
                "name": "Custom RPM Check",
                "assertions": [{"type": "SIGNAL_IN_RANGE", "signal_name": "EngineRPM", "min": 2000, "max": 3000}],
            },
        ).json()
        assert tc["name"] == "Custom RPM Check"

        # Execute all tests
        run_res = client.post("/api/tests/run").json()
        assert run_res["total"] == 4
        assert run_res["passed"] == 4
        assert run_res["failed"] == 0

        # Verify templates & report endpoints (HTML + PDF)
        tpls = client.get("/api/reports/templates").json()["templates"]
        assert len(tpls) == 3

        html_res = client.post(
            "/api/reports/generate",
            json={"format": "html", "template_id": "engineering", "title": "QA Bench Report"},
        )
        assert html_res.status_code == 200
        assert "QA Bench Report" in html_res.text
        assert "TC-AUTO-01" in html_res.text

        pdf_res = client.post(
            "/api/reports/generate",
            json={"format": "pdf", "template_id": "qa_validation", "custom_sections": ["summary", "tests"]},
        )
        assert pdf_res.status_code == 200
        assert pdf_res.content.startswith(b"%PDF-1.4")

        client.delete(f"/api/tests/{tc['id']}")
