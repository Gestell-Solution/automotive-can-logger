const $ = (id) => document.getElementById(id);

const SETTINGS_KEYS = [
  "bitrate",
  "mode",
  "ftype",
  "fval",
  "baud",
  "demo_rate",
  "sim_jitter_ms",
  "sim_missing_pct",
  "sim_bus_errors",
  "display_mode",
];
const DEVICE_CMD_KEYS = ["bitrate", "mode", "ftype", "fval", "baud"];
const PRESETS_KEY = "gestell_can_filter_presets_v1";

let serverState = null;
let dbcCatalog = null;
let paused = false;
let formDirty = false;
let viewMode = "physical"; // "physical" | "raw"
let ws = null;
let reconnectTimer = null;
let selectedFrame = null;
let followSelectedId = false;
let compareFrameA = null;
let historySearchFrames = null;
let activeInspTab = "overview";

// Graphs state (Stage 3)
const GRAPH_COLORS = ["#2450e6", "#0f8a5f", "#d97706", "#c0283c", "#7c3aed", "#0891b2"];
let graphWindowS = 30;
let graphSelectedSignals = [];
let graphData = null;
let graphPollTimer = null;
let sigZoom = { startRatio: 0, endRatio: 1, dragging: false, dragX: 0, cursorX: null };
let busCursorX = null;

function escapeHtml(text) {
  return String(text)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

async function apiJson(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(body.detail || `Request failed (${res.status})`);
  }
  return body;
}

function setBanner(title, body, variant = "demo", actionMsg = null) {
  const banner = $("banner");
  banner.className = "note" + (variant === "live" ? " live-device" : variant === "err" ? " err" : "");
  $("banner-title").textContent = title;
  $("banner-body").textContent = body;
  if (actionMsg !== null) {
    $("msg").textContent = actionMsg ? " " + actionMsg : "";
  }
}

function formatSignalSummary(decoded, mode) {
  if (!decoded || !decoded.signals || !decoded.signals.length) return "";
  const chips = decoded.signals.slice(0, 4).map((s) => {
    const val = mode === "raw" ? s.raw_value : s.display_value;
    return `<span class="sig-chip"><span>${escapeHtml(s.name)}</span><b>${escapeHtml(val)}</b></span>`;
  });
  const extra = decoded.signals.length > 4 ? `<span class="hint">+${decoded.signals.length - 4}</span>` : "";
  return `<div class="sig-inline"><strong>${escapeHtml(decoded.message_name)}</strong> ${chips.join("")}${extra}</div>`;
}

function getFilterCriteria() {
  return {
    can_id: $("find").value.trim(),
    id_type: $("af-id-type").value,
    change_mode: $("af-change").value,
    payload_pattern: $("af-payload").value.trim(),
    signal_name: $("af-sig-name").value.trim(),
    signal_op: $("af-sig-op").value,
    signal_value: $("af-sig-val").value.trim(),
    time_min_ms: $("af-tmin").value.trim(),
    time_max_ms: $("af-tmax").value.trim(),
  };
}

function matchPayloadPattern(bytesList, pattern) {
  const tokens = pattern.replaceAll(",", " ").trim().split(/\s+/).filter(Boolean);
  if (!tokens.length) return true;
  if (tokens.length > bytesList.length) return false;
  for (let start = 0; start <= bytesList.length - tokens.length; start++) {
    let ok = true;
    for (let off = 0; off < tokens.length; off++) {
      const tok = tokens[off].toUpperCase();
      if (tok === "??" || tok === "*" || tok === "XX") continue;
      const expected = parseInt(tok, 16);
      if (Number.isNaN(expected) || bytesList[start + off] !== expected) {
        ok = false;
        break;
      }
    }
    if (ok) return true;
  }
  return false;
}

function matchesFilterClient(frame, c) {
  const idQ = c.can_id.toUpperCase().replace(/^0X/, "");
  if (idQ && !frame.can_id.toUpperCase().replace(/^0X/, "").includes(idQ)) return false;
  if (c.id_type !== "ALL" && frame.id_type !== c.id_type) return false;
  const changed = (frame.changed || []).some(Boolean);
  if (c.change_mode === "CHANGED" && !changed) return false;
  if (c.change_mode === "UNCHANGED" && changed) return false;
  if (c.time_min_ms !== "" && Number(frame.time_ms) < Number(c.time_min_ms)) return false;
  if (c.time_max_ms !== "" && Number(frame.time_ms) > Number(c.time_max_ms)) return false;
  if (c.payload_pattern && !matchPayloadPattern(frame.bytes || [], c.payload_pattern)) return false;

  if (c.signal_name) {
    const q = c.signal_name.toLowerCase();
    const sigs = (frame.decoded && frame.decoded.signals) || [];
    const match = sigs.find((s) => s.name.toLowerCase().includes(q));
    if (!match) return false;
    if (c.signal_value !== "") {
      if (c.signal_op === "contains") {
        if (!String(match.display_value).toLowerCase().includes(c.signal_value.toLowerCase())) return false;
      } else {
        const a = Number(match.physical_value);
        const b = Number(c.signal_value);
        if (Number.isNaN(a) || Number.isNaN(b)) return false;
        if (c.signal_op === ">" && !(a > b)) return false;
        if (c.signal_op === ">=" && !(a >= b)) return false;
        if (c.signal_op === "<" && !(a < b)) return false;
        if (c.signal_op === "<=" && !(a <= b)) return false;
        if (c.signal_op === "==" && !(a === b)) return false;
        if (c.signal_op === "!=" && !(a !== b)) return false;
      }
    }
  }
  return true;
}

