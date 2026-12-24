"""Session manager wiring SourceAdapters, DBC decoder, state, CSV writer, and WebSocket clients."""

from __future__ import annotations

import asyncio
import base64
import threading
from pathlib import Path
from typing import Any, Literal

from .adapters import (
    DbcSimulatorAdapter,
    Esp32SerialAdapter,
    SourceAdapter,
    list_serial_ports,
    record_to_unified,
)
from .csv_writer import CaptureSummary, CsvCaptureWriter
from .dbc_engine import BUILTIN_DEMO_DBC, BUILTIN_DEMO_DBC_NAME, DbcEngine
from .models import CanFrame, DeviceInfo, DeviceStats, DeviceStatus
from .playback import (
    SUPPORTED_CAPTURE_EXTS,
    CapturePlaybackAdapter,
    detect_capture_format,
    export_frames_bytes,
    inspect_capture_file,
    load_capture_bytes,
    load_capture_frames,
)
from .protocol import ProtocolError, UnsupportedProtocolVersionError
from .reports import REPORT_TEMPLATES, build_report_context, render_html_report, render_pdf_report
from .rules import RuleEngine
from .session_compare import compare_sessions
from .state import DashboardState, build_set_commands, validate_filter
from .test_runner import TestCaseManager


class LoggerManager:
    """Coordinates active SourceAdapter, DBC decoder, CSV logging, and WebSocket broadcasts."""

    def __init__(self, captures_dir: Path) -> None:
        self.captures_dir = Path(captures_dir)
        self.dbc = DbcEngine(load_demo=True)
        self.rules = RuleEngine(load_defaults=True)
        self.test_manager = TestCaseManager(load_defaults=True)
        self.state = DashboardState()
        self.state.set_dbc_summary(self.dbc.summary())
        self.csv_writer = CsvCaptureWriter(self.captures_dir)
        self._source: SourceAdapter | None = None
        self._source_lock = threading.Lock()
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._broadcast_task: asyncio.Task[None] | None = None

    async def startup(self, auto_connect_sim: bool = True) -> None:
        self._loop = asyncio.get_running_loop()
        if self._broadcast_task is None:
            self._broadcast_task = asyncio.create_task(self._broadcast_loop())
        if auto_connect_sim and self._source is None:
            self.connect("sim")

    async def shutdown(self) -> None:
        if self._broadcast_task is not None:
            self._broadcast_task.cancel()
            try:
                await self._broadcast_task
            except asyncio.CancelledError:
                pass
            self._broadcast_task = None
        self.disconnect()
        self.stop_recording()

    def _notify_soon(self) -> None:
        if self._loop is None or self._loop.is_closed():
            return
        snap = self.state.snapshot()
        self._loop.call_soon_threadsafe(self._push_snapshot, snap)

    def _push_snapshot(self, snap: dict[str, Any]) -> None:
        snap["rules"] = self.rules.list_rules()
        snap["events"] = self.rules.events(limit=60)
        for queue in list(self._subscribers):
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                queue.put_nowait(snap)
            except asyncio.QueueFull:
                pass

    async def _broadcast_loop(self) -> None:
        while True:
            await asyncio.sleep(0.1)
            self._sync_playback_status()
            snap_base = self.state.snapshot()
            self.rules.evaluate_timeouts(
                connected=bool(snap_base.get("connected")),
                stream_time_ms=self.state._latest_stream_us / 1000.0,
            )
            if self._subscribers:
                self._push_snapshot(snap_base)

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=4)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(queue)

    def list_ports(self) -> list[dict[str, str]]:
        return list_serial_ports()

    def load_dbc(self, content: str, filename: str) -> dict[str, Any]:
        summary = self.dbc.load_dbc_string(content, name=filename)
        self.state.set_dbc_summary(summary)
        self.state.redecode_buffered(self.dbc)
        self._notify_soon()
        return summary

    def load_demo_dbc(self) -> dict[str, Any]:
        return self.load_dbc(BUILTIN_DEMO_DBC, BUILTIN_DEMO_DBC_NAME)

    def clear_dbc(self) -> dict[str, Any]:
        self.dbc.clear()
        summary = self.dbc.summary()
        self.state.set_dbc_summary(summary)
        self.state.redecode_buffered(self.dbc)
        self._notify_soon()
        return summary

    def connect(
        self,
        source_id: str,
        baud: int | None = None,
        demo_rate: int | None = None,
    ) -> dict[str, Any]:
        self.disconnect()
        updates: dict[str, Any] = {}
        if baud is not None:
            updates["baud"] = int(baud)
        if demo_rate is not None:
            updates["demo_rate"] = int(demo_rate)
        if updates:
            self.state.apply_config(updates)

        cfg = self.state.snapshot()["config"]
        self.state.reset_capture_data()
        self.rules.reset_runtime()

        if source_id == "sim":
            src: SourceAdapter = DbcSimulatorAdapter(
                config=cfg,
                dbc_engine=self.dbc,
                on_event=self.handle_event,
            )
            with self._source_lock:
                self._source = src
            src.start()
            self.state.set_connection(
                connected=True,
                source="sim",
                source_type="SIMULATOR",
                is_demo=True,
                message="DBC-driven simulated stream active (demo data).",
            )
        else:
            src = Esp32SerialAdapter(
                port=source_id,
                baudrate=int(cfg["baud"]),
                on_event=self.handle_event,
                on_protocol_error=self._handle_protocol_error,
                on_disconnect=self._handle_source_disconnect,
            )
            with self._source_lock:
                self._source = src
            try:
                src.start()
            except Exception as exc:
                with self._source_lock:
                    self._source = None
                self.state.set_connection(
                    connected=False,
                    source=source_id,
                    source_type="ESP32",
                    is_demo=False,
                    message=f"Failed to open {source_id}: {exc}",
                )
                self._notify_soon()
                raise
            self.state.set_connection(
                connected=True,
                source=source_id,
                source_type="ESP32",
                is_demo=False,
                message=f"Connected to {source_id} at {cfg['baud']} baud.",
            )

        self._notify_soon()
        return self.state.snapshot()

    def disconnect(self) -> dict[str, Any]:
        with self._source_lock:
            src = self._source
            self._source = None
        if src is not None:
            src.stop()
        self.state.set_playback_status(None)
        snap = self.state.snapshot()
        self.state.set_connection(
            connected=False,
            source=snap["source"],
            source_type=snap["source_type"],
            is_demo=snap["is_demo"],
            message="Disconnected",
        )
        self._notify_soon()
        return self.state.snapshot()

    def _handle_source_disconnect(self, reason: str) -> None:
        with self._source_lock:
            self._source = None
        snap = self.state.snapshot()
        self.state.set_connection(
            connected=False,
            source=snap["source"],
            source_type=snap["source_type"],
            is_demo=snap["is_demo"],
            message=reason,
        )
        self._notify_soon()

    def _handle_protocol_error(self, message: str, fatal: bool) -> None:
        if fatal:
            self.state.set_protocol_error(message)
            self._handle_source_disconnect(f"Rejected stream: {message}")
        else:
            self.state.record_parse_error()

    def handle_event(self, model: CanFrame | DeviceStatus | DeviceInfo | DeviceStats) -> None:
        """Process a unified Data Contract model from any SourceAdapter."""
        if isinstance(model, DeviceInfo):
            self.state.apply_info(model)
        elif isinstance(model, CanFrame):
            decoded = self.dbc.decode_frame(model)
            self.state.apply_frame(model, decoded=decoded)
            self.rules.evaluate_frame(model, decoded, self.dbc)
            if self.csv_writer.write_frame(model):
                self.state.update_recording(
                    True,
                    self.csv_writer.current_filename,
                    self.csv_writer.row_count,
                )
        elif isinstance(model, DeviceStats):
            self.state.apply_stats(model)
        elif isinstance(model, DeviceStatus):
            self.state.apply_error(model)
            self.rules.evaluate_status(model)

    def get_snapshot(self) -> dict[str, Any]:
        snap = self.state.snapshot()
        snap["rules"] = self.rules.list_rules()
        snap["events"] = self.rules.events(limit=60)
        return snap

    def generate_report(
        self,
        *,
        fmt: Literal["html", "pdf"],
        title: str = "Gestell CAN Analysis Report",
        template_id: str = "engineering",
        custom_sections: list[str] | None = None,
        notes: str = "",
    ) -> bytes:
        ctx = build_report_context(
            title=title,
            template_id=template_id,
            custom_sections=custom_sections,
            snapshot=self.get_snapshot(),
            diagnostics=self.state.query_diagnostics(),
            test_runs=self.test_manager.latest_results(),
            notes=notes,
        )
        if fmt == "html":
            return render_html_report(ctx).encode("utf-8")
        return render_pdf_report(ctx)

    def handle_line(self, line: str) -> None:
        """Parse an ASCII ESP32 line and route through the unified pipeline."""
        try:
            model = record_to_unified(line, source_type="ESP32")
        except UnsupportedProtocolVersionError as exc:
            self._handle_protocol_error(str(exc), fatal=True)
            return
        except ProtocolError as exc:
            self._handle_protocol_error(str(exc), fatal=False)
            return
        self.handle_event(model)

    def start_recording(self, filename: str | None = None) -> dict[str, Any]:
        path = self.csv_writer.start(filename=filename)
        self.state.update_recording(True, path.name, self.csv_writer.row_count)
        self._notify_soon()
        return self.state.snapshot()["recording"]

    def stop_recording(self) -> CaptureSummary | None:
        summary = self.csv_writer.stop()
        self.state.update_recording(False, None, summary.rows if summary else 0)
        self._notify_soon()
        return summary

    def apply_settings(self, updates: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
        ftype = str(updates.get("ftype", self.state.config["ftype"]))
        fval = str(updates.get("fval", self.state.config["fval"]))
        validate_filter(ftype, fval)

        current = dict(self.state.config)
        commands = build_set_commands(current, updates)
        self.state.apply_config(updates)
        new_cfg = dict(self.state.config)

        with self._source_lock:
            src = self._source

        if src is not None:
            for cmd in commands:
                src.send_command(cmd)
            src.update_config(new_cfg)

        self._notify_soon()
        return commands, self.state.snapshot()

    def import_capture(
        self,
        filename: str,
        *,
        content: str | None = None,
        content_b64: str | None = None,
    ) -> dict[str, Any]:
        safe_name = Path(filename).name
        detect_capture_format(safe_name)
        if content_b64 is not None:
            raw_bytes = base64.b64decode(content_b64)
        elif content is not None:
            raw_bytes = content.encode("utf-8")
        else:
            raise ValueError("Missing capture file content")

        frames = load_capture_bytes(safe_name, raw_bytes)
        self.captures_dir.mkdir(parents=True, exist_ok=True)
        target = self.captures_dir / safe_name
        target.write_bytes(raw_bytes)
        info = inspect_capture_file(target)
        return {
            "filename": info.filename,
            "format": info.format,
            "size_bytes": info.size_bytes,
            "frame_count": info.frame_count,
            "duration_ms": info.duration_ms,
            "validated_frames": len(frames),
        }

    def delete_capture(self, filename: str) -> bool:
        safe_name = Path(filename).name
        target = self.captures_dir / safe_name
        if self.csv_writer.current_filename == safe_name:
            raise ValueError("Cannot delete a capture while actively recording to it")
        if not target.is_file():
            return False
        target.unlink()
        return True

    def start_playback(
        self,
        filename: str,
        *,
        speed: float = 1.0,
        offline_instant: bool = False,
        loop: bool = False,
    ) -> dict[str, Any]:
        safe_name = Path(filename).name
        target = self.captures_dir / safe_name
        if not target.is_file():
            raise FileNotFoundError(f"Capture file not found: {safe_name}")

        fmt = detect_capture_format(safe_name)
        frames = load_capture_frames(target)
        self.stop_recording()
        self.disconnect()
        self.state.reset_capture_data()

        adapter = CapturePlaybackAdapter(
            filename=safe_name,
            frames=frames,
            source_type=fmt,
            on_event=self.handle_event,
            on_state_change=self._notify_soon,
            speed=speed,
            offline_instant=offline_instant,
            loop=loop,
        )
        with self._source_lock:
            self._source = adapter
        adapter.start()
        mode_label = f"Offline {fmt} analysis" if offline_instant else f"{fmt} playback ({speed}×)"
        self.state.set_connection(
            connected=not offline_instant,
            source=f"{fmt.lower()}:{safe_name}",
            source_type=fmt,
            is_demo=False,
            message=f"{mode_label}: {safe_name} ({len(frames)} frames).",
        )
        self.state.set_playback_status(adapter.status_dict())
        self._notify_soon()
        return self.state.snapshot()

    def control_playback(
        self,
        *,
        action: str | None = None,
        speed: float | None = None,
        seek_index: int | None = None,
        seek_time_ms: float | None = None,
        loop: bool | None = None,
    ) -> dict[str, Any]:
        with self._source_lock:
            src = self._source
        if not isinstance(src, CapturePlaybackAdapter):
            raise ValueError("No capture playback session is currently active")

        if speed is not None:
            src.set_speed(speed)
        if loop is not None:
            src.set_loop(loop)
        if seek_time_ms is not None:
            src.seek_time_ms(seek_time_ms)
        if seek_index is not None:
            src.seek(seek_index)
        if action == "pause":
            src.pause()
        elif action == "resume":
            src.resume()
        elif action == "restart":
            src.seek(0)
            src.resume()
        elif action == "step_next":
            src.step_next()
        elif action == "step_back":
            src.step_back()

        self.state.set_playback_status(src.status_dict())
        self._notify_soon()
        return self.state.snapshot()

    def _sync_playback_status(self) -> None:
        with self._source_lock:
            src = self._source
        if isinstance(src, CapturePlaybackAdapter):
            self.state.set_playback_status(src.status_dict())

    def export_selected_frames(
        self,
        *,
        fmt: Literal["csv", "asc", "blf"],
        criteria: dict[str, Any] | None = None,
        seqs: list[int] | None = None,
    ) -> tuple[bytes, int]:
        frames = self.state.extract_frames_for_export(criteria=criteria, seqs=seqs)
        payload = export_frames_bytes(frames, fmt)
        return payload, len(frames)

    def compare_capture_sessions(self, file_a: str, file_b: str) -> dict[str, Any]:
        path_a = self.captures_dir / Path(file_a).name
        path_b = self.captures_dir / Path(file_b).name
        if not path_a.is_file():
            raise FileNotFoundError(f"Capture file not found: {path_a.name}")
        if not path_b.is_file():
            raise FileNotFoundError(f"Capture file not found: {path_b.name}")
        frames_a = load_capture_frames(path_a)
        frames_b = load_capture_frames(path_b)
        bitrate_bps = int(self.state.config.get("bitrate", 500000))
        return compare_sessions(
            name_a=path_a.name,
            frames_a=frames_a,
            name_b=path_b.name,
            frames_b=frames_b,
            dbc=self.dbc,
            bitrate_bps=bitrate_bps,
        )

    def list_captures(self) -> list[dict[str, Any]]:
        if not self.captures_dir.exists():
            return []
        files = sorted(
            (
                p
                for p in self.captures_dir.iterdir()
                if p.is_file() and p.suffix.lower() in SUPPORTED_CAPTURE_EXTS
            ),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        out: list[dict[str, Any]] = []
        for f in files:
            info = inspect_capture_file(f)
            out.append(
                {
                    "filename": info.filename,
                    "format": info.format,
                    "size_bytes": info.size_bytes,
                    "frame_count": info.frame_count,
                    "duration_ms": info.duration_ms,
                }
            )
        return out
