"use strict";
// Read-only client: only GET requests and one EventSource. Nothing here can
// change IDPS records or send anything toward the vehicle side.
const $ = (id) => document.getElementById(id);
const fmt = (n) => (n == null ? "–" : Number(n).toLocaleString("ko-KR"));
const STALE_S = 3; // display choice only: when to show "no data" vs "no detections"

const RULE_KO = {
  GATEWAY_INPUT_REJECTED: "Gateway 기본 검증 거부",
};
const ACTION_KO = {
  baseline_reject: "기본 검증 거부",
  observe_candidate: "관측 후보 (차단 안 함)",
  drop_candidate: "차단 후보",
  idps_drop: "IPS 실제 차단",
  forwarded: "전달",
  baseline_rejected: "기본 검증 거부",
  pending: "IPS 판정 요청",
  diagnostic_ignored: "진단 frame (판정 제외)",
};
const STATUS_KO = {
  OK: "정상", UNKNOWN_ID: "미등록 ID", DLC: "DLC 오류", CRC: "CRC 오류", RESERVED: "예약 비트 오류",
  NOT_VALID: "valid 비트 꺼짐", RANGE: "신호 범위 초과", COUNTER_DUPLICATE: "counter 중복",
  COUNTER_JUMP: "counter 점프", ARG: "인자 오류", FRAME_FORMAT: "frame 형식 오류", DIAGNOSTIC: "진단",
};

const state = {
  run: "", es: null, lastId: 0, paused: false, sound: false, audio: null,
  rate: [], prevTotal: null, prevAt: null, lastChangeAt: Date.now(), events: 0,
  toastQueue: 0, toastTimer: null, lastBeep: 0, runs: [], gen: 0,
};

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
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}
function wallTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleTimeString("ko-KR", { hour12: false }) + "." + String(d.getMilliseconds()).padStart(3, "0");
}
function pill(id, cls, text) {
  const p = $(id);
  p.className = "pill " + cls;
  p.querySelector("b").textContent = text;
}

// ---------- events list + alarms ----------
function eventItem(r) {
  const li = el("li", r.kind === "security" ? "sec" : "app");
  const title = r.kind === "security"
    ? `🚨 ${RULE_KO[r.rule_id] || r.rule_id} · ${r.can_id_hex}`
    : r.bypassed ? `⚠ IDPS 우회: 기존 검증만 적용 · ${r.can_id_hex}`
    : `🛡 ${ACTION_KO[r.action] || r.action} · ${r.can_id_hex}`;
  li.append(el("span", "t", title));
  const ack = el("button", "", "확인");
  ack.type = "button";
  ack.onclick = () => { li.classList.add("acked"); ack.remove(); };
  li.append(ack);
  const detail = [
    wallTime(r.ingested_wall),
    `data ${r.data}`,
    `검증 ${STATUS_KO[r.status_name] || r.status_name}`,
    `처리 ${ACTION_KO[r.action] || r.action}`,
    `seq ${r.session}:${r.sequence}`,
  ].join(" · ");
  li.append(el("span", "d", detail));
  return li;
}
function addEvents(rows, alarm) {
  const list = $("events");
  for (const r of rows) {
    state.lastId = Math.max(state.lastId, r.id);
    list.prepend(eventItem(r));
    state.events++;
    if (alarm && r.kind === "security") raise(r);
  }
  while (list.children.length > 300) list.lastChild.remove();
  $("ev-count").textContent = `화면 ${fmt(Math.min(state.events, 300))}건`;
}
function raise(r) {
  state.toastQueue++;
  if (!state.toastTimer) {
    // Coalesce bursts: at most one toast per second, with the count of the rest.
    flushToast(r);
    state.toastTimer = setTimeout(() => { state.toastTimer = null; if (state.toastQueue) flushToast(null); }, 1000);
  }
  $("k-ids").parentElement.classList.add("on");
  const now = Date.now();
  if (state.sound && now - state.lastBeep > 2000) { state.lastBeep = now; beep(); }
  if ("Notification" in window && Notification.permission === "granted" && document.hidden) {
    new Notification("CAN 악성 의심 패킷", { body: `${RULE_KO[r.rule_id] || r.rule_id} · ${r.can_id_hex}`, tag: "sil-idps" });
  }
}
function flushToast(r) {
  const n = state.toastQueue;
  state.toastQueue = 0;
  const t = el("div", "toast");
  t.append(el("b", "", "🚨 악성 의심 패킷 탐지"));
  if (r) t.append(el("div", "", `${RULE_KO[r.rule_id] || r.rule_id} · ${r.can_id_hex} · data ${r.data}`));
  else t.append(el("div", "", `이어서 ${fmt(n)}건 더 탐지됨 (오른쪽 이벤트 목록 참고)`));
  $("toasts").prepend(t);
  while ($("toasts").children.length > 3) $("toasts").lastChild.remove();
  setTimeout(() => t.remove(), 6000);
}
function beep() {
  try {
    const ctx = state.audio;
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.frequency.value = 880; g.gain.value = 0.08;
    o.connect(g).connect(ctx.destination);
    o.start(); o.stop(ctx.currentTime + 0.18);
  } catch (_) { /* audio unavailable */ }
}

