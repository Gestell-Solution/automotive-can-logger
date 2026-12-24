"""FastAPI application and WebSocket endpoint for the Gestell CAN Logger Dashboard."""

from __future__ import annotations

import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .manager import LoggerManager


def resolve_base_dir() -> Path:
    """Resolve runtime base directory for both source execution and PyInstaller bundles."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent


def resolve_captures_dir() -> Path:
    """Resolve writable captures directory outside temporary PyInstaller extraction dirs."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "captures"
    return Path(__file__).resolve().parent.parent / "captures"


class ConnectRequest(BaseModel):
    source: str = Field(default="sim", min_length=1)
    baud: int | None = Field(default=None, ge=9600, le=4000000)
    demo_rate: int | None = Field(default=None, ge=10, le=10000)


class RecordStartRequest(BaseModel):
    filename: str | None = None


class DbcUploadRequest(BaseModel):
    filename: str = Field(default="uploaded.dbc", min_length=1)
    content: str = Field(min_length=1)


class FrameSearchRequest(BaseModel):
    can_id: str = ""
    id_type: Literal["ALL", "STD", "EXT"] = "ALL"
    change_mode: Literal["ALL", "CHANGED", "UNCHANGED"] = "ALL"
    payload_pattern: str = ""
    signal_name: str = ""
    signal_op: Literal[">", ">=", "<", "<=", "==", "!=", "contains"] = ">"
    signal_value: str = ""
    time_min_ms: float | None = None
    time_max_ms: float | None = None
    limit: int = Field(default=120, ge=1, le=500)


class CaptureUploadRequest(BaseModel):
    filename: str = Field(default="imported_capture.csv", min_length=1)
    content: str | None = None
    content_b64: str | None = None


class PlaybackStartRequest(BaseModel):
    filename: str = Field(min_length=1)
    speed: float = Field(default=1.0, ge=0.1, le=20.0)
    offline_instant: bool = False
    loop: bool = False


class PlaybackControlRequest(BaseModel):
    action: Literal["pause", "resume", "restart", "step_next", "step_back"] | None = None
    speed: float | None = Field(default=None, ge=0.1, le=20.0)
    seek_index: int | None = Field(default=None, ge=0)
    seek_time_ms: float | None = Field(default=None, ge=0.0)
    loop: bool | None = None


class ExportFramesRequest(BaseModel):
    format: Literal["csv", "asc", "blf"] = "csv"
    can_id: str = ""
    id_type: Literal["ALL", "STD", "EXT"] = "ALL"
    change_mode: Literal["ALL", "CHANGED", "UNCHANGED"] = "ALL"
    payload_pattern: str = ""
    signal_name: str = ""
    signal_op: Literal[">", ">=", "<", "<=", "==", "!=", "contains"] = ">"
    signal_value: str = ""
    time_min_ms: float | None = None
    time_max_ms: float | None = None
    seqs: list[int] | None = None


class RuleCreateRequest(BaseModel):
    name: str = Field(min_length=1)
    rule_type: Literal[
        "SIGNAL_THRESHOLD",
        "SIGNAL_TIMEOUT",
        "ID_TIMEOUT",
        "UNEXPECTED_ID",
        "BUS_SILENCE",
    ]
    severity: Literal["INFO", "WARN", "CRITICAL"] = "WARN"
    params: dict = Field(default_factory=dict)
    cooldown_ms: int = Field(default=1500, ge=100, le=60000)
    enabled: bool = True


class MarkerRequest(BaseModel):
    label: str = Field(min_length=1)
    severity: Literal["INFO", "WARN", "CRITICAL"] = "INFO"


class ReportRequest(BaseModel):
    format: Literal["html", "pdf"] = "html"
    title: str = "Gestell CAN Analysis Report"
    template_id: Literal["executive", "engineering", "qa_validation"] = "engineering"
    custom_sections: list[str] | None = None
    notes: str = ""


class TestCaseCreateRequest(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1)
    description: str = ""
    assertions: list[dict] = Field(min_length=1)


class SettingsRequest(BaseModel):
    bitrate: int | None = Field(default=None, ge=10000, le=1000000)
    mode: Literal["NORMAL", "LISTEN_ONLY"] | None = None
    ftype: Literal["ALL", "LIST", "RANGE", "MASK"] | None = None
    fval: str | None = None
    baud: int | None = Field(default=None, ge=9600, le=4000000)
    demo_rate: int | None = Field(default=None, ge=10, le=10000)
    sim_jitter_ms: float | None = Field(default=None, ge=0.0, le=100.0)
    sim_missing_pct: float | None = Field(default=None, ge=0.0, le=90.0)
    sim_bus_errors: bool | None = None
    display_mode: Literal["physical", "raw", "both"] | None = None


