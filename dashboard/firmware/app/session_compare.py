"""Capture session comparison engine (V2-04).

Compares two recorded sessions (CSV, ASC, or BLF) across frame counts, duration,
CAN ID presence/cadence differences, and decoded DBC signal statistics.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .dbc_engine import DbcEngine
from .models import CanFrame
from .telemetry import estimate_frame_wire_bits


@dataclass
class _SessionSummaryAcc:
    frames: list[CanFrame]
    per_id_count: dict[str, int] = field(default_factory=dict)
    per_id_ts: dict[str, list[int]] = field(default_factory=dict)
    sig_stats: dict[str, dict[str, Any]] = field(default_factory=dict)
    std_count: int = 0
    ext_count: int = 0
    rtr_count: int = 0
    total_wire_bits: int = 0


def _summarize_session(
    frames: list[CanFrame],
    dbc: DbcEngine | None,
    bitrate_bps: int,
) -> tuple[dict[str, Any], _SessionSummaryAcc]:
    acc = _SessionSummaryAcc(frames=frames)
    for f in frames:
        if f.is_extended:
            acc.ext_count += 1
        else:
            acc.std_count += 1
        if f.is_remote:
            acc.rtr_count += 1
        acc.total_wire_bits += estimate_frame_wire_bits(f)

        cid = f.can_id_hex
        acc.per_id_count[cid] = acc.per_id_count.get(cid, 0) + 1
        acc.per_id_ts.setdefault(cid, []).append(f.timestamp_us)

        if dbc is not None and dbc.is_loaded:
            decoded = dbc.decode_frame(f)
            if decoded is not None:
                for s in decoded.signals:
                    if not isinstance(s.physical_value, (int, float)):
                        continue
                    val = float(s.physical_value)
                    key = f"{decoded.message_name}.{s.name}"
                    st = acc.sig_stats.get(key)
                    if st is None:
                        acc.sig_stats[key] = {
                            "key": key,
                            "unit": s.unit,
                            "min": val,
                            "max": val,
                            "sum": val,
                            "count": 1,
                        }
                    else:
                        st["min"] = min(st["min"], val)
                        st["max"] = max(st["max"], val)
                        st["sum"] += val
                        st["count"] += 1

    if len(frames) >= 2:
        dur_us = max(0, frames[-1].timestamp_us - frames[0].timestamp_us)
    else:
        dur_us = 0
    dur_ms = round(dur_us / 1000.0, 2)
    dur_s = dur_us / 1_000_000.0
    avg_fps = round(len(frames) / dur_s, 1) if dur_s > 0 else 0.0
    est_bus_load_pct = (
        round(min(100.0, (acc.total_wire_bits / (max(1, bitrate_bps) * dur_s)) * 100.0), 2)
        if dur_s > 0
        else 0.0
    )

    meta = {
        "frame_count": len(frames),
        "duration_ms": dur_ms,
        "unique_ids": len(acc.per_id_count),
        "std_count": acc.std_count,
        "ext_count": acc.ext_count,
        "rtr_count": acc.rtr_count,
        "avg_fps": avg_fps,
        "est_bus_load_pct": est_bus_load_pct,
    }
    return meta, acc


def _avg_period_ms(timestamps: list[int]) -> float | None:
    if len(timestamps) < 2:
        return None
    span_us = timestamps[-1] - timestamps[0]
    if span_us < 0:
        return None
    return round((span_us / (len(timestamps) - 1)) / 1000.0, 2)


def compare_sessions(
    *,
    name_a: str,
    frames_a: list[CanFrame],
    name_b: str,
    frames_b: list[CanFrame],
    dbc: DbcEngine | None = None,
    bitrate_bps: int = 500_000,
) -> dict[str, Any]:
    """Produce a full structural, cadence, and DBC-signal comparison between two sessions."""
    meta_a, acc_a = _summarize_session(frames_a, dbc, bitrate_bps)
    meta_b, acc_b = _summarize_session(frames_b, dbc, bitrate_bps)

    ids_a = set(acc_a.per_id_count.keys())
    ids_b = set(acc_b.per_id_count.keys())
    all_ids = sorted(ids_a | ids_b, key=lambda x: int(x, 16))

    only_in_a = sorted(ids_a - ids_b, key=lambda x: int(x, 16))
    only_in_b = sorted(ids_b - ids_a, key=lambda x: int(x, 16))

    id_diffs: list[dict[str, Any]] = []
    for cid in all_ids:
        cnt_a = acc_a.per_id_count.get(cid, 0)
        cnt_b = acc_b.per_id_count.get(cid, 0)
        per_a = _avg_period_ms(acc_a.per_id_ts.get(cid, []))
        per_b = _avg_period_ms(acc_b.per_id_ts.get(cid, []))
        per_delta = round(per_b - per_a, 2) if (per_a is not None and per_b is not None) else None

        msg_name = None
        if dbc is not None and dbc.is_loaded:
            is_ext = len(cid) > 5
            m = dbc.get_message(int(cid, 16), is_ext)
            if m is not None:
                msg_name = m.name

        presence = "BOTH" if (cnt_a > 0 and cnt_b > 0) else ("ONLY_A" if cnt_a > 0 else "ONLY_B")
        id_diffs.append(
            {
                "can_id": cid,
                "message_name": msg_name,
                "presence": presence,
                "count_a": cnt_a,
                "count_b": cnt_b,
                "count_delta": cnt_b - cnt_a,
                "period_a_ms": per_a,
                "period_b_ms": per_b,
                "period_delta_ms": per_delta,
            }
        )

    all_sigs = sorted(set(acc_a.sig_stats.keys()) | set(acc_b.sig_stats.keys()))
    signal_diffs: list[dict[str, Any]] = []
    for key in all_sigs:
        sa = acc_a.sig_stats.get(key)
        sb = acc_b.sig_stats.get(key)
        avg_a = round(sa["sum"] / sa["count"], 3) if sa else None
        avg_b = round(sb["sum"] / sb["count"], 3) if sb else None
        avg_delta = round(avg_b - avg_a, 3) if (avg_a is not None and avg_b is not None) else None
        signal_diffs.append(
            {
                "key": key,
                "unit": (sa or sb or {}).get("unit", ""),
                "min_a": round(sa["min"], 3) if sa else None,
                "avg_a": avg_a,
                "max_a": round(sa["max"], 3) if sa else None,
                "min_b": round(sb["min"], 3) if sb else None,
                "avg_b": avg_b,
                "max_b": round(sb["max"], 3) if sb else None,
                "avg_delta": avg_delta,
            }
        )

    return {
        "session_a": {"filename": name_a, **meta_a},
        "session_b": {"filename": name_b, **meta_b},
        "only_in_a": only_in_a,
        "only_in_b": only_in_b,
        "id_diffs": id_diffs,
        "signal_diffs": signal_diffs,
    }
