"""In-memory aggregated state and software filter helpers for the CAN dashboard."""

from __future__ import annotations

import itertools
import threading
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from .analysis import IdAnalysisState, compare_frames, matches_advanced_filter
from .models import CanFrame, DecodedMessage, DeviceInfo, DeviceStats, DeviceStatus
from .protocol import ErrorRecord, FrameRecord, InfoRecord, StatsRecord
from .telemetry import TelemetryEngine

DEFAULT_CONFIG: dict[str, Any] = {
    "bitrate": 500000,
    "mode": "NORMAL",
    "ftype": "ALL",
    "fval": "",
    "baud": 921600,
    "demo_rate": 300,
    "sim_jitter_ms": 0.0,
    "sim_missing_pct": 0.0,
    "sim_bus_errors": False,
    "display_mode": "physical",
}

VALID_FILTER_TYPES = frozenset({"ALL", "LIST", "RANGE", "MASK"})


def validate_filter(ftype: str, fval: str) -> None:
    """Validate software filter syntax before applying or sending commands."""
    if ftype not in VALID_FILTER_TYPES:
        raise ValueError(f"Unsupported filter type: {ftype}")
    val = fval.strip()
    if ftype == "ALL" or not val:
        return
    if ftype == "LIST":
        for item in val.split(","):
            token = item.strip()
            if not token:
                raise ValueError("Empty ID in LIST filter")
            int(token, 16)
        return
    if ftype == "RANGE":
        parts = val.split("-")
        if len(parts) != 2:
            raise ValueError("RANGE filter must be MIN-MAX in hex (e.g. 100-4FF)")
        lo, hi = int(parts[0].strip(), 16), int(parts[1].strip(), 16)
        if lo > hi:
            raise ValueError("RANGE start ID cannot exceed end ID")
        return
    if ftype == "MASK":
        parts = val.split("/")
        if len(parts) != 2:
            raise ValueError("MASK filter must be CODE/MASK in hex (e.g. 120/7F0)")
        int(parts[0].strip(), 16)
        int(parts[1].strip(), 16)


def accept_frame(can_id_int: int, ftype: str, fval: str) -> bool:
    """Evaluate a CAN ID against a software filter specification."""
    val = fval.strip()
    if ftype == "ALL" or not val:
        return True
    if ftype == "LIST":
        return any(int(item.strip(), 16) == can_id_int for item in val.split(",") if item.strip())
    if ftype == "RANGE":
        lo_s, hi_s = val.split("-", 1)
        return int(lo_s.strip(), 16) <= can_id_int <= int(hi_s.strip(), 16)
    if ftype == "MASK":
        code_s, mask_s = val.split("/", 1)
        code = int(code_s.strip(), 16)
        mask = int(mask_s.strip(), 16)
        return (can_id_int & mask) == (code & mask)
    return True


def build_set_commands(current: dict[str, Any], updates: dict[str, Any]) -> list[str]:
    """Generate C,SET,<KEY>,<VALUE> device commands for changed settings."""
    command_keys = ("bitrate", "mode", "ftype", "fval", "baud")
    cmds: list[str] = []
    for key in command_keys:
        if key in updates and str(updates[key]) != str(current.get(key, "")):
            cmds.append(f"C,SET,{key.upper()},{updates[key]}")
    return cmds


def _to_can_frame(rec: FrameRecord | CanFrame, source_type: str = "ESP32") -> CanFrame:
    if isinstance(rec, CanFrame):
        return rec
    return CanFrame(
        timestamp_us=rec.timestamp_us,
        can_id=rec.can_id_int,
        is_extended=(rec.id_type == "EXT"),
        is_remote=(rec.frame_type == "RTR"),
        is_error=False,
        dlc=rec.dlc,
        data=bytes(rec.data_bytes),
        source_type=source_type,  # type: ignore[arg-type]
    )


@dataclass
class PerIdEntry:
    can_id: str
    can_id_int: int
    id_type: str
    dlc: int
    count: int = 0
    last_seen_ms: float = 0.0
    last_seen_us: int = 0
    last_data_bytes: tuple[int, ...] = ()
    changed_mask: list[bool] = field(default_factory=list)
    decoded: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "can_id": self.can_id,
            "id_type": self.id_type,
            "dlc": self.dlc,
            "count": self.count,
            "last_seen_ms": round(self.last_seen_ms, 1),
            "bytes": [f"{b:02X}" for b in self.last_data_bytes],
            "changed": self.changed_mask,
            "decoded": self.decoded,
        }


