"""Advanced frame, bit-level, timing, comparison, and filter analysis (V1-14 to V1-19)."""

from __future__ import annotations

from dataclasses import dataclass, field
from statistics import median
from typing import Any


@dataclass
class IdAnalysisState:
    """Per-CAN-ID byte/bit mutation counters and timing/missing-frame statistics."""

    can_id: str
    dbc_cycle_ms: int | None = None
    byte_change_counts: list[int] = field(default_factory=lambda: [0] * 8)
    bit_change_counts: list[list[int]] = field(
        default_factory=lambda: [[0] * 8 for _ in range(8)]
    )
    delta_samples_us: list[int] = field(default_factory=list)
    min_delta_us: int | None = None
    max_delta_us: int | None = None
    sum_delta_us: int = 0
    delta_count: int = 0
    last_delta_us: int | None = None
    learned_period_us: int | None = None
    cadence_type: str = "LEARNING"  # "PERIODIC" | "APERIODIC" | "LEARNING"
    timing_violations: int = 0
    missed_frames: int = 0
    last_violation: dict[str, Any] | None = None

    def expected_period_us(self) -> tuple[int | None, str | None]:
        if self.dbc_cycle_ms is not None and self.dbc_cycle_ms > 0:
            return self.dbc_cycle_ms * 1000, "DBC"
        if self.learned_period_us is not None and self.learned_period_us > 0:
            return self.learned_period_us, "LEARNED"
        return None, None

    def record_frame(
        self,
        *,
        timestamp_us: int,
        delta_us: int | None,
        prev_bytes: tuple[int, ...],
        curr_bytes: tuple[int, ...],
        is_first: bool,
    ) -> dict[str, Any] | None:
        if not is_first:
            for b_idx, curr_b in enumerate(curr_bytes[:8]):
                prev_b = prev_bytes[b_idx] if b_idx < len(prev_bytes) else 0
                diff = curr_b ^ prev_b
                if diff:
                    self.byte_change_counts[b_idx] += 1
                    for bit_idx in range(8):
                        if diff & (1 << bit_idx):
                            self.bit_change_counts[b_idx][bit_idx] += 1

        violation: dict[str, Any] | None = None
        if delta_us is not None and delta_us >= 0:
            self.last_delta_us = delta_us
            self.delta_count += 1
            self.sum_delta_us += delta_us
            if self.min_delta_us is None or delta_us < self.min_delta_us:
                self.min_delta_us = delta_us
            if self.max_delta_us is None or delta_us > self.max_delta_us:
                self.max_delta_us = delta_us

            if len(self.delta_samples_us) < 40:
                self.delta_samples_us.append(delta_us)
                if (
                    self.dbc_cycle_ms is None
                    and self.learned_period_us is None
                    and len(self.delta_samples_us) >= 15
                ):
                    med = median(self.delta_samples_us)
                    if med > 0:
                        sorted_s = sorted(self.delta_samples_us)
                        p10 = sorted_s[int(len(sorted_s) * 0.1)]
                        p90 = sorted_s[int(len(sorted_s) * 0.9)]
                        # Learn periodic cadence only when baseline spread is tight
                        if (p90 - p10) <= med * 0.4:
                            self.learned_period_us = int(round(med))
                            self.cadence_type = "PERIODIC"
                        else:
                            self.cadence_type = "APERIODIC"
            if self.dbc_cycle_ms is not None and self.dbc_cycle_ms > 0:
                self.cadence_type = "PERIODIC"

            exp_us, exp_src = self.expected_period_us()
            if exp_us is not None and exp_us > 0 and delta_us > int(exp_us * 1.5):
                self.timing_violations += 1
                est_missed = max(1, int(round(delta_us / exp_us)) - 1)
                self.missed_frames += est_missed
                violation = {
                    "can_id": self.can_id,
                    "expected_ms": round(exp_us / 1000.0, 2),
                    "actual_ms": round(delta_us / 1000.0, 2),
                    "period_source": exp_src,
                    "missed_in_gap": est_missed,
                    "timestamp_ms": round(timestamp_us / 1000.0, 1),
                    "status": "TIMING_VIOLATION",
                }
                self.last_violation = violation
        return violation

    def to_summary(self, latest_stream_us: int, last_seen_us: int) -> dict[str, Any]:
        exp_us, exp_src = self.expected_period_us()
        avg_us = (self.sum_delta_us / self.delta_count) if self.delta_count > 0 else None
        jitter_us = (
            (self.max_delta_us - self.min_delta_us)
            if (self.min_delta_us is not None and self.max_delta_us is not None)
            else None
        )

        status = "OK"
        silence_ms = round(max(0, latest_stream_us - last_seen_us) / 1000.0, 1)
        if exp_us is not None and exp_us > 0:
            if (latest_stream_us - last_seen_us) > int(exp_us * 2.5):
                status = "MISSING"
            elif self.last_delta_us is not None and self.last_delta_us > int(exp_us * 1.5):
                status = "TIMING_VIOLATION"

        cadence = "PERIODIC" if (self.dbc_cycle_ms and self.dbc_cycle_ms > 0) else self.cadence_type
        return {
            "expected_ms": round(exp_us / 1000.0, 2) if exp_us else None,
            "period_source": exp_src,
            "cadence_type": cadence,
            "last_delta_ms": round(self.last_delta_us / 1000.0, 2) if self.last_delta_us is not None else None,
            "min_delta_ms": round(self.min_delta_us / 1000.0, 2) if self.min_delta_us is not None else None,
            "avg_delta_ms": round(avg_us / 1000.0, 2) if avg_us is not None else None,
            "max_delta_ms": round(self.max_delta_us / 1000.0, 2) if self.max_delta_us is not None else None,
            "jitter_ms": round(jitter_us / 1000.0, 2) if jitter_us is not None else None,
            "timing_violations": self.timing_violations,
            "missed_frames": self.missed_frames,
            "silence_ms": silence_ms,
            "status": status,
            "last_violation": self.last_violation,
            "byte_change_counts": list(self.byte_change_counts),
            "bit_change_counts": [list(row) for row in self.bit_change_counts],
        }