function renderState(snap) {
  serverState = snap;

  // Source selector sync
  const srcSelect = $("src");
  if ([...srcSelect.options].some((o) => o.value === snap.source)) {
    srcSelect.value = snap.source;
  }

  // Connection controls & status pill
  const connBtn = $("conn");
  connBtn.textContent = snap.connected ? "Disconnect" : "Connect";
  connBtn.classList.toggle("pri", !snap.connected);

  const statusPill = $("status");
  statusPill.className = snap.connected ? "" : "off";
  const kbps = snap.config.bitrate / 1000;
  statusPill.lastChild.textContent = snap.connected
    ? `${snap.is_demo ? "Simulated stream" : snap.source}, ${kbps} kbit/s`
    : "Disconnected";

  // Sync display mode from backend config if changed
  if (!formDirty && snap.config.display_mode && snap.config.display_mode !== viewMode) {
    viewMode = snap.config.display_mode;
  }

  // DBC Pill
  const dbcInfo = snap.dbc || { loaded: false };
  $("dbc-pill").textContent = dbcInfo.loaded
    ? `DBC: ${dbcInfo.filename} (${dbcInfo.message_count} msgs)`
    : "DBC: none";
  $("dbc-status").textContent = dbcInfo.loaded
    ? `Loaded ${dbcInfo.filename} — ${dbcInfo.message_count} messages, ${dbcInfo.signal_count} signals`
    : "No DBC loaded. Showing raw CAN frames.";
  $("dbc-msg-count").textContent = dbcInfo.message_count || 0;
  $("dbc-sig-count").textContent = dbcInfo.signal_count || 0;
  $("dbc-active-sigs").textContent = (snap.signals || []).length;
  $("dbc-view-mode").textContent =
    viewMode === "both" ? "Both (Phys + Raw)" : viewMode === "physical" ? "Physical" : "Raw";

  // Banner
  if (snap.protocol_error) {
    setBanner("Protocol rejected.", snap.protocol_error, "err");
  } else if (["CSV", "ASC", "BLF"].includes(snap.source_type)) {
    const modeLabel = snap.playback && snap.playback.offline_instant
      ? `Offline ${snap.source_type} analysis.`
      : `${snap.source_type} playback.`;
    setBanner(modeLabel, snap.status_message || "Replaying recorded CAN frames through the unified pipeline.", "live");
  } else if (snap.is_demo) {
    setBanner(
      "Demo data.",
      "DBC-driven simulated traffic. Nothing here comes from a real vehicle or hardware.",
      "demo"
    );
  } else {
    const fw = snap.device_info
      ? `FW ${snap.device_info.firmware_version} (v${snap.device_info.protocol_version})`
      : "Awaiting Info (I) record";
    setBanner("Live device.", `${snap.source} @ ${snap.config.baud} baud — ${fw}.`, "live");
  }

  // Playback transport bar
  const pbBar = $("playback-bar");
  if (snap.playback && snap.playback.active) {
    const pb = snap.playback;
    pbBar.hidden = false;
    $("pb-mode-tag").textContent = pb.offline_instant ? `OFFLINE ${pb.source_type || "CSV"}` : `${pb.source_type || "CSV"} PLAYBACK`;
    $("pb-file").textContent = pb.filename;
    $("pb-progress").textContent =
      `${pb.cursor} / ${pb.total_frames} (${pb.progress_pct}%) · ${pb.current_ms ?? 0} / ${pb.duration_ms ?? 0} ms`;
    const seekEl = $("pb-seek");
    seekEl.max = String(pb.total_frames);
    if (document.activeElement !== seekEl) {
      seekEl.value = String(pb.cursor);
    }
    const isOff = Boolean(pb.offline_instant);
    $("pb-toggle").hidden = isOff;
    $("pb-step-back").hidden = isOff;
    $("pb-step-next").hidden = isOff;
    $("pb-loop").hidden = isOff;
    $("pb-speed").hidden = isOff;
    $("pb-restart").hidden = isOff;
    $("pb-jump-ms").hidden = isOff;
    $("pb-jump-btn").hidden = isOff;
    seekEl.hidden = isOff;
    $("pb-toggle").textContent = pb.paused || pb.finished ? "Play" : "Pause";
    $("pb-loop").setAttribute("aria-pressed", String(Boolean(pb.loop)));
    if (!$("pb-speed").matches(":focus")) {
      $("pb-speed").value = String(pb.speed);
    }
  } else {
    pbBar.hidden = true;
  }

  // Segmented toggles
  document.querySelectorAll("[data-m]").forEach((btn) => {
    btn.setAttribute("aria-pressed", String(btn.dataset.m === snap.config.mode));
  });
  document.querySelectorAll("[data-view]").forEach((btn) => {
    btn.setAttribute("aria-pressed", String(btn.dataset.view === viewMode));
  });
  $("frames-data-col").textContent =
    viewMode === "raw" || !dbcInfo.loaded
      ? "Data (Hex)"
      : viewMode === "both"
        ? "Decoded Signals + Raw Hex"
        : "Decoded Signals / Data";

  // Record CSV button
  const recBtn = $("rec");
  recBtn.classList.toggle("live", snap.recording.active);
  recBtn.textContent = snap.recording.active ? "Stop recording" : "Record CSV";
  const recBadge = $("rec-file");
  if (snap.recording.active && snap.recording.filename) {
    recBadge.hidden = false;
    recBadge.textContent = `Writing: ${snap.recording.filename}`;
  } else {
    recBadge.hidden = true;
    recBadge.textContent = "";
  }

  // Serial link load meter
  const pct = snap.serial_load.percent;
  $("bar").style.width = `${Math.min(pct, 100)}%`;
  $("bar").style.background = snap.serial_load.overloaded
    ? "var(--bad)"
    : pct >= 70
      ? "var(--warn)"
      : "var(--acc)";
  $("load").textContent =
    `${pct}% of about ${snap.serial_load.capacity_fps} frames/s` +
    (snap.serial_load.overloaded ? " (full, frames are dropping)" : "");

  if (snap.bus_load) {
    const bl = snap.bus_load;
    $("bus-load-inline").textContent = `Est. Bus Load: ${bl.estimated_pct}%${bl.is_partial ? " (partial)" : ""}`;
  }

  // Stats
  $("tot").textContent = snap.stats.total_frames;
  $("fps").textContent = snap.stats.frames_per_second;
  $("drop").textContent = snap.stats.dropped;
  $("drop").style.color = snap.stats.dropped ? "var(--bad)" : "";
  $("filt").textContent = snap.stats.filtered_out;
  const violCount = (snap.timing && snap.timing.total_violations) || 0;
  $("viol").textContent = violCount;
  $("viol").style.color = violCount ? "var(--warn)" : "";
  $("csv").textContent = snap.recording.rows;

  // Bus health & info
  const busState = snap.bus_health.bus_state;
  $("state").textContent = busState;
  $("state").style.color =
    busState === "RUNNING"
      ? "var(--ok)"
      : busState === "BUS_OFF"
        ? "var(--bad)"
        : busState === "RECOVERING"
          ? "var(--warn)"
          : "var(--mute)";
  $("tec").textContent = snap.bus_health.tx_error_counter;
  $("rec-err").textContent = snap.bus_health.rx_error_counter;
  $("bus-err").textContent = snap.bus_health.bus_errors;
  $("rx-miss").textContent = snap.bus_health.rx_missed;
  $("rx-ovr").textContent = snap.bus_health.rx_overrun;

  $("info-src").textContent = snap.source_type || "-";
  $("info-proto").textContent = snap.device_info ? snap.device_info.protocol_version : "-";
  $("info-fw").textContent = snap.device_info ? snap.device_info.firmware_version : "-";
  $("info-std").textContent = snap.stats.std_frames;
  $("info-ext").textContent = snap.stats.ext_frames;
  $("parse-err").textContent = snap.parse_error_count;

  if (!formDirty) {
    syncSettingsForm(snap.config);
  }

  if (followSelectedId && selectedFrame) {
    const newer = snap.frames.find(
      (r) => r.can_id === selectedFrame.can_id && r.seq > selectedFrame.seq
    );
    if (newer) {
      selectedFrame = newer;
      renderInspector();
      if (activeInspTab === "timing") loadIdHistory(newer.can_id);
    } else {
      // Refresh timing & bit heatmap live even if no newer frame for this ID
      renderInspectorPerIdWidgets(selectedFrame);
    }
  }

  if (paused && !historySearchFrames) return;

  // Live frames table (or buffer search results)
  const sourceList = historySearchFrames || snap.frames;
  const criteria = getFilterCriteria();
  const filteredFrames = (historySearchFrames ? sourceList : sourceList.filter((r) => matchesFilterClient(r, criteria))).slice(0, 80);

  $("frames").innerHTML =
    filteredFrames
      .map((r) => {
        const isSelected = selectedFrame && r.seq === selectedFrame.seq;
        const rowClass = [
          isSelected ? "selected" : "",
          r.timing_violation ? "row-viol" : "",
        ]
          .filter(Boolean)
          .join(" ");
        const hasDecoded = r.decoded && r.decoded.signals.length;
        const payloadCell =
          viewMode !== "raw" && hasDecoded
            ? formatSignalSummary(r.decoded, "physical") +
              (viewMode === "both" ? `<div class="hint" style="margin-top:2px">${escapeHtml(r.data || "-")}</div>` : "")
            : escapeHtml(r.data || "-");
        return (
          `<tr data-seq="${r.seq}" class="${rowClass}">` +
          `<td>${Number(r.time_ms).toFixed(1)}</td>` +
          `<td>${escapeHtml(r.can_id)}</td>` +
          `<td><span class="tag ${escapeHtml(r.id_type)}">${escapeHtml(r.id_type)}</span>` +
          (r.frame_type === "RTR" ? ` <span class="tag RTR">RTR</span>` : "") +
          (r.timing_violation ? ` <span class="tag WARN">TIMING</span>` : "") +
          `</td>` +
          `<td>${r.dlc}</td>` +
          `<td>${payloadCell}</td>` +
          `</tr>`
        );
      })
      .join("") ||
    '<tr><td colspan="5">No frames match the active filters.</td></tr>';

  // By ID table with Timing & Missing Frame status
  $("per").innerHTML =
    snap.per_id
      .map((item) => {
        const bytesHtml = item.bytes
          .map((b, idx) => (item.changed[idx] ? `<mark>${escapeHtml(b)}</mark>` : escapeHtml(b)))
          .join(" ");
        const msgName = item.decoded ? escapeHtml(item.decoded.message_name) : '<span class="hint">-</span>';
        const dataOrSig =
          viewMode !== "raw" && item.decoded && item.decoded.signals.length
            ? formatSignalSummary(item.decoded, "physical") +
              (viewMode === "both" ? `<div class="hint" style="margin-top:2px">${bytesHtml || "<em>RTR</em>"}</div>` : "")
            : bytesHtml || "<em>RTR / empty</em>";
        const a = item.analysis || {};
        const cadence = a.cadence_type || "LEARNING";
        const cadenceCls = cadence === "PERIODIC" ? "OK" : cadence === "APERIODIC" ? "WARN" : "";
        const expStr = a.expected_ms != null ? `${a.expected_ms} (${a.period_source})` : "-";
        const avgStr = a.avg_delta_ms != null ? `${a.avg_delta_ms}` : "-";
        const jitterStr = a.jitter_ms != null ? `${a.jitter_ms}` : "-";
        const contrib = item.bus_contribution || { total_share_pct: 0, window_share_pct: 0 };
        const statusCls =
          a.status === "MISSING"
            ? "BAD"
            : a.status === "TIMING_VIOLATION"
              ? "WARN"
              : "OK";
        const statusLabel =
          a.status === "MISSING"
            ? `MISSING (${a.missed_frames} missed)`
            : a.status === "TIMING_VIOLATION"
              ? `VIOLATION (${a.timing_violations})`
              : a.timing_violations > 0
                ? `OK (${a.timing_violations} past)`
                : "OK";
        return (
          `<tr data-id="${escapeHtml(item.can_id)}" title="Click to inspect latest frame for ${escapeHtml(item.can_id)}">` +
          `<td>${escapeHtml(item.can_id)}</td>` +
          `<td>${msgName}</td>` +
          `<td>${item.count}</td>` +
          `<td><span class="tag ${cadenceCls}">${escapeHtml(cadence)}</span></td>` +
          `<td>${escapeHtml(expStr)} / ${escapeHtml(avgStr)}</td>` +
          `<td>${escapeHtml(jitterStr)}</td>` +
          `<td>${contrib.window_share_pct || contrib.total_share_pct}%</td>` +
          `<td><span class="tag ${statusCls}">${escapeHtml(statusLabel)}</span></td>` +
          `<td>${Number(item.last_seen_ms).toFixed(1)}</td>` +
          `<td>${dataOrSig}</td>` +
          `</tr>`
        );
      })
      .join("") || '<tr><td colspan="10">No IDs seen yet.</td></tr>';

  // Recent Timing Violations table
  const violations = (snap.timing && snap.timing.recent_violations) || [];
  $("violations-body").innerHTML =
    violations
      .map(
        (v) =>
          `<tr>` +
          `<td>${Number(v.timestamp_ms).toFixed(1)}</td>` +
          `<td><b>${escapeHtml(v.can_id)}</b></td>` +
          `<td>${v.expected_ms}</td>` +
          `<td><span class="tag WARN">${v.actual_ms}</span></td>` +
          `<td>${v.missed_in_gap}</td>` +
          `<td>${escapeHtml(v.period_source || "-")}</td>` +
          `</tr>`
      )
      .join("") || '<tr><td colspan="6">No timing violations detected.</td></tr>';

  // Live Signals table
  const sigFilter = $("sig-find").value.trim().toLowerCase();
  const sigRows = (snap.signals || []).filter(
    (s) =>
      !sigFilter ||
      s.name.toLowerCase().includes(sigFilter) ||
      s.message_name.toLowerCase().includes(sigFilter) ||
      s.can_id.toLowerCase().includes(sigFilter)
  );
  $("signals-body").innerHTML =
    sigRows
      .map((s) => {
        const valText =
          viewMode === "raw"
            ? `${s.raw_value} (raw)`
            : viewMode === "both"
              ? `${s.display_value}  [raw: ${s.raw_value}]`
              : s.display_value;
        return (
          `<tr>` +
          `<td>${escapeHtml(s.message_name)}</td>` +
          `<td><b>${escapeHtml(s.name)}</b></td>` +
          `<td>${escapeHtml(s.can_id)}</td>` +
          `<td><b>${escapeHtml(valText)}</b></td>` +
          `<td>${escapeHtml(s.min_seen)} / ${escapeHtml(s.max_seen)} ${escapeHtml(s.unit)}</td>` +
          `<td>${s.count}</td>` +
          `<td>${Number(s.last_seen_ms).toFixed(1)}</td>` +
          `</tr>`
        );
      })
      .join("") || '<tr><td colspan="7">No decoded signals yet. Load a DBC or start stream.</td></tr>';

  renderRulesAndEvents(snap);
}

function formatRuleCondition(r) {
  const p = r.params || {};
  if (r.rule_type === "SIGNAL_THRESHOLD") return `${p.signal_name || "*"} ${p.op || ">"} ${p.threshold ?? 0}`;
  if (r.rule_type === "SIGNAL_TIMEOUT") return `Signal ${p.signal_name || "?"} > ${p.timeout_ms ?? 1000} ms`;
  if (r.rule_type === "ID_TIMEOUT") return `ID ${p.can_id || "?"} > ${p.timeout_ms ?? 1000} ms`;
  if (r.rule_type === "BUS_SILENCE") return `No frames > ${p.timeout_ms ?? 2000} ms`;
  if (r.rule_type === "UNEXPECTED_ID") return "ID not in loaded DBC";
  return "-";
}

function renderRulesAndEvents(snap) {
  const rules = snap.rules || [];
  const events = snap.events || [];
  const badge = $("events-badge");
  if (events.length > 0) {
    badge.hidden = false;
    badge.textContent = String(events.length > 99 ? "99+" : events.length);
  } else {
    badge.hidden = true;
  }

  $("rules-body").innerHTML =
    rules
      .map(
        (r) =>
          `<tr>` +
          `<td><b>${escapeHtml(r.name)}</b></td>` +
          `<td><span class="tag">${escapeHtml(r.rule_type)}</span></td>` +
          `<td><span class="tag ${escapeHtml(r.severity)}">${escapeHtml(r.severity)}</span></td>` +
          `<td>${escapeHtml(formatRuleCondition(r))}</td>` +
          `<td>${r.trigger_count}</td>` +
          `<td><div class="cap-actions">` +
          `<button type="button" class="ghost" data-rule-toggle="${escapeHtml(r.id)}">${r.enabled ? "Disable" : "Enable"}</button>` +
          `<button type="button" class="ghost" data-rule-del="${escapeHtml(r.id)}">Delete</button>` +
          `</div></td>` +
          `</tr>`
      )
      .join("") || '<tr><td colspan="6">No automation rules configured.</td></tr>';

  $("events-body").innerHTML =
    events
      .map(
        (ev) =>
          `<tr>` +
          `<td>${Number(ev.stream_time_ms || 0).toFixed(1)}</td>` +
          `<td><span class="tag">${escapeHtml(ev.category)}</span></td>` +
          `<td><span class="tag ${escapeHtml(ev.severity)}">${escapeHtml(ev.severity)}</span></td>` +
          `<td><b>${escapeHtml(ev.title)}</b></td>` +
          `<td>${escapeHtml(ev.detail)}</td>` +
          `</tr>`
      )
      .join("") || '<tr><td colspan="5">No alerts, bus transitions, or markers recorded yet.</td></tr>';
}

