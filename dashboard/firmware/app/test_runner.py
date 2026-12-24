"""Automated Test Case Manager, execution engine, and evidence recorder (V2-18 to V2-20)."""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

AssertionType = Literal[
    "MIN_FRAMES",
    "MAX_DROPPED",
    "MAX_BUS_ERRORS",
    "ID_PRESENT",
    "SIGNAL_IN_RANGE",
    "MAX_TIMING_VIOLATIONS",
    "BUS_STATE_IS",
]


def _eval_assertion(
    assertion: dict[str, Any],
    snapshot: dict[str, Any],
) -> tuple[bool, dict[str, Any]]:
    atype = str(assertion.get("type", ""))
    stats = snapshot.get("stats", {})
    bus = snapshot.get("bus_health", {})
    timing = snapshot.get("timing", {})
    per_id = {p["can_id"].upper(): p for p in snapshot.get("per_id", [])}
    signals = snapshot.get("signals", [])

    if atype == "MIN_FRAMES":
        expected = int(assertion.get("min", 1))
        actual = int(stats.get("total_frames", 0))
        return actual >= expected, {"type": atype, "expected_min": expected, "actual": actual}

    if atype == "MAX_DROPPED":
        limit = int(assertion.get("max", 0))
        actual = int(stats.get("dropped", 0))
        return actual <= limit, {"type": atype, "max_allowed": limit, "actual": actual}

    if atype == "MAX_BUS_ERRORS":
        limit = int(assertion.get("max", 0))
        actual = int(bus.get("bus_errors", 0))
        return actual <= limit, {"type": atype, "max_allowed": limit, "actual": actual}

    if atype == "MAX_TIMING_VIOLATIONS":
        limit = int(assertion.get("max", 0))
        actual = int(timing.get("total_violations", 0))
        return actual <= limit, {"type": atype, "max_allowed": limit, "actual": actual}

    if atype == "BUS_STATE_IS":
        expected_state = str(assertion.get("state", "RUNNING")).upper()
        actual_state = str(bus.get("bus_state", "STOPPED")).upper()
        return actual_state == expected_state, {
            "type": atype,
            "expected": expected_state,
            "actual": actual_state,
        }

    if atype == "ID_PRESENT":
        raw_id = str(assertion.get("can_id", "")).strip().upper()
        if not raw_id.startswith("0X"):
            raw_id = "0X" + raw_id
        entry = per_id.get(raw_id)
        min_count = int(assertion.get("min_count", 1))
        actual_cnt = int(entry.get("count", 0)) if entry else 0
        return actual_cnt >= min_count, {
            "type": atype,
            "can_id": raw_id,
            "min_count": min_count,
            "actual_count": actual_cnt,
        }

    if atype == "SIGNAL_IN_RANGE":
        sig_q = str(assertion.get("signal_name", "")).strip()
        match = next(
            (s for s in signals if sig_q in (s.get("name"), s.get("key"))),
            None,
        )
        if match is None:
            return False, {"type": atype, "signal": sig_q, "error": "Signal not observed"}
        lo = assertion.get("min")
        hi = assertion.get("max")
        min_seen = float(match.get("min_seen", 0))
        max_seen = float(match.get("max_seen", 0))
        ok = True
        if lo is not None and min_seen < float(lo):
            ok = False
        if hi is not None and max_seen > float(hi):
            ok = False
        return ok, {
            "type": atype,
            "signal": sig_q,
            "expected_min": lo,
            "expected_max": hi,
            "observed_min": min_seen,
            "observed_max": max_seen,
        }

    return False, {"type": atype, "error": f"Unknown assertion type: {atype}"}


@dataclass
class TestCase:
    id: str
    name: str
    description: str
    assertions: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "assertions": [dict(a) for a in self.assertions],
        }


