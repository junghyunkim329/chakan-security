"use strict";
// Read-only client: only GET requests and one EventSource. Nothing here can
// change IDPS records or send anything toward the vehicle side.
const $ = (id) => document.getElementById(id);
const fmt = (n) => (n == null ? "–" : Number(n).toLocaleString("ko-KR"));
const STALE_S = 3; // display choice only: when "receiving" turns into "stopped"
const RECENT_S = 10; // display choice only: how long the banner stays on "attack detected"

const RULE_KO = { GATEWAY_INPUT_REJECTED: "Gateway 기본 검증 거부", TEST_ONLY_RPM_7000: "RPM 7000 시험 패턴" };
const ACTION_KO = {
  baseline_reject: "기본 검증 거부", observe_candidate: "관측 후보 (차단 안 함)", drop_candidate: "차단 후보",
  idps_drop: "IPS 실제 차단", forwarded: "전달", baseline_rejected: "기본 검증 거부", pending: "IPS 판정 요청",
  diagnostic_ignored: "진단 frame (판정 제외)",
};
const STATUS_KO = {
  OK: "정상", UNKNOWN_ID: "미등록 ID", DLC: "DLC 오류", CRC: "CRC 오류", RESERVED: "예약 비트 오류",
  NOT_VALID: "valid 비트 꺼짐", RANGE: "신호 범위 초과", COUNTER_DUPLICATE: "counter 중복",
  COUNTER_JUMP: "counter 점프", ARG: "인자 오류", FRAME_FORMAT: "frame 형식 오류", DIAGNOSTIC: "진단",
};
const KIND_KO = { observation: "Gateway 관측", security: "IDS 탐지", application: "Gateway 적용 결과" };
const TYPE_MATCH = {
  all: () => true,
  ids: (r) => r.kind === "security",
  ips: (r) => r.kind === "application" && r.action === "idps_drop",
  bypass: (r) => r.bypassed,
};

const state = {
  run: "", type: "all", es: null, lastId: 0, gen: 0, paused: false, alarm: false, audio: null,
  rate: null, prevTotal: null, prevAt: null, lastChangeAt: 0, lastDetect: null, lastDetectAt: 0,
  toastQueue: 0, toastTimer: null, lastBeep: 0, runs: [], tab: "overview",
};

