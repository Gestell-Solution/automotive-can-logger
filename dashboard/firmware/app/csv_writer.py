"""Thread-safe direct-to-disk CSV logger matching docs/data-formats.md."""

from __future__ import annotations

import csv
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import IO

from .models import CanFrame
from .protocol import FrameRecord

CSV_COLUMNS = [
    "host_time_utc",
    "esp_timestamp_us",
    "can_id",
    "id_type",
    "frame_type",
    "dlc",
    "data_hex",
]


@dataclass(frozen=True, slots=True)
class CaptureSummary:
    filename: str
    path: Path
    rows: int


class CsvCaptureWriter:
    """Writes accepted CAN frames directly to a CSV file on disk."""

    def __init__(self, output_dir: Path, flush_interval: int = 50) -> None:
        self._output_dir = Path(output_dir)
        self._flush_interval = max(1, flush_interval)
        self._lock = threading.Lock()
        self._file: IO[str] | None = None
        self._writer: csv.writer | None = None
        self._path: Path | None = None
        self._rows: int = 0

    @property
    def is_recording(self) -> bool:
        with self._lock:
            return self._file is not None

    @property
    def current_filename(self) -> str | None:
        with self._lock:
            return self._path.name if self._path is not None else None

    @property
    def row_count(self) -> int:
        with self._lock:
            return self._rows

    def start(self, filename: str | None = None) -> Path:
        with self._lock:
            if self._file is not None:
                assert self._path is not None
                return self._path

            self._output_dir.mkdir(parents=True, exist_ok=True)
            if filename:
                safe_name = Path(filename).name
                if not safe_name.endswith(".csv"):
                    safe_name += ".csv"
            else:
                stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%SZ")
                safe_name = f"can_capture_{stamp}.csv"

            target = self._output_dir / safe_name
            fh = target.open("w", newline="", encoding="utf-8")
            writer = csv.writer(fh)
            writer.writerow(CSV_COLUMNS)
            fh.flush()

            self._file = fh
            self._writer = writer
            self._path = target
            self._rows = 0
            return target

    def write_frame(
        self,
        frame: FrameRecord | CanFrame,
        host_time: datetime | None = None,
    ) -> bool:
        ts = host_time or datetime.now(timezone.utc)
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        else:
            ts = ts.astimezone(timezone.utc)
        host_time_utc = ts.strftime("%Y-%m-%dT%H:%M:%S.%fZ")

        can_id = frame.can_id_hex if isinstance(frame, CanFrame) else frame.can_id
        with self._lock:
            if self._writer is None or self._file is None:
                return False
            self._writer.writerow(
                [
                    host_time_utc,
                    frame.timestamp_us,
                    can_id,
                    frame.id_type,
                    frame.frame_type,
                    frame.dlc,
                    frame.data_hex,
                ]
            )
            self._rows += 1
            if self._rows % self._flush_interval == 0:
                self._file.flush()
            return True

    def stop(self) -> CaptureSummary | None:
        with self._lock:
            if self._file is None or self._path is None:
                return None
            self._file.flush()
            self._file.close()
            summary = CaptureSummary(
                filename=self._path.name,
                path=self._path,
                rows=self._rows,
            )
            self._file = None
            self._writer = None
            self._path = None
            return summary
