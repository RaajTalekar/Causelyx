"use strict";
/* Causelyx dashboard - vanilla JS, no dependencies, works offline. */

const $ = (id) => document.getElementById(id);
const S = {
  mode: "case", cases: [], caseDetail: null, status: null,
  run: null, es: null, running: false, lastReport: null,
  units: [], shortlist: [], selectedUid: null, failed: new Set(), fixedUid: null, truth: [],
  attempts: {}, repoTokens: 0, bench: { es: null, id: null, rows: {}, order: [], repeats: 1 },
};

/* ---------- helpers ---------- */
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v == null) continue;
    if (k === "class") el.className = v;
    else if (k === "text") el.textContent = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  return el;
}
const fmt = (n) => (n == null || Number.isNaN(n) ? "-" : Number(n).toLocaleString("en-IN"));
const secs = (n) => (n == null ? "-" : n < 10 ? n.toFixed(1) + "s" : Math.round(n) + "s");
async function api(path, opts) {
  const res = await fetch(path, opts);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}
function toast(msg) {
  const t = $("toast"); t.textContent = msg; t.hidden = false;
  clearTimeout(toast._t); toast._t = setTimeout(() => (t.hidden = true), 2600);
}
const tokensOf = (src) => Math.ceil((src || "").length / 4);

/* ---------- tabs ---------- */
document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => showView(b.dataset.view)));
function showView(v) {
  document.querySelectorAll(".tab").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.view === v)));
  document.querySelectorAll(".view").forEach((s) => (s.hidden = s.id !== "view-" + v));
  if (v === "bench") initBench();
}

/* ---------- rail ---------- */
function setMode(m) {
  S.mode = m;
  $("src-case").setAttribute("aria-pressed", String(m === "case"));
  $("src-path").setAttribute("aria-pressed", String(m === "path"));
  $("box-case").hidden = m !== "case"; $("box-path").hidden = m !== "path";
  if (m === "case") { $("bug").value = S.caseDetail ? S.caseDetail.bug_report : ""; }
  $("src-details").hidden = !(m === "case" && S.caseDetail);
}
$("src-case").onclick = () => setMode("case");
$("src-path").onclick = () => { setMode("path"); $("bug").value = ""; };

function backendChanged() {
  const b = $("backend").value;
  $("box-model").hidden = b === "baseline";
  $("box-key").hidden = b !== "openai";
  if (b === "openai" && $("host").value.includes("11434")) { $("host").value = "https://api.openai.com/v1"; $("model").value = "gpt-4o-mini"; }
  if (b === "ollama" && !$("host").value.includes("11434")) { $("host").value = "http://localhost:11434"; $("model").value = "qwen2.5-coder:7b"; }
  refreshStatus();
}
$("backend").onchange = backendChanged;
$("model").onchange = $("host").onchange = () => refreshStatus();

async function refreshStatus() {
  const b = $("backend").value, dot = $("engine-dot"), msg = $("engine-msg");
  try {
    const st = await api("/api/status?host=" + encodeURIComponent($("host").value) + "&model=" + encodeURIComponent($("model").value));
    S.status = st;
    $("pill-tests").innerHTML = ""; $("pill-tests").append(h("i", { class: "dot " + (st.pytest ? "ok" : "warn") }), h("span", { text: st.pytest ? "pytest ready" : "built-in test runner" }));
    let ok = true, text = "";
    if (b === "baseline") { text = "Rule-based baseline - no model needed"; }
    else if (b === "ollama") { ok = st.ollama.model_ready; text = st.ollama.message; }
    else { text = "Hosted API - code is sent to the server above"; ok = true; }
    dot.className = "dot " + (ok ? "ok" : "bad"); msg.textContent = text;
    const label = b === "ollama" ? (ok ? "Ollama - " + $("model").value : st.ollama.reachable ? "model missing" : "Ollama offline") : b === "baseline" ? "baseline engine" : "hosted API";
    $("pill-engine").innerHTML = ""; $("pill-engine").append(h("i", { class: "dot " + (ok ? "ok" : "bad") }), h("span", { text: label }));
  } catch (e) { dot.className = "dot bad"; msg.textContent = "Server not reachable: " + e.message; }
}

function getConfig() {
  const b = $("backend").value;
  return {
    backend: b, model: b === "baseline" ? "rule-based-mutation" : $("model").value.trim(), host: $("host").value.trim(),
    api_key: $("apikey").value, max_attempts: +$("attempts").value || 3, top_k: +$("topk").value || 8,
    use_callee_expansion: $("o-callee").checked, use_test_signal: $("o-signal").checked,
    evidence_first_attempt: $("o-evidence").checked, class_context: $("o-class").checked, explain: $("o-explain").checked,
  };
}
function getSource() {
  const body = { bug_report: $("bug").value, config: getConfig() };
  if (S.mode === "case") { body.source = "case"; body.case_id = $("case-select").value; }
  else { body.source = "path"; body.path = $("repo-path").value.trim(); }
  return body;
}

