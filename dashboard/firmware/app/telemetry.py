"""Bus load estimation, signal statistics, and time-series buffers (V1-08 to V1-13)."""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from .models import CanFrame, DecodedMessage, DeviceStatus


def estimate_frame_wire_bits(frame: CanFrame) -> int:
    """Estimate Classical CAN (2.0A/2.0B) wire bits including overhead, IFS, and bit stuffing.

    Standard frame (11-bit ID): 34 stuffable bits + 8*DLC + 13 unstuffed tail (CRCdel, ACK, EOF, IFS).
    Extended frame (29-bit ID): 54 stuffable bits + 8*DLC + 13 unstuffed tail.
    Average bit-stuffing contribution is approximated as floor(stuffable / 5) (~20% of worst-case).
    """
    data_bits = 0 if frame.is_remote else max(0, min(8, frame.dlc)) * 8
    stuffable = (54 if frame.is_extended else 34) + data_bits
    stuff_bits = stuffable // 5
    return stuffable + stuff_bits + 13


@dataclass
class SignalStatsTracker:
    key: str
    can_id: str
    message_name: str
    name: str
    unit: str
    min_val: float
    max_val: float
    sum_val: float
    count: int
    last_raw: int | float
    last_phys: int | float
    display_value: str
    enum_label: str | None
    last_seen_ms: float
    series: deque[tuple[float, float]] = field(default_factory=lambda: deque(maxlen=1500))

    def to_summary(self) -> dict[str, Any]:
        avg_val = self.sum_val / self.count if self.count else 0.0
        return {
            "key": self.key,
            "can_id": self.can_id,
            "message_name": self.message_name,
            "name": self.name,
            "unit": self.unit,
            "raw_value": self.last_raw,
            "physical_value": self.last_phys,
            "display_value": self.display_value,
            "enum_label": self.enum_label,
            "min_seen": round(self.min_val, 4),
            "max_seen": round(self.max_val, 4),
            "avg_seen": round(avg_val, 4),
            "count": self.count,
            "last_seen_ms": self.last_seen_ms,
        }