function renderDbcCatalog(catalog) {
  dbcCatalog = catalog;
  const tbody = $("dbc-catalog-body");
  if (!catalog || !catalog.loaded || !catalog.messages.length) {
    tbody.innerHTML = '<tr><td colspan="7">No DBC loaded.</td></tr>';
    return;
  }
  const rows = [];
  for (const m of catalog.messages) {
    for (const s of m.signals) {
      const endian = s.byte_order === "little_endian" ? "Intel (LE)" : "Motorola (BE)";
      const sign = s.is_signed ? "Signed" : "Unsigned";
      const range =
        s.minimum !== null && s.maximum !== null
          ? `[${s.minimum} .. ${s.maximum}] ${s.unit}`
          : s.unit || "-";
      let muxText = "-";
      if (s.is_multiplexer) muxText = '<span class="tag EXT">MUX M</span>';
      else if (s.multiplexer_ids && s.multiplexer_ids.length)
        muxText = `<span class="tag">m${s.multiplexer_ids.join(",")}</span>`;
      const choiceCount = Object.keys(s.choices || {}).length;
      if (choiceCount > 0) muxText += ` ${choiceCount} enums`;

      rows.push(
        `<tr>` +
          `<td><b>${escapeHtml(m.name)}</b> (${escapeHtml(m.can_id)})</td>` +
          `<td>${escapeHtml(s.name)}</td>` +
          `<td>${s.start_bit} | ${s.length}b</td>` +
          `<td>${endian} · ${sign}</td>` +
          `<td>×${s.scale}, +${s.offset}</td>` +
          `<td>${escapeHtml(range)}</td>` +
          `<td>${muxText}</td>` +
          `</tr>`
      );
    }
  }
  tbody.innerHTML = rows.join("") || '<tr><td colspan="7">DBC contains no signals.</td></tr>';
}

function formatBitsGrouped(num, width) {
  const bin = (num >>> 0).toString(2).padStart(width, "0");
  return bin.replace(/(.{4})(?=.)/g, "$1 ");
}

function selectFrame(frame) {
  selectedFrame = frame;
  renderInspector();
  loadIdHistory(frame.can_id);
  if (serverState) {
    document.querySelectorAll("#frames tr[data-seq]").forEach((tr) => {
      tr.classList.toggle("selected", Number(tr.dataset.seq) === frame.seq);
    });
  }
}

function closeInspector() {
  selectedFrame = null;
  followSelectedId = false;
  $("insp-follow").setAttribute("aria-pressed", "false");
  $("inspector").hidden = true;
  $("live-split").classList.remove("has-inspector");
  document.querySelectorAll("#frames tr.selected").forEach((tr) => tr.classList.remove("selected"));
}

function renderInspectorPerIdWidgets(f) {
  if (!serverState || !f) return;
  const perEntry = (serverState.per_id || []).find((p) => p.can_id === f.can_id);
  const a = perEntry && perEntry.analysis ? perEntry.analysis : null;

  if (!a) {
    $("insp-timing-kv").innerHTML = '<div><span>Status</span><b>No timing stats yet</b></div>';
    $("insp-bit-grid").innerHTML = "";
    return;
  }

  const expText = a.expected_ms != null ? `${a.expected_ms} ms (${a.period_source})` : "Not learned yet";
  const rangeText =
    a.min_delta_ms != null
      ? `${a.min_delta_ms} / ${a.avg_delta_ms} / ${a.max_delta_ms} ms`
      : "-";
  const violText = `${a.timing_violations} viol · ${a.missed_frames} missed`;
  $("insp-timing-kv").innerHTML =
    `<div><span>Expected Period</span><b>${escapeHtml(expText)}</b></div>` +
    `<div><span>Min / Avg / Max</span><b>${escapeHtml(rangeText)}</b></div>` +
    `<div><span>Jitter / Silence</span><b>${a.jitter_ms ?? "-"} ms / ${a.silence_ms} ms</b></div>` +
    `<div><span>Timing Status</span><b>${escapeHtml(a.status)} (${escapeHtml(violText)})</b></div>`;

  // Bit-level heatmap (B0..B7, bit 7..0)
  const bitCounts = a.bit_change_counts || [];
  const byteCounts = a.byte_change_counts || [];
  const dlc = Math.max(1, f.dlc || 0);
  let maxCount = 1;
  for (let i = 0; i < dlc; i++) {
    for (let bit = 0; bit < 8; bit++) {
      const c = (bitCounts[i] && bitCounts[i][bit]) || 0;
      if (c > maxCount) maxCount = c;
    }
  }
  const rowsHtml = [
    '<div class="bit-row bit-hdr"><span></span><span>b7</span><span>b6</span><span>b5</span><span>b4</span><span>b3</span><span>b2</span><span>b1</span><span>b0</span><span>Δ</span></div>',
  ];
  for (let i = 0; i < dlc; i++) {
    const cells = [];
    for (let bit = 7; bit >= 0; bit--) {
      const c = (bitCounts[i] && bitCounts[i][bit]) || 0;
      let cls = "bit-cell";
      if (c > 0) {
        const ratio = c / maxCount;
        cls += ratio >= 0.66 ? " hot-3" : ratio >= 0.25 ? " hot-2" : " hot-1";
      }
      cells.push(`<span class="${cls}" title="Byte ${i} bit ${bit}: changed ${c} times"></span>`);
    }
    const bChanges = byteCounts[i] || 0;
    rowsHtml.push(`<div class="bit-row"><span>B${i}</span>${cells.join("")}<span>${bChanges}×</span></div>`);
  }
  $("insp-bit-grid").innerHTML = rowsHtml.join("");
}

async function loadIdHistory(canId) {
  try {
    const data = await apiJson(`/api/ids/${encodeURIComponent(canId)}/history?limit=12`);
    const tbody = $("insp-history-body");
    tbody.innerHTML = (data.history || [])
      .map((h) => {
        const dtStr = h.delta_us != null ? `${(h.delta_us / 1000).toFixed(2)} ms` : "-";
        const isSel = selectedFrame && selectedFrame.seq === h.seq;
        return (
          `<tr data-seq="${h.seq}" class="${isSel ? "selected" : ""}">` +
          `<td>${Number(h.time_ms).toFixed(1)}</td>` +
          `<td>${dtStr}</td>` +
          `<td>${escapeHtml(h.data || "-")}</td>` +
          `</tr>`
        );
      })
      .join("") || '<tr><td colspan="3">No history yet.</td></tr>';
  } catch {
    // Ignore transient clear races
  }
}

function renderInspector() {
  if (!selectedFrame) {
    closeInspector();
    return;
  }

  const f = selectedFrame;
  $("inspector").hidden = false;
  $("live-split").classList.add("has-inspector");

  $("insp-id").textContent = f.can_id;
  $("insp-tags").innerHTML =
    `<span class="tag ${escapeHtml(f.id_type)}">${escapeHtml(f.id_type)}</span>` +
    (f.frame_type === "RTR"
      ? ` <span class="tag RTR">RTR</span>`
      : ` <span class="tag">DATA</span>`) +
    (f.timing_violation ? ` <span class="tag WARN">TIMING</span>` : "");
  $("insp-msg-name").textContent = f.decoded
    ? `${f.decoded.message_name} · ${f.decoded.sender}` +
      (f.decoded.cycle_time_ms ? ` · cycle ${f.decoded.cycle_time_ms} ms` : "")
    : "No DBC definition for this ID";

  $("insp-ts").textContent = `${Number(f.time_ms).toFixed(3)} ms (${f.timestamp_us} µs)`;
  if (f.delta_us === null || f.delta_us === undefined) {
    $("insp-dt").textContent = "First seen";
  } else if (f.delta_us > 0) {
    const hz = (1_000_000 / f.delta_us).toFixed(1);
    $("insp-dt").textContent = `${(f.delta_us / 1000).toFixed(2)} ms (${hz} Hz)`;
  } else {
    $("insp-dt").textContent = "0.00 ms";
  }

  const idInt = f.can_id_int ?? parseInt(f.can_id, 16);
  $("insp-dec").textContent = `${idInt} (${f.id_type === "EXT" ? "29-bit" : "11-bit"})`;
  $("insp-dlc").textContent = `${f.dlc} bytes · #${f.id_count ?? "-"}`;
  $("insp-id-bin").textContent = formatBitsGrouped(idInt, f.id_type === "EXT" ? 29 : 11);

  $("insp-cmp-b").disabled = !compareFrameA || compareFrameA.seq === f.seq;
  $("insp-set-a").textContent = compareFrameA && compareFrameA.seq === f.seq ? "Marked A" : "Set A";

  renderInspectorPerIdWidgets(f);

  const sigWrap = $("insp-signals-wrap");
  if (f.decoded && f.decoded.signals && f.decoded.signals.length) {
    $("insp-signals").innerHTML = f.decoded.signals
      .map((s) => {
        const valPrimary = viewMode === "raw" ? `${s.raw_value}` : s.display_value;
        const valSecondary = viewMode === "raw" ? `Phys ${s.display_value}` : `Raw ${s.raw_value}`;
        const endian = s.byte_order === "little_endian" ? "LE" : "BE";
        const sign = s.is_signed ? "Signed" : "Unsigned";
        const metaTitle = `bit ${s.start_bit}|${s.length} · ${endian}/${sign} · ×${s.scale}+${s.offset}`;
        return (
          `<div class="insp-sig-card" title="${escapeHtml(metaTitle)}">` +
          `<div class="insp-sig-top"><b>${escapeHtml(s.name)}</b></div>` +
          `<div class="insp-sig-val">${escapeHtml(valPrimary)}</div>` +
          `<div class="insp-sig-meta">${escapeHtml(valSecondary)}</div>` +
          `</div>`
        );
      })
      .join("");
    sigWrap.hidden = false;
  } else {
    sigWrap.hidden = true;
  }

  const bytes = f.bytes || [];
  const changed = f.changed || [];
  $("insp-hex-pills").innerHTML =
    bytes.length
      ? bytes
          .map((val, idx) => {
            const hex = val.toString(16).toUpperCase().padStart(2, "0");
            return `<span class="hex-pill${changed[idx] ? " changed" : ""}">B${idx}: ${hex}</span>`;
          })
          .join("")
      : '<span class="hint">No payload bytes (RTR / DLC 0)</span>';
  if (f.frame_type === "RTR" || bytes.length === 0) {
    $("insp-bytes-body").innerHTML =
      `<tr><td colspan="5">${f.frame_type === "RTR" ? "Remote Transmission Request (no payload)" : "Empty payload (DLC 0)"}</td></tr>`;
  } else {
    $("insp-bytes-body").innerHTML = bytes
      .map((val, idx) => {
        const hex = val.toString(16).toUpperCase().padStart(2, "0");
        const bin = val.toString(2).padStart(8, "0").replace(/(.{4})/, "$1 ");
        const ch = val >= 32 && val <= 126 ? String.fromCharCode(val) : ".";
        const cls = changed[idx] ? ' class="byte-changed"' : "";
        return (
          `<tr${cls}>` +
          `<td>B${idx}</td>` +
          `<td>0x${hex}</td>` +
          `<td>${val}</td>` +
          `<td>${bin}</td>` +
          `<td>${escapeHtml(ch)}</td>` +
          `</tr>`
        );
      })
      .join("");
  }

  const multiWrap = $("insp-multi-wrap");
  if (f.frame_type === "DATA" && bytes.length >= 2) {
    const items = [];
    const u16le = bytes[0] | (bytes[1] << 8);
    const u16be = (bytes[0] << 8) | bytes[1];
    items.push(`<div><span>U16 Little Endian</span><b>${u16le} (0x${u16le.toString(16).toUpperCase().padStart(4, "0")})</b></div>`);
    items.push(`<div><span>U16 Big Endian</span><b>${u16be} (0x${u16be.toString(16).toUpperCase().padStart(4, "0")})</b></div>`);
    if (bytes.length >= 4) {
      const u32le = ((bytes[0] | (bytes[1] << 8) | (bytes[2] << 16) | (bytes[3] << 24)) >>> 0);
      const u32be = (((bytes[0] << 24) | (bytes[1] << 16) | (bytes[2] << 8) | bytes[3]) >>> 0);
      items.push(`<div><span>U32 Little Endian</span><b>${u32le}</b></div>`);
      items.push(`<div><span>U32 Big Endian</span><b>${u32be}</b></div>`);
    }
    $("insp-multi").innerHTML = items.join("");
    multiWrap.hidden = false;
  } else {
    multiWrap.hidden = true;
  }

  $("insp-raw").textContent =
    `F,${f.timestamp_us},${f.can_id},${f.id_type},${f.frame_type},${f.dlc},${f.data || ""}`;
}