class DashboardState:
    """Thread-safe container for live CAN telemetry, DBC signals, stats, errors, and recording."""

    def __init__(self, max_frames: int = 2000, snapshot_frames: int = 80) -> None:
        self._lock = threading.Lock()
        self._max_frames = max_frames
        self._snapshot_frames = snapshot_frames
        self.connected: bool = False
        self.source: str = "sim"
        self.source_type: str = "SIMULATOR"
        self.is_demo: bool = True
        self.status_message: str = "Disconnected"
        self.protocol_error: str | None = None
        self.parse_error_count: int = 0
        self.config: dict[str, Any] = dict(DEFAULT_CONFIG)
        self.device_info: dict[str, Any] | None = None
        self.dbc_summary: dict[str, Any] = {
            "loaded": False,
            "filename": None,
            "message_count": 0,
            "signal_count": 0,
            "messages": [],
        }

        self.stats: dict[str, Any] = {
            "total_frames": 0,
            "std_frames": 0,
            "ext_frames": 0,
            "frames_per_second": 0,
            "filtered_out": 0,
            "dropped": 0,
        }
        self.bus_health: dict[str, Any] = {
            "bus_state": "STOPPED",
            "tx_error_counter": 0,
            "rx_error_counter": 0,
            "bus_errors": 0,
            "rx_missed": 0,
            "rx_overrun": 0,
        }
        self.recording: dict[str, Any] = {
            "active": False,
            "filename": None,
            "rows": 0,
        }
        self.playback: dict[str, Any] | None = None
        self._frames: deque[dict[str, Any]] = deque(maxlen=max_frames)
        self._per_id: dict[str, PerIdEntry] = {}
        self._analysis: dict[str, IdAnalysisState] = {}
        self._violations: deque[dict[str, Any]] = deque(maxlen=50)
        self._telemetry = TelemetryEngine()
        self._local_total: int = 0
        self._latest_stream_us: int = 0

    def reset_capture_data(self) -> None:
        with self._lock:
            self._frames.clear()
            self._per_id.clear()
            self._analysis.clear()
            self._violations.clear()
            self._telemetry.reset()
            self._local_total = 0
            self._latest_stream_us = 0
            self.parse_error_count = 0
            self.protocol_error = None
            self.stats = {
                "total_frames": 0,
                "std_frames": 0,
                "ext_frames": 0,
                "frames_per_second": 0,
                "filtered_out": 0,
                "dropped": 0,
            }
            self.bus_health = {
                "bus_state": "RUNNING" if self.connected else "STOPPED",
                "tx_error_counter": 0,
                "rx_error_counter": 0,
                "bus_errors": 0,
                "rx_missed": 0,
                "rx_overrun": 0,
            }

    def set_dbc_summary(self, summary: dict[str, Any]) -> None:
        with self._lock:
            self.dbc_summary = summary
            cycle_by_id = {
                m["can_id"]: m.get("cycle_time_ms")
                for m in summary.get("messages", [])
            }
            for cid, ast in self._analysis.items():
                ast.dbc_cycle_ms = cycle_by_id.get(cid)

    def redecode_buffered(self, decoder: Any) -> None:
        """Re-decode buffered frames and per-ID entries when DBC changes."""
        with self._lock:
            self._telemetry.reset_signals()
            bitrate_bps = int(self.config.get("bitrate", 500000))
            for frame_dict in reversed(self._frames):
                cf = CanFrame(
                    timestamp_us=frame_dict["timestamp_us"],
                    can_id=frame_dict["can_id_int"],
                    is_extended=(frame_dict["id_type"] == "EXT"),
                    is_remote=(frame_dict["frame_type"] == "RTR"),
                    is_error=False,
                    dlc=frame_dict["dlc"],
                    data=bytes(frame_dict["bytes"]),
                    source_type=frame_dict.get("source_type", self.source_type),
                )
                decoded_msg = decoder.decode_frame(cf)
                decoded_dict = decoded_msg.to_dict() if decoded_msg else None
                frame_dict["decoded"] = decoded_dict
                if decoded_msg:
                    self._telemetry.record_frame(cf, decoded_msg, bitrate_bps)

            for entry in self._per_id.values():
                cf = CanFrame(
                    timestamp_us=entry.last_seen_us,
                    can_id=entry.can_id_int,
                    is_extended=(entry.id_type == "EXT"),
                    is_remote=False,
                    is_error=False,
                    dlc=entry.dlc,
                    data=bytes(entry.last_data_bytes),
                    source_type=self.source_type,  # type: ignore[arg-type]
                )
                decoded_msg = decoder.decode_frame(cf)
                entry.decoded = decoded_msg.to_dict() if decoded_msg else None

    def set_connection(
        self,
        *,
        connected: bool,
        source: str,
        is_demo: bool,
        message: str,
        source_type: str | None = None,
    ) -> None:
        with self._lock:
            self.connected = connected
            self.source = source
            self.is_demo = is_demo
            if source_type is not None:
                self.source_type = source_type
            else:
                self.source_type = "SIMULATOR" if source == "sim" else "ESP32"
            self.status_message = message
            if connected:
                self.protocol_error = None
                self.bus_health["bus_state"] = "RUNNING"
            else:
                self.bus_health["bus_state"] = "STOPPED"
                self.stats["frames_per_second"] = 0

    def set_protocol_error(self, error_msg: str) -> None:
        with self._lock:
            self.protocol_error = error_msg
            self.status_message = error_msg

    def record_parse_error(self) -> None:
        with self._lock:
            self.parse_error_count += 1

    def update_recording(self, active: bool, filename: str | None, rows: int) -> None:
        with self._lock:
            self.recording = {
                "active": active,
                "filename": filename,
                "rows": rows,
            }

    def set_playback_status(self, status: dict[str, Any] | None) -> None:
        with self._lock:
            self.playback = dict(status) if status is not None else None

    def apply_config(self, updates: dict[str, Any]) -> None:
        with self._lock:
            for key, value in updates.items():
                if key in self.config:
                    self.config[key] = value

    def apply_info(self, rec: InfoRecord | DeviceInfo) -> None:
        with self._lock:
            self.device_info = {
                "protocol_version": rec.protocol_version,
                "firmware_version": rec.firmware_version,
                "bitrate_bps": rec.bitrate_bps,
                "mode": rec.mode,
                "source_type": getattr(rec, "source_type", self.source_type),
            }
            self.config["bitrate"] = rec.bitrate_bps
            self.config["mode"] = rec.mode

    def apply_frame(
        self,
        rec: FrameRecord | CanFrame,
        decoded: DecodedMessage | None = None,
    ) -> None:
        frame = _to_can_frame(rec, source_type=self.source_type)
        time_ms = round(frame.timestamp_us / 1000.0, 1)
        can_id_hex = frame.can_id_hex
        data_bytes = tuple(frame.data)
        decoded_dict = decoded.to_dict() if decoded is not None else None

        with self._lock:
            bitrate_bps = int(self.config.get("bitrate", 500000))
            if frame.timestamp_us > self._latest_stream_us:
                self._latest_stream_us = frame.timestamp_us
            self._local_total += 1
            if self._local_total > self.stats["total_frames"]:
                self.stats["total_frames"] = self._local_total
                if not frame.is_extended:
                    self.stats["std_frames"] += 1
                else:
                    self.stats["ext_frames"] += 1

            entry = self._per_id.get(can_id_hex)
            ast = self._analysis.get(can_id_hex)
            if ast is None:
                dbc_cycle = decoded.cycle_time_ms if decoded is not None else None
                ast = IdAnalysisState(can_id=can_id_hex, dbc_cycle_ms=dbc_cycle)
                self._analysis[can_id_hex] = ast
            elif decoded is not None and decoded.cycle_time_ms is not None:
                ast.dbc_cycle_ms = decoded.cycle_time_ms

            delta_us: int | None = None
            is_first = entry is None
            prev_bytes: tuple[int, ...] = ()
            if entry is None:
                changed = [False] * len(data_bytes)
                entry = PerIdEntry(
                    can_id=can_id_hex,
                    can_id_int=frame.can_id,
                    id_type=frame.id_type,
                    dlc=frame.dlc,
                    count=1,
                    last_seen_ms=time_ms,
                    last_seen_us=frame.timestamp_us,
                    last_data_bytes=data_bytes,
                    changed_mask=changed,
                    decoded=decoded_dict,
                )
                self._per_id[can_id_hex] = entry
            else:
                prev_bytes = entry.last_data_bytes
                changed = [
                    i >= len(prev_bytes) or b != prev_bytes[i]
                    for i, b in enumerate(data_bytes)
                ]
                if frame.timestamp_us >= entry.last_seen_us:
                    delta_us = frame.timestamp_us - entry.last_seen_us
                entry.count += 1
                entry.dlc = frame.dlc
                entry.last_seen_ms = time_ms
                entry.last_seen_us = frame.timestamp_us
                entry.last_data_bytes = data_bytes
                entry.changed_mask = changed
                entry.decoded = decoded_dict

            violation = ast.record_frame(
                timestamp_us=frame.timestamp_us,
                delta_us=delta_us,
                prev_bytes=prev_bytes,
                curr_bytes=data_bytes,
                is_first=is_first,
            )
            if violation is not None:
                self._violations.appendleft(violation)

            self._telemetry.record_frame(frame, decoded, bitrate_bps)

            frame_dict = {
                "seq": self._local_total,
                "timestamp_us": frame.timestamp_us,
                "time_ms": time_ms,
                "delta_us": delta_us,
                "can_id": can_id_hex,
                "can_id_int": frame.can_id,
                "id_type": frame.id_type,
                "frame_type": frame.frame_type,
                "dlc": frame.dlc,
                "data": frame.data_hex,
                "bytes": list(data_bytes),
                "changed": changed,
                "id_count": entry.count,
                "source_type": frame.source_type,
                "decoded": decoded_dict,
                "timing_violation": violation is not None,
            }
            self._frames.appendleft(frame_dict)

    def apply_stats(self, rec: StatsRecord | DeviceStats) -> None:
        with self._lock:
            if rec.timestamp_us > self._latest_stream_us:
                self._latest_stream_us = rec.timestamp_us
            self.stats = {
                "total_frames": rec.total_frames,
                "std_frames": rec.std_frames,
                "ext_frames": rec.ext_frames,
                "frames_per_second": rec.frames_per_second,
                "filtered_out": rec.filtered_out,
                "dropped": rec.dropped,
            }

    def apply_error(self, rec: ErrorRecord | DeviceStatus) -> None:
        if isinstance(rec, DeviceStatus):
            status = rec
        else:
            status = DeviceStatus(
                timestamp_us=rec.timestamp_us,
                bus_state=rec.bus_state,
                tx_error_counter=rec.tx_error_counter,
                rx_error_counter=rec.rx_error_counter,
                bus_errors=rec.bus_errors,
                rx_missed=rec.rx_missed,
                rx_overrun=rec.rx_overrun,
                source_type=self.source_type,  # type: ignore[arg-type]
            )
        with self._lock:
            if status.timestamp_us > self._latest_stream_us:
                self._latest_stream_us = status.timestamp_us
            self.bus_health = {
                "bus_state": status.bus_state,
                "tx_error_counter": status.tx_error_counter,
                "rx_error_counter": status.rx_error_counter,
                "bus_errors": status.bus_errors,
                "rx_missed": status.rx_missed,
                "rx_overrun": status.rx_overrun,
            }
            self._telemetry.record_status(status)

    def query_diagnostics(self) -> dict[str, Any]:
        with self._lock:
            return {
                **self._telemetry.error_timeline(),
                "id_contributions": self._telemetry.id_bus_contributions(),
            }

    def get_frame_by_seq(self, seq: int) -> dict[str, Any] | None:
        with self._lock:
            return next((f for f in self._frames if f["seq"] == seq), None)

    def compare_seqs(self, seq_a: int, seq_b: int) -> dict[str, Any]:
        with self._lock:
            fa = next((f for f in self._frames if f["seq"] == seq_a), None)
            fb = next((f for f in self._frames if f["seq"] == seq_b), None)
        if fa is None or fb is None:
            raise KeyError("Requested frame sequence is no longer in buffer")
        return compare_frames(fa, fb)

    def get_id_detail(self, can_id: str, limit: int = 30) -> dict[str, Any]:
        norm = can_id.strip().upper()
        if not norm.startswith("0X"):
            norm = "0x" + norm
        else:
            norm = "0x" + norm[2:]
        with self._lock:
            entry = self._per_id.get(norm)
            ast = self._analysis.get(norm)
            if entry is None or ast is None:
                raise KeyError(f"Unknown CAN ID: {can_id}")
            history = [f for f in self._frames if f["can_id"] == norm][:limit]
            return {
                "entry": entry.to_dict(),
                "analysis": ast.to_summary(self._latest_stream_us, entry.last_seen_us),
                "history": history,
            }

    def search_frames(self, criteria: dict[str, Any], limit: int = 120) -> list[dict[str, Any]]:
        with self._lock:
            matches = [f for f in self._frames if matches_advanced_filter(f, criteria)]
            return matches[:limit]

    def extract_frames_for_export(
        self,
        *,
        criteria: dict[str, Any] | None = None,
        seqs: list[int] | None = None,
    ) -> list[CanFrame]:
        with self._lock:
            seq_set = set(seqs) if seqs else None
            selected: list[dict[str, Any]] = []
            for f in self._frames:
                if seq_set is not None and f["seq"] not in seq_set:
                    continue
                if criteria and not matches_advanced_filter(f, criteria):
                    continue
                selected.append(f)

        return [
            CanFrame(
                timestamp_us=int(f["timestamp_us"]),
                can_id=int(f["can_id_int"]),
                is_extended=(f["id_type"] == "EXT"),
                is_remote=(f["frame_type"] == "RTR"),
                is_error=False,
                dlc=int(f["dlc"]),
                data=bytes(f.get("bytes", [])),
                source_type=f.get("source_type", self.source_type),
            )
            for f in reversed(selected)
        ]

    def query_graphs(
        self,
        signal_keys: list[str] | None = None,
        window_s: float | None = 30.0,
    ) -> dict[str, Any]:
        with self._lock:
            bitrate_bps = int(self.config.get("bitrate", 500000))
            ftype = str(self.config.get("ftype", "ALL"))
            filtered_out = int(self.stats.get("filtered_out", 0))
            dropped = int(self.stats.get("dropped", 0))
            is_partial = (ftype != "ALL") or filtered_out > 0 or dropped > 0
            data = self._telemetry.query_timeseries(signal_keys=signal_keys, window_s=window_s)
            data["bus_load_summary"] = {
                **self._telemetry.current_bus_load(bitrate_bps),
                "bitrate_bps": bitrate_bps,
                "is_partial": is_partial,
                "note": (
                    "Estimated from received frames only (filters or drops active)"
                    if is_partial
                    else "Estimated Classical CAN wire bits (incl. overhead, IFS & bit stuffing)"
                ),
            }
            return data

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            baud = int(self.config.get("baud", 921600))
            bitrate_bps = int(self.config.get("bitrate", 500000))
            capacity_fps = max(1.0, baud / 10.0 / 52.0)
            fps = int(self.stats.get("frames_per_second", 0))
            load_pct = min(100, round((fps / capacity_fps) * 100)) if self.connected else 0
            contrib_map = {
                c["can_id"]: c for c in self._telemetry.id_bus_contributions()
            }
            per_id_sorted = []
            total_violations = 0
            total_missed = 0
            for entry in sorted(self._per_id.values(), key=lambda item: int(item.can_id, 16)):
                item = entry.to_dict()
                ast = self._analysis.get(entry.can_id)
                if ast is not None:
                    summary = ast.to_summary(self._latest_stream_us, entry.last_seen_us)
                    item["analysis"] = summary
                    total_violations += summary["timing_violations"]
                    total_missed += summary["missed_frames"]
                item["bus_contribution"] = contrib_map.get(entry.can_id, {"total_share_pct": 0.0, "window_share_pct": 0.0})
                per_id_sorted.append(item)

            signals_sorted = self._telemetry.signal_summaries()
            bus_load_cur = self._telemetry.current_bus_load(bitrate_bps)
            ftype = str(self.config.get("ftype", "ALL"))
            is_partial = (
                ftype != "ALL"
                or int(self.stats.get("filtered_out", 0)) > 0
                or int(self.stats.get("dropped", 0)) > 0
            )
            return {
                "connected": self.connected,
                "source": self.source,
                "source_type": self.source_type,
                "is_demo": self.is_demo,
                "status_message": self.status_message,
                "protocol_error": self.protocol_error,
                "parse_error_count": self.parse_error_count,
                "config": dict(self.config),
                "device_info": dict(self.device_info) if self.device_info else None,
                "dbc": {
                    "loaded": self.dbc_summary["loaded"],
                    "filename": self.dbc_summary["filename"],
                    "message_count": self.dbc_summary["message_count"],
                    "signal_count": self.dbc_summary["signal_count"],
                },
                "stats": dict(self.stats),
                "bus_health": dict(self.bus_health),
                "bus_load": {
                    **bus_load_cur,
                    "is_partial": is_partial,
                },
                "timing": {
                    "total_violations": total_violations,
                    "total_missed": total_missed,
                    "recent_violations": list(self._violations)[:15],
                },
                "recording": dict(self.recording),
                "playback": dict(self.playback) if self.playback else None,
                "serial_load": {
                    "percent": load_pct,
                    "capacity_fps": round(capacity_fps),
                    "overloaded": load_pct >= 95,
                },
                "frames": list(itertools.islice(self._frames, self._snapshot_frames)),
                "history_size": len(self._frames),
                "per_id": per_id_sorted,
                "signals": signals_sorted,
            }