class TelemetryEngine:
    """Thread-safe time-series collector for signal plots, ID frequency, and estimated bus load."""

    def __init__(self, max_bus_points: int = 600) -> None:
        self._lock = threading.RLock()
        self._signals: dict[str, SignalStatsTracker] = {}
        self._bus_series: deque[dict[str, Any]] = deque(maxlen=max_bus_points)
        self._window_frames: deque[tuple[int, str, int]] = deque()  # (timestamp_us, can_id_hex, bits)
        self._last_bucket_us: int | None = None
        self._bucket_bits: int = 0
        self._bucket_frames: int = 0
        self._bucket_us: int = 200_000  # 200 ms buckets (5 Hz bus-load curve)
        self._per_id_total_bits: dict[str, int] = {}
        self._total_wire_bits: int = 0
        self._error_series: deque[dict[str, Any]] = deque(maxlen=400)
        self._bus_transitions: deque[dict[str, Any]] = deque(maxlen=100)
        self._prev_bus_state: str | None = None
        self._prev_bus_errors: int = 0

    def reset(self) -> None:
        with self._lock:
            self._signals.clear()
            self._bus_series.clear()
            self._window_frames.clear()
            self._last_bucket_us = None
            self._bucket_bits = 0
            self._bucket_frames = 0
            self._per_id_total_bits.clear()
            self._total_wire_bits = 0
            self._error_series.clear()
            self._bus_transitions.clear()
            self._prev_bus_state = None
            self._prev_bus_errors = 0

    def reset_signals(self) -> None:
        with self._lock:
            self._signals.clear()

    def record_frame(
        self,
        frame: CanFrame,
        decoded: DecodedMessage | None,
        bitrate_bps: int,
    ) -> None:
        time_ms = round(frame.timestamp_us / 1000.0, 2)
        wire_bits = estimate_frame_wire_bits(frame)

        with self._lock:
            self._total_wire_bits += wire_bits
            self._per_id_total_bits[frame.can_id_hex] = (
                self._per_id_total_bits.get(frame.can_id_hex, 0) + wire_bits
            )
            # Sliding 1-second window for current Bus Load & per-ID frequency
            self._window_frames.append((frame.timestamp_us, frame.can_id_hex, wire_bits))
            cutoff = frame.timestamp_us - 1_000_000
            while self._window_frames and self._window_frames[0][0] < cutoff:
                self._window_frames.popleft()

            # 200ms bus-load buckets
            if self._last_bucket_us is None:
                self._last_bucket_us = frame.timestamp_us
            self._bucket_bits += wire_bits
            self._bucket_frames += 1

            elapsed_us = frame.timestamp_us - self._last_bucket_us
            if elapsed_us >= self._bucket_us:
                dt_s = max(0.05, elapsed_us / 1_000_000.0)
                load_pct = min(
                    100.0,
                    (self._bucket_bits / (max(1, bitrate_bps) * dt_s)) * 100.0,
                )
                fps = self._bucket_frames / dt_s
                self._bus_series.append(
                    {
                        "t_ms": time_ms,
                        "bus_load_pct": round(load_pct, 2),
                        "fps": round(fps, 1),
                    }
                )
                self._last_bucket_us = frame.timestamp_us
                self._bucket_bits = 0
                self._bucket_frames = 0

            if decoded is not None:
                for sig in decoded.signals:
                    if not isinstance(sig.physical_value, (int, float)):
                        continue
                    val = float(sig.physical_value)
                    key = f"{decoded.message_name}.{sig.name}"
                    tracker = self._signals.get(key)
                    if tracker is None:
                        tracker = SignalStatsTracker(
                            key=key,
                            can_id=frame.can_id_hex,
                            message_name=decoded.message_name,
                            name=sig.name,
                            unit=sig.unit,
                            min_val=val,
                            max_val=val,
                            sum_val=val,
                            count=1,
                            last_raw=sig.raw_value,
                            last_phys=sig.physical_value,
                            display_value=sig.display_value,
                            enum_label=sig.enum_label,
                            last_seen_ms=round(time_ms, 1),
                        )
                        self._signals[key] = tracker
                    else:
                        tracker.min_val = min(tracker.min_val, val)
                        tracker.max_val = max(tracker.max_val, val)
                        tracker.sum_val += val
                        tracker.count += 1
                        tracker.last_raw = sig.raw_value
                        tracker.last_phys = sig.physical_value
                        tracker.display_value = sig.display_value
                        tracker.enum_label = sig.enum_label
                        tracker.last_seen_ms = round(time_ms, 1)
                    tracker.series.append((time_ms, round(val, 4)))

    def current_bus_load(self, bitrate_bps: int) -> dict[str, Any]:
        with self._lock:
            if not self._window_frames:
                return {"estimated_pct": 0.0, "window_fps": 0, "bits_per_sec": 0}
            total_bits = sum(item[2] for item in self._window_frames)
            newest_us = self._window_frames[-1][0]
            oldest_us = self._window_frames[0][0]
            span_s = max(0.25, (newest_us - oldest_us) / 1_000_000.0)
            bps = total_bits / span_s
            pct = min(100.0, (bps / max(1, bitrate_bps)) * 100.0)
            return {
                "estimated_pct": round(pct, 2),
                "window_fps": round(len(self._window_frames) / span_s),
                "bits_per_sec": round(bps),
            }

    def signal_summaries(self) -> list[dict[str, Any]]:
        with self._lock:
            return sorted(
                (t.to_summary() for t in self._signals.values()),
                key=lambda item: (int(item["can_id"], 16), item["name"]),
            )

    def record_status(self, status: DeviceStatus) -> None:
        """Record error counter samples and bus-state transitions over time (V2-13)."""
        time_ms = round(status.timestamp_us / 1000.0, 1)
        with self._lock:
            delta_err = max(0, status.bus_errors - self._prev_bus_errors)
            self._prev_bus_errors = status.bus_errors
            self._error_series.append(
                {
                    "t_ms": time_ms,
                    "bus_state": status.bus_state,
                    "tec": status.tx_error_counter,
                    "rec": status.rx_error_counter,
                    "bus_errors": status.bus_errors,
                    "delta_errors": delta_err,
                    "rx_missed": status.rx_missed,
                    "rx_overrun": status.rx_overrun,
                }
            )
            if self._prev_bus_state != status.bus_state:
                self._bus_transitions.appendleft(
                    {
                        "t_ms": time_ms,
                        "from_state": self._prev_bus_state or "INIT",
                        "to_state": status.bus_state,
                        "tec": status.tx_error_counter,
                        "rec": status.rx_error_counter,
                        "bus_errors": status.bus_errors,
                    }
                )
                self._prev_bus_state = status.bus_state

    def error_timeline(self, limit: int = 200) -> dict[str, Any]:
        with self._lock:
            return {
                "series": list(self._error_series)[-limit:],
                "transitions": list(self._bus_transitions)[:30],
            }

    def id_bus_contributions(self) -> list[dict[str, Any]]:
        """Per-ID share of total wire bits and recent window bandwidth (V2-14)."""
        with self._lock:
            total_bits = max(1, self._total_wire_bits)
            win_bits_map: dict[str, int] = {}
            win_total = 0
            for _, cid, bits in self._window_frames:
                win_bits_map[cid] = win_bits_map.get(cid, 0) + bits
                win_total += bits
            win_denom = max(1, win_total)

            rows = []
            for cid, bits in self._per_id_total_bits.items():
                w_bits = win_bits_map.get(cid, 0)
                rows.append(
                    {
                        "can_id": cid,
                        "total_bits": bits,
                        "total_share_pct": round((bits / total_bits) * 100.0, 2),
                        "window_share_pct": round((w_bits / win_denom) * 100.0, 2) if win_total > 0 else 0.0,
                    }
                )
            return sorted(rows, key=lambda x: x["total_bits"], reverse=True)

    def id_frequencies(self) -> list[dict[str, Any]]:
        with self._lock:
            if not self._window_frames:
                return []
            newest_us = self._window_frames[-1][0]
            oldest_us = self._window_frames[0][0]
            span_s = max(0.25, (newest_us - oldest_us) / 1_000_000.0)
            counts: dict[str, int] = {}
            bits_map: dict[str, int] = {}
            for _, cid, bits in self._window_frames:
                counts[cid] = counts.get(cid, 0) + 1
                bits_map[cid] = bits_map.get(cid, 0) + bits
            return sorted(
                [
                    {
                        "can_id": cid,
                        "hz": round(cnt / span_s, 1),
                        "count_window": cnt,
                        "bits_per_sec": round(bits_map[cid] / span_s),
                    }
                    for cid, cnt in counts.items()
                ],
                key=lambda x: x["hz"],
                reverse=True,
            )

    def query_timeseries(
        self,
        *,
        signal_keys: list[str] | None = None,
        window_s: float | None = 30.0,
        max_points: int = 350,
    ) -> dict[str, Any]:
        with self._lock:
            all_keys = sorted(self._signals.keys())
            selected = [k for k in (signal_keys or []) if k in self._signals]
            if not selected:
                selected = all_keys[:4]

            latest_t = 0.0
            for k in selected:
                pts = self._signals[k].series
                if pts and pts[-1][0] > latest_t:
                    latest_t = pts[-1][0]
            if self._bus_series and self._bus_series[-1]["t_ms"] > latest_t:
                latest_t = self._bus_series[-1]["t_ms"]

            cutoff_ms = (latest_t - window_s * 1000.0) if (window_s and window_s > 0) else -1.0

            series_out: dict[str, Any] = {}
            for k in selected:
                tracker = self._signals[k]
                pts = [p for p in tracker.series if p[0] >= cutoff_ms]
                if len(pts) > max_points:
                    step = len(pts) / max_points
                    pts = [pts[int(i * step)] for i in range(max_points)]
                summary = tracker.to_summary()
                summary["points"] = [[p[0], p[1]] for p in pts]
                series_out[k] = summary

            bus_pts = [b for b in self._bus_series if b["t_ms"] >= cutoff_ms]
            if len(bus_pts) > max_points:
                step = len(bus_pts) / max_points
                bus_pts = [bus_pts[int(i * step)] for i in range(max_points)]

            return {
                "available_signals": all_keys,
                "selected_signals": selected,
                "series": series_out,
                "bus_load": bus_pts,
                "id_frequencies": self.id_frequencies(),
            }