def create_app(
    captures_dir: Path | None = None,
    auto_connect_sim: bool = True,
) -> FastAPI:
    base_dir = resolve_base_dir()
    static_dir = base_dir / "app" / "static"
    if not static_dir.exists():
        static_dir = Path(__file__).resolve().parent / "static"

    target_captures = captures_dir or resolve_captures_dir()
    manager = LoggerManager(captures_dir=target_captures)

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI):
        app_instance.state.manager = manager
        await manager.startup(auto_connect_sim=auto_connect_sim)
        try:
            yield
        finally:
            await manager.shutdown()

    app = FastAPI(title="Gestell ESP32 CAN Logger Dashboard", lifespan=lifespan)
    app.state.manager = manager

    @app.get("/api/ports")
    def get_ports() -> dict:
        return {"ports": manager.list_ports()}

    @app.get("/api/state")
    def get_state() -> dict:
        return manager.get_snapshot()

    @app.get("/api/dbc")
    def get_dbc() -> dict:
        return manager.dbc.summary()

    @app.post("/api/dbc/upload")
    def upload_dbc(req: DbcUploadRequest) -> dict:
        try:
            summary = manager.load_dbc(req.content, Path(req.filename).name)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid DBC file: {exc}") from exc
        return summary

    @app.post("/api/dbc/demo")
    def load_demo_dbc() -> dict:
        return manager.load_demo_dbc()

    @app.post("/api/dbc/clear")
    def clear_dbc() -> dict:
        return manager.clear_dbc()

    @app.post("/api/connect")
    def connect_source(req: ConnectRequest) -> dict:
        try:
            return manager.connect(
                source_id=req.source,
                baud=req.baud,
                demo_rate=req.demo_rate,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/disconnect")
    def disconnect_source() -> dict:
        return manager.disconnect()

    @app.post("/api/clear")
    def clear_data() -> dict:
        manager.state.reset_capture_data()
        return manager.state.snapshot()

    @app.post("/api/record/start")
    def start_recording(req: RecordStartRequest | None = None) -> dict:
        fname = req.filename if req else None
        return manager.start_recording(filename=fname)

    @app.post("/api/record/stop")
    def stop_recording() -> dict:
        summary = manager.stop_recording()
        return {
            "stopped": summary is not None,
            "filename": summary.filename if summary else None,
            "rows": summary.rows if summary else 0,
        }

    @app.get("/api/captures")
    def list_captures() -> dict:
        return {"captures": manager.list_captures()}

    @app.get("/api/captures/compare")
    def compare_captures(
        file_a: str = Query(..., min_length=1),
        file_b: str = Query(..., min_length=1),
    ) -> dict:
        try:
            return manager.compare_capture_sessions(file_a, file_b)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/captures/{filename}")
    def download_capture(filename: str) -> FileResponse:
        safe_name = Path(filename).name
        target = manager.captures_dir / safe_name
        if not target.is_file():
            raise HTTPException(status_code=404, detail="Capture file not found")
        media = "text/csv" if target.suffix.lower() == ".csv" else "application/octet-stream"
        return FileResponse(path=target, media_type=media, filename=safe_name)

    @app.post("/api/captures/import")
    def import_capture(req: CaptureUploadRequest) -> dict:
        try:
            return manager.import_capture(
                req.filename,
                content=req.content,
                content_b64=req.content_b64,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/captures/{filename}")
    def delete_capture(filename: str) -> dict:
        try:
            deleted = manager.delete_capture(filename)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not deleted:
            raise HTTPException(status_code=404, detail="Capture file not found")
        return {"deleted": True, "filename": Path(filename).name}

    @app.post("/api/playback/start")
    def start_playback(req: PlaybackStartRequest) -> dict:
        try:
            return manager.start_playback(
                req.filename,
                speed=req.speed,
                offline_instant=req.offline_instant,
                loop=req.loop,
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/playback/control")
    def control_playback(req: PlaybackControlRequest) -> dict:
        try:
            return manager.control_playback(
                action=req.action,
                speed=req.speed,
                seek_index=req.seek_index,
                seek_time_ms=req.seek_time_ms,
                loop=req.loop,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/frames/export")
    def export_frames_api(req: ExportFramesRequest) -> Response:
        criteria = req.model_dump(exclude={"format", "seqs"})
        payload, count = manager.export_selected_frames(
            fmt=req.format,
            criteria=criteria,
            seqs=req.seqs,
        )
        ext = req.format.lower()
        media = "application/octet-stream" if ext == "blf" else "text/plain"
        return Response(
            content=payload,
            media_type=media,
            headers={
                "Content-Disposition": f'attachment; filename="can_export.{ext}"',
                "X-Exported-Count": str(count),
            },
        )

    @app.get("/api/frames/compare")
    def compare_frames_api(
        seq_a: int = Query(..., ge=1),
        seq_b: int = Query(..., ge=1),
    ) -> dict:
        try:
            return manager.state.compare_seqs(seq_a, seq_b)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/frames/{seq}")
    def get_frame_api(seq: int) -> dict:
        frame = manager.state.get_frame_by_seq(seq)
        if frame is None:
            raise HTTPException(status_code=404, detail="Frame not in buffer")
        return frame

    @app.get("/api/graphs/timeseries")
    def get_graphs_timeseries(
        signals: str = Query(default=""),
        window_s: float = Query(default=30.0, ge=0.0, le=3600.0),
    ) -> dict:
        keys = [s.strip() for s in signals.split(",") if s.strip()] if signals else None
        return manager.state.query_graphs(
            signal_keys=keys,
            window_s=(window_s if window_s > 0 else None),
        )

    @app.get("/api/diagnostics/timeline")
    def get_diagnostics_timeline() -> dict:
        return manager.state.query_diagnostics()

    @app.get("/api/rules")
    def list_rules() -> dict:
        return {"rules": manager.rules.list_rules()}

    @app.post("/api/rules")
    def create_rule(req: RuleCreateRequest) -> dict:
        return manager.rules.add_rule(
            name=req.name,
            rule_type=req.rule_type,
            severity=req.severity,
            params=req.params,
            cooldown_ms=req.cooldown_ms,
            enabled=req.enabled,
        )

    @app.post("/api/rules/{rule_id}/toggle")
    def toggle_rule(rule_id: str) -> dict:
        try:
            return manager.rules.toggle_rule(rule_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.delete("/api/rules/{rule_id}")
    def delete_rule(rule_id: str) -> dict:
        if not manager.rules.delete_rule(rule_id):
            raise HTTPException(status_code=404, detail="Rule not found")
        return {"deleted": True, "id": rule_id}

    @app.get("/api/events")
    def get_events() -> dict:
        return {"events": manager.rules.events()}

    @app.post("/api/events/marker")
    def add_marker(req: MarkerRequest) -> dict:
        return manager.rules.add_marker(
            req.label,
            stream_time_ms=manager.state._latest_stream_us / 1000.0,
            severity=req.severity,
        )

    @app.post("/api/events/clear")
    def clear_events() -> dict:
        manager.rules.clear_events()
        return {"cleared": True}

    @app.get("/api/reports/templates")
    def get_report_templates() -> dict:
        from .reports import REPORT_TEMPLATES
        return {"templates": list(REPORT_TEMPLATES.values())}

    @app.post("/api/reports/generate")
    def generate_report_api(req: ReportRequest) -> Response:
        payload = manager.generate_report(
            fmt=req.format,
            title=req.title,
            template_id=req.template_id,
            custom_sections=req.custom_sections,
            notes=req.notes,
        )
        media = "text/html; charset=utf-8" if req.format == "html" else "application/pdf"
        return Response(
            content=payload,
            media_type=media,
            headers={
                "Content-Disposition": f'attachment; filename="gestell_can_report.{req.format}"',
            },
        )

    @app.get("/api/tests")
    def list_test_cases() -> dict:
        return {
            "cases": manager.test_manager.list_cases(),
            "results": manager.test_manager.latest_results(),
        }

    @app.post("/api/tests")
    def create_test_case(req: TestCaseCreateRequest) -> dict:
        return manager.test_manager.add_case(
            case_id=req.id,
            name=req.name,
            description=req.description,
            assertions=req.assertions,
        )

    @app.delete("/api/tests/{case_id}")
    def delete_test_case(case_id: str) -> dict:
        if not manager.test_manager.delete_case(case_id):
            raise HTTPException(status_code=404, detail="Test case not found")
        return {"deleted": True, "id": case_id}

    @app.post("/api/tests/run")
    def run_test_cases() -> dict:
        return manager.test_manager.run_all(manager.get_snapshot())

    @app.post("/api/frames/search")
    def search_frames_api(req: FrameSearchRequest) -> dict:
        frames = manager.state.search_frames(req.model_dump(), limit=req.limit)
        return {"count": len(frames), "frames": frames}

    @app.get("/api/ids/{can_id}/history")
    def get_id_history(can_id: str, limit: int = Query(default=30, ge=1, le=200)) -> dict:
        try:
            return manager.state.get_id_detail(can_id, limit=limit)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/settings")
    def update_settings(req: SettingsRequest) -> dict:
        updates = req.model_dump(exclude_none=True)
        try:
            commands, snapshot = manager.apply_settings(updates)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"commands": commands, "state": snapshot}

    @app.websocket("/ws")
    async def websocket_stream(websocket: WebSocket) -> None:
        await websocket.accept()
        queue = manager.subscribe()
        try:
            await websocket.send_json(manager.get_snapshot())
            while True:
                snapshot = await queue.get()
                await websocket.send_json(snapshot)
        except WebSocketDisconnect:
            pass
        finally:
            manager.unsubscribe(queue)

    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(static_dir / "index.html")

    return app


app = create_app()