async function loadCases() {
  S.cases = await api("/api/cases");
  const sel = $("case-select"); sel.innerHTML = "";
  const order = { easy: 0, medium: 1, hard: 2 };
  [...S.cases].sort((a, b) => order[a.difficulty] - order[b.difficulty] || a.id.localeCompare(b.id)).forEach((c) =>
    sel.append(h("option", { value: c.id, text: `${c.id}  (${c.difficulty})` })));
  sel.onchange = () => selectCase(sel.value);
  if (S.cases.length) await selectCase(sel.value);
}
async function selectCase(id) {
  S.caseDetail = await api("/api/cases/" + id);
  const c = S.caseDetail;
  if (S.mode === "case") $("bug").value = c.bug_report;
  const tags = $("case-tags"); tags.innerHTML = "";
  tags.append(h("span", { class: "tag diff-" + c.difficulty, text: c.difficulty }), h("span", { class: "tag", text: c.category }));
  c.tags.forEach((t) => tags.append(h("span", { class: "tag", text: t })));
  renderSource(c.files, []);
  $("src-details").hidden = S.mode !== "case";
}

/* ---------- source viewer ---------- */
function renderSource(files, hot) {
  const list = $("src-files"); list.innerHTML = "";
  const names = Object.keys(files);
  const show = (name) => {
    [...list.querySelectorAll("button")].forEach((b) => b.setAttribute("aria-current", String(b.dataset.n === name)));
    const code = $("src-code"); code.innerHTML = "";
    files[name].split("\n").forEach((line, i) => code.append(h("span", { class: "l" + (hot.includes(name + ":" + (i + 1)) ? " hot" : "") }, h("i", { text: i + 1 }), line)));
  };
  names.forEach((n) => list.append(h("li", {}, h("button", { "data-n": n, onclick: () => show(n), text: n }))));
  if (names.length) show(names.find((n) => !n.startsWith("tests/")) || names[0]);
}

/* ---------- stations ---------- */
const STAGES = [["input", "Input"], ["localize", "Bug localization"], ["repair", "AI repair"], ["verify", "Verification"], ["output", "Output"]];
function buildTrack() {
  const t = $("track"); t.innerHTML = "";
  STAGES.forEach(([k, name], i) => t.append(h("div", { class: "station s-" + k, id: "st-" + k, "data-state": "idle" },
    h("div", { class: "nm" }, h("span", { class: "num", text: i + 1 }), name), h("div", { class: "txt", id: "stt-" + k, text: "waiting" }))));
}
function station(k, state, text) {
  const el = $("st-" + k); if (!el) return;
  if (state) el.dataset.state = state;
  if (text != null) $("stt-" + k).textContent = text;
}
function hotLoop(text) {
  const l = $("loop"); l.classList.add("hot"); $("loop-text").textContent = text;
  clearTimeout(hotLoop._t); hotLoop._t = setTimeout(() => { l.classList.remove("hot"); $("loop-text").textContent = "If the tests still fail, the patch is rolled back and the next attempt starts"; }, 3200);
}

