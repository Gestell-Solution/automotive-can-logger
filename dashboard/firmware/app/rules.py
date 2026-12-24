"""Automation rule engine, alerts, timeout/silence detection, and event markers (V2-06..12)."""

from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Literal

from .dbc_engine import DbcEngine
from .models import CanFrame, DecodedMessage, DeviceStatus

RuleType = Literal[
    "SIGNAL_THRESHOLD",
    "SIGNAL_TIMEOUT",
    "ID_TIMEOUT",
    "UNEXPECTED_ID",
    "BUS_SILENCE",
]
Severity = Literal["INFO", "WARN", "CRITICAL"]


def _compare_numeric(actual: float, op: str, target: float) -> bool:
    if op == ">":
        return actual > target
    if op == ">=":
        return actual >= target
    if op == "<":
        return actual < target
    if op == "<=":
        return actual <= target
    if op == "==":
        return actual == target
    if op == "!=":
        return actual != target
    return False


@dataclass
class RuleDefinition:
    id: str
    name: str
    rule_type: RuleType
    severity: Severity = "WARN"
    enabled: bool = True
    params: dict[str, Any] = field(default_factory=dict)
    cooldown_ms: int = 1500
    trigger_count: int = 0
    last_triggered_wall_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "rule_type": self.rule_type,
            "severity": self.severity,
            "enabled": self.enabled,
            "params": dict(self.params),
            "cooldown_ms": self.cooldown_ms,
            "trigger_count": self.trigger_count,
        }