// ---------- live log ----------
function addLive(rows) {
  if (state.paused || !rows.length) return;
  const body = $("live");
  for (const r of rows) {
    const tr = el("tr", "fresh" + (r.validation_status !== 0 && r.status_name !== "DIAGNOSTIC" ? " rej" : ""));
    tr.append(el("td", "mono", wallTime(r.ingested_wall)), el("td", "mono", r.can_id_hex), el("td", "", r.dlc),
      el("td", "mono", r.data), el("td", "", STATUS_KO[r.status_name] || r.status_name),
      el("td", "", ACTION_KO[r.action] || r.action));
    body.prepend(tr);
  }
  while (body.children.length > 200) body.lastChild.remove();
}

// ---------- status / KPIs ----------
function renderStatus(s) {
  const t = s.totals, p = s.prevention;
  $("k-frames").textContent = fmt(t.observation);
  $("k-ids").textContent = fmt(t.security);
  $("k-drop").textContent = fmt(p.applied);
  $("k-bypass").textContent = fmt(s.bypassed);
  $("k-unconf").textContent = fmt(p.unconfirmed);
  $("f-cand").textContent = fmt(p.candidates);
  $("f-applied").textContent = fmt(p.applied);
  $("f-bypass").textContent = fmt(p.bypassed);
  $("f-unconf").textContent = fmt(p.unconfirmed);
  $("f-inflight").textContent = fmt(p.in_flight);
  $("f-observe").textContent = fmt(p.observe_only);
  $("errs").textContent = s.ingest_errors ? `수집 오류 ${fmt(s.ingest_errors)}건 (/api/ingest-errors)` : "";

  const now = Date.now();
  if (state.prevTotal != null && t.observation !== state.prevTotal) state.lastChangeAt = now;
  if (state.prevTotal != null && state.prevAt != null) {
    const dt = (now - state.prevAt) / 1000;
    const r = dt > 0 ? Math.max(0, (t.observation - state.prevTotal) / dt) : 0;
    state.rate.push(r);
    if (state.rate.length > 60) state.rate.shift();
    $("k-rate").textContent = fmt(Math.round(r));
    drawSpark();
  }
  state.prevTotal = t.observation; state.prevAt = now;

  const hbAge = s.ingest_heartbeat_unix ? s.server_unix - s.ingest_heartbeat_unix : Infinity;
  if (hbAge > STALE_S) pill("fresh", "bad", "수집기 응답 없음");
  else if (!t.observation) pill("fresh", "warn", "아직 수신 없음");
  else if ((now - state.lastChangeAt) / 1000 > STALE_S) pill("fresh", "warn", "CAN 수신 멈춤 (데이터 없음)");
  else if (t.security) pill("fresh", "ok", "수신 중 · 탐지 있음");
  else pill("fresh", "ok", "수신 중 · 탐지 없음");

  const rules = Object.entries(s.rules).sort((a, b) => b[1] - a[1]);
  const box = $("rules");
  box.replaceChildren();
  if (!rules.length) box.append(el("div", "empty", "아직 탐지가 없습니다."));
  const max = Math.max(1, ...rules.map((x) => x[1]));
  for (const [rule, n] of rules) {
    const row = el("div", "bar");
    row.title = `${rule}: ${n}건`;
    row.append(el("span", "", RULE_KO[rule] ? `${RULE_KO[rule]} (${rule})` : rule), el("span", "n", fmt(n)));
    const track = el("div", "track"), fill = el("div", "fill");
    fill.style.width = `${(100 * n) / max}%`;
    track.append(fill); row.append(track); box.append(row);
    if (rule === "GATEWAY_INPUT_REJECTED") {
      for (const [why, m] of Object.entries(s.reject_reasons || {}).sort((a, b) => b[1] - a[1])) {
        const sub = el("div", "bar sub");
        sub.title = `${why}: ${m}건`;
        sub.append(el("span", "", `└ ${STATUS_KO[why] || why}`), el("span", "n", fmt(m)));
        const t2 = el("div", "track"), f2 = el("div", "fill");
        f2.style.width = `${(100 * m) / max}%`;
        t2.append(f2); sub.append(t2); box.append(sub);
      }
    }
  }
}
function drawSpark() {
  const svg = $("spark"), W = 240, H = 48, pad = 4, data = state.rate;
  const max = Math.max(1, ...data);
  const x = (i) => (data.length < 2 ? W : (i * W) / 59);
  const y = (v) => H - pad - (v / max) * (H - 2 * pad);
  const pts = data.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  svg.innerHTML = `<line class="base" x1="0" x2="${W}" y1="${H - pad}" y2="${H - pad}"/><polyline class="line" points="${pts}"/>`;
}
$("spark").addEventListener("mousemove", (e) => {
  const data = state.rate;
  if (!data.length) return;
  const box = e.currentTarget.getBoundingClientRect();
  const i = Math.min(data.length - 1, Math.max(0, Math.round(((e.clientX - box.left) / box.width) * 59)));
  const tip = $("spark-tip");
  tip.hidden = false;
  tip.textContent = `${data.length - 1 - i}초 전 · ${fmt(Math.round(data[i]))} frame/s`;
  const svg = $("spark"), xx = (i * 240) / 59, max = Math.max(1, ...data), yy = 44 - (data[i] / max) * 40;
  drawSpark();
  svg.insertAdjacentHTML("beforeend", `<line class="cross" x1="${xx}" x2="${xx}" y1="0" y2="48"/><circle class="dot" cx="${xx}" cy="${yy}" r="4"/>`);
});
$("spark").addEventListener("mouseleave", () => { $("spark-tip").hidden = true; drawSpark(); });