def compare_frames(frame_a: dict[str, Any], frame_b: dict[str, Any]) -> dict[str, Any]:
    """Compare two frame dictionaries at byte, bit, timing, and decoded-signal levels."""
    bytes_a: list[int] = list(frame_a.get("bytes", []))
    bytes_b: list[int] = list(frame_b.get("bytes", []))
    max_len = max(len(bytes_a), len(bytes_b))

    byte_diffs: list[dict[str, Any]] = []
    changed_byte_count = 0
    changed_bit_count = 0

    for idx in range(max_len):
        va = bytes_a[idx] if idx < len(bytes_a) else None
        vb = bytes_b[idx] if idx < len(bytes_b) else None
        xor_val = ((va or 0) ^ (vb or 0)) if (va is not None and vb is not None) else 0xFF
        is_changed = va != vb
        if is_changed:
            changed_byte_count += 1
        bit_diffs = [bool(xor_val & (1 << b)) for b in range(7, -1, -1)]
        if va is not None and vb is not None:
            changed_bit_count += sum(1 for flag in bit_diffs if flag)
        byte_diffs.append(
            {
                "index": idx,
                "a_hex": f"{va:02X}" if va is not None else "--",
                "b_hex": f"{vb:02X}" if vb is not None else "--",
                "xor_hex": f"{xor_val:02X}",
                "changed": is_changed,
                "bit_diffs": bit_diffs,
            }
        )

    dec_a = {
        s["name"]: s
        for s in ((frame_a.get("decoded") or {}).get("signals") or [])
    }
    dec_b = {
        s["name"]: s
        for s in ((frame_b.get("decoded") or {}).get("signals") or [])
    }
    all_sig_names = list(dict.fromkeys([*dec_a.keys(), *dec_b.keys()]))
    signal_diffs: list[dict[str, Any]] = []
    for name in all_sig_names:
        sa = dec_a.get(name)
        sb = dec_b.get(name)
        val_a = sa["display_value"] if sa else "-"
        val_b = sb["display_value"] if sb else "-"
        delta_phys: float | None = None
        if sa and sb and isinstance(sa["physical_value"], (int, float)) and isinstance(sb["physical_value"], (int, float)):
            delta_phys = round(float(sb["physical_value"]) - float(sa["physical_value"]), 4)
        signal_diffs.append(
            {
                "name": name,
                "a_display": val_a,
                "b_display": val_b,
                "delta_physical": delta_phys,
                "changed": val_a != val_b,
            }
        )

    dt_us = int(frame_b["timestamp_us"]) - int(frame_a["timestamp_us"])
    return {
        "frame_a": {
            "seq": frame_a["seq"],
            "can_id": frame_a["can_id"],
            "time_ms": frame_a["time_ms"],
            "dlc": frame_a["dlc"],
            "data": frame_a["data"],
        },
        "frame_b": {
            "seq": frame_b["seq"],
            "can_id": frame_b["can_id"],
            "time_ms": frame_b["time_ms"],
            "dlc": frame_b["dlc"],
            "data": frame_b["data"],
        },
        "delta_ms": round(dt_us / 1000.0, 3),
        "changed_byte_count": changed_byte_count,
        "changed_bit_count": changed_bit_count,
        "byte_diffs": byte_diffs,
        "signal_diffs": signal_diffs,
    }