/* ---------- run ---------- */
function resetRunUI() {
  S.units = []; S.shortlist = []; S.selectedUid = null; S.failed = new Set(); S.fixedUid = null; S.truth = []; S.attempts = {}; S.lastReport = null;
  $("empty").hidden = true; $("live").hidden = false;
  buildTrack();
  ["sec-baseline", "sec-localize", "sec-repair", "sec-output"].forEach((i) => ($(i).hidden = true));
  $("verdict").hidden = true; $("verdict").className = "verdict";
  $("attempt-list").innerHTML = ""; $("rca").innerHTML = ""; $("map").innerHTML = ""; $("shortlist").innerHTML = "";
  $("funnel").innerHTML = ""; $("saved").textContent = ""; $("reason").hidden = true; $("rerank-stream").hidden = true; $("rerank-stream").textContent = "";
  $("edges").querySelectorAll("path.e").forEach((p) => p.remove());
}
function setRunning(on) {
  S.running = on;
  const b = $("run");
  b.textContent = on ? "Stop" : "Run Causelyx"; b.classList.toggle("stop", on);
  $("preview").disabled = on;
}
$("run").onclick = async () => {
  if (S.running) { if (S.run) api("/api/runs/" + S.run + "/cancel", { method: "POST", body: "{}" }); return; }
  const body = getSource();
  if (!body.bug_report.trim()) return toast("Write a bug report first.");
  try {
    resetRunUI(); station("input", "running", "Starting...");
    const { id } = await api("/api/runs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    S.run = id; setRunning(true);
    if (S.es) S.es.close();
    S.es = new EventSource("/api/runs/" + id + "/events");
    S.es.onmessage = (m) => onEvent(JSON.parse(m.data));
    S.es.addEventListener("end", () => { S.es.close(); setRunning(false); });
    S.es.onerror = () => { if (S.es.readyState === EventSource.CLOSED) setRunning(false); };
  } catch (e) { toast(e.message); setRunning(false); $("live").hidden = true; $("empty").hidden = false; }
};

function stageText(ev) {
  const s = ev.stage, st = ev.state;
  if (s === "input") return st === "running" ? "Checking model and repository" : st === "done" ? "Ready" : ev.message;
  if (s === "verify") {
    if (st === "running") return ev.phase === "baseline" ? "Running baseline tests" : "Running tests, attempt " + ev.attempt;
    if (st === "idle") return `baseline: ${ev.failing} failing, ${ev.passing} passing`;
    if (st === "done") return `${ev.passed} tests pass`;
    if (st === "failed") return ev.message || "no patch passed";
  }
  if (s === "localize") return st === "running" ? "Scoring functions" : st === "done" ? "selected " + ev.selected : ev.message;
  if (s === "repair") return st === "running" ? "Attempt " + ev.attempt : st === "done" ? "patch accepted" : st === "failed" ? "no fix accepted" : "";
  if (s === "output") return st === "running" ? "Writing root cause" : "complete";
  return null;
}

function onEvent(ev) {
  switch (ev.type) {
    case "run_start":
      $("pill-engine").lastChild.textContent = ev.label; break;
    case "stage": {
      const st = ev.state === "idle" ? "idle" : ev.state;
      const text = stageText(ev);
      station(ev.stage, st, text);
      if (ev.stage === "verify" && ev.state === "idle") $("st-verify").dataset.state = "idle";
      if (ev.state === "failed" && ev.message) stageFailed(ev);
      if (ev.stage === "repair" && ev.state === "running") $("sec-repair").hidden = false;
      break;
    }
    case "baseline": renderBaseline(ev); break;
    case "index":
      S.units = ev.units; S.repoTokens = ev.repo_tokens_est; $("sec-localize").hidden = false;
      $("loc-sub").textContent = `${ev.units_total} functions in ${ev.files_total} files - keywords: ${ev.keywords.slice(0, 8).join(", ") || "none"}`;
      renderMap(); renderFunnel(); break;
    case "shortlist":
      S.shortlist = ev.units; renderMap(); renderShortlist(ev.fallback); renderFunnel();
      station("localize", "running", `${ev.units.length} candidates, asking the model`);
      $("rerank-stream").hidden = false; break;
    case "llm_token": routeToken(ev); break;
    case "selected":
      S.selectedUid = ev.unit.uid; $("rerank-stream").hidden = true;
      $("reason").hidden = false; $("reason").textContent = "";
      $("reason").append(h("b", { text: ev.unit.qualname + ": " }), ev.reason + (ev.llm_used ? "" : ""));
      renderMap(); renderShortlist(); renderFunnel(); break;
    case "attempt_start": startAttempt(ev); break;
    case "patch": showPatch(ev); break;
    case "verify_result": showVerify(ev); break;
    case "rollback": hotLoop("Tests still failing: patch rolled back, original file restored"); break;
    case "attempt_end": endAttempt(ev.attempt); break;
    case "switch_unit":
      S.selectedUid = ev.to.uid; renderMap(); renderShortlist();
      $("attempt-list").append(h("div", { class: "reason", text: `Switching to the next suspect: ${ev.to.qualname} (${ev.reason}; functions called by the failed one are tried first).` })); break;
    case "root_cause": renderRCA(ev.root_cause); break;
    case "fatal": toast(ev.message); station("input", "failed", ev.message); setRunning(false); break;
    case "run_end": finish(ev.report); break;
  }
}
function stageFailed(ev) { /* the verdict banner explains; nothing else to do */ }

function routeToken(ev) {
  if (ev.stage === "localize") { const s = $("rerank-stream"); s.hidden = false; s.textContent += ev.text; s.scrollTop = s.scrollHeight; }
  else if (ev.stage === "repair") { const a = S.attempts[ev.attempt]; if (a) { a.stream.hidden = false; a.raw += ev.text; a.stream.textContent = a.raw; a.stream.scrollTop = a.stream.scrollHeight; } }
  else if (ev.stage === "explain") { let s = $("rca-stream"); if (!s) { $("sec-output").hidden = false; $("rca").innerHTML = ""; s = h("pre", { class: "stream", id: "rca-stream", style: "grid-column:1/-1" }); $("rca").append(s); } s.textContent += ev.text; }
}

/* ---------- baseline ---------- */
function renderBaseline(ev) {
  const tr = ev.test_run; $("sec-baseline").hidden = false;
  $("baseline-sub").textContent = `${ev.runner === "pytest" ? "pytest" : "built-in runner"} - ${tr.duration.toFixed(1)}s`;
  const box = $("baseline"); box.innerHTML = "";
  if (!tr.clean) box.append(h("p", { class: "chip bad", text: "Unreliable: " + tr.reason }));
  box.append(h("div", { class: "testline", style: "border:0;padding:0 0 8px" }, h("b", { text: `${tr.failed + tr.errors} failing, ${tr.passed} passing` }),
    ...tr.failed_tests.map((t) => h("span", { class: "tpill fail", text: t }))));
  box.append(h("details", {}, h("summary", { text: "Test output", style: "cursor:pointer;color:var(--muted)" }), h("pre", { class: "out", text: tr.output })));
}

/* ---------- map / funnel / shortlist ---------- */
function shortMap() { const m = {}; S.shortlist.forEach((u, i) => (m[u.uid] = { ...u, rank: i + 1 })); return m; }
function renderMap() {
  const map = $("map"); map.innerHTML = "";
  const sm = shortMap(), groups = {};
  S.units.forEach((u) => (groups[u.file] = groups[u.file] || []).push(u));
  Object.keys(groups).sort().forEach((f) => {
    const g = h("div", { class: "fgroup" }, h("h4", { text: f }));
    const tiles = h("div", { class: "tiles" });
    groups[f].forEach((u) => {
      const s = sm[u.uid];
      let cls = "tile";
      if (s) cls += " " + (s.origin || "keyword") + (s.origin === "keyword" ? (s.score >= 5 ? " s3" : s.score >= 3 ? " s2" : "") : "");
      if (s && s.test_signal && s.origin !== "callee") cls += " test";
      if (S.failed.has(u.uid)) cls += " failed";
      if (u.uid === S.selectedUid && !S.failed.has(u.uid)) cls += " selected";
      if (u.uid === S.fixedUid) cls += " fixed";
      if (S.truth.some((t) => t.file === u.file && (t.function === u.name || t.function === u.qualname))) cls += " truth";
      const tip = s ? `#${s.rank} score ${s.score}${s.test_signal ? " (+" + s.test_signal + " test evidence)" : ""}${s.keyword_hits.length ? " - matches: " + s.keyword_hits.join(", ") : ""} - ${s.origin}` : "not a candidate";
      tiles.append(h("span", { class: cls, "data-uid": u.uid, title: u.qualname + "  " + u.file + ":" + u.start + "-" + u.end + "\n" + tip, text: u.qualname }));
    });
    g.append(tiles); map.append(g);
  });
  requestAnimationFrame(drawEdges);
}
function drawEdges() {
  const svg = $("edges"); svg.querySelectorAll("path.e").forEach((p) => p.remove());
  const wrap = $("mapwrap").getBoundingClientRect();
  const el = (uid) => $("map").querySelector(`[data-uid="${CSS.escape(uid)}"]`);
  const sm = S.shortlist;
  sm.filter((u) => u.origin === "callee").forEach((callee) => {
    const caller = sm.find((c) => c.origin !== "callee" && c.calls && c.calls.includes(callee.name));
    if (!caller) return;
    const a = el(caller.uid), b = el(callee.uid); if (!a || !b) return;
    const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
    const x1 = ra.left + ra.width / 2 - wrap.left, y1 = ra.bottom - wrap.top, x2 = rb.left + rb.width / 2 - wrap.left, y2 = rb.top - wrap.top;
    const up = y2 < y1;
    const sy = up ? ra.top - wrap.top : y1, ey = up ? rb.bottom - wrap.top : y2;
    const cx = (x1 + x2) / 2, cy = (sy + ey) / 2 + (Math.abs(x1 - x2) < 8 ? 0 : 0);
    const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
    p.setAttribute("class", "e"); p.setAttribute("marker-end", "url(#ah)");
    p.setAttribute("d", `M${x1},${sy} Q${cx + (x1 < x2 ? -12 : 12)},${cy} ${x2},${ey}`);
    svg.append(p);
  });
}
window.addEventListener("resize", () => requestAnimationFrame(drawEdges));

function renderFunnel() {
  const f = $("funnel"); f.innerHTML = "";
  const repo = S.repoTokens || 1, sl = S.shortlist.reduce((a, u) => a + tokensOf(u.source), 0);
  const sel = S.shortlist.find((u) => u.uid === S.selectedUid), seltok = sel ? tokensOf(sel.source) : 0;
  const step = (n, l, pct) => h("div", { class: "fstep" }, h("div", { class: "n", text: n }), h("div", { class: "l", text: l }), h("div", { class: "bar", style: `width:${Math.max(pct, 1.5)}%` }));
  f.append(step(S.units.length + " functions", "~" + fmt(S.repoTokens) + " tokens in the repository", 100));
  if (S.shortlist.length) f.append(step(S.shortlist.length + " suspects", "~" + fmt(sl) + " tokens shown to the re-ranker", (100 * sl) / repo));
  if (sel) f.append(step("1 function", "~" + fmt(seltok) + " tokens shown to the repair step", (100 * seltok) / repo));
  if (S.lastReport) f.append(step(fmt(S.lastReport.tokens_in) + " tokens", "actually consumed by the model (input)", (100 * S.lastReport.tokens_in) / repo));
  const saved = S.shortlist.length ? Math.max(0, 100 - (100 * sl) / repo) : 0;
  $("saved").innerHTML = S.shortlist.length && S.units.length > S.shortlist.length ? `The model never sees the other <b>${S.units.length - S.shortlist.length} functions</b> - about <b>${saved.toFixed(0)}%</b> of the repository stays out of its context.` : "";
}
function renderShortlist() {
  const t = $("shortlist"); t.innerHTML = "";
  t.append(h("tr", {}, ...["#", "Function", "Location", "Score", "Why it is on the list"].map((x, i) => h("th", { class: i === 3 ? "num" : "", text: x }))));
  S.shortlist.forEach((u, i) => {
    const why = [];
    if (u.origin === "fallback") why.push(h("span", { class: "chip fallback", text: "small-repo fallback" }));
    if (u.keyword_hits.length) why.push(h("span", { class: "chip keyword", text: "words: " + u.keyword_hits.slice(0, 4).join(", ") }));
    if (u.test_signal) why.push(h("span", { class: "chip test", text: "failing test touches it" }));
    if (u.origin === "callee") why.push(h("span", { class: "chip callee", text: "called by a top match" }));
    t.append(h("tr", { class: u.uid === S.selectedUid ? "sel" : "" }, h("td", { text: i + 1 }), h("td", { class: "mono", text: u.qualname }),
      h("td", { class: "mono", text: u.file + ":" + u.start + "-" + u.end }), h("td", { class: "num", text: u.score }), h("td", {}, ...why)));
  });
}

/* ---------- attempts ---------- */
function startAttempt(ev) {
  $("sec-repair").hidden = false;
  $("rep-sub").textContent = `attempt ${ev.number} of ${ev.max}`;
  S.selectedUid = ev.unit.uid; renderMap(); renderShortlist();
  const a = {
    raw: "", chip: h("span", { class: "chip", text: "generating" }),
    stream: h("pre", { class: "stream" }), body: h("div", { class: "body" }), note: h("div", { class: "note", hidden: true }),
  };
  a.el = h("div", { class: "attempt" }, h("header", {}, h("b", { text: `Attempt ${ev.number}` }), h("span", { class: "mono", text: ev.unit.qualname }),
    h("span", { class: "hint", style: "margin:0", text: ev.unit_attempt > 1 ? `try ${ev.unit_attempt} on this function` : "" }), h("span", { style: "margin-left:auto" }, a.chip)), a.body, a.note);
  a.body.append(a.stream);
  S.attempts[ev.number] = a; a.unit = ev.unit;
  $("attempt-list").append(a.el); a.el.scrollIntoView({ block: "nearest", behavior: "smooth" });
}
function diffEl(diff) {
  const d = h("div", { class: "diff" });
  diff.split("\n").forEach((line) => {
    if (line.startsWith("--- ") || line.startsWith("+++ ")) return;
    const cls = line.startsWith("@@") ? "hunk" : line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : "";
    d.append(h("div", { class: "ln " + cls }, h("span", { class: "g", text: line.startsWith("@@") ? "" : line[0] || " " }), line.startsWith("@@") ? line : line.slice(1)));
  });
  return d;
}
function showPatch(ev) {
  const a = S.attempts[ev.attempt]; if (!a) return;
  a.stream.hidden = true;
  if (a.raw.trim()) a.body.append(h("details", { style: "padding:6px 14px;border-bottom:1px solid var(--line-soft)" }, h("summary", { text: "Raw model reply", style: "cursor:pointer;color:var(--muted);font-size:12.5px" }), h("pre", { class: "out", text: a.raw })));
  a.body.append(diffEl(ev.diff));
  a.chip.textContent = "testing patch"; station("repair", "running", "attempt " + ev.attempt + ": patch written");
}
function showVerify(ev) {
  const a = S.attempts[ev.attempt]; if (!a) return;
  const tr = ev.test_run;
  const row = h("div", { class: "testline" }, h("b", { text: ev.accepted ? "All tests pass" : tr.clean ? `${tr.failed + tr.errors} still failing` : "Unclean run" }),
    h("span", { class: "tpill " + (tr.failed + tr.errors ? "fail" : "pass"), text: `${tr.passed} passed, ${tr.failed + tr.errors} failed` }),
    ...(tr.clean ? tr.failed_tests.slice(0, 4).map((t) => h("span", { class: "tpill fail", text: t })) : [h("span", { class: "chip bad", text: tr.reason })]));
  a.body.append(row);
  if (!ev.accepted && ev.failure_text) a.body.append(h("details", { style: "padding:6px 14px" }, h("summary", { text: "Test output after this patch", style: "cursor:pointer;color:var(--muted);font-size:12.5px" }), h("pre", { class: "out", text: ev.failure_text })));
  station("verify", "running", `attempt ${ev.attempt}: ${tr.passed} passed, ${tr.failed + tr.errors} failed`);
}
function endAttempt(att) {
  const a = S.attempts[att.number]; if (!a) return;
  a.stream.hidden = true;
  const labels = { accepted: ["accepted", "ok"], rejected: ["rolled back", "bad"], not_applied: ["not applied", "bad"], conflict: ["conflict", "bad"], error: ["model error", "bad"] };
  const [txt, kind] = labels[att.status] || [att.status, ""];
  a.chip.textContent = txt; a.chip.className = "chip " + kind; a.el.classList.add(att.status);
  a.note.hidden = false; a.note.textContent = att.note + (att.tokens_in || att.tokens_out ? `  (${fmt(att.tokens_in)} in / ${fmt(att.tokens_out)} out tokens, ${secs(att.seconds)})` : "");
  if (att.status === "accepted") S.fixedUid = att.unit_uid; else S.failed.add(att.unit_uid);
  if (att.status === "accepted") S.failed.delete(att.unit_uid);
  renderMap(); renderShortlist();
}

/* ---------- root cause, verdict ---------- */
function renderRCA(rc) {
  $("sec-output").hidden = false;
  const box = $("rca"); box.innerHTML = "";
  $("rca-sub").textContent = rc.source === "llm" ? "explained by the model" : "built from the AST diff (no model text)";
  box.append(h("div", {}, h("span", { class: "cat", text: labelFor(rc.category) }),
    h("h3", { text: "What went wrong" }), h("p", { text: rc.summary }),
    h("h3", { text: "Why the test failed" }), h("p", { text: rc.why_tests_failed }),
    h("h3", { text: "How to prevent it" }), h("p", { text: rc.prevention })),
    h("div", { id: "ledger" }));
  if (rc.change_kind) box.firstChild.append(h("p", { class: "hint", text: "Edit: " + rc.change_kind }));
  if (S.lastReport) renderLedger(S.lastReport);
  $("st-output").dataset.state = "done"; station("output", "done", labelFor(rc.category));
}
const LABELS = { "off-by-one": "Off-by-one error", "boundary-condition": "Boundary condition", "wrong-comparison": "Wrong comparison", "wrong-operator": "Wrong operator", "wrong-boolean-operator": "Wrong and/or", "wrong-constant": "Wrong constant", "wrong-variable": "Wrong variable", "sort-order": "Wrong sort order", "case-sensitivity": "Case sensitivity", "shared-state-mutation": "Mutated shared state", "missing-edge-case": "Missing edge case", "missing-logic": "Missing logic", "extra-logic": "Extra logic", "logic-error": "Logic error" };
const labelFor = (c) => LABELS[c] || c || "Logic error";
function renderLedger(r) {
  const box = $("ledger"); if (!box) return;
  box.innerHTML = "";
  const t = r.tokens || {}, row = (k, v) => [h("dt", { text: k }), h("dd", { text: v })];
  const dl = h("dl", { class: "kv" },
    ...row("Re-ranking tokens", fmt((t.select || {}).in + (t.select || {}).out || 0)),
    ...row("Repair tokens", fmt((t.repair || {}).in + (t.repair || {}).out || 0)),
    ...row("Explanation tokens", fmt((t.explain || {}).in + (t.explain || {}).out || 0)),
    ...row("Total tokens", fmt(r.tokens_total)),
    ...row("Attempts", r.attempts.length),
    ...row("Total time", secs(r.total_seconds)),
    ...row("Cost", r.config.backend === "openai" ? "see provider" : "0 (runs locally)"));
  box.append(h("h3", { text: "Run ledger", style: "margin:0 0 8px;font-size:13px;color:var(--muted)" }), dl);
}

function finish(r) {
  S.lastReport = r; setRunning(false);
  const v = $("verdict"); v.hidden = false; v.innerHTML = "";
  const cls = r.status === "verified" ? "ok" : r.status === "not_fixed" ? "no" : "stop";
  v.className = "verdict " + cls;
  const title = { verified: "Verified fix", not_fixed: "No verified fix", could_not_run: "Could not run" }[r.status];
  const mark = { verified: "✓", not_fixed: "✕", could_not_run: "!" }[r.status];
  const text = h("div", {}, h("h3", { text: title }), h("p", { text: r.message }));
  if (r.ground_truth) {
    S.truth = r.ground_truth.faulty;
    if (r.status === "verified" && !r.ground_truth.fixed_unit_correct) text.append(h("p", { style: "font-size:12.5px;color:var(--repair);font-weight:700", text: "Heads-up: the tests pass, but the patch is in a different function than the seeded bug - a plausible fix that may treat the symptom, not the root cause." }));
    text.append(h("p", { style: "font-size:12.5px", text: `Ground truth: the seeded bug is in ${r.ground_truth.faulty.map((f) => f.function).join(" or ")}. Shortlist ${r.ground_truth.shortlist_hit ? "contained" : "missed"} it.` }));
  }
  const actions = h("div", { class: "actions" });
  if (r.status === "verified") {
    actions.append(h("button", { class: "btn small", text: "Copy diff", onclick: () => { navigator.clipboard.writeText(r.diff); toast("Diff copied"); } }));
    if (S.mode === "path") actions.append(h("button", { class: "btn small", text: "Apply fix to my repository", onclick: applyFix }));
  }
  if (r.status !== "could_not_run" || true) actions.append(h("button", { class: "btn small", text: "Download report", onclick: () => downloadReport(r) }));
  if (r.status === "could_not_run" && $("backend").value !== "baseline") actions.append(h("button", { class: "btn small", text: "Use rule-based baseline", onclick: () => { $("backend").value = "baseline"; backendChanged(); toast("Switched to the baseline engine - press Run"); } }));
  v.append(h("span", { class: "badge", text: mark }), text, actions);
  if (r.status === "not_fixed") { station("repair", "failed", "no fix accepted"); station("verify", "failed", "no patch passed"); }
  if (r.status === "verified") { station("localize", "done"); }
  if (r.status === "could_not_run") { /* failing station is already marked */ }
  renderMap(); renderFunnel(); renderShortlist();
  if (r.status === "verified" && !r.root_cause) { station("output", "done", "report ready"); }
  if (S.lastReport && $("ledger")) renderLedger(r);
  if (r.status !== "verified" && !r.root_cause) { /* no RCA section */ }
}
async function applyFix() {
  try { const r = await api("/api/runs/" + S.run + "/apply", { method: "POST", body: "{}" }); toast("Fix written to " + r.file); }
  catch (e) { toast(e.message); }
}
function downloadReport(r) {
  const blob = new Blob([JSON.stringify(r, null, 2)], { type: "application/json" });
  const a = h("a", { href: URL.createObjectURL(blob), download: "causelyx-report.json" }); a.click();
}

/* ---------- localization preview ---------- */
$("preview").onclick = async () => {
  const body = getSource(); if (!body.bug_report.trim()) return toast("Write a bug report first.");
  resetRunUI(); buildTrack(); station("input", "done", "Preview only - no model used"); $("preview").disabled = true;
  try {
    const r = await api("/api/localize", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (r.baseline) renderBaseline({ test_run: r.baseline, runner: r.baseline.runner });
    S.units = r.units; S.repoTokens = r.repo_tokens_est; S.shortlist = r.shortlist;
    $("sec-localize").hidden = false;
    $("loc-sub").textContent = `${r.units_total} functions in ${r.files_total} files - keywords: ${r.keywords.slice(0, 8).join(", ") || "none"}`;
    station("localize", "done", r.shortlist.length ? `${r.shortlist.length} candidates` : "no candidates");
    renderMap(); renderFunnel(); renderShortlist();
    if (!r.shortlist.length) $("reason").hidden = false, ($("reason").textContent = r.empty_reason);
  } catch (e) { toast(e.message); }
  $("preview").disabled = false;
};

/* ---------- benchmark ---------- */
function initBench() { loadAblation(); loadSaved(); }
async function loadAblation() {
  const t = $("ablation"); if (t.dataset.loaded) return;
  t.innerHTML = ""; t.append(h("tr", {}, h("td", { text: "Computing..." })));
  try {
    const ab = await api("/api/ablation"); renderAblation(ab); t.dataset.loaded = "1";
  } catch (e) { t.innerHTML = ""; t.append(h("tr", {}, h("td", { text: e.message }))); }
}
function renderAblation(ab) {
  const t = $("ablation"); t.innerHTML = "";
  t.append(h("tr", {}, ...["Variant", "Fault in shortlist", "Ranked first", "In top 3", "MRR", "Avg list size"].map((x, i) => h("th", { class: i ? "num" : "", text: x }))));
  Object.values(ab.summary).forEach((s, i) => t.append(h("tr", {}, h("td", {}, h("b", { text: s.label })),
    ...[s.recall + "%", s.top1 + "%", s.top3 + "%", s.mrr, s.avg_size].map((x) => h("td", { class: "num", text: x })))));
}
async function loadSaved() {
  try {
    const files = await api("/api/bench/files"); const sel = $("saved-results"); sel.innerHTML = "";
    if (!files.length) { sel.append(h("option", { value: "", text: "(none yet)" })); return; }
    sel.append(h("option", { value: "", text: "Choose a saved run..." }));
    files.forEach((f) => sel.append(h("option", { value: f.name, text: `${f.meta.backend} ${f.meta.model} - ${f.meta.created} - ${f.summary.repair_rate}%` })));
    sel.onchange = async () => { if (!sel.value) return; const d = await api("/api/bench/file?name=" + encodeURIComponent(sel.value)); showBenchResult(d); };
  } catch (e) { /* ignore */ }
}
function showBenchResult(d) {
  S.bench.rows = {}; S.bench.order = []; S.bench.repeats = d.meta.repeats;
  d.results.forEach((r) => { if (!S.bench.rows[r.case]) { S.bench.rows[r.case] = { meta: r, runs: [] }; S.bench.order.push(r.case); } S.bench.rows[r.case].runs.push(r); });
  renderBenchTable(); renderSummary(d.summary); if (d.ablation) renderAblation(d.ablation);
  $("bench-msg").textContent = `${d.meta.backend} / ${d.meta.model} - ${d.meta.created} - ${d.meta.seconds}s`;
}
$("bench-run").onclick = async () => {
  const cfg = getConfig();
  try {
    const cases = await api("/api/cases");
    S.bench.rows = {}; S.bench.order = cases.map((c) => c.id); S.bench.repeats = +$("repeats").value;
    cases.forEach((c) => (S.bench.rows[c.id] = { meta: c, runs: [] }));
    renderBenchTable(); $("bench-summary").hidden = true; $("bench-charts").hidden = true;
    const { id } = await api("/api/bench", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ config: cfg, repeats: S.bench.repeats }) });
    S.bench.id = id; $("bench-run").hidden = true; $("bench-stop").hidden = false; $("bench-progress").hidden = false;
    $("bench-msg").textContent = "Running... each bug is repaired on a fresh copy.";
    const es = new EventSource("/api/bench/" + id + "/events"); S.bench.es = es;
    es.onmessage = (m) => onBench(JSON.parse(m.data));
    es.addEventListener("end", () => { es.close(); benchIdle(); });
  } catch (e) { toast(e.message); }
};
$("bench-stop").onclick = () => { if (S.bench.id) api("/api/bench/" + S.bench.id + "/cancel", { method: "POST", body: "{}" }); };
function benchIdle() { $("bench-run").hidden = false; $("bench-stop").hidden = true; $("bench-progress").hidden = true; loadSaved(); }
function onBench(ev) {
  if (ev.type === "case_start") { const r = S.bench.rows[ev.case]; if (r) r.running = true; renderBenchTable(); }
  else if (ev.type === "case_done") {
    const r = S.bench.rows[ev.result.case]; if (r) { r.running = false; r.runs.push(ev.result); }
    $("bench-progress").firstChild.style.width = (100 * ev.done / ev.total) + "%";
    renderBenchTable(); renderSummary(ev.summary);
  } else if (ev.type === "bench_done") {
    $("bench-msg").textContent = "Finished. Saved as evaluation/results/" + ev.file; renderSummary(ev.summary); renderAblation(ev.ablation);
  } else if (ev.type === "fatal") { toast(ev.message); $("bench-msg").textContent = ev.message; benchIdle(); }
}
function renderBenchTable() {
  const t = $("bench-table"); t.innerHTML = "";
  t.append(h("tr", {}, ...["Bug", "Level", "Defect type", "Result", "Fault located", "Attempts", "Tokens", "Time"].map((x, i) => h("th", { class: i > 4 ? "num" : "", text: x }))));
  S.bench.order.forEach((id) => {
    const r = S.bench.rows[id], runs = r.runs, n = S.bench.repeats;
    const dots = h("span", { class: "dots" }); for (let i = 0; i < n; i++) dots.append(h("i", { class: runs[i] ? (runs[i].fixed ? (runs[i].fix_at_fault === false ? "warn" : "ok") : "no") : "" }));
    const avg = (k) => (runs.length ? runs.reduce((a, x) => a + x[k], 0) / runs.length : null);
    const loc = runs.length ? runs.filter((x) => x.shortlist_hit).length + "/" + runs.length : (r.running ? "..." : "");
    t.append(h("tr", {}, h("td", { class: "mono", text: id }), h("td", { class: "diff-" + r.meta.difficulty, text: r.meta.difficulty }), h("td", { text: r.meta.category }),
      h("td", {}, dots, r.running ? " running" : ""), h("td", { text: loc }), h("td", { class: "num", text: runs.length ? avg("attempts").toFixed(1) : "" }),
      h("td", { class: "num", text: runs.length ? fmt(Math.round(avg("tokens"))) : "" }), h("td", { class: "num", text: runs.length ? secs(avg("seconds")) : "" })));
  });
  $("bench-table-sub").textContent = "each square is one run: green = verified fix in the faulty function, amber = tests pass but a different function was changed, red = no fix";
}
function renderSummary(s) {
  if (!s || !s.runs) return;
  $("bench-summary").hidden = false; $("bench-charts").hidden = false;
  const box = $("bench-ledger"); box.innerHTML = "";
  [[s.repair_rate + "%", `tests pass (${s.fixed}/${s.runs})`], ...(s.correct_fix_rate != null ? [[s.correct_fix_rate + "%", "fixed in the faulty function"]] : []), [s.localization_recall + "%", "fault in shortlist"], [s.selection_accuracy + "%", "right function selected"],
   [fmt(s.avg_tokens), "avg tokens per run"], [s.tokens_per_fix == null ? "-" : fmt(s.tokens_per_fix), "tokens per verified fix"], [secs(s.avg_seconds), "avg time per run"]]
    .forEach(([n, l]) => box.append(h("div", {}, h("div", { class: "n", text: n }), h("div", { class: "l", text: l }))));
  const bars = (el, data, color) => { el.innerHTML = ""; Object.entries(data).forEach(([k, v]) => { el.append(h("span", { text: k }), h("span", { class: "track" }, h("i", { style: `width:${v || 0}%;--c:${color}` })), h("span", { class: "v", text: v == null ? "-" : v + "%" })); }); };
  bars($("chart-cat"), s.by_category, "var(--localize)"); bars($("chart-diff"), s.by_difficulty, "var(--repair)");
}

/* ---------- init ---------- */
(async function init() {
  buildTrack();
  try { await loadCases(); } catch (e) { toast("Could not load cases: " + e.message); }
  setMode("case"); await refreshStatus();
  if (S.status && !S.status.ollama.model_ready) { $("backend").value = S.status.ollama.reachable ? "ollama" : "ollama"; }
})();
