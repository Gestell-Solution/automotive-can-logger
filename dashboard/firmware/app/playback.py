"""Unified capture I/O (CSV, ASC, BLF), export, and advanced replay (V1-20..22, V2-01..05)."""

from __future__ import annotations

import csv
import io
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal

import can

from .csv_writer import CSV_COLUMNS
from .models import CanFrame, DeviceInfo, DeviceStats, DeviceStatus, SourceType

EventCallback = Callable[[CanFrame | DeviceStatus | DeviceInfo | DeviceStats], None]
SUPPORTED_CAPTURE_EXTS = frozenset({".csv", ".asc", ".blf"})


@dataclass(frozen=True, slots=True)
class CaptureFileInfo:
    filename: str
    format: str
    path: Path
    size_bytes: int
    frame_count: int
    duration_ms: float


def detect_capture_format(filename: str) -> SourceType:
    ext = Path(filename).suffix.lower()
    if ext == ".csv":
        return "CSV"
    if ext == ".asc":
        return "ASC"
    if ext == ".blf":
        return "BLF"
    raise ValueError(f"Unsupported capture format {ext!r}. Expected .csv, .asc, or .blf")


def _can_message_to_frame(msg: can.Message, source_type: SourceType) -> CanFrame:
    ts_us = max(0, int(round(float(msg.timestamp or 0.0) * 1_000_000.0)))
    raw_data = bytes(msg.data or b"")
    dlc = int(msg.dlc) if msg.dlc is not None else len(raw_data)
    if msg.is_remote_frame:
        raw_data = b""
    return CanFrame(
        timestamp_us=ts_us,
        can_id=int(msg.arbitration_id),
        is_extended=bool(msg.is_extended_id),
        is_remote=bool(msg.is_remote_frame),
        is_error=bool(msg.is_error_frame),
        dlc=max(0, min(8, dlc)),
        data=raw_data[:8],
        source_type=source_type,
    )


def _frame_to_can_message(frame: CanFrame, base_ts_us: int = 0) -> can.Message:
    rel_s = max(0.0, (frame.timestamp_us - base_ts_us) / 1_000_000.0)
    return can.Message(
        timestamp=rel_s,
        arbitration_id=frame.can_id,
        is_extended_id=frame.is_extended,
        is_remote_frame=frame.is_remote,
        is_error_frame=frame.is_error,
        dlc=frame.dlc,
        data=frame.data,
    )


def load_csv_frames(path_or_text: Path | str, *, is_text: bool = False) -> list[CanFrame]:
    """Parse a dashboard CSV capture into unified CanFrame objects (source_type='CSV')."""
    if is_text:
        fh: io.StringIO | io.TextIOWrapper = io.StringIO(str(path_or_text))
    else:
        fh = Path(path_or_text).open("r", newline="", encoding="utf-8")

    try:
        reader = csv.DictReader(fh)
        if not reader.fieldnames:
            raise ValueError("CSV file is empty or missing header row")
        missing_cols = [c for c in CSV_COLUMNS if c not in reader.fieldnames]
        if missing_cols:
            raise ValueError(f"CSV missing required columns: {', '.join(missing_cols)}")

        frames: list[CanFrame] = []
        for idx, row in enumerate(reader, start=2):
            try:
                ts_us = int(str(row["esp_timestamp_us"]).strip())
                can_id = int(str(row["can_id"]).strip(), 16)
                id_type = str(row["id_type"]).strip().upper()
                frame_type = str(row["frame_type"]).strip().upper()
                dlc = int(str(row["dlc"]).strip())
                data_hex = str(row["data_hex"] or "").strip()
                data = (
                    bytes(int(tok, 16) for tok in data_hex.split())
                    if (data_hex and frame_type != "RTR")
                    else b""
                )
            except Exception as exc:
                raise ValueError(f"Malformed CSV row {idx}: {exc}") from exc

            frames.append(
                CanFrame(
                    timestamp_us=ts_us,
                    can_id=can_id,
                    is_extended=(id_type == "EXT"),
                    is_remote=(frame_type == "RTR"),
                    is_error=False,
                    dlc=dlc,
                    data=data,
                    source_type="CSV",
                )
            )
        return frames
    finally:
        fh.close()