def _match_payload_pattern(bytes_list: list[int], pattern: str) -> bool:
    tokens = [tok.strip().upper() for tok in pattern.replace(",", " ").split() if tok.strip()]
    if not tokens:
        return True
    if len(tokens) > len(bytes_list):
        return False

    for start in range(len(bytes_list) - len(tokens) + 1):
        matched = True
        for offset, tok in enumerate(tokens):
            if tok in ("??", "*", "XX"):
                continue
            try:
                expected = int(tok, 16)
            except ValueError:
                return False
            if bytes_list[start + offset] != expected:
                matched = False
                break
        if matched:
            return True
    return False


def matches_advanced_filter(frame: dict[str, Any], criteria: dict[str, Any]) -> bool:
    """Evaluate combined ID, type, changed-only, payload, time-range, and signal filters."""
    can_id_q = str(criteria.get("can_id", "")).strip().upper().replace("0X", "")
    if can_id_q:
        frame_id_clean = str(frame.get("can_id", "")).upper().replace("0X", "")
        if can_id_q not in frame_id_clean:
            return False

    id_type = str(criteria.get("id_type", "ALL")).upper()
    if id_type in ("STD", "EXT") and frame.get("id_type") != id_type:
        return False

    change_mode = str(criteria.get("change_mode", "ALL")).upper()
    has_change = any(bool(c) for c in frame.get("changed", []))
    if change_mode == "CHANGED" and not has_change:
        return False
    if change_mode == "UNCHANGED" and has_change:
        return False

    t_min = criteria.get("time_min_ms")
    if t_min not in (None, "") and float(frame.get("time_ms", 0)) < float(t_min):
        return False

    t_max = criteria.get("time_max_ms")
    if t_max not in (None, "") and float(frame.get("time_ms", 0)) > float(t_max):
        return False

    payload_pat = str(criteria.get("payload_pattern", "")).strip()
    if payload_pat and not _match_payload_pattern(frame.get("bytes", []), payload_pat):
        return False

    sig_name = str(criteria.get("signal_name", "")).strip().lower()
    if sig_name:
        decoded_sigs = (frame.get("decoded") or {}).get("signals") or []
        matching_sig = next(
            (s for s in decoded_sigs if sig_name in str(s.get("name", "")).lower()),
            None,
        )
        if matching_sig is None:
            return False
        sig_val_raw = criteria.get("signal_value")
        if sig_val_raw not in (None, ""):
            op = str(criteria.get("signal_op", ">"))
            target_str = str(sig_val_raw).strip()
            if op == "contains":
                if target_str.lower() not in str(matching_sig.get("display_value", "")).lower():
                    return False
            else:
                try:
                    actual = float(matching_sig["physical_value"])
                    target = float(target_str)
                except (ValueError, TypeError, KeyError):
                    return False
                if op == ">" and not (actual > target):
                    return False
                if op == ">=" and not (actual >= target):
                    return False
                if op == "<" and not (actual < target):
                    return False
                if op == "<=" and not (actual <= target):
                    return False
                if op == "==" and not (actual == target):
                    return False
                if op == "!=" and not (actual != target):
                    return False

    return True