async function refreshSlow() {
  try {
    const ids = await get("/api/can-ids");
    const body = $("canids");
    body.replaceChildren();
    for (const r of ids) {
      const tr = el("tr", r.rejected ? "rej" : "");
      tr.append(el("td", "mono", r.can_id_hex), el("td", "", fmt(r.frames)), el("td", "", fmt(r.rejected)),
        el("td", "mono", wallTime(r.last_ingested_wall)));
      body.append(tr);
    }
    const runs = await fetch("/api/runs").then((r) => r.json());
    state.runs = runs;
    const sel = $("run");
    for (const r of runs) {
      let o = sel.querySelector(`option[value="${r.id}"]`);
      if (!o) { o = el("option"); o.value = r.id; sel.append(o); }
      // Refresh every time: a run first seen while running gets its manifest later.
      o.textContent = `${r.simulated ? "[시뮬] " : ""}${r.label}${r.manifest ? ` · ${r.manifest.mode} · ${r.manifest.status}` : " · 실행 중"}`;
    }
    const shown = state.run ? runs.filter((r) => String(r.id) === state.run) : runs;
    $("sim-badge").hidden = !shown.some((r) => r.simulated);
  } catch (_) { /* shown by the connection pill */ }
}

// ---------- stream ----------
async function start() {
  const gen = ++state.gen; // a newer start() (run switched) makes this one stale
  if (state.es) { state.es.close(); state.es = null; }
  state.lastId = 0; state.events = 0; state.rate = []; state.prevTotal = null; state.prevAt = null;
  $("events").replaceChildren(); $("live").replaceChildren();
  let loaded = false;
  try {
    const [status, recent, live] = await Promise.all([get("/api/status"), get("/api/events?latest=1&limit=200"), get("/api/observations?limit=50")]);
    if (gen !== state.gen) return;
    addEvents(recent, false);
    addLive(live);
    renderStatus(status);
    loaded = true;
  } catch (e) {
    if (gen !== state.gen) return;
    pill("conn", "bad", "서버 오류");
  }
  const u = q("/api/stream");
  // Without a loaded position the server starts at "now", so old events never re-alarm.
  if (loaded) u.searchParams.set("after", state.lastId);
  const es = new EventSource(u);
  state.es = es;
  es.onopen = () => pill("conn", "ok", "실시간 연결됨");
  es.onerror = () => pill("conn", "warn", "재연결 중…"); // EventSource retries with Last-Event-ID
  es.addEventListener("record", (e) => addEvents([JSON.parse(e.data)], true));
  es.addEventListener("status", (e) => { const s = JSON.parse(e.data); renderStatus(s); addLive(s.tail || []); });
  refreshSlow();
}

$("run").onchange = (e) => { state.run = e.target.value; start(); };
$("pause").onclick = (e) => { state.paused = !state.paused; e.target.setAttribute("aria-pressed", state.paused); e.target.textContent = state.paused ? "다시 보기" : "일시정지"; };
$("sound").onclick = (e) => {
  state.sound = !state.sound;
  if (state.sound && !state.audio) state.audio = new (window.AudioContext || window.webkitAudioContext)();
  e.target.setAttribute("aria-pressed", state.sound);
  e.target.textContent = state.sound ? "🔔 소리 켬" : "🔕 소리 끔";
  if (state.sound) beep();
};
$("notify").onclick = async () => {
  if (!("Notification" in window)) { $("notify").textContent = "알림 미지원"; return; }
  const p = await Notification.requestPermission();
  $("notify").textContent = p === "granted" ? "브라우저 알림 켜짐" : "알림 거부됨";
};
setInterval(refreshSlow, 5000);
start();