class RuleEngine:
    """Thread-safe evaluator for threshold, timeout, unexpected-ID, bus-silence rules and markers."""

    def __init__(self, max_events: int = 250, load_defaults: bool = True) -> None:
        self._lock = threading.Lock()
        self._rules: dict[str, RuleDefinition] = {}
        self._events: deque[dict[str, Any]] = deque(maxlen=max_events)
        self._last_frame_wall_ms: float | None = None
        self._last_id_wall_ms: dict[str, float] = {}
        self._last_sig_wall_ms: dict[str, float] = {}
        self._last_bus_state: str | None = None
        self._event_seq: int = 0

        if load_defaults:
            self.add_rule(
                name="High Engine RPM (> 6500)",
                rule_type="SIGNAL_THRESHOLD",
                severity="WARN",
                params={"signal_name": "EngineRPM", "op": ">", "threshold": 6500},
                cooldown_ms=2000,
            )
            self.add_rule(
                name="Unexpected CAN ID (not in DBC)",
                rule_type="UNEXPECTED_ID",
                severity="WARN",
                params={},
                cooldown_ms=3000,
            )
            self.add_rule(
                name="Bus Silence (> 2000 ms)",
                rule_type="BUS_SILENCE",
                severity="CRITICAL",
                params={"timeout_ms": 2000},
                cooldown_ms=3000,
            )

    def reset_runtime(self) -> None:
        with self._lock:
            self._events.clear()
            self._last_frame_wall_ms = None
            self._last_id_wall_ms.clear()
            self._last_sig_wall_ms.clear()
            self._last_bus_state = None
            for rule in self._rules.values():
                rule.trigger_count = 0
                rule.last_triggered_wall_ms = 0.0

    def clear_events(self) -> None:
        with self._lock:
            self._events.clear()

    def add_rule(
        self,
        *,
        name: str,
        rule_type: RuleType,
        severity: Severity = "WARN",
        params: dict[str, Any] | None = None,
        cooldown_ms: int = 1500,
        enabled: bool = True,
    ) -> dict[str, Any]:
        rule_id = uuid.uuid4().hex[:8]
        rule = RuleDefinition(
            id=rule_id,
            name=name.strip() or rule_type,
            rule_type=rule_type,
            severity=severity,
            enabled=enabled,
            params=dict(params or {}),
            cooldown_ms=max(100, int(cooldown_ms)),
        )
        with self._lock:
            self._rules[rule_id] = rule
            return rule.to_dict()

    def toggle_rule(self, rule_id: str, enabled: bool | None = None) -> dict[str, Any]:
        with self._lock:
            rule = self._rules.get(rule_id)
            if rule is None:
                raise KeyError(f"Unknown rule ID: {rule_id}")
            rule.enabled = (not rule.enabled) if enabled is None else bool(enabled)
            return rule.to_dict()

    def delete_rule(self, rule_id: str) -> bool:
        with self._lock:
            return self._rules.pop(rule_id, None) is not None

    def list_rules(self) -> list[dict[str, Any]]:
        with self._lock:
            return [r.to_dict() for r in self._rules.values()]

    def add_marker(
        self,
        label: str,
        *,
        stream_time_ms: float = 0.0,
        severity: Severity = "INFO",
    ) -> dict[str, Any]:
        with self._lock:
            evt = self._append_event_locked(
                category="MARKER",
                severity=severity,
                title="Event Marker",
                detail=label.strip() or "User marker",
                stream_time_ms=stream_time_ms,
            )
            return evt

    def _append_event_locked(
        self,
        *,
        category: str,
        severity: Severity,
        title: str,
        detail: str,
        stream_time_ms: float,
        can_id: str | None = None,
        rule_id: str | None = None,
    ) -> dict[str, Any]:
        self._event_seq += 1
        evt = {
            "seq": self._event_seq,
            "category": category,
            "severity": severity,
            "title": title,
            "detail": detail,
            "can_id": can_id,
            "rule_id": rule_id,
            "stream_time_ms": round(stream_time_ms, 1),
            "wall_time_ms": round(time.time() * 1000.0, 1),
        }
        self._events.appendleft(evt)
        return evt

    def _maybe_trigger_locked(
        self,
        rule: RuleDefinition,
        *,
        now_wall_ms: float,
        detail: str,
        stream_time_ms: float,
        can_id: str | None = None,
    ) -> dict[str, Any] | None:
        if now_wall_ms - rule.last_triggered_wall_ms < rule.cooldown_ms:
            return None
        rule.last_triggered_wall_ms = now_wall_ms
        rule.trigger_count += 1
        return self._append_event_locked(
            category="RULE_ALERT",
            severity=rule.severity,
            title=rule.name,
            detail=detail,
            stream_time_ms=stream_time_ms,
            can_id=can_id,
            rule_id=rule.id,
        )

    def evaluate_frame(
        self,
        frame: CanFrame,
        decoded: DecodedMessage | None,
        dbc: DbcEngine,
        *,
        now_wall_ms: float | None = None,
    ) -> list[dict[str, Any]]:
        """Evaluate frame-driven rules (thresholds, unexpected IDs) and update activity clocks."""
        wall_ms = now_wall_ms if now_wall_ms is not None else time.monotonic() * 1000.0
        stream_ms = frame.timestamp_us / 1000.0
        cid_hex = frame.can_id_hex
        triggered: list[dict[str, Any]] = []

        with self._lock:
            self._last_frame_wall_ms = wall_ms
            self._last_id_wall_ms[cid_hex] = wall_ms
            if decoded is not None:
                for sig in decoded.signals:
                    self._last_sig_wall_ms[sig.name] = wall_ms
                    self._last_sig_wall_ms[f"{decoded.message_name}.{sig.name}"] = wall_ms

            for rule in self._rules.values():
                if not rule.enabled:
                    continue

                if rule.rule_type == "SIGNAL_THRESHOLD" and decoded is not None:
                    target_sig = str(rule.params.get("signal_name", "")).strip()
                    op = str(rule.params.get("op", ">"))
                    try:
                        thresh = float(rule.params.get("threshold", 0))
                    except (TypeError, ValueError):
                        continue
                    for sig in decoded.signals:
                        full_name = f"{decoded.message_name}.{sig.name}"
                        if target_sig and target_sig not in (sig.name, full_name):
                            continue
                        if isinstance(sig.physical_value, (int, float)) and _compare_numeric(
                            float(sig.physical_value), op, thresh
                        ):
                            evt = self._maybe_trigger_locked(
                                rule,
                                now_wall_ms=wall_ms,
                                detail=f"{sig.name} = {sig.display_value} ({op} {thresh})",
                                stream_time_ms=stream_ms,
                                can_id=cid_hex,
                            )
                            if evt:
                                triggered.append(evt)

                elif rule.rule_type == "UNEXPECTED_ID":
                    allowed_raw = rule.params.get("expected_ids")
                    is_unexpected = False
                    if isinstance(allowed_raw, list) and allowed_raw:
                        norm_allowed = {
                            f"0x{int(str(x), 16):X}" for x in allowed_raw if str(x).strip()
                        }
                        is_unexpected = f"0x{frame.can_id:X}" not in norm_allowed
                    elif dbc.is_loaded:
                        is_unexpected = dbc.get_message(frame.can_id, frame.is_extended) is None

                    if is_unexpected:
                        evt = self._maybe_trigger_locked(
                            rule,
                            now_wall_ms=wall_ms,
                            detail=f"Unexpected CAN ID {cid_hex} ({frame.id_type})",
                            stream_time_ms=stream_ms,
                            can_id=cid_hex,
                        )
                        if evt:
                            triggered.append(evt)

        return triggered

    def evaluate_status(self, status: DeviceStatus) -> dict[str, Any] | None:
        """Record significant bus state transitions as timeline events."""
        with self._lock:
            prev = self._last_bus_state
            self._last_bus_state = status.bus_state
            if prev is not None and prev != status.bus_state:
                sev: Severity = (
                    "CRITICAL"
                    if status.bus_state == "BUS_OFF"
                    else "WARN"
                    if status.bus_state in ("RECOVERING", "STOPPED")
                    else "INFO"
                )
                return self._append_event_locked(
                    category="BUS_EVENT",
                    severity=sev,
                    title=f"Bus state: {prev} → {status.bus_state}",
                    detail=f"TEC={status.tx_error_counter}, REC={status.rx_error_counter}, bus_errors={status.bus_errors}",
                    stream_time_ms=status.timestamp_us / 1000.0,
                )
        return None

    def evaluate_timeouts(
        self,
        *,
        connected: bool,
        stream_time_ms: float = 0.0,
        now_wall_ms: float | None = None,
    ) -> list[dict[str, Any]]:
        """Evaluate ID_TIMEOUT, SIGNAL_TIMEOUT, and BUS_SILENCE rules."""
        if not connected:
            return []
        wall_ms = now_wall_ms if now_wall_ms is not None else time.monotonic() * 1000.0
        triggered: list[dict[str, Any]] = []

        with self._lock:
            for rule in self._rules.values():
                if not rule.enabled:
                    continue
                try:
                    timeout_ms = float(rule.params.get("timeout_ms", 1000))
                except (TypeError, ValueError):
                    continue
                if timeout_ms <= 0:
                    continue

                if rule.rule_type == "BUS_SILENCE" and self._last_frame_wall_ms is not None:
                    silence = wall_ms - self._last_frame_wall_ms
                    if silence > timeout_ms:
                        evt = self._maybe_trigger_locked(
                            rule,
                            now_wall_ms=wall_ms,
                            detail=f"No CAN frames received for {round(silence)} ms (> {int(timeout_ms)} ms)",
                            stream_time_ms=stream_time_ms,
                        )
                        if evt:
                            triggered.append(evt)

                elif rule.rule_type == "ID_TIMEOUT":
                    raw_id = str(rule.params.get("can_id", "")).strip()
                    if not raw_id:
                        continue
                    try:
                        val = int(raw_id, 16)
                    except ValueError:
                        continue
                    cid_std = f"0x{val:03X}"
                    cid_ext = f"0x{val:08X}"
                    last_seen = self._last_id_wall_ms.get(cid_std) or self._last_id_wall_ms.get(cid_ext)
                    if last_seen is not None and (wall_ms - last_seen) > timeout_ms:
                        evt = self._maybe_trigger_locked(
                            rule,
                            now_wall_ms=wall_ms,
                            detail=f"CAN ID {raw_id} silent for {round(wall_ms - last_seen)} ms",
                            stream_time_ms=stream_time_ms,
                            can_id=raw_id,
                        )
                        if evt:
                            triggered.append(evt)

                elif rule.rule_type == "SIGNAL_TIMEOUT":
                    sig_name = str(rule.params.get("signal_name", "")).strip()
                    if not sig_name:
                        continue
                    last_seen = self._last_sig_wall_ms.get(sig_name)
                    if last_seen is not None and (wall_ms - last_seen) > timeout_ms:
                        evt = self._maybe_trigger_locked(
                            rule,
                            now_wall_ms=wall_ms,
                            detail=f"Signal {sig_name} timed out ({round(wall_ms - last_seen)} ms)",
                            stream_time_ms=stream_time_ms,
                        )
                        if evt:
                            triggered.append(evt)

        return triggered

    def events(self, limit: int = 80) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._events)[:limit]