function renderComparison(cmp) {
  $("compare-pane").hidden = false;
  $("cmp-summary").textContent =
    `Frame A (#${cmp.frame_a.seq} ${cmp.frame_a.can_id} @ ${cmp.frame_a.time_ms} ms) vs ` +
    `Frame B (#${cmp.frame_b.seq} ${cmp.frame_b.can_id} @ ${cmp.frame_b.time_ms} ms) · ` +
    `Δt = ${cmp.delta_ms} ms · ${cmp.changed_byte_count} byte(s) / ${cmp.changed_bit_count} bit(s) changed`;

  $("cmp-bytes-body").innerHTML = (cmp.byte_diffs || [])
    .map((bd) => {
      const dots = bd.bit_diffs
        .map((on, idx) => `<span class="bit-diff-dot${on ? " on" : ""}" title="bit ${7 - idx}"></span>`)
        .join("");
      return (
        `<tr class="${bd.changed ? "byte-changed" : ""}">` +
        `<td>B${bd.index}</td>` +
        `<td>${bd.a_hex}</td>` +
        `<td>${bd.b_hex}</td>` +
        `<td>${bd.xor_hex}</td>` +
        `<td><div class="bit-diff-strip">${dots}</div></td>` +
        `</tr>`
      );
    })
    .join("");

  $("cmp-signals-body").innerHTML =
    (cmp.signal_diffs || [])
      .map(
        (sd) =>
          `<tr class="${sd.changed ? "byte-changed" : ""}">` +
          `<td><b>${escapeHtml(sd.name)}</b></td>` +
          `<td>${escapeHtml(sd.a_display)}</td>` +
          `<td>${escapeHtml(sd.b_display)}</td>` +
          `<td>${sd.delta_physical !== null ? escapeHtml(sd.delta_physical) : "-"}</td>` +
          `</tr>`
      )
      .join("") || '<tr><td colspan="4">No decoded signals on these frames.</td></tr>';
}

// Filter Presets
function loadPresets() {
  try {
    return JSON.parse(localStorage.getItem(PRESETS_KEY) || "{}");
  } catch {
    return {};
  }
}

function refreshPresetDropdown() {
  const presets = loadPresets();
  const sel = $("af-preset-select");
  const cur = sel.value;
  sel.innerHTML = '<option value="">Saved presets...</option>';
  for (const name of Object.keys(presets).sort()) {
    const opt = document.createElement("option");
    opt.value = name;
    opt.textContent = name;
    sel.appendChild(opt);
  }
  if (presets[cur]) sel.value = cur;
}

function getFormValue(k) {
  const el = $(k);
  return el.type === "checkbox" ? Boolean(el.checked) : el.value;
}

function setFormValue(k, val) {
  const el = $(k);
  if (el.type === "checkbox") el.checked = Boolean(val);
  else el.value = String(val);
}

function pendingKeys() {
  if (!serverState) return [];
  return SETTINGS_KEYS.filter((k) => String(getFormValue(k)) !== String(serverState.config[k]));
}

function previewCommands() {
  const pending = pendingKeys();
  formDirty = pending.length > 0;
  const cmdLines = pending
    .filter((k) => DEVICE_CMD_KEYS.includes(k))
    .map((k) => `C,SET,${k.toUpperCase()},${getFormValue(k)}`);
  for (const simKey of ["demo_rate", "sim_jitter_ms", "sim_missing_pct", "sim_bus_errors"]) {
    if (pending.includes(simKey)) {
      cmdLines.push(`# Simulator ${simKey}: ${getFormValue(simKey)}`);
    }
  }
  if (pending.includes("display_mode")) {
    cmdLines.push(`# UI display_mode: ${getFormValue("display_mode")}`);
  }
  $("cmd").textContent = cmdLines.length ? cmdLines.join("\n") : "No changes yet.";
  $("apply").disabled = $("revert").disabled = pending.length === 0;
}

function syncSettingsForm(cfg) {
  SETTINGS_KEYS.forEach((k) => {
    if (cfg[k] !== undefined) setFormValue(k, cfg[k]);
  });
  formDirty = false;
  previewCommands();
}

async function refreshPorts() {
  try {
    const data = await apiJson("/api/ports");
    const select = $("src");
    const current = select.value;
    select.innerHTML = '<option value="sim">Simulated stream</option>';
    for (const p of data.ports) {
      const opt = document.createElement("option");
      opt.value = p.device;
      opt.textContent = p.description && p.description !== p.device
        ? `${p.device} (${p.description})`
        : p.device;
      select.appendChild(opt);
    }
    if ([...select.options].some((o) => o.value === current)) {
      select.value = current;
    }
  } catch (err) {
    $("msg").textContent = ` ${err.message}`;
  }
}

async function refreshDbcCatalog() {
  try {
    const catalog = await apiJson("/api/dbc");
    renderDbcCatalog(catalog);
  } catch (err) {
    $("msg").textContent = ` ${err.message}`;
  }
}

async function refreshCaptures() {
  try {
    const data = await apiJson("/api/captures");
    const tbody = $("captures-list");
    const selA = $("sc-file-a");
    const selB = $("sc-file-b");
    const prevA = selA.value;
    const prevB = selB.value;
    selA.innerHTML = '<option value="">Session A...</option>';
    selB.innerHTML = '<option value="">Session B...</option>';

    if (!data.captures.length) {
      tbody.innerHTML = '<tr><td colspan="6">No captures (.csv, .asc, .blf) recorded or imported yet.</td></tr>';
      return;
    }
    tbody.innerHTML = data.captures
      .map(
        (c) =>
          `<tr>` +
          `<td><b>${escapeHtml(c.filename)}</b></td>` +
          `<td><span class="tag">${escapeHtml(c.format || "CSV")}</span></td>` +
          `<td>${c.frame_count ?? 0}</td>` +
          `<td>${Number(c.duration_ms || 0).toFixed(1)} ms</td>` +
          `<td>${(c.size_bytes / 1024).toFixed(1)} KB</td>` +
          `<td><div class="cap-actions">` +
          `<button type="button" class="pri" data-cap-offline="${escapeHtml(c.filename)}">Analyze Offline</button>` +
          `<button type="button" class="ghost" data-cap-play="${escapeHtml(c.filename)}">Play</button>` +
          `<a class="link-btn" href="/api/captures/${encodeURIComponent(c.filename)}">Download</a>` +
          `<button type="button" class="ghost" data-cap-del="${escapeHtml(c.filename)}">Delete</button>` +
          `</div></td>` +
          `</tr>`
      )
      .join("");

    for (const c of data.captures) {
      const optA = document.createElement("option");
      optA.value = c.filename;
      optA.textContent = `${c.filename} (${c.frame_count} frames)`;
      selA.appendChild(optA);
      selB.appendChild(optA.cloneNode(true));
    }
    if ([...selA.options].some((o) => o.value === prevA)) selA.value = prevA;
    if ([...selB.options].some((o) => o.value === prevB)) selB.value = prevB;
  } catch (err) {
    $("msg").textContent = ` ${err.message}`;
  }
}

function connectWebSocket() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  ws = new WebSocket(`${proto}//${location.host}/ws`);
  ws.onmessage = (evt) => {
    const snap = JSON.parse(evt.data);
    renderState(snap);
  };
  ws.onclose = () => {
    $("status").className = "off";
    $("status").lastChild.textContent = "Server reconnecting...";
    clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(connectWebSocket, 1000);
  };
}

// Event handlers
SETTINGS_KEYS.forEach((k) => {
  $(k).addEventListener("input", previewCommands);
  $(k).addEventListener("change", previewCommands);
});

document.querySelectorAll("[data-m]").forEach((btn) => {
  btn.addEventListener("click", () => {
    if (!serverState || btn.dataset.m === serverState.config.mode) return;
    $("mode").value = btn.dataset.m;
    previewCommands();
    location.hash = "setup";
    $("msg").textContent =
      " Review the change, then apply it." +
      (btn.dataset.m === "LISTEN_ONLY"
        ? " With only one sender on the bench, it will get no acknowledgment and report errors."
        : "");
  });
});

document.querySelectorAll("[data-view]").forEach((btn) => {
  btn.addEventListener("click", async () => {
    viewMode = btn.dataset.view;
    $("display_mode").value = viewMode;
    if (serverState) renderState(serverState);
    if (selectedFrame) renderInspector();
    try {
      await apiJson("/api/settings", {
        method: "POST",
        body: JSON.stringify({ display_mode: viewMode }),
      });
    } catch {
      // ignore transient error
    }
  });
});

$("toggle-adv-filter").addEventListener("click", (e) => {
  const bar = $("adv-filter-bar");
  bar.hidden = !bar.hidden;
  e.target.setAttribute("aria-expanded", String(!bar.hidden));
});

["find", "af-id-type", "af-change", "af-payload", "af-sig-name", "af-sig-op", "af-sig-val", "af-tmin", "af-tmax"].forEach((id) => {
  $(id).addEventListener("input", () => {
    historySearchFrames = null;
    $("af-search-banner").hidden = true;
    if (serverState && !paused) renderState(serverState);
  });
  $(id).addEventListener("change", () => {
    historySearchFrames = null;
    $("af-search-banner").hidden = true;
    if (serverState && !paused) renderState(serverState);
  });
});

$("af-search-history").addEventListener("click", async () => {
  const c = getFilterCriteria();
  const payload = {
    ...c,
    time_min_ms: c.time_min_ms === "" ? null : Number(c.time_min_ms),
    time_max_ms: c.time_max_ms === "" ? null : Number(c.time_max_ms),
    limit: 150,
  };
  try {
    const res = await apiJson("/api/frames/search", { method: "POST", body: JSON.stringify(payload) });
    historySearchFrames = res.frames;
    $("af-search-banner").hidden = false;
    $("af-search-banner").textContent = `Showing ${res.count} matching frame(s) from the 2000-frame buffer (click Reset to return to live view).`;
    if (serverState) renderState(serverState);
  } catch (err) {
    $("msg").textContent = ` Search error: ${err.message}`;
  }
});

$("af-reset").addEventListener("click", () => {
  $("find").value = "";
  $("af-id-type").value = "ALL";
  $("af-change").value = "ALL";
  $("af-payload").value = "";
  $("af-sig-name").value = "";
  $("af-sig-op").value = ">";
  $("af-sig-val").value = "";
  $("af-tmin").value = "";
  $("af-tmax").value = "";
  historySearchFrames = null;
  $("af-search-banner").hidden = true;
  if (serverState) renderState(serverState);
});

$("af-save-preset").addEventListener("click", () => {
  const name = prompt("Preset name:");
  if (!name || !name.trim()) return;
  const presets = loadPresets();
  presets[name.trim()] = getFilterCriteria();
  localStorage.setItem(PRESETS_KEY, JSON.stringify(presets));
  refreshPresetDropdown();
  $("af-preset-select").value = name.trim();
});

$("af-preset-select").addEventListener("change", (e) => {
  const name = e.target.value;
  if (!name) return;
  const preset = loadPresets()[name];
  if (!preset) return;
  $("find").value = preset.can_id || "";
  $("af-id-type").value = preset.id_type || "ALL";
  $("af-change").value = preset.change_mode || "ALL";
  $("af-payload").value = preset.payload_pattern || "";
  $("af-sig-name").value = preset.signal_name || "";
  $("af-sig-op").value = preset.signal_op || ">";
  $("af-sig-val").value = preset.signal_value || "";
  $("af-tmin").value = preset.time_min_ms || "";
  $("af-tmax").value = preset.time_max_ms || "";
  historySearchFrames = null;
  if (serverState) renderState(serverState);
});

