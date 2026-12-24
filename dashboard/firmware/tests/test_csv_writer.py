"""Tests for direct-to-disk CSV capture writer (docs/data-formats.md)."""

import csv
from datetime import datetime, timezone
from pathlib import Path

from app.csv_writer import CSV_COLUMNS, CsvCaptureWriter
from app.protocol import FrameRecord, parse_record


def test_csv_writer_creates_exact_schema_and_rows(tmp_path: Path) -> None:
    writer = CsvCaptureWriter(output_dir=tmp_path, flush_interval=1)
    path = writer.start("bench_test.csv")
    assert path.parent == tmp_path
    assert writer.is_recording is True

    f1 = parse_record("F,125430000,0x123,STD,DATA,8,11 22 33 44 55 66 77 88")
    f2 = parse_record("F,125450000,0x18DAF110,EXT,RTR,2,")
    assert isinstance(f1, FrameRecord)
    assert isinstance(f2, FrameRecord)

    t1 = datetime(2026, 12, 24, 10, 0, 0, 123456, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 24, 10, 0, 1, 0, tzinfo=timezone.utc)
    assert writer.write_frame(f1, host_time=t1) is True
    assert writer.write_frame(f2, host_time=t2) is True

    summary = writer.stop()
    assert summary is not None
    assert summary.rows == 2
    assert writer.is_recording is False

    with path.open("r", newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))

    assert rows[0] == CSV_COLUMNS
    assert rows[1] == [
        "2026-12-24T10:00:00.123456Z",
        "125430000",
        "0x123",
        "STD",
        "DATA",
        "8",
        "11 22 33 44 55 66 77 88",
    ]
    assert rows[2] == [
        "2026-12-24T10:00:01.000000Z",
        "125450000",
        "0x18DAF110",
        "EXT",
        "RTR",
        "2",
        "",
    ]