def load_capture_frames(path: Path) -> list[CanFrame]:
    """Load CSV, ASC, or BLF capture file into unified CanFrame objects."""
    fmt = detect_capture_format(path.name)
    if fmt == "CSV":
        return load_csv_frames(path)
    if fmt == "ASC":
        with can.ASCReader(path) as reader:
            return [_can_message_to_frame(msg, "ASC") for msg in reader]
    with can.BLFReader(path) as reader:
        return [_can_message_to_frame(msg, "BLF") for msg in reader]


def load_capture_bytes(filename: str, raw_bytes: bytes) -> list[CanFrame]:
    """Validate and parse raw capture bytes (.csv, .asc, or .blf)."""
    fmt = detect_capture_format(filename)
    if fmt == "CSV":
        return load_csv_frames(raw_bytes.decode("utf-8"), is_text=True)
    suffix = Path(filename).suffix.lower()
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=True) as tmp:
        tmp.write(raw_bytes)
        tmp.flush()
        return load_capture_frames(Path(tmp.name))


def inspect_capture_file(path: Path) -> CaptureFileInfo:
    """Read frame count and duration metadata for CSV, ASC, or BLF captures."""
    fmt = detect_capture_format(path.name)
    row_count = 0
    first_ts: int | None = None
    last_ts: int | None = None

    if fmt == "CSV":
        with path.open("r", newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            if reader.fieldnames and "esp_timestamp_us" in reader.fieldnames:
                for row in reader:
                    row_count += 1
                    try:
                        ts = int(str(row["esp_timestamp_us"]).strip())
                        if first_ts is None:
                            first_ts = ts
                        last_ts = ts
                    except ValueError:
                        pass
    else:
        try:
            frames = load_capture_frames(path)
            row_count = len(frames)
            if frames:
                first_ts = frames[0].timestamp_us
                last_ts = frames[-1].timestamp_us
        except Exception:
            row_count = 0

    dur_ms = (
        round((last_ts - first_ts) / 1000.0, 1)
        if (first_ts is not None and last_ts is not None and last_ts >= first_ts)
        else 0.0
    )
    return CaptureFileInfo(
        filename=path.name,
        format=fmt,
        path=path,
        size_bytes=path.stat().st_size,
        frame_count=row_count,
        duration_ms=dur_ms,
    )


# Backward-compatible alias
inspect_csv_file = inspect_capture_file


def export_frames_bytes(
    frames: list[CanFrame],
    fmt: Literal["csv", "asc", "blf"],
) -> bytes:
    """Serialize selected CanFrame objects into CSV, ASC, or BLF bytes."""
    fmt_lower = fmt.lower()
    ordered = sorted(frames, key=lambda f: f.timestamp_us)

    if fmt_lower == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(CSV_COLUMNS)
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        for f in ordered:
            writer.writerow(
                [
                    now_iso,
                    f.timestamp_us,
                    f.can_id_hex,
                    f.id_type,
                    f.frame_type,
                    f.dlc,
                    f.data_hex,
                ]
            )
        return buf.getvalue().encode("utf-8")

    base_ts_us = ordered[0].timestamp_us if ordered else 0
    if fmt_lower == "asc":
        with tempfile.NamedTemporaryFile(suffix=".asc", delete=True) as tmp:
            tmp_path = Path(tmp.name)
            with can.ASCWriter(tmp_path) as writer:
                for f in ordered:
                    writer.on_message_received(_frame_to_can_message(f, base_ts_us=base_ts_us))
            return tmp_path.read_bytes()

    if fmt_lower == "blf":
        with tempfile.NamedTemporaryFile(suffix=".blf", delete=True) as tmp:
            tmp_path = Path(tmp.name)
            with can.BLFWriter(tmp_path) as writer:
                for f in ordered:
                    writer.on_message_received(_frame_to_can_message(f, base_ts_us=base_ts_us))
            return tmp_path.read_bytes()

    raise ValueError(f"Unsupported export format: {fmt}")


class CapturePlaybackAdapter:
    """Replays or offline-loads CSV/ASC/BLF frames through the Unified Data Contract pipeline."""

    def __init__(
        self,
        *,
        filename: str,
        frames: list[CanFrame],
        source_type: SourceType = "CSV",
        on_event: EventCallback,
        on_state_change: Callable[[], None] | None = None,
        speed: float = 1.0,
        offline_instant: bool = False,
        loop: bool = False,
    ) -> None:
        self._filename = filename
        self._frames = frames
        self.source_type = source_type
        self._on_event = on_event
        self._on_state_change = on_state_change
        self._speed = max(0.1, min(20.0, float(speed)))
        self._offline_instant = offline_instant
        self._loop = loop

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._paused = False
        self._cursor = 0
        self._thread: threading.Thread | None = None
        self._finished = False

        self._std_count = 0
        self._ext_count = 0
        self._start_ts_us = frames[0].timestamp_us if frames else 0
        self._end_ts_us = frames[-1].timestamp_us if frames else 0

    def start(self) -> None:
        self._stop_event.clear()
        self._finished = False
        self._on_event(
            DeviceInfo(
                protocol_version=1,
                firmware_version=f"{self.source_type.lower()}:{self._filename}",
                bitrate_bps=500000,
                mode="LISTEN_ONLY",
                source_type=self.source_type,
            )
        )
        if self._offline_instant:
            self._emit_all_instant()
            return

        self._thread = threading.Thread(
            target=self._play_loop,
            name=f"capture-playback-{self._filename}",
            daemon=True,
        )
        self._thread.start()

    def _emit_frame(self, frame: CanFrame, idx: int, fps_est: int) -> None:
        if frame.is_extended:
            self._ext_count += 1
        else:
            self._std_count += 1
        self._on_event(frame)
        if idx % 20 == 0 or idx + 1 == len(self._frames):
            self._on_event(
                DeviceStats(
                    timestamp_us=frame.timestamp_us,
                    total_frames=idx + 1,
                    std_frames=self._std_count,
                    ext_frames=self._ext_count,
                    frames_per_second=fps_est,
                    filtered_out=0,
                    dropped=0,
                    source_type=self.source_type,
                )
            )

    def _emit_all_instant(self) -> None:
        total = len(self._frames)
        if total == 0:
            self._finished = True
            return
        span_s = max(0.001, (self._end_ts_us - self._start_ts_us) / 1_000_000.0)
        avg_fps = round(total / span_s)
        for idx, frame in enumerate(self._frames):
            self._emit_frame(frame, idx, avg_fps)
        self._cursor = total
        self._finished = True
        self._on_event(
            DeviceStatus(
                timestamp_us=self._frames[-1].timestamp_us,
                bus_state="RUNNING",
                source_type=self.source_type,
            )
        )

    def _play_loop(self) -> None:
        total = len(self._frames)
        if total == 0:
            self._finished = True
            return

        prev_ts: int | None = None
        while not self._stop_event.is_set():
            with self._lock:
                paused = self._paused
                idx = self._cursor
                speed = self._speed
                loop_enabled = self._loop

            if paused:
                self._stop_event.wait(0.05)
                continue

            if idx >= total:
                if loop_enabled:
                    with self._lock:
                        self._cursor = 0
                        self._finished = False
                        self._std_count = 0
                        self._ext_count = 0
                    prev_ts = None
                    continue

                if not self._finished:
                    self._finished = True
                    self._on_event(
                        DeviceStats(
                            timestamp_us=self._frames[-1].timestamp_us,
                            total_frames=total,
                            std_frames=self._std_count,
                            ext_frames=self._ext_count,
                            frames_per_second=0,
                            filtered_out=0,
                            dropped=0,
                            source_type=self.source_type,
                        )
                    )
                    if self._on_state_change:
                        self._on_state_change()
                self._stop_event.wait(0.1)
                continue

            frame = self._frames[idx]
            if prev_ts is not None and frame.timestamp_us > prev_ts:
                delta_s = (frame.timestamp_us - prev_ts) / 1_000_000.0
                wait_s = min(0.5, delta_s / speed)
                if wait_s > 0.001:
                    self._stop_event.wait(wait_s)
                    if self._stop_event.is_set():
                        break
            prev_ts = frame.timestamp_us

            fps_est = 0
            if idx > 0 and self._frames[idx].timestamp_us > self._frames[idx - 1].timestamp_us:
                dt = (self._frames[idx].timestamp_us - self._frames[idx - 1].timestamp_us) / 1_000_000.0
                fps_est = min(10000, round(speed / max(0.0001, dt)))

            self._emit_frame(frame, idx, fps_est)
            with self._lock:
                if self._cursor == idx:
                    self._cursor += 1

    def pause(self) -> None:
        with self._lock:
            self._paused = True

    def resume(self) -> None:
        with self._lock:
            self._paused = False
            if self._cursor >= len(self._frames):
                self._cursor = 0
                self._finished = False
                self._std_count = 0
                self._ext_count = 0

    def step_next(self) -> bool:
        with self._lock:
            self._paused = True
            idx = self._cursor
            if idx >= len(self._frames):
                return False
            frame = self._frames[idx]
            self._cursor = idx + 1
            self._finished = self._cursor >= len(self._frames)
        self._emit_frame(frame, idx, 0)
        return True

    def step_back(self) -> bool:
        with self._lock:
            self._paused = True
            if self._cursor <= 0:
                return False
            self._cursor = max(0, self._cursor - 1)
            self._finished = False
            idx = self._cursor
            frame = self._frames[idx] if idx < len(self._frames) else None
        if frame is not None:
            self._emit_frame(frame, idx, 0)
        return True

    def set_speed(self, speed: float) -> None:
        with self._lock:
            self._speed = max(0.1, min(20.0, float(speed)))

    def set_loop(self, enabled: bool) -> None:
        with self._lock:
            self._loop = bool(enabled)

    def seek(self, index: int) -> None:
        with self._lock:
            self._cursor = max(0, min(len(self._frames), int(index)))
            self._finished = self._cursor >= len(self._frames)

    def seek_time_ms(self, rel_ms: float) -> int:
        target_us = self._start_ts_us + max(0, int(round(rel_ms * 1000.0)))
        idx = 0
        for i, f in enumerate(self._frames):
            idx = i
            if f.timestamp_us >= target_us:
                break
        else:
            idx = len(self._frames)
        self.seek(idx)
        return idx

    def send_command(self, command: str) -> None:
        _ = command

    def update_config(self, config: dict) -> None:
        _ = config

    def status_dict(self) -> dict[str, Any]:
        with self._lock:
            total = len(self._frames)
            cur = self._cursor
            if total > 0:
                cur_idx = min(cur, total - 1)
                cur_rel_ms = round((self._frames[cur_idx].timestamp_us - self._start_ts_us) / 1000.0, 1)
                dur_ms = round((self._end_ts_us - self._start_ts_us) / 1000.0, 1)
            else:
                cur_rel_ms = 0.0
                dur_ms = 0.0
            return {
                "active": True,
                "filename": self._filename,
                "source_type": self.source_type,
                "offline_instant": self._offline_instant,
                "paused": self._paused,
                "finished": self._finished,
                "loop": self._loop,
                "speed": self._speed,
                "cursor": cur,
                "total_frames": total,
                "current_ms": cur_rel_ms,
                "duration_ms": dur_ms,
                "progress_pct": round((cur / total) * 100, 1) if total > 0 else 0.0,
            }

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)


# Backward-compatible alias
CsvPlaybackAdapter = CapturePlaybackAdapter