$("af-del-preset").addEventListener("click", () => {
  const name = $("af-preset-select").value;
  if (!name) return;
  const presets = loadPresets();
  delete presets[name];
  localStorage.setItem(PRESETS_KEY, JSON.stringify(presets));
  refreshPresetDropdown();
});

$("dbc-upload-btn").addEventListener("click", () => $("dbc-file-input").click());

$("dbc-file-input").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  try {
    const content = await file.text();
    const catalog = await apiJson("/api/dbc/upload", {
      method: "POST",
      body: JSON.stringify({ filename: file.name, content }),
    });
    renderDbcCatalog(catalog);
    $("msg").textContent = ` Loaded DBC: ${catalog.filename} (${catalog.message_count} messages).`;
  } catch (err) {
    $("msg").textContent = ` DBC error: ${err.message}`;
  } finally {
    e.target.value = "";
  }
});

$("dbc-demo-btn").addEventListener("click", async () => {
  try {
    const catalog = await apiJson("/api/dbc/demo", { method: "POST" });
    renderDbcCatalog(catalog);
    $("msg").textContent = ` Loaded demo DBC (${catalog.message_count} messages).`;
  } catch (err) {
    $("msg").textContent = ` DBC error: ${err.message}`;
  }
});

$("dbc-clear-btn").addEventListener("click", async () => {
  try {
    const catalog = await apiJson("/api/dbc/clear", { method: "POST" });
    renderDbcCatalog(catalog);
    $("msg").textContent = " Unloaded DBC.";
  } catch (err) {
    $("msg").textContent = ` DBC error: ${err.message}`;
  }
});

function arrayBufferToBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

// V1 Stage 4 + V2 Stage 1: CSV / ASC / BLF Capture Manager, Playback, Export & Session Compare
$("export-btn").addEventListener("click", async () => {
  const fmt = $("export-fmt").value;
  const c = getFilterCriteria();
  const payload = {
    format: fmt,
    ...c,
    time_min_ms: c.time_min_ms === "" ? null : Number(c.time_min_ms),
    time_max_ms: c.time_max_ms === "" ? null : Number(c.time_max_ms),
  };
  try {
    const res = await fetch("/api/frames/export", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(`Export failed (${res.status})`);
    const exportedCount = res.headers.get("X-Exported-Count") || "0";
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `can_export.${fmt}`;
    a.click();
    URL.revokeObjectURL(url);
    $("msg").textContent = ` Exported ${exportedCount} frame(s) as ${fmt.toUpperCase()}.`;
  } catch (err) {
    $("msg").textContent = ` Export error: ${err.message}`;
  }
});

$("csv-import-btn").addEventListener("click", () => $("csv-import-input").click());

$("csv-import-input").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  try {
    const isBinary = file.name.toLowerCase().endsWith(".blf");
    const body = isBinary
      ? { filename: file.name, content_b64: arrayBufferToBase64(await file.arrayBuffer()) }
      : { filename: file.name, content: await file.text() };
    const info = await apiJson("/api/captures/import", {
      method: "POST",
      body: JSON.stringify(body),
    });
    await refreshCaptures();
    $("msg").textContent = ` Imported ${info.filename} [${info.format}] (${info.frame_count} frames).`;
  } catch (err) {
    $("msg").textContent = ` Import error: ${err.message}`;
  } finally {
    e.target.value = "";
  }
});

$("captures-list").addEventListener("click", async (e) => {
  const offlineBtn = e.target.closest("[data-cap-offline]");
  const playBtn = e.target.closest("[data-cap-play]");
  const delBtn = e.target.closest("[data-cap-del]");
  try {
    if (offlineBtn) {
      const snap = await apiJson("/api/playback/start", {
        method: "POST",
        body: JSON.stringify({ filename: offlineBtn.dataset.capOffline, offline_instant: true }),
      });
      renderState(snap);
      location.hash = "live";
    } else if (playBtn) {
      const snap = await apiJson("/api/playback/start", {
        method: "POST",
        body: JSON.stringify({
          filename: playBtn.dataset.capPlay,
          speed: Number($("pb-speed").value || 1),
          offline_instant: false,
        }),
      });
      renderState(snap);
      location.hash = "live";
    } else if (delBtn) {
      await apiJson(`/api/captures/${encodeURIComponent(delBtn.dataset.capDel)}`, { method: "DELETE" });
      await refreshCaptures();
      $("msg").textContent = ` Deleted ${delBtn.dataset.capDel}.`;
    }
  } catch (err) {
    $("msg").textContent = ` Capture error: ${err.message}`;
  }
});

$("sc-run-btn").addEventListener("click", async () => {
  const fileA = $("sc-file-a").value;
  const fileB = $("sc-file-b").value;
  if (!fileA || !fileB) {
    $("msg").textContent = " Select both Session A and Session B to compare.";
    return;
  }
  try {
    const res = await apiJson(
      `/api/captures/compare?file_a=${encodeURIComponent(fileA)}&file_b=${encodeURIComponent(fileB)}`
    );
    const a = res.session_a;
    const b = res.session_b;
    $("sc-summary-cards").innerHTML =
      `<div><b>${a.frame_count} → ${b.frame_count}</b><span>Frames (A → B)</span></div>` +
      `<div><b>${a.duration_ms} → ${b.duration_ms} ms</b><span>Duration</span></div>` +
      `<div><b>${a.unique_ids} → ${b.unique_ids}</b><span>Unique IDs</span></div>` +
      `<div><b>${a.avg_fps} → ${b.avg_fps}</b><span>Avg FPS</span></div>` +
      `<div><b>${a.est_bus_load_pct}% → ${b.est_bus_load_pct}%</b><span>Est. Bus Load</span></div>`;

    $("sc-id-diffs").innerHTML =
      (res.id_diffs || [])
        .map((d) => {
          const pTag = d.presence === "BOTH" ? "OK" : d.presence === "ONLY_A" ? "WARN" : "EXT";
          const perStr =
            d.period_a_ms !== null || d.period_b_ms !== null
              ? `${d.period_a_ms ?? "-"} → ${d.period_b_ms ?? "-"}`
              : "-";
          return (
            `<tr>` +
            `<td><b>${escapeHtml(d.can_id)}</b>${d.message_name ? ` <span class="hint">${escapeHtml(d.message_name)}</span>` : ""}</td>` +
            `<td><span class="tag ${pTag}">${escapeHtml(d.presence)}</span></td>` +
            `<td>${d.count_a} → ${d.count_b} (${d.count_delta >= 0 ? "+" : ""}${d.count_delta})</td>` +
            `<td>${escapeHtml(perStr)}</td>` +
            `</tr>`
          );
        })
        .join("") || '<tr><td colspan="4">No IDs in sessions.</td></tr>';

    $("sc-sig-diffs").innerHTML =
      (res.signal_diffs || [])
        .map(
          (s) =>
            `<tr>` +
            `<td><b>${escapeHtml(s.key)}</b></td>` +
            `<td>${s.avg_a !== null ? `${s.avg_a} ${escapeHtml(s.unit)}` : "-"}</td>` +
            `<td>${s.avg_b !== null ? `${s.avg_b} ${escapeHtml(s.unit)}` : "-"}</td>` +
            `<td>${s.avg_delta !== null ? `${s.avg_delta >= 0 ? "+" : ""}${s.avg_delta}` : "-"}</td>` +
            `</tr>`
        )
        .join("") || '<tr><td colspan="4">No decoded DBC signals in sessions.</td></tr>';

    $("sc-results").hidden = false;
  } catch (err) {
    $("msg").textContent = ` Compare error: ${err.message}`;
  }
});

$("pb-toggle").addEventListener("click", async () => {
  if (!serverState || !serverState.playback) return;
  const action = serverState.playback.paused || serverState.playback.finished ? "resume" : "pause";
  const snap = await apiJson("/api/playback/control", {
    method: "POST",
    body: JSON.stringify({ action }),
  });
  renderState(snap);
});

$("pb-step-next").addEventListener("click", async () => {
  const snap = await apiJson("/api/playback/control", {
    method: "POST",
    body: JSON.stringify({ action: "step_next" }),
  });
  renderState(snap);
});

$("pb-step-back").addEventListener("click", async () => {
  const snap = await apiJson("/api/playback/control", {
    method: "POST",
    body: JSON.stringify({ action: "step_back" }),
  });
  renderState(snap);
});

$("pb-loop").addEventListener("click", async () => {
  if (!serverState || !serverState.playback) return;
  const snap = await apiJson("/api/playback/control", {
    method: "POST",
    body: JSON.stringify({ loop: !serverState.playback.loop }),
  });
  renderState(snap);
});

$("pb-jump-btn").addEventListener("click", async () => {
  const val = Number($("pb-jump-ms").value);
  if (Number.isNaN(val) || val < 0) return;
  const snap = await apiJson("/api/playback/control", {
    method: "POST",
    body: JSON.stringify({ seek_time_ms: val }),
  });
  renderState(snap);
});

$("pb-restart").addEventListener("click", async () => {
  const snap = await apiJson("/api/playback/control", {
    method: "POST",
    body: JSON.stringify({ action: "restart" }),
  });
  renderState(snap);
});

$("pb-speed").addEventListener("change", async (e) => {
  const snap = await apiJson("/api/playback/control", {
    method: "POST",
    body: JSON.stringify({ speed: Number(e.target.value) }),
  });
  renderState(snap);
});

$("pb-seek").addEventListener("change", async (e) => {
  const snap = await apiJson("/api/playback/control", {
    method: "POST",
    body: JSON.stringify({ seek_index: Number(e.target.value) }),
  });
  renderState(snap);
});

$("pb-exit").addEventListener("click", async () => {
  const snap = await apiJson("/api/disconnect", { method: "POST" });
  renderState(snap);
});