// ---------- helpers ----------
function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}
function q(path) {
  const u = new URL(path, location.origin);
  if (state.run) u.searchParams.set("run", state.run);
  return u;
}
async function get(path) {
  const r = await fetch(q(path));
  if (!r.ok) throw new Error(`${r.status}`);
  return r.json();
}
function wallTime(iso) {
  if (!iso) return "";
  const d = new Date(iso), p = (n, w = 2) => String(n).padStart(w, "0");
  return `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}
function localDate(iso) {
  const d = new Date(iso), p = (n) => String(n).padStart(2, "0");
  return isNaN(d) ? iso : `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
const ruleName = (id) => RULE_KO[id] || id;
function evClass(r) {
  return r.kind === "security" ? "sec" : r.bypassed ? "byp" : r.action === "idps_drop" ? "drop" : "app";
}
function evTitle(r) {
  if (r.kind === "security") return ruleName(r.rule_id);
  if (r.bypassed) return "IDPS 우회";
  return r.action === "idps_drop" ? "IPS 차단" : ACTION_KO[r.action] || r.action;
}

// ---------- feed + alarms ----------
function feedItem(r) {
  const li = el("li", evClass(r));
  li.tabIndex = 0;
  const t = el("span", "t", evTitle(r));
  t.append(el("span", "id mono", r.can_id_hex));
  li.append(el("span", "dot"), t, el("span", "w", wallTime(r.ingested_wall)));
  li.onclick = () => openDetail(r.id);
  li.onkeydown = (e) => { if (e.key === "Enter") openDetail(r.id); };
  return li;
}
function addEvents(rows, live) {
  const list = $("events");
  for (const r of rows) {
    state.lastId = Math.max(state.lastId, r.id);
    if (r.kind === "security") {
      state.lastDetect = r;
      if (live) { state.lastDetectAt = Date.now(); raise(r); }
    }
    if (!TYPE_MATCH[state.type](r)) continue;
    list.prepend(feedItem(r));
  }
  while (list.children.length > 200) list.lastChild.remove();
  if (!list.children.length) list.append(el("li", "empty", "탐지 없음"));
  else { const e = list.querySelector(".empty"); if (e) e.remove(); }
}
function raise(r) {
  state.toastQueue++;
  if (!state.toastTimer) {
    flushToast(r); // at most one toast per second
    state.toastTimer = setTimeout(() => { state.toastTimer = null; if (state.toastQueue) flushToast(null); }, 1000);
  }
  if (!state.alarm) return;
  const now = Date.now();
  if (now - state.lastBeep > 2000) { state.lastBeep = now; beep(); }
  if ("Notification" in window && Notification.permission === "granted" && document.hidden) {
    new Notification("CAN 공격 탐지", { body: `${ruleName(r.rule_id)} · ${r.can_id_hex}`, tag: "sil-idps" });
  }
}
function flushToast(r) {
  const n = state.toastQueue;
  state.toastQueue = 0;
  const t = el("div", "toast");
  t.append(el("b", "", r ? "공격 탐지" : `이어서 ${fmt(n)}건 탐지`));
  if (r) t.append(el("span", "", `${ruleName(r.rule_id)} · ${r.can_id_hex}`));
  $("toasts").prepend(t);
  while ($("toasts").children.length > 3) $("toasts").lastChild.remove();
  setTimeout(() => t.remove(), 5000);
}
function beep() {
  try {
    const ctx = state.audio, o = ctx.createOscillator(), g = ctx.createGain();
    o.frequency.value = 880; g.gain.value = 0.08;
    o.connect(g).connect(ctx.destination);
    o.start(); o.stop(ctx.currentTime + 0.18);
  } catch (_) { /* audio unavailable */ }
}

// ---------- overview ----------
function renderStatus(s) {
  const t = s.totals, p = s.prevention, now = Date.now();
  $("k-ids").textContent = fmt(t.security);
  $("k-drop").textContent = fmt(p.applied);
  $("k-bypass").textContent = fmt(s.bypassed);
  $("k-unconf").textContent = fmt(p.unconfirmed);
  $("k-unconf").parentElement.classList.toggle("on", p.unconfirmed > 0);
  $("errs").textContent = s.ingest_errors ? `수집 오류 ${fmt(s.ingest_errors)}건` : "";

  if (state.prevTotal != null && t.observation !== state.prevTotal) state.lastChangeAt = now;
  if (state.prevTotal != null && state.prevAt != null) {
    const dt = (now - state.prevAt) / 1000;
    state.rate = dt > 0 ? Math.max(0, (t.observation - state.prevTotal) / dt) : 0;
  }
  state.prevTotal = t.observation; state.prevAt = now;
  $("b-rate").textContent = state.rate == null ? "–" : fmt(Math.round(state.rate));

  const hbAge = s.ingest_heartbeat_unix ? s.server_unix - s.ingest_heartbeat_unix : Infinity;
  const receiving = (now - state.lastChangeAt) / 1000 <= STALE_S;
  const d = state.lastDetect;
  const lastTxt = d ? `마지막 탐지 ${wallTime(d.ingested_wall)} · ${ruleName(d.rule_id)} · ${d.can_id_hex}` : "탐지 기록 없음";
  let cls, head, sub;
  if (hbAge > STALE_S) { cls = "warn"; head = "수집기 응답 없음"; sub = "IDPS 기록을 읽는 수집기를 확인하세요"; }
  else if (!t.observation) { cls = "idle"; head = "데이터 없음"; sub = "아직 받은 CAN frame이 없습니다"; }
  else if (receiving && (now - state.lastDetectAt) / 1000 <= RECENT_S) { cls = "alert"; head = "공격 탐지 중"; sub = lastTxt; }
  else if (receiving) { cls = "ok"; head = "정상 수신 중"; sub = t.security ? lastTxt : "탐지 없음"; }
  else { cls = "idle"; head = state.run ? "실험 종료" : "수신 멈춤"; sub = lastTxt; }
  $("banner").className = "banner " + cls;
  $("b-state").textContent = head;
  $("b-sub").textContent = sub;

  renderPrevention(p);
  renderRules(s.rules, s.reject_reasons || {});
}
function renderPrevention(p) {
  const bar = $("p-bar"), legend = $("p-legend");
  bar.replaceChildren(); legend.replaceChildren();
  if (!p.candidates) {
    $("p-total").textContent = "";
    legend.append(el("li", "empty", p.observe_only ? `관측 모드 · 탐지 ${fmt(p.observe_only)}건, 차단 안 함` : "차단 후보 없음"));
    bar.hidden = true;
    return;
  }
  bar.hidden = false;
  $("p-total").textContent = `차단 후보 ${fmt(p.candidates)}건`;
  const parts = [["s-drop", "실제 차단", p.applied, "var(--ips)"], ["s-byp", "우회 (전달 유지)", p.bypassed, "var(--byp)"],
    ["s-wait", "판정 반영 대기", p.in_flight, "var(--axis)"], ["s-unc", "미확인", p.unconfirmed, "var(--ids)"]];
  for (const [cls, label, n, color] of parts) {
    if (n) { const seg = el("div", cls); seg.style.flex = String(n); seg.title = `${label} ${fmt(n)}`; bar.append(seg); }
    if (!n && (cls === "s-wait")) continue;
    const li = el("li"), sw = el("i");
    sw.style.background = color;
    li.append(sw, el("span", "", label), el("b", "", `${fmt(n)} · ${Math.round((100 * n) / p.candidates)}%`));
    legend.append(li);
  }
}
function renderRules(rules, reasons) {
  const box = $("rules");
  box.replaceChildren();
  const list = Object.entries(rules).sort((a, b) => b[1] - a[1]).slice(0, 6);
  if (!list.length) { box.append(el("li", "empty", "탐지 없음")); return; }
  const max = Math.max(...list.map((x) => x[1]));
  for (const [rule, n] of list) {
    const li = el("li");
    let name = ruleName(rule);
    if (rule === "GATEWAY_INPUT_REJECTED") {
      const why = Object.entries(reasons).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${STATUS_KO[k] || k} ${fmt(v)}`).join(", ");
      if (why) name += ` (${why})`;
    }
    const track = el("div", "track"), fill = el("div", "fill");
    fill.style.width = `${(100 * n) / max}%`;
    track.append(fill);
    li.title = rule;
    li.append(el("span", "", name), el("span", "n", fmt(n)), track);
    box.append(li);
  }
}

// ---------- timeline: IDS detections only ----------
let tl = null;
async function refreshTimeline() {
  try { tl = await get("/api/timeline?buckets=60"); } catch (_) { return; }
  drawTimeline();
}
function tickLabel(t) {
  if (tl.basis === "run") return t < 10 ? `${t.toFixed(1)}s` : `${Math.round(t)}s`;
  const d = new Date((tl.start_unix + t) * 1000), p = (n) => String(n).padStart(2, "0");
  return `${p(d.getHours())}:${p(d.getMinutes())}`;
}
function drawTimeline() {
  const box = $("timeline"), pts = tl ? tl.points : [];
  $("tl-basis").textContent = !pts.length ? "" : tl.basis === "run" ? "시험 시작 후 경과" : "수집 시각";
  if (!pts.some((p) => p.ids)) { box.replaceChildren(el("div", "empty", "탐지 없음")); return; }
  const W = Math.max(240, box.clientWidth), H = box.clientHeight || 220, L = 36, B = 24, T = 8;
  const max = Math.max(1, ...pts.map((p) => p.ids)), n = pts.length, bw = (W - L) / n;
  const x = (i) => L + i * bw, y = (v) => T + (H - T - B) * (1 - v / max);
  let svg = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}">`;
  for (const f of [0, 0.5, 1]) {
    const v = Math.round(max * f);
    svg += `<line class="gridl" x1="${L}" x2="${W}" y1="${y(v)}" y2="${y(v)}"/><text class="axis" x="${L - 8}" y="${y(v) + 4}" text-anchor="end">${v}</text>`;
  }
  pts.forEach((p, i) => {
    if (p.ids) svg += `<rect class="tbar" x="${x(i) + 1}" y="${y(p.ids)}" width="${Math.max(1, bw - 2)}" height="${y(0) - y(p.ids)}" rx="${Math.min(2, bw / 4)}"/>`;
  });
  for (const i of [0, Math.floor(n / 2), n - 1]) {
    svg += `<text class="axis" x="${x(i) + bw / 2}" y="${H - 4}" text-anchor="${i === 0 ? "start" : i === n - 1 ? "end" : "middle"}">${tickLabel(pts[i].t)}</text>`;
  }
  svg += `<rect id="tl-hover" class="hover" x="0" y="${T}" width="${bw}" height="${H - T - B}" visibility="hidden"/>`;
  box.innerHTML = svg + "</svg>";
  box.onmousemove = (e) => {
    const r = box.getBoundingClientRect(), i = Math.floor((e.clientX - r.left - L) / bw);
    const tip = $("tl-tip"), hov = $("tl-hover");
    if (i < 0 || i >= n) { tip.hidden = true; hov.setAttribute("visibility", "hidden"); return; }
    hov.setAttribute("x", x(i)); hov.setAttribute("visibility", "visible");
    tip.hidden = false;
    tip.textContent = `${tickLabel(pts[i].t)} · IDS 탐지 ${fmt(pts[i].ids)}건`;
  };
  box.onmouseleave = () => { $("tl-tip").hidden = true; const h = $("tl-hover"); if (h) h.setAttribute("visibility", "hidden"); };
}
window.addEventListener("resize", () => { if (tl) drawTimeline(); });

// ---------- CAN log tab ----------
function addLive(rows) {
  if (state.paused || !rows.length) return;
  const body = $("live");
  for (const r of rows) {
    const tr = el("tr", r.validation_status !== 0 && r.status_name !== "DIAGNOSTIC" ? "rej" : "");
    tr.append(el("td", "mono", wallTime(r.ingested_wall)), el("td", "mono", r.can_id_hex), el("td", "", r.dlc),
      el("td", "mono", r.data), el("td", "", STATUS_KO[r.status_name] || r.status_name), el("td", "", ACTION_KO[r.action] || r.action));
    body.prepend(tr);
  }
  while (body.children.length > 300) body.lastChild.remove();
}
async function refreshSlow() {
  try {
    const ids = await get("/api/can-ids");
    const body = $("canids");
    body.replaceChildren();
    for (const r of ids) {
      const tr = el("tr", r.rejected ? "rej" : "");
      tr.append(el("td", "mono", r.can_id_hex), el("td", "num", fmt(r.frames)), el("td", "num", fmt(r.rejected)), el("td", "mono", wallTime(r.last_ingested_wall)));
      body.append(tr);
    }
    const runs = await fetch("/api/runs").then((r) => r.json());
    state.runs = runs;
    const sel = $("run");
    for (const r of runs.slice().reverse()) { // newest first, right under "모든 실험"
      let o = sel.querySelector(`option[value="${r.id}"]`);
      if (!o) { o = el("option"); o.value = r.id; }
      sel.append(o); // re-append keeps the order newest → oldest; the selection stays
      const name = r.label.replace(/\/worker$/, "");
      o.textContent = `${r.simulated ? "[시뮬] " : ""}${name}${r.manifest ? ` · ${r.manifest.mode}` : " · 실행 중"}`;
    }
    const shown = state.run ? runs.filter((r) => String(r.id) === state.run) : runs;
    $("sim-badge").hidden = !shown.some((r) => r.simulated);
  } catch (_) { /* banner shows the connection state */ }
}

// ---------- stream ----------
async function start() {
  const gen = ++state.gen; // a newer start() (run or filter switched) makes this one stale
  if (state.es) { state.es.close(); state.es = null; }
  Object.assign(state, { lastId: 0, rate: null, prevTotal: null, prevAt: null, lastDetect: null, lastDetectAt: 0 });
  $("events").replaceChildren(); $("live").replaceChildren();
  let loaded = false;
  try {
    const [status, recent, live, latestIds] = await Promise.all([
      get("/api/status"), get(`/api/events?latest=1&limit=200&type=${state.type}`), get("/api/observations?limit=50"),
      get("/api/events?latest=1&limit=1&type=ids")]);
    if (gen !== state.gen) return;
    if (latestIds.length) state.lastDetect = latestIds[0];
    addEvents(recent, false);
    addLive(live);
    renderStatus(status);
    // A filtered list ends earlier than the newest event; never replay the hidden ones as alarms.
    state.lastId = Math.max(state.lastId, status.last_notable_id || 0);
    loaded = true;
  } catch (e) {
    if (gen !== state.gen) return;
    $("banner").className = "banner warn"; $("b-state").textContent = "서버 연결 안 됨"; $("b-sub").textContent = "";
  }
  const u = q("/api/stream");
  if (loaded) u.searchParams.set("after", state.lastId); // otherwise the server starts at "now"
  const es = new EventSource(u);
  state.es = es;
  es.onerror = () => { $("b-state").textContent = "다시 연결 중"; };
  es.addEventListener("record", (e) => addEvents([JSON.parse(e.data)], true));
  es.addEventListener("status", (e) => { const s = JSON.parse(e.data); renderStatus(s); addLive(s.tail || []); });
  refreshSlow();
  refreshTimeline();
}

// ---------- controls ----------
$("run").onchange = (e) => { state.run = e.target.value; start(); if (state.tab === "compare") loadCompare(); };
for (const b of document.querySelectorAll(".seg button")) {
  b.onclick = () => {
    state.type = b.dataset.type;
    for (const o of document.querySelectorAll(".seg button")) o.setAttribute("aria-pressed", String(o === b));
    start();
  };
}
$("pause").onclick = (e) => {
  state.paused = !state.paused;
  e.target.setAttribute("aria-pressed", state.paused);
  e.target.textContent = state.paused ? "다시 보기" : "일시정지";
};
$("alarm").onclick = async (e) => {
  state.alarm = !state.alarm;
  if (state.alarm) {
    if (!state.audio) state.audio = new (window.AudioContext || window.webkitAudioContext)();
    if ("Notification" in window && Notification.permission === "default") { try { await Notification.requestPermission(); } catch (_) { /* ignore */ } }
    beep();
  }
  e.target.setAttribute("aria-pressed", state.alarm);
  e.target.textContent = state.alarm ? "알람 켜짐" : "알람 꺼짐";
};

// ---------- tabs ----------
function showTab(name) {
  state.tab = name;
  for (const b of document.querySelectorAll(".tabs button")) b.setAttribute("aria-selected", String(b.dataset.tab === name));
  for (const v of ["overview", "log", "compare"]) $(`view-${v}`).hidden = v !== name;
  if (name === "compare") loadCompare();
  if (name === "overview" && tl) drawTimeline();
  if (!/^#record=/.test(location.hash)) history.replaceState(null, "", name === "overview" ? location.pathname : `#${name}`);
}
for (const b of document.querySelectorAll(".tabs button")) b.onclick = () => showTab(b.dataset.tab);

// ---------- detail dialog ----------
function kv(pairs) {
  const dl = el("dl", "kv");
  for (const [k, v] of pairs) { if (v == null || v === "") continue; dl.append(el("dt", "", k), el("dd", "", String(v))); }
  return dl;
}
async function openDetail(id) {
  let d;
  try { d = await get(`/api/records/${id}`); } catch (_) { return; }
  const r = d.record, body = $("dt-body");
  $("dt-title").textContent = `${evTitle(r)} · ${r.can_id_hex}`;
  body.replaceChildren();

  const flow = el("section");
  const steps = el("ol", "steps");
  for (const c of d.chain) {
    const li = el("li", evClass(c) + (c.id === r.id ? " me" : ""));
    li.append(el("span", "dot"), el("span", "", `${KIND_KO[c.kind] || c.kind} · ${c.rule_id ? ruleName(c.rule_id) + " · " : ""}${ACTION_KO[c.action] || c.action}${c.bypassed ? " · 우회" : ""}`));
    steps.append(li);
  }
  flow.append(el("h3", "", "이 frame의 처리 흐름"), steps);

  const frame = el("section"), bytes = el("div", "bytes");
  for (let i = 0; i < 8; i++) {
    const b = el("div", "", r.data.slice(i * 2, i * 2 + 2));
    b.prepend(el("small", "", `B${i}`));
    if (i >= r.dlc) b.style.opacity = "0.4";
    bytes.append(b);
  }
  frame.append(el("h3", "", "CAN frame"), kv([
    ["CAN ID", r.can_id_hex], ["DLC", r.dlc], ["Gateway 검증", `${STATUS_KO[r.status_name] || r.status_name} (status ${r.validation_status})`],
    ["규칙", r.rule_id || "–"], ["처리", `${ACTION_KO[r.action] || r.action} (${r.action})`],
  ]), bytes);

  const src = el("section");
  src.append(el("h3", "", "출처"), kv([
    ["실험", `${r.simulated ? "[시뮬] " : ""}${r.run_label}`], ["experiment ID", r.experiment_id],
    ["session · sequence", `${r.session} · ${r.sequence}`], ["Gateway 시각 (ns)", r.source_timestamp_ns],
    ["worker 수신까지", `${(r.worker_delay_ns / 1e3).toFixed(1)} µs`], ["정책 SHA-256", r.policy_sha256],
  ]));
  body.append(flow, frame, src);
  history.replaceState(null, "", `#record=${r.id}`); // shareable link to this detection
  if (!$("detail").open) $("detail").showModal();
}
$("dt-close").onclick = () => $("detail").close();
$("detail").addEventListener("click", (e) => { if (e.target === $("detail")) $("detail").close(); });
$("detail").addEventListener("close", () => history.replaceState(null, "", state.tab === "overview" ? location.pathname : `#${state.tab}`));

// ---------- comparison tab (post-hoc; never mixed into live counts) ----------
const pct = (x) => (x == null ? "–" : `${(x * 100).toFixed(1)}%`);
function cmpRow(label, a, b) {
  const row = el("div", "cmp-row"), nums = el("span", "nums");
  nums.append(document.createTextNode(fmt(a)), el("small", "", "→"), document.createTextNode(fmt(b)));
  const m = a == null || b == null ? el("span", "", "") : a === b ? el("span", "ok-t", "일치") : el("span", "diff-t", `차이 ${fmt(Math.abs(a - b))}`);
  row.append(el("span", "", label), nums, m);
  return row;
}
function table(head, rows) {
  const t = el("table"), th = el("tr");
  head.forEach((h, i) => th.append(el("th", i ? "num" : "", h)));
  const thead = el("thead"); thead.append(th); t.append(thead);
  const tb = el("tbody"); rows.forEach((r) => tb.append(r)); t.append(tb);
  return t;
}
const td = (v, cls = "num") => el("td", cls, typeof v === "number" ? fmt(v) : v == null ? "–" : v);
const PHASES = {
  normal: "정상", pattern: "패턴", unavailable: "IDPS 꺼짐", delayed: "IDPS 멈춤", pressure: "부하",
  "after-pressure": "부하 후", "recovered-normal": "복구 후 정상", "recovered-pattern": "복구 후 패턴",
};
const phaseName = (p) => PHASES[p] || p;
function caseBox(c) {
  const box = el("div", "case"), h = el("h3");
  h.append(el("span", "", c.case), el("span", c.passed ? "pass" : "fail", c.passed ? "통과" : "실패"));
  const g = c.gateway, d = c.idps, rows = el("div", "cmp-rows");
  rows.append(cmpRow("관측 frame", g.frames_read, d.observations), cmpRow("IPS 차단", g.blocked, d.ips), cmpRow("우회", g.bypasses, d.bypass));
  box.append(h, rows);
  if (g.queue_drops) box.append(el("p", "why", `IDPS가 멈춘 동안의 ${fmt(g.queue_drops)} frame은 IDPS 기록에 없습니다 (시험 의도)`));
  const more = el("details", "more");
  more.append(el("summary", "", "CAN ID별 보낸 frame과 탐지"),
    table(["CAN ID", ...c.phases.map(phaseName), "IDS", "IPS"], c.by_can_id.map((r) => {
      const tr = el("tr");
      tr.append(td(r.can_id_hex, "mono"), ...c.phases.map((p) => td(r.sent[p] || 0)), td(r.ids), td(r.ips));
      return tr;
    })));
  box.append(more);
  return box;
}
function renderSil(list) {
  const root = $("cmp-sil");
  root.replaceChildren();
  if (!list.length) { root.append(el("p", "cmp-empty", "SIL 시험 결과 없음")); return; }
  for (const t of list) {
    const wrap = el("div", "cmp-run"), head = el("div", "cmp-head"), cases = el("div", "cases");
    head.append(el("b", "", t.label), el("span", t.passed ? "pass" : "fail", t.passed ? "전체 통과" : t.failure ? "중단됨" : "실패 포함"));
    if (t.started) head.append(el("span", "", localDate(t.started)));
    if (t.commit) head.append(el("span", "mono", t.commit.slice(0, 7)));
    head.title = "시험 기록(왼쪽) → IDPS 기록(오른쪽)";
    t.cases.forEach((c) => cases.append(caseBox(c)));
    wrap.append(head);
    if (t.failure) wrap.append(el("p", "why", `시험이 끝나지 못하고 멈췄습니다: ${t.failure.error}`));
    wrap.append(cases);
    root.append(wrap);
  }
}
function renderAutohack(list) {
  const root = $("cmp-autohack");
  root.replaceChildren();
  if (!list.length) {
    const box = el("div", "cmp-empty");
    box.append(el("p", "", "평가 결과 없음 — IDPS/docs/results 아래에 canids evaluate 결과 폴더(manifest.json, report.json)를 두면 표시됩니다."));
    root.append(box);
    return;
  }
  for (const r of list) {
    const rep = r.report, b = rep.metrics.binary, wrap = el("div", "cmp-run"), head = el("div", "cmp-head");
    head.append(el("b", "", (rep.source || {}).member || r.path.split("/").slice(-3, -1).join("/")),
      el("span", "", `frame ${fmt(rep.frames)}`));
    if (r.manifest.completed_at) head.append(el("span", "", localDate(r.manifest.completed_at)));
    wrap.append(head);
    if (rep.evaluation_kind === "calibration_reuse") wrap.append(el("p", "warnbox", "학습 데이터로 평가한 결과 — 성능 근거 아님"));
    const m = el("div", "metrics");
    for (const [k, v] of [["정밀도", pct(b.precision)], ["재현율", pct(b.recall)], ["F1", pct(b.f1)], ["오탐률", pct(b.false_positive_rate)]]) {
      const x = el("div", "metric"); x.append(el("span", "k", k), el("span", "v", v)); m.append(x);
    }
    const cm = el("div", "cm");
    const cell = (n, label) => { const d = el("div", "c", fmt(n)); d.prepend(el("small", "", label)); return d; };
    cm.append(el("div", "h", ""), el("div", "h", "경보"), el("div", "h", "경보 없음"),
      el("div", "h", "공격"), cell(b.tp, "TP"), cell(b.fn, "FN 놓침"),
      el("div", "h", "정상"), cell(b.fp, "FP 오탐"), cell(b.tn, "TN"));
    const more = el("details", "more");
    more.append(el("summary", "", "규칙별 · 정답 종류별 · 한계"),
      table(["규칙", "TP", "FP", "FN", "정밀도", "재현율"], Object.entries(rep.metrics.per_rule || {}).map(([k, x]) => {
        const tr = el("tr"); tr.append(td(k, "mono"), td(x.tp), td(x.fp), td(x.fn), td(pct(x.precision)), td(pct(x.recall))); return tr;
      })),
      table(["정답", "frame", "경보", "경보율"], Object.entries(rep.metrics.per_class || {}).sort((a, c) => c[1].frames - a[1].frames).map(([k, x]) => {
        const tr = el("tr"); tr.append(td(k, ""), td(x.frames), td(x.alerted_frames), td(pct(x.alert_rate))); return tr;
      })));
    if (rep.limitations) { const ul = el("ul", "why"); rep.limitations.forEach((l) => ul.append(el("li", "", l))); more.append(ul); }
    wrap.append(m, cm, more);
    root.append(wrap);
  }
}
async function loadCompare() {
  try {
    const d = await fetch("/api/compare").then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); });
    renderSil(d.sil); renderAutohack(d.autohack);
  } catch (_) { $("cmp-sil").replaceChildren(el("p", "cmp-empty", "불러오지 못했습니다")); }
}

// ---------- boot ----------
setInterval(refreshSlow, 5000);
setInterval(refreshTimeline, 5000);
start();
{
  const h = location.hash;
  if (h === "#log" || h === "#compare") showTab(h.slice(1));
  const m = /^#record=(\d+)$/.exec(h);
  if (m) openDetail(Number(m[1]));
}
