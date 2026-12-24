"""Professional HTML, PDF, and customizable report generator (V2-15 to V2-17)."""

from __future__ import annotations

import html
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


REPORT_TEMPLATES: dict[str, dict[str, Any]] = {
    "executive": {
        "id": "executive",
        "name": "Executive Summary",
        "description": "High-level session KPIs, bus health, top active IDs, and rule alerts.",
        "sections": ["summary", "bus_load", "top_ids", "errors", "events"],
    },
    "engineering": {
        "id": "engineering",
        "name": "Full Engineering Diagnostic",
        "description": "Complete technical report including DBC signal stats, timing violations, and test evidence.",
        "sections": ["summary", "bus_load", "top_ids", "signals", "errors", "events", "tests"],
    },
    "qa_validation": {
        "id": "qa_validation",
        "name": "QA & Test Validation",
        "description": "Focused on automated test case execution, pass/fail evidence, and timing/error anomalies.",
        "sections": ["summary", "tests", "errors", "events", "top_ids"],
    },
}


@dataclass(frozen=True, slots=True)
class ReportContext:
    title: str
    template_id: str
    sections: list[str]
    generated_utc: str
    snapshot: dict[str, Any]
    diagnostics: dict[str, Any]
    test_runs: list[dict[str, Any]]
    notes: str = ""


def resolve_report_sections(
    template_id: str,
    custom_sections: list[str] | None = None,
) -> list[str]:
    if custom_sections:
        valid = {"summary", "bus_load", "top_ids", "signals", "errors", "events", "tests"}
        filtered = [s for s in custom_sections if s in valid]
        if filtered:
            return filtered
    tpl = REPORT_TEMPLATES.get(template_id) or REPORT_TEMPLATES["engineering"]
    return list(tpl["sections"])


def build_report_context(
    *,
    title: str,
    template_id: str,
    custom_sections: list[str] | None,
    snapshot: dict[str, Any],
    diagnostics: dict[str, Any],
    test_runs: list[dict[str, Any]],
    notes: str = "",
) -> ReportContext:
    return ReportContext(
        title=title.strip() or "Gestell CAN Analysis Report",
        template_id=template_id if template_id in REPORT_TEMPLATES else "engineering",
        sections=resolve_report_sections(template_id, custom_sections),
        generated_utc=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        snapshot=snapshot,
        diagnostics=diagnostics,
        test_runs=test_runs,
        notes=notes.strip(),
    )