$("apply").addEventListener("click", async () => {
  const payload = {
    bitrate: Number($("bitrate").value),
    mode: $("mode").value,
    ftype: $("ftype").value,
    fval: $("fval").value,
    baud: Number($("baud").value),
    demo_rate: Number($("demo_rate").value),
    sim_jitter_ms: Number($("sim_jitter_ms").value || 0),
    sim_missing_pct: Number($("sim_missing_pct").value || 0),
    sim_bus_errors: Boolean($("sim_bus_errors").checked),
    display_mode: $("display_mode").value,
  };
  try {
    const res = await apiJson("/api/settings", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    viewMode = payload.display_mode;
    formDirty = false;
    renderState(res.state);
    $("msg").textContent = res.commands.length
      ? ` Applied (${res.commands.length} command${res.commands.length > 1 ? "s" : ""}).`
      : " Settings applied.";
  } catch (err) {
    $("msg").textContent = ` Error: ${err.message}`;
  }
});

$("revert").addEventListener("click", () => {
  if (serverState) syncSettingsForm(serverState.config);
  $("msg").textContent = " Changes discarded.";
});

$("conn").addEventListener("click", async () => {
  try {
    if (serverState && serverState.connected) {
      const snap = await apiJson("/api/disconnect", { method: "POST" });
      renderState(snap);
      $("msg").textContent = " Disconnected.";
    } else {
      const snap = await apiJson("/api/connect", {
        method: "POST",
        body: JSON.stringify({
          source: $("src").value,
          baud: Number($("baud").value),
          demo_rate: Number($("demo_rate").value),
        }),
      });
      renderState(snap);
      $("msg").textContent = "";
    }
  } catch (err) {
    $("msg").textContent = ` Connection failed: ${err.message}`;
  }
});

$("src").addEventListener("change", async () => {
  if (serverState && serverState.connected) {
    try {
      const snap = await apiJson("/api/connect", {
        method: "POST",
        body: JSON.stringify({
          source: $("src").value,
          baud: Number($("baud").value),
          demo_rate: Number($("demo_rate").value),
        }),
      });
      renderState(snap);
      $("msg").textContent = "";
    } catch (err) {
      $("msg").textContent = ` Connection failed: ${err.message}`;
    }
  }
});

$("refresh-ports").addEventListener("click", refreshPorts);
$("refresh-captures").addEventListener("click", refreshCaptures);

$("rec").addEventListener("click", async () => {
  try {
    if (serverState && serverState.recording.active) {
      const summary = await apiJson("/api/record/stop", { method: "POST" });
      $("msg").textContent = summary.filename
        ? ` Saved ${summary.filename} (${summary.rows} rows).`
        : " Recording stopped.";
      refreshCaptures();
    } else {
      const rec = await apiJson("/api/record/start", { method: "POST" });
      $("msg").textContent = ` Recording to ${rec.filename}.`;
    }
  } catch (err) {
    $("msg").textContent = ` Recording error: ${err.message}`;
  }
});

$("pause").addEventListener("click", (e) => {
  paused = !paused;
  e.target.textContent = paused ? "Resume view" : "Pause view";
  e.target.classList.toggle("paused", paused);
});

$("clear").addEventListener("click", async () => {
  closeInspector();
  compareFrameA = null;
  $("compare-pane").hidden = true;
  historySearchFrames = null;
  const snap = await apiJson("/api/clear", { method: "POST" });
  renderState(snap);
});

$("frames").addEventListener("pointerdown", async (e) => {
  const row = e.target.closest("tr[data-seq]");
  if (!row || !serverState) return;
  const seq = Number(row.dataset.seq);
  const pool = historySearchFrames || serverState.frames;
  let found = pool.find((r) => r.seq === seq);
  if (!found) {
    try {
      found = await apiJson(`/api/frames/${seq}`);
    } catch {
      return;
    }
  }
  if (found) selectFrame(found);
});

$("insp-history-body").addEventListener("pointerdown", async (e) => {
  const row = e.target.closest("tr[data-seq]");
  if (!row || !selectedFrame) return;
  const seq = Number(row.dataset.seq);
  try {
    const found = await apiJson(`/api/frames/${seq}`);
    if (found) selectFrame(found);
  } catch {
    // ignore
  }
});

$("per").addEventListener("pointerdown", (e) => {
  const row = e.target.closest("tr[data-id]");
  if (!row || !serverState) return;
  const canId = row.dataset.id;
  const found = serverState.frames.find((r) => r.can_id === canId);
  if (found) {
    selectFrame(found);
    location.hash = "live";
  }
});

document.querySelectorAll("[data-it]").forEach((btn) => {
  btn.addEventListener("click", () => {
    activeInspTab = btn.dataset.it;
    document.querySelectorAll("[data-it]").forEach((b) => {
      b.setAttribute("aria-selected", String(b.dataset.it === activeInspTab));
    });
    document.querySelectorAll("[data-ip]").forEach((p) => {
      p.hidden = p.dataset.ip !== activeInspTab;
    });
  });
});

$("sig-find").addEventListener("input", () => {
  if (serverState && !paused) renderState(serverState);
});

addEventListener("keydown", (e) => {
  if (e.key === "Escape" && selectedFrame) {
    closeInspector();
  }
});

$("insp-close").addEventListener("click", closeInspector);

$("insp-prev").addEventListener("click", async () => {
  if (!selectedFrame) return;
  const data = await apiJson(`/api/ids/${encodeURIComponent(selectedFrame.can_id)}/history?limit=50`);
  const hist = data.history || [];
  const idx = hist.findIndex((h) => h.seq === selectedFrame.seq);
  if (idx >= 0 && idx + 1 < hist.length) {
    selectFrame(hist[idx + 1]);
  } else {
    $("msg").textContent = " Reached oldest buffered frame for this ID.";
  }
});

$("insp-next").addEventListener("click", async () => {
  if (!selectedFrame) return;
  const data = await apiJson(`/api/ids/${encodeURIComponent(selectedFrame.can_id)}/history?limit=50`);
  const hist = data.history || [];
  const idx = hist.findIndex((h) => h.seq === selectedFrame.seq);
  if (idx > 0) {
    selectFrame(hist[idx - 1]);
  } else {
    $("msg").textContent = " Already at newest frame for this ID.";
  }
});

$("insp-set-a").addEventListener("click", () => {
  if (!selectedFrame) return;
  compareFrameA = selectedFrame;
  renderInspector();
  $("msg").textContent = ` Marked Frame #${selectedFrame.seq} (${selectedFrame.can_id}) as Frame A.`;
});

$("insp-cmp-b").addEventListener("click", async () => {
  if (!compareFrameA || !selectedFrame) return;
  try {
    const cmp = await apiJson(
      `/api/frames/compare?seq_a=${compareFrameA.seq}&seq_b=${selectedFrame.seq}`
    );
    renderComparison(cmp);
  } catch (err) {
    $("msg").textContent = ` Compare error: ${err.message}`;
  }
});

$("cmp-close").addEventListener("click", () => {
  $("compare-pane").hidden = true;
});

$("insp-follow").addEventListener("click", () => {
  followSelectedId = !followSelectedId;
  $("insp-follow").setAttribute("aria-pressed", String(followSelectedId));
});

$("insp-filter").addEventListener("click", () => {
  if (!selectedFrame) return;
  const cleanId = selectedFrame.can_id.replace(/^0X/i, "");
  $("find").value = $("find").value.toUpperCase() === cleanId.toUpperCase() ? "" : cleanId;
  historySearchFrames = null;
  if (serverState) renderState(serverState);
});

$("insp-copy").addEventListener("click", async () => {
  const raw = $("insp-raw").textContent;
  try {
    await navigator.clipboard.writeText(raw);
    $("msg").textContent = " Raw frame copied.";
  } catch {
    $("msg").textContent = ` ${raw}`;
  }
});

$("theme").addEventListener("click", () => {
  const root = document.documentElement;
  const isDark = root.dataset.theme
    ? root.dataset.theme === "dark"
    : matchMedia("(prefers-color-scheme:dark)").matches;
  root.dataset.theme = isDark ? "light" : "dark";
});

function route() {
  const hash = ["ids", "dbc", "graphs", "rules", "bus", "reports", "setup"].includes(location.hash.slice(1))
    ? location.hash.slice(1)
    : "live";
  document.querySelectorAll("section").forEach((s) => {
    s.hidden = s.id !== hash;
  });
  document.querySelectorAll("nav a").forEach((a) => {
    if (a.hash === "#" + hash) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  if (hash === "setup") {
    refreshCaptures();
  } else if (hash === "dbc") {
    refreshDbcCatalog();
  } else if (hash === "bus") {
    refreshDiagnostics();
  } else if (hash === "reports") {
    refreshTests();
  }
  if (hash === "graphs" || hash === "bus") {
    if (!graphPollTimer) {
      graphPollTimer = setInterval(() => {
        if (paused) return;
        if (location.hash === "#graphs") refreshGraphs();
        if (location.hash === "#bus") refreshDiagnostics();
      }, 450);
    }
    if (hash === "graphs") refreshGraphs();
  } else if (graphPollTimer) {
    clearInterval(graphPollTimer);
    graphPollTimer = null;
  }
}

// ---------- V2 Stage 2: Rules, Markers & Diagnostics Timeline ----------
$("rule-add-btn").addEventListener("click", async () => {
  const ruleType = $("rule-type").value;
  const target = $("rule-target").value.trim();
  const op = $("rule-op").value;
  const numVal = Number($("rule-val").value || 0);
  const name = $("rule-name").value.trim() || `${ruleType} ${target}`.trim();
  const severity = $("rule-sev").value;

  const params = {};
  if (ruleType === "SIGNAL_THRESHOLD") {
    params.signal_name = target;
    params.op = op;
    params.threshold = numVal;
  } else if (ruleType === "SIGNAL_TIMEOUT") {
    params.signal_name = target;
    params.timeout_ms = numVal || 1000;
  } else if (ruleType === "ID_TIMEOUT") {
    params.can_id = target;
    params.timeout_ms = numVal || 1000;
  } else if (ruleType === "BUS_SILENCE") {
    params.timeout_ms = numVal || 2000;
  } else if (ruleType === "UNEXPECTED_ID" && target) {
    params.expected_ids = target.split(",").map((x) => x.trim()).filter(Boolean);
  }

  try {
    await apiJson("/api/rules", {
      method: "POST",
      body: JSON.stringify({ name, rule_type: ruleType, severity, params }),
    });
    $("rule-name").value = "";
    const snap = await apiJson("/api/state");
    renderState(snap);
    $("msg").textContent = ` Added rule: ${name}.`;
  } catch (err) {
    $("msg").textContent = ` Rule error: ${err.message}`;
  }
});

$("rules-body").addEventListener("click", async (e) => {
  const tBtn = e.target.closest("[data-rule-toggle]");
  const dBtn = e.target.closest("[data-rule-del]");
  try {
    if (tBtn) {
      await apiJson(`/api/rules/${encodeURIComponent(tBtn.dataset.ruleToggle)}/toggle`, { method: "POST" });
    } else if (dBtn) {
      await apiJson(`/api/rules/${encodeURIComponent(dBtn.dataset.ruleDel)}`, { method: "DELETE" });
    } else {
      return;
    }
    renderState(await apiJson("/api/state"));
  } catch (err) {
    $("msg").textContent = ` Rule error: ${err.message}`;
  }
});

$("marker-add-btn").addEventListener("click", async () => {
  const label = $("marker-label").value.trim();
  if (!label) return;
  try {
    await apiJson("/api/events/marker", {
      method: "POST",
      body: JSON.stringify({ label, severity: "INFO" }),
    });
    $("marker-label").value = "";
    renderState(await apiJson("/api/state"));
  } catch (err) {
    $("msg").textContent = ` Marker error: ${err.message}`;
  }
});

$("events-clear-btn").addEventListener("click", async () => {
  await apiJson("/api/events/clear", { method: "POST" });
  renderState(await apiJson("/api/state"));
});

function drawErrorTimeline(data) {
  const canvas = $("err-canvas");
  if (!canvas) return;
  const { ctx, w, h } = prepCanvas(canvas);
  const theme = getCanvasTheme();
  ctx.clearRect(0, 0, w, h);

  const pts = (data && data.series) || [];
  const pad = { l: 40, r: 14, t: 14, b: 22 };
  const pw = w - pad.l - pad.r;
  const ph = h - pad.t - pad.b;

  if (!pts.length) {
    ctx.fillStyle = theme.mute;
    ctx.font = "13px Poppins, sans-serif";
    ctx.fillText("Waiting for device status samples...", pad.l, h / 2);
    return;
  }

  let maxY = 10;
  for (const p of pts) {
    maxY = Math.max(maxY, p.tec || 0, p.rec || 0, p.delta_errors || 0);
  }
  maxY = Math.ceil(maxY / 10) * 10;

  ctx.strokeStyle = theme.line;
  ctx.lineWidth = 1;
  ctx.font = '11px "IBM Plex Mono", monospace';
  ctx.fillStyle = theme.mute;
  for (let g = 0; g <= 4; g++) {
    const y = pad.t + (ph * g) / 4;
    ctx.beginPath();
    ctx.moveTo(pad.l, y);
    ctx.lineTo(w - pad.r, y);
    ctx.stroke();
  }
  ctx.fillText(String(maxY), 4, pad.t + 10);
  ctx.fillText("0", 16, pad.t + ph);

  const minT = pts[0].t_ms;
  const maxT = Math.max(minT + 100, pts[pts.length - 1].t_ms);

  const plotLine = (field, color) => {
    ctx.strokeStyle = color;
    ctx.lineWidth = 2;
    ctx.beginPath();
    pts.forEach((p, idx) => {
      const x = pad.l + ((p.t_ms - minT) / (maxT - minT)) * pw;
      const y = pad.t + ph - (Math.min(maxY, p[field] || 0) / maxY) * ph;
      if (idx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
  };

  plotLine("tec", theme.acc);
  plotLine("rec", theme.warn);
  plotLine("delta_errors", theme.bad);
}

async function refreshDiagnostics() {
  try {
    const data = await apiJson("/api/diagnostics/timeline");
    drawErrorTimeline(data);

    $("bus-contrib-body").innerHTML =
      (data.id_contributions || [])
        .map(
          (c) =>
            `<tr>` +
            `<td><b>${escapeHtml(c.can_id)}</b></td>` +
            `<td>${c.window_share_pct}%</td>` +
            `<td>${c.total_share_pct}%</td>` +
            `<td><span class="share-bar"><i style="width:${Math.min(100, c.total_share_pct)}%"></i></span></td>` +
            `</tr>`
        )
        .join("") || '<tr><td colspan="4">No frames captured yet.</td></tr>';

    $("bus-trans-body").innerHTML =
      (data.transitions || [])
        .map(
          (tr) =>
            `<tr>` +
            `<td>${Number(tr.t_ms).toFixed(1)}</td>` +
            `<td><b>${escapeHtml(tr.from_state)} → ${escapeHtml(tr.to_state)}</b></td>` +
            `<td>${tr.tec}</td>` +
            `<td>${tr.rec}</td>` +
            `<td>${tr.bus_errors}</td>` +
            `</tr>`
        )
        .join("") || '<tr><td colspan="5">No bus state transitions yet.</td></tr>';
  } catch {
    // ignore transient poll errors
  }
}

// ---------- V2 Stage 3: Reports & Automated Test Case Manager ----------
const TEMPLATE_SECTIONS = {
  engineering: ["summary", "bus_load", "top_ids", "signals", "errors", "events", "tests"],
  executive: ["summary", "bus_load", "top_ids", "errors", "events"],
  qa_validation: ["summary", "tests", "errors", "events", "top_ids"],
};

$("rep-template").addEventListener("change", (e) => {
  const allowed = new Set(TEMPLATE_SECTIONS[e.target.value] || []);
  document.querySelectorAll('input[name="rep-sec"]').forEach((cb) => {
    cb.checked = allowed.has(cb.value);
  });
});

async function downloadReport(fmt) {
  const selectedSecs = [...document.querySelectorAll('input[name="rep-sec"]:checked')].map((el) => el.value);
  try {
    const res = await fetch("/api/reports/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        format: fmt,
        title: $("rep-title").value.trim() || "Gestell CAN Analysis Report",
        template_id: $("rep-template").value,
        custom_sections: selectedSecs.length ? selectedSecs : null,
        notes: $("rep-notes").value.trim(),
      }),
    });
    if (!res.ok) throw new Error(`Report generation failed (${res.status})`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `gestell_can_report.${fmt}`;
    a.click();
    URL.revokeObjectURL(url);
    $("msg").textContent = ` Generated ${fmt.toUpperCase()} report.`;
  } catch (err) {
    $("msg").textContent = ` Report error: ${err.message}`;
  }
}

$("rep-html-btn").addEventListener("click", () => downloadReport("html"));
$("rep-pdf-btn").addEventListener("click", () => downloadReport("pdf"));

async function refreshTests() {
  try {
    const data = await apiJson("/api/tests");
    const resultsById = {};
    for (const r of data.results || []) {
      resultsById[r.test_id] = r;
    }
    if ((data.results || []).length) {
      const passed = data.results.filter((r) => r.status === "PASS").length;
      $("tc-run-summary").textContent = `Last execution: ${passed}/${data.results.length} passed (${data.results[0].executed_at})`;
    }
    $("tc-body").innerHTML =
      (data.cases || [])
        .map((tc) => {
          const res = resultsById[tc.id];
          const resTag = res
            ? `<span class="tag ${res.status}">${res.status}</span>`
            : '<span class="tag">NOT RUN</span>';
          const evSummary = res
            ? `${escapeHtml(res.summary)} · ${escapeHtml(JSON.stringify(res.evidence.assertions))}`
            : escapeHtml(tc.description || "-");
          return (
            `<tr>` +
            `<td><b>${escapeHtml(tc.id)}</b></td>` +
            `<td>${escapeHtml(tc.name)}</td>` +
            `<td>${tc.assertions.length}</td>` +
            `<td>${resTag}</td>` +
            `<td style="max-width:340px;overflow:hidden;text-overflow:ellipsis" title="${escapeHtml(evSummary)}">${evSummary}</td>` +
            `<td><button type="button" class="ghost" data-tc-del="${escapeHtml(tc.id)}">Delete</button></td>` +
            `</tr>`
          );
        })
        .join("") || '<tr><td colspan="6">No test cases defined.</td></tr>';
  } catch (err) {
    $("msg").textContent = ` Test load error: ${err.message}`;
  }
}

$("tc-add-btn").addEventListener("click", async () => {
  const name = $("tc-name").value.trim();
  const atype = $("tc-atype").value;
  const target = $("tc-target").value.trim();
  const minVal = Number($("tc-min").value || 0);
  const maxVal = Number($("tc-max").value || 0);

  const assertion = { type: atype };
  if (atype === "MIN_FRAMES") assertion.min = minVal;
  else if (atype === "MAX_DROPPED" || atype === "MAX_BUS_ERRORS" || atype === "MAX_TIMING_VIOLATIONS") assertion.max = maxVal;
  else if (atype === "ID_PRESENT") { assertion.can_id = target || "0x123"; assertion.min_count = Math.max(1, minVal); }
  else if (atype === "SIGNAL_IN_RANGE") { assertion.signal_name = target || "EngineRPM"; assertion.min = minVal; assertion.max = maxVal; }
  else if (atype === "BUS_STATE_IS") { assertion.state = target || "RUNNING"; }

  try {
    await apiJson("/api/tests", {
      method: "POST",
      body: JSON.stringify({
        name: name || `${atype} Check`,
        assertions: [assertion],
      }),
    });
    $("tc-name").value = "";
    await refreshTests();
  } catch (err) {
    $("msg").textContent = ` Test error: ${err.message}`;
  }
});

$("tc-run-btn").addEventListener("click", async () => {
  try {
    const out = await apiJson("/api/tests/run", { method: "POST" });
    await refreshTests();
    $("msg").textContent = ` Executed ${out.total} test(s): ${out.passed} passed, ${out.failed} failed.`;
  } catch (err) {
    $("msg").textContent = ` Test run error: ${err.message}`;
  }
});

$("tc-body").addEventListener("click", async (e) => {
  const delBtn = e.target.closest("[data-tc-del]");
  if (!delBtn) return;
  await apiJson(`/api/tests/${encodeURIComponent(delBtn.dataset.tcDel)}`, { method: "DELETE" });
  await refreshTests();
});

// ---------- Stage 3: Graphs & Visualization ----------
function getCanvasTheme() {
  const s = getComputedStyle(document.documentElement);
  return {
    bg: s.getPropertyValue("--bg").trim() || "#070c1f",
    pane: s.getPropertyValue("--pane").trim() || "#0e1633",
    ink: s.getPropertyValue("--ink").trim() || "#e6eaf8",
    mute: s.getPropertyValue("--mute").trim() || "#98a2c6",
    line: s.getPropertyValue("--line").trim() || "#243059",
    acc: s.getPropertyValue("--acc").trim() || "#7b98ff",
    ok: s.getPropertyValue("--ok").trim() || "#3fd09a",
    warn: s.getPropertyValue("--warn").trim() || "#f0a93e",
    bad: s.getPropertyValue("--bad").trim() || "#ff6b7d",
  };
}

function prepCanvas(canvas) {
  const dpr = Math.max(1, Math.min(2, window.devicePixelRatio || 1));
  const w = Math.max(300, canvas.clientWidth || 600);
  const h = Number(canvas.getAttribute("height") || 240);
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return { ctx, w, h };
}

function drawSignalPlot() {
  const canvas = $("sig-canvas");
  if (!canvas) return;
  const { ctx, w, h } = prepCanvas(canvas);
  const theme = getCanvasTheme();
  ctx.clearRect(0, 0, w, h);

  const pad = { l: 48, r: 16, t: 16, b: 26 };
  const pw = w - pad.l - pad.r;
  const ph = h - pad.t - pad.b;

  const seriesMap = (graphData && graphData.series) || {};
  const keys = Object.keys(seriesMap).filter((k) => (seriesMap[k].points || []).length > 0);
  if (!keys.length) {
    ctx.fillStyle = theme.mute;
    ctx.font = "13px Poppins, sans-serif";
    ctx.fillText("Select one or more decoded signals above to plot.", pad.l, h / 2);
    return;
  }

  let globalMinT = Infinity;
  let globalMaxT = -Infinity;
  for (const k of keys) {
    const pts = seriesMap[k].points;
    if (pts[0][0] < globalMinT) globalMinT = pts[0][0];
    if (pts[pts.length - 1][0] > globalMaxT) globalMaxT = pts[pts.length - 1][0];
  }
  if (globalMaxT <= globalMinT) globalMaxT = globalMinT + 1000;

  const spanT = globalMaxT - globalMinT;
  const viewMinT = globalMinT + sigZoom.startRatio * spanT;
  const viewMaxT = globalMinT + sigZoom.endRatio * spanT;
  const viewSpan = Math.max(10, viewMaxT - viewMinT);

  // Grid lines
  ctx.strokeStyle = theme.line;
  ctx.lineWidth = 1;
  ctx.font = '11px "IBM Plex Mono", monospace';
  ctx.fillStyle = theme.mute;
  for (let g = 0; g <= 4; g++) {
    const y = pad.t + (ph * g) / 4;
    ctx.beginPath();
    ctx.moveTo(pad.l, y);
    ctx.lineTo(w - pad.r, y);
    ctx.stroke();
  }

  // Time axis labels
  for (let g = 0; g <= 4; g++) {
    const tVal = viewMinT + (viewSpan * g) / 4;
    const x = pad.l + (pw * g) / 4;
    ctx.fillText(`${(tVal / 1000).toFixed(1)}s`, Math.min(w - 42, Math.max(pad.l, x - 14)), h - 6);
  }

  const singleMode = keys.length === 1;
  const cursorReport = [];
  let cursorTime = null;
  if (sigZoom.cursorX !== null && sigZoom.cursorX >= pad.l && sigZoom.cursorX <= w - pad.r) {
    cursorTime = viewMinT + ((sigZoom.cursorX - pad.l) / pw) * viewSpan;
  }

  keys.forEach((k, idx) => {
    const entry = seriesMap[k];
    const pts = entry.points.filter((p) => p[0] >= viewMinT - viewSpan * 0.05 && p[0] <= viewMaxT + viewSpan * 0.05);
    if (!pts.length) return;
    let lo = Infinity;
    let hi = -Infinity;
    for (const [, v] of pts) {
      if (v < lo) lo = v;
      if (v > hi) hi = v;
    }
    if (hi === lo) {
      lo -= 1;
      hi += 1;
    }
    const color = GRAPH_COLORS[idx % GRAPH_COLORS.length];
    if (singleMode) {
      ctx.fillStyle = theme.mute;
      ctx.fillText(hi.toFixed(1), 4, pad.t + 10);
      ctx.fillText(((hi + lo) / 2).toFixed(1), 4, pad.t + ph / 2 + 4);
      ctx.fillText(lo.toFixed(1), 4, pad.t + ph);
    } else if (idx === 0) {
      ctx.fillStyle = theme.mute;
      ctx.fillText("100%", 6, pad.t + 10);
      ctx.fillText("50%", 6, pad.t + ph / 2 + 4);
      ctx.fillText("0%", 6, pad.t + ph);
    }

    ctx.strokeStyle = color;
    ctx.lineWidth = 2;
    ctx.beginPath();
    pts.forEach(([t, v], pIdx) => {
      const x = pad.l + ((t - viewMinT) / viewSpan) * pw;
      const norm = (v - lo) / (hi - lo);
      const y = pad.t + ph - norm * ph;
      if (pIdx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();

    if (cursorTime !== null) {
      let nearest = pts[0];
      let bestDist = Math.abs(pts[0][0] - cursorTime);
      for (const p of pts) {
        const d = Math.abs(p[0] - cursorTime);
        if (d < bestDist) {
          bestDist = d;
          nearest = p;
        }
      }
      const nx = pad.l + ((nearest[0] - viewMinT) / viewSpan) * pw;
      const ny = pad.t + ph - ((nearest[1] - lo) / (hi - lo)) * ph;
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(nx, ny, 4, 0, Math.PI * 2);
      ctx.fill();
      cursorReport.push(`${entry.name}: ${nearest[1]} ${entry.unit}`);
    }
  });

  if (cursorTime !== null) {
    ctx.strokeStyle = theme.mute;
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(sigZoom.cursorX, pad.t);
    ctx.lineTo(sigZoom.cursorX, pad.t + ph);
    ctx.stroke();
    ctx.setLineDash([]);
    $("sig-cursor").textContent =
      `t = ${(cursorTime / 1000).toFixed(2)}s  |  ` + (cursorReport.join("  ·  ") || "No samples at cursor");
  }
}

function drawBusLoadPlot() {
  const canvas = $("bus-canvas");
  if (!canvas) return;
  const { ctx, w, h } = prepCanvas(canvas);
  const theme = getCanvasTheme();
  ctx.clearRect(0, 0, w, h);

  const pts = (graphData && graphData.bus_load) || [];
  const pad = { l: 42, r: 14, t: 14, b: 24 };
  const pw = w - pad.l - pad.r;
  const ph = h - pad.t - pad.b;

  if (!pts.length) {
    ctx.fillStyle = theme.mute;
    ctx.font = "13px Poppins, sans-serif";
    ctx.fillText("Waiting for bus load samples...", pad.l, h / 2);
    return;
  }

  let maxLoad = 10;
  for (const p of pts) {
    if (p.bus_load_pct > maxLoad) maxLoad = p.bus_load_pct;
  }
  maxLoad = Math.min(100, Math.ceil(maxLoad / 10) * 10);

  ctx.strokeStyle = theme.line;
  ctx.lineWidth = 1;
  ctx.font = '11px "IBM Plex Mono", monospace';
  ctx.fillStyle = theme.mute;
  for (let g = 0; g <= 4; g++) {
    const y = pad.t + (ph * g) / 4;
    ctx.beginPath();
    ctx.moveTo(pad.l, y);
    ctx.lineTo(w - pad.r, y);
    ctx.stroke();
  }
  ctx.fillText(`${maxLoad}%`, 4, pad.t + 10);
  ctx.fillText("0%", 10, pad.t + ph);

  const minT = pts[0].t_ms;
  const maxT = Math.max(minT + 100, pts[pts.length - 1].t_ms);
  ctx.strokeStyle = theme.ok;
  ctx.lineWidth = 2;
  ctx.beginPath();
  pts.forEach((p, idx) => {
    const x = pad.l + ((p.t_ms - minT) / (maxT - minT)) * pw;
    const y = pad.t + ph - (Math.min(maxLoad, p.bus_load_pct) / maxLoad) * ph;
    if (idx === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.stroke();

  if (busCursorX !== null && busCursorX >= pad.l && busCursorX <= w - pad.r) {
    const idx = Math.min(pts.length - 1, Math.max(0, Math.round(((busCursorX - pad.l) / pw) * (pts.length - 1))));
    const pt = pts[idx];
    const cx = pad.l + ((pt.t_ms - minT) / (maxT - minT)) * pw;
    const cy = pad.t + ph - (Math.min(maxLoad, pt.bus_load_pct) / maxLoad) * ph;
    ctx.strokeStyle = theme.mute;
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(cx, pad.t);
    ctx.lineTo(cx, pad.t + ph);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = theme.ok;
    ctx.beginPath();
    ctx.arc(cx, cy, 4, 0, Math.PI * 2);
    ctx.fill();
    $("bus-cursor").textContent = `t = ${(pt.t_ms / 1000).toFixed(2)}s  |  Est. Bus Load: ${pt.bus_load_pct}%  |  ${pt.fps} fps`;
  }
}

function drawFreqChart() {
  const canvas = $("freq-canvas");
  if (!canvas) return;
  const { ctx, w, h } = prepCanvas(canvas);
  const theme = getCanvasTheme();
  ctx.clearRect(0, 0, w, h);

  const items = ((graphData && graphData.id_frequencies) || []).slice(0, 7);
  if (!items.length) {
    ctx.fillStyle = theme.mute;
    ctx.font = "13px Poppins, sans-serif";
    ctx.fillText("No active CAN IDs in window.", 18, h / 2);
    return;
  }

  const maxHz = Math.max(1, ...items.map((x) => x.hz));
  const rowH = Math.min(28, Math.floor((h - 16) / items.length));
  ctx.font = '12px "IBM Plex Mono", monospace';
  items.forEach((item, idx) => {
    const y = 12 + idx * rowH;
    const labelW = 92;
    const barMax = Math.max(40, w - labelW - 88);
    const barW = Math.max(2, (item.hz / maxHz) * barMax);

    ctx.fillStyle = theme.ink;
    ctx.fillText(item.can_id, 6, y + 15);
    ctx.fillStyle = GRAPH_COLORS[idx % GRAPH_COLORS.length];
    ctx.fillRect(labelW, y + 4, barW, Math.max(10, rowH - 10));
    ctx.fillStyle = theme.mute;
    ctx.fillText(`${item.hz} Hz`, labelW + barW + 8, y + 15);
  });
}

function renderGraphWidgets(data) {
  graphData = data;
  if (!graphSelectedSignals.length && data.selected_signals.length) {
    graphSelectedSignals = [...data.selected_signals];
  }

  // Signal selector chips
  const chipsEl = $("graph-sig-chips");
  chipsEl.innerHTML = (data.available_signals || [])
    .map((key) => {
      const idx = graphSelectedSignals.indexOf(key);
      const active = idx >= 0;
      const color = active ? GRAPH_COLORS[idx % GRAPH_COLORS.length] : "var(--mute)";
      return (
        `<button type="button" class="graph-chip" data-sig="${escapeHtml(key)}" aria-pressed="${active}">` +
        `<i style="background:${color}"></i><span>${escapeHtml(key)}</span>` +
        `</button>`
      );
    })
    .join("") || '<span class="hint">No decoded numeric signals yet.</span>';

  // Min / Max / Avg table
  const series = data.series || {};
  $("graph-sig-stats").innerHTML =
    Object.values(series)
      .map(
        (s) =>
          `<tr>` +
          `<td><b>${escapeHtml(s.key)}</b></td>` +
          `<td>${escapeHtml(s.display_value)}</td>` +
          `<td>${s.min_seen} ${escapeHtml(s.unit)}</td>` +
          `<td>${s.avg_seen} ${escapeHtml(s.unit)}</td>` +
          `<td>${s.max_seen} ${escapeHtml(s.unit)}</td>` +
          `<td>${s.count}</td>` +
          `</tr>`
      )
      .join("") || '<tr><td colspan="6">Select signals above to inspect statistics.</td></tr>';

  if (data.bus_load_summary) {
    const b = data.bus_load_summary;
    $("busload-pct").textContent = `${b.estimated_pct}%`;
    $("busload-note").textContent = b.note;
  }

  drawSignalPlot();
  drawBusLoadPlot();
  drawFreqChart();
}

async function refreshGraphs() {
  try {
    const q = new URLSearchParams({
      window_s: String(graphWindowS),
      signals: graphSelectedSignals.join(","),
    });
    const data = await apiJson(`/api/graphs/timeseries?${q.toString()}`);
    renderGraphWidgets(data);
  } catch {
    // ignore transient poll errors
  }
}

document.querySelectorAll("[data-win]").forEach((btn) => {
  btn.addEventListener("click", () => {
    graphWindowS = Number(btn.dataset.win);
    sigZoom.startRatio = 0;
    sigZoom.endRatio = 1;
    document.querySelectorAll("[data-win]").forEach((b) => {
      b.setAttribute("aria-pressed", String(b === btn));
    });
    refreshGraphs();
  });
});

$("graph-reset-zoom").addEventListener("click", () => {
  sigZoom.startRatio = 0;
  sigZoom.endRatio = 1;
  drawSignalPlot();
});

$("graph-sig-chips").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-sig]");
  if (!btn) return;
  const key = btn.dataset.sig;
  if (graphSelectedSignals.includes(key)) {
    graphSelectedSignals = graphSelectedSignals.filter((k) => k !== key);
  } else {
    graphSelectedSignals = [...graphSelectedSignals, key];
  }
  refreshGraphs();
});

const sigCanvas = $("sig-canvas");
sigCanvas.addEventListener("wheel", (e) => {
  e.preventDefault();
  const rect = sigCanvas.getBoundingClientRect();
  const rel = Math.min(1, Math.max(0, (e.clientX - rect.left - 48) / Math.max(1, rect.width - 64)));
  const span = sigZoom.endRatio - sigZoom.startRatio;
  const factor = e.deltaY < 0 ? 0.8 : 1.25;
  const nextSpan = Math.min(1, Math.max(0.05, span * factor));
  const anchor = sigZoom.startRatio + rel * span;
  let start = anchor - rel * nextSpan;
  let end = start + nextSpan;
  if (start < 0) { end -= start; start = 0; }
  if (end > 1) { start = Math.max(0, start - (end - 1)); end = 1; }
  sigZoom.startRatio = start;
  sigZoom.endRatio = end;
  drawSignalPlot();
}, { passive: false });

sigCanvas.addEventListener("mousedown", (e) => {
  sigZoom.dragging = true;
  sigZoom.dragX = e.clientX;
});
addEventListener("mouseup", () => { sigZoom.dragging = false; });
sigCanvas.addEventListener("mousemove", (e) => {
  const rect = sigCanvas.getBoundingClientRect();
  const x = e.clientX - rect.left;
  if (sigZoom.dragging) {
    const dx = e.clientX - sigZoom.dragX;
    sigZoom.dragX = e.clientX;
    const span = sigZoom.endRatio - sigZoom.startRatio;
    const shift = -(dx / Math.max(1, rect.width - 64)) * span;
    let start = sigZoom.startRatio + shift;
    let end = sigZoom.endRatio + shift;
    if (start < 0) { end -= start; start = 0; }
    if (end > 1) { start -= (end - 1); end = 1; }
    sigZoom.startRatio = Math.max(0, start);
    sigZoom.endRatio = Math.min(1, end);
  }
  sigZoom.cursorX = x;
  drawSignalPlot();
});
sigCanvas.addEventListener("mouseleave", () => {
  sigZoom.cursorX = null;
  drawSignalPlot();
});

const busCanvas = $("bus-canvas");
busCanvas.addEventListener("mousemove", (e) => {
  const rect = busCanvas.getBoundingClientRect();
  busCursorX = e.clientX - rect.left;
  drawBusLoadPlot();
});
busCanvas.addEventListener("mouseleave", () => {
  busCursorX = null;
  drawBusLoadPlot();
});

addEventListener("hashchange", route);
addEventListener("pointermove", (e) => {
  const el = e.target.closest("button, .stats>div");
  if (!el) return;
  const r = el.getBoundingClientRect();
  el.style.setProperty("--x", e.clientX - r.left + "px");
  el.style.setProperty("--y", e.clientY - r.top + "px");
});

addEventListener("pointerdown", (e) => {
  const b = e.target.closest("button");
  if (!b || b.disabled || matchMedia("(prefers-reduced-motion:reduce)").matches) return;
  const r = b.getBoundingClientRect();
  const s = document.createElement("span");
  s.className = "ripple";
  s.style.left = e.clientX - r.left + "px";
  s.style.top = e.clientY - r.top + "px";
  b.append(s);
  s.animate({ transform: "scale(14)", opacity: 0 }, 450).onfinish = () => s.remove();
});

refreshPresetDropdown();
route();
refreshPorts();
refreshDbcCatalog();
refreshCaptures();
connectWebSocket();