class TestCaseManager:
    """Manages reusable CAN validation test cases and records pass/fail evidence."""

    def __init__(self, load_defaults: bool = True) -> None:
        self._lock = threading.Lock()
        self._cases: dict[str, TestCase] = {}
        self._results: list[dict[str, Any]] = []
        if load_defaults:
            self._seed_defaults()

    def _seed_defaults(self) -> None:
        defaults = [
            TestCase(
                id="TC-AUTO-01",
                name="Core CAN Traffic & Zero Drops",
                description="Verify frames are captured on the active stream with zero firmware queue drops.",
                assertions=[
                    {"type": "MIN_FRAMES", "min": 10},
                    {"type": "MAX_DROPPED", "max": 0},
                    {"type": "BUS_STATE_IS", "state": "RUNNING"},
                ],
            ),
            TestCase(
                id="TC-AUTO-02",
                name="DBC Bench IDs Presence (0x123, 0x456, 0x18DAF110)",
                description="Verify all standard and extended bench DBC messages are received.",
                assertions=[
                    {"type": "ID_PRESENT", "can_id": "0x123", "min_count": 1},
                    {"type": "ID_PRESENT", "can_id": "0x456", "min_count": 1},
                    {"type": "ID_PRESENT", "can_id": "0x18DAF110", "min_count": 1},
                ],
            ),
            TestCase(
                id="TC-AUTO-03",
                name="EngineRPM Signal Bounds & Timing Integrity",
                description="Verify EngineRPM stays within [0, 8000] rpm and no timing violations occurred.",
                assertions=[
                    {"type": "SIGNAL_IN_RANGE", "signal_name": "EngineRPM", "min": 0, "max": 8000},
                    {"type": "MAX_TIMING_VIOLATIONS", "max": 0},
                    {"type": "MAX_BUS_ERRORS", "max": 0},
                ],
            ),
        ]
        for tc in defaults:
            self._cases[tc.id] = tc

    def list_cases(self) -> list[dict[str, Any]]:
        with self._lock:
            return [tc.to_dict() for tc in self._cases.values()]

    def add_case(
        self,
        *,
        name: str,
        description: str = "",
        assertions: list[dict[str, Any]],
        case_id: str | None = None,
    ) -> dict[str, Any]:
        cid = (case_id or f"TC-{uuid.uuid4().hex[:6].upper()}").strip()
        tc = TestCase(
            id=cid,
            name=name.strip() or cid,
            description=description.strip(),
            assertions=list(assertions),
        )
        with self._lock:
            self._cases[cid] = tc
            return tc.to_dict()

    def delete_case(self, case_id: str) -> bool:
        with self._lock:
            return self._cases.pop(case_id, None) is not None

    def run_all(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        """Execute all configured test cases against the current unified snapshot."""
        with self._lock:
            cases = list(self._cases.values())

        executed_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        runs: list[dict[str, Any]] = []
        passed_count = 0

        for tc in cases:
            assertion_evidence: list[dict[str, Any]] = []
            all_ok = len(tc.assertions) > 0
            for a in tc.assertions:
                ok, ev = _eval_assertion(a, snapshot)
                assertion_evidence.append({"passed": ok, **ev})
                if not ok:
                    all_ok = False
            if all_ok:
                passed_count += 1
            runs.append(
                {
                    "test_id": tc.id,
                    "name": tc.name,
                    "status": "PASS" if all_ok else "FAIL",
                    "executed_at": executed_at,
                    "summary": f"{sum(1 for x in assertion_evidence if x['passed'])}/{len(assertion_evidence)} assertions passed",
                    "evidence": {
                        "source_type": snapshot.get("source_type"),
                        "source": snapshot.get("source"),
                        "total_frames": snapshot.get("stats", {}).get("total_frames", 0),
                        "assertions": assertion_evidence,
                    },
                }
            )

        with self._lock:
            self._results = runs

        return {
            "executed_at": executed_at,
            "total": len(runs),
            "passed": passed_count,
            "failed": len(runs) - passed_count,
            "results": runs,
        }

    def latest_results(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._results)