def render_html_report(ctx: ReportContext) -> str:
    """Render a self-contained interactive HTML report."""
    s = ctx.snapshot
    stats = s.get("stats", {})
    bus = s.get("bus_health", {})
    bl = s.get("bus_load", {})
    timing = s.get("timing", {})
    per_id = sorted(
        s.get("per_id", []),
        key=lambda x: x.get("count", 0),
        reverse=True,
    )
    signals = s.get("signals", [])
    events = s.get("events", [])
    transitions = ctx.diagnostics.get("transitions", [])
    contribs = {c["can_id"]: c for c in ctx.diagnostics.get("id_contributions", [])}

    parts: list[str] = []
    esc = html.escape

    if "summary" in ctx.sections:
        parts.append(
            f"""<section class="card">
  <h2>Session Summary</h2>
  <div class="kpis">
    <div><span>Source</span><b>{esc(str(s.get("source_type", "-")))} ({esc(str(s.get("source", "-")))})</b></div>
    <div><span>DBC</span><b>{esc(str((s.get("dbc") or {}).get("filename") or "None"))}</b></div>
    <div><span>Total Frames</span><b>{stats.get("total_frames", 0)}</b></div>
    <div><span>STD / EXT</span><b>{stats.get("std_frames", 0)} / {stats.get("ext_frames", 0)}</b></div>
    <div><span>Dropped / Filtered</span><b>{stats.get("dropped", 0)} / {stats.get("filtered_out", 0)}</b></div>
    <div><span>Timing Violations</span><b>{timing.get("total_violations", 0)} (missed ~{timing.get("total_missed", 0)})</b></div>
  </div>
  {f'<p class="notes"><strong>Notes:</strong> {esc(ctx.notes)}</p>' if ctx.notes else ''}
</section>"""
        )

    if "bus_load" in ctx.sections:
        cfg = s.get("config", {})
        parts.append(
            f"""<section class="card">
  <h2>Bus Load &amp; Link Summary</h2>
  <div class="kpis">
    <div><span>Bitrate</span><b>{cfg.get("bitrate", 500000)} bps</b></div>
    <div><span>CAN Mode</span><b>{esc(str(cfg.get("mode", "NORMAL")))}</b></div>
    <div><span>Est. Bus Load</span><b>{bl.get("estimated_pct", 0)}%{" (partial)" if bl.get("is_partial") else ""}</b></div>
    <div><span>Window FPS</span><b>{bl.get("window_fps", 0)} fps</b></div>
    <div><span>Throughput</span><b>{bl.get("bits_per_sec", 0)} bps</b></div>
  </div>
</section>"""
        )

    if "top_ids" in ctx.sections:
        rows_html = []
        for item in per_id[:25]:
            cid = item["can_id"]
            msg_name = (item.get("decoded") or {}).get("message_name", "-")
            a = item.get("analysis") or {}
            c = contribs.get(cid, {})
            rows_html.append(
                f"<tr><td>{esc(cid)}</td><td>{esc(msg_name)}</td><td>{item.get('count', 0)}</td>"
                f"<td>{esc(str(a.get('cadence_type', '-')))}</td>"
                f"<td>{a.get('avg_delta_ms', '-')}</td><td>{c.get('total_share_pct', 0)}%</td>"
                f"<td>{esc(str(a.get('status', 'OK')))}</td></tr>"
            )
        parts.append(
            f"""<section class="card">
  <h2>Top Active CAN IDs</h2>
  <table><thead><tr><th>CAN ID</th><th>Message</th><th>Count</th><th>Cadence</th><th>Avg Period (ms)</th><th>Bus Share</th><th>Status</th></tr></thead>
  <tbody>{''.join(rows_html) or '<tr><td colspan="7">No frames captured.</td></tr>'}</tbody></table>
</section>"""
        )

    if "signals" in ctx.sections:
        sig_rows = [
            f"<tr><td>{esc(sig['message_name'])}</td><td>{esc(sig['name'])}</td>"
            f"<td>{esc(str(sig['display_value']))}</td><td>{sig['min_seen']}</td>"
            f"<td>{sig['avg_seen']}</td><td>{sig['max_seen']}</td><td>{esc(sig['unit'])}</td><td>{sig['count']}</td></tr>"
            for sig in signals
        ]
        parts.append(
            f"""<section class="card">
  <h2>Decoded Signal Statistics</h2>
  <table><thead><tr><th>Message</th><th>Signal</th><th>Last</th><th>Min</th><th>Avg</th><th>Max</th><th>Unit</th><th>Samples</th></tr></thead>
  <tbody>{''.join(sig_rows) or '<tr><td colspan="8">No DBC signals decoded.</td></tr>'}</tbody></table>
</section>"""
        )

    if "errors" in ctx.sections:
        trans_rows = [
            f"<tr><td>{t['t_ms']}</td><td>{esc(t['from_state'])} &rarr; {esc(t['to_state'])}</td>"
            f"<td>{t['tec']}</td><td>{t['rec']}</td><td>{t['bus_errors']}</td></tr>"
            for t in transitions
        ]
        parts.append(
            f"""<section class="card">
  <h2>Bus Health &amp; Error Summary</h2>
  <div class="kpis" style="margin-bottom:12px">
    <div><span>Current State</span><b>{esc(str(bus.get("bus_state", "STOPPED")))}</b></div>
    <div><span>TEC / REC</span><b>{bus.get("tx_error_counter", 0)} / {bus.get("rx_error_counter", 0)}</b></div>
    <div><span>Bus Errors</span><b>{bus.get("bus_errors", 0)}</b></div>
    <div><span>RX Missed / Overrun</span><b>{bus.get("rx_missed", 0)} / {bus.get("rx_overrun", 0)}</b></div>
  </div>
  <table><thead><tr><th>Time (ms)</th><th>Transition</th><th>TEC</th><th>REC</th><th>Bus Errors</th></tr></thead>
  <tbody>{''.join(trans_rows) or '<tr><td colspan="5">No state transitions recorded.</td></tr>'}</tbody></table>
</section>"""
        )

    if "events" in ctx.sections:
        ev_rows = [
            f"<tr><td>{ev.get('stream_time_ms', 0)}</td><td>{esc(ev.get('category', '-'))}</td>"
            f"<td><span class='sev {esc(ev.get('severity', 'INFO'))}'>{esc(ev.get('severity', 'INFO'))}</span></td>"
            f"<td>{esc(ev.get('title', '-'))}</td><td>{esc(ev.get('detail', '-'))}</td></tr>"
            for ev in events[:60]
        ]
        parts.append(
            f"""<section class="card">
  <h2>Rule Alerts &amp; Event Markers</h2>
  <table><thead><tr><th>Stream (ms)</th><th>Category</th><th>Severity</th><th>Title</th><th>Detail</th></tr></thead>
  <tbody>{''.join(ev_rows) or '<tr><td colspan="5">No alerts or markers recorded.</td></tr>'}</tbody></table>
</section>"""
        )

    if "tests" in ctx.sections:
        test_rows = []
        for run in ctx.test_runs:
            ev_json = esc(json.dumps(run.get("evidence", {}), ensure_ascii=False))
            test_rows.append(
                f"<tr><td>{esc(run.get('test_id', '-'))}</td><td>{esc(run.get('name', '-'))}</td>"
                f"<td><span class='sev {esc(run.get('status', 'INFO'))}'>{esc(run.get('status', '-'))}</span></td>"
                f"<td>{esc(run.get('summary', '-'))}</td><td><code>{ev_json}</code></td></tr>"
            )
        parts.append(
            f"""<section class="card">
  <h2>Automated Test Results &amp; Evidence</h2>
  <table><thead><tr><th>ID</th><th>Test Case</th><th>Result</th><th>Summary</th><th>Evidence</th></tr></thead>
  <tbody>{''.join(test_rows) or '<tr><td colspan="5">No test cases executed yet.</td></tr>'}</tbody></table>
</section>"""
        )

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{esc(ctx.title)}</title>
<style>
  body{{margin:0;padding:24px;font:14px/1.55 system-ui,-apple-system,sans-serif;background:#eef1f7;color:#0b1640}}
  .wrap{{max-width:1100px;margin:0 auto}}
  header{{background:#0b1640;color:#fff;padding:20px 24px;border-radius:12px;border-bottom:4px solid #2450e6;margin-bottom:18px}}
  header h1{{margin:0 0 4px;font-size:22px}} header small{{color:#9aa5cf}}
  .card{{background:#fff;border:1px solid #d8ddea;border-radius:12px;padding:18px;margin-bottom:16px}}
  .card h2{{margin:0 0 12px;font-size:16px;border-bottom:1px solid #eef1f7;padding-bottom:6px}}
  .kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px}}
  .kpis>div{{background:#f6f8fc;border:1px solid #e2e7f2;border-radius:8px;padding:10px 12px}}
  .kpis span{{display:block;font-size:11px;color:#5b6485}} .kpis b{{font:600 15px ui-monospace,monospace}}
  table{{width:100%;border-collapse:collapse;font:13px ui-monospace,monospace}}
  th{{text-align:left;font-family:system-ui,sans-serif;font-size:12px;color:#5b6485;border-bottom:2px solid #d8ddea;padding:7px 8px}}
  td{{padding:7px 8px;border-bottom:1px solid #eef1f7;vertical-align:top}}
  code{{font-size:11px;word-break:break-all;color:#334155}}
  .sev{{padding:2px 7px;border-radius:4px;font-weight:600;font-size:11px}}
  .sev.PASS,.sev.INFO{{background:#dcfce7;color:#166534}}
  .sev.WARN{{background:#fef3c7;color:#92400e}}
  .sev.FAIL,.sev.CRITICAL{{background:#fee2e2;color:#991b1b}}
  .notes{{margin:12px 0 0;padding:10px 12px;background:#f8fafc;border-left:3px solid #2450e6}}
  @media print{{body{{background:#fff;padding:0}} .card{{break-inside:avoid}}}}
</style></head><body><div class="wrap">
<header><h1>{esc(ctx.title)}</h1><small>Template: {esc(ctx.template_id)} · Generated: {esc(ctx.generated_utc)}</small></header>
{''.join(parts)}
</div></body></html>"""


def _pdf_escape(text: str) -> str:
    ascii_safe = text.encode("latin-1", "replace").decode("latin-1")
    return ascii_safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def render_pdf_report(ctx: ReportContext) -> bytes:
    """Render a valid multi-page PDF 1.4 report using pure Python (zero native deps)."""
    lines: list[tuple[str, bool]] = [
        (ctx.title, True),
        (f"Template: {ctx.template_id} | Generated: {ctx.generated_utc}", False),
        ("", False),
    ]
    if ctx.notes:
        lines.append((f"Notes: {ctx.notes}", False))
        lines.append(("", False))

    s = ctx.snapshot
    stats = s.get("stats", {})
    bus = s.get("bus_health", {})
    bl = s.get("bus_load", {})
    timing = s.get("timing", {})

    if "summary" in ctx.sections:
        lines.append(("== Session Summary ==", True))
        lines.append((f"Source: {s.get('source_type', '-')} ({s.get('source', '-')})", False))
        lines.append((f"DBC: {(s.get('dbc') or {}).get('filename') or 'None'}", False))
        lines.append((f"Frames: {stats.get('total_frames', 0)} (STD={stats.get('std_frames', 0)}, EXT={stats.get('ext_frames', 0)})", False))
        lines.append((f"Dropped: {stats.get('dropped', 0)} | Filtered: {stats.get('filtered_out', 0)} | Timing Violations: {timing.get('total_violations', 0)}", False))
        lines.append(("", False))

    if "bus_load" in ctx.sections:
        cfg = s.get("config", {})
        lines.append(("== Bus Load & Link ==", True))
        lines.append((f"Bitrate: {cfg.get('bitrate', 500000)} bps | Mode: {cfg.get('mode', 'NORMAL')}", False))
        lines.append((f"Estimated Bus Load: {bl.get('estimated_pct', 0)}% | Window FPS: {bl.get('window_fps', 0)} | {bl.get('bits_per_sec', 0)} bps", False))
        lines.append(("", False))

    if "top_ids" in ctx.sections:
        lines.append(("== Top Active CAN IDs ==", True))
        contribs = {c["can_id"]: c for c in ctx.diagnostics.get("id_contributions", [])}
        for item in sorted(s.get("per_id", []), key=lambda x: x.get("count", 0), reverse=True)[:15]:
            cid = item["can_id"]
            msg = (item.get("decoded") or {}).get("message_name", "-")
            a = item.get("analysis") or {}
            share = contribs.get(cid, {}).get("total_share_pct", 0)
            lines.append((f"{cid:10s} {msg[:18]:18s} cnt={item.get('count', 0):<6d} avg={str(a.get('avg_delta_ms', '-')):>6s}ms share={share}% [{a.get('status', 'OK')}]", False))
        lines.append(("", False))

    if "signals" in ctx.sections:
        lines.append(("== Signal Statistics ==", True))
        for sig in s.get("signals", [])[:25]:
            lines.append((f"{sig['message_name']}.{sig['name']}: last={sig['display_value']} | min={sig['min_seen']} avg={sig['avg_seen']} max={sig['max_seen']} ({sig['count']})", False))
        lines.append(("", False))

    if "errors" in ctx.sections:
        lines.append(("== Bus Health & Errors ==", True))
        lines.append((f"State: {bus.get('bus_state', 'STOPPED')} | TEC={bus.get('tx_error_counter', 0)} REC={bus.get('rx_error_counter', 0)} BusErr={bus.get('bus_errors', 0)}", False))
        for tr in ctx.diagnostics.get("transitions", [])[:10]:
            lines.append((f"  {tr['t_ms']} ms: {tr['from_state']} -> {tr['to_state']} (TEC={tr['tec']} REC={tr['rec']})", False))
        lines.append(("", False))

    if "events" in ctx.sections:
        lines.append(("== Alerts & Event Markers ==", True))
        for ev in s.get("events", [])[:20]:
            lines.append((f"  [{ev.get('severity')}] {ev.get('stream_time_ms')}ms {ev.get('title')}: {ev.get('detail')}", False))
        lines.append(("", False))

    if "tests" in ctx.sections:
        lines.append(("== Automated Test Results ==", True))
        for run in ctx.test_runs:
            lines.append((f"  [{run.get('status')}] {run.get('test_id')} {run.get('name')}: {run.get('summary')}", False))

    # Paginate into 46 lines per A4/Letter page
    per_page = 46
    pages: list[list[tuple[str, bool]]] = [
        lines[i : i + per_page] for i in range(0, max(1, len(lines)), per_page)
    ]

    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    font_regular_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")
    font_bold_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold >>")

    page_ids: list[int] = []
    pages_placeholder_idx = len(objects)
    objects.append(b"")  # reserve object id for /Pages
    pages_obj_id = pages_placeholder_idx + 1

    for page_lines in pages:
        cmds: list[str] = ["BT", "/F2 11 Tf", "40 760 Td", "15 TL"]
        for text, is_bold in page_lines:
            font_tag = "/F2 10 Tf" if is_bold else "/F1 8.5 Tf"
            cmds.append(font_tag)
            cmds.append(f"({_pdf_escape(text[:98])}) Tj T*")
        cmds.append("ET")
        stream_bytes = "\n".join(cmds).encode("latin-1", "replace")
        content_id = add_obj(
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )
        page_id = add_obj(
            (
                f"<< /Type /Page /Parent {pages_obj_id} 0 R "
                f"/MediaBox [0 0 612 792] "
                f"/Resources << /Font << /F1 {font_regular_id} 0 R /F2 {font_bold_id} 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode("ascii")
        )
        page_ids.append(page_id)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[pages_placeholder_idx] = (
        f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")
    )
    catalog_id = add_obj(f"<< /Type /Catalog /Pages {pages_obj_id} 0 R >>".encode("ascii"))

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode("ascii"))
        out.extend(obj)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(out)
