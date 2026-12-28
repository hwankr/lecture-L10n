// 강의 현지화 웹 틀의 화면. 빌드 없이 이 파일 그대로 쓴다.
// 화면은 세 가지다: 차시 목록(#/), 새 차시(#/new), 차시 하나(#/l/이름).
// 서버의 /api/lessons... 를 몇 초마다 다시 읽어 그린다. 상태는 서버가 차시 폴더의 파일에서 읽어 주는 것이 전부다.
"use strict";

const view = document.getElementById("view");
const foot = document.getElementById("foot");
let timer = null;   // 다음에 다시 읽기로 한 예약
let token = 0;      // 화면이 바뀔 때마다 올라간다. 늦게 온 응답이 다른 화면을 덮지 않게 한다
let admin = true;   // 올리기와 실행을 할 수 있는지. 보기 비밀번호로 들어왔으면 false (막는 것은 서버가 한다)

const STATE = { need_input: "입력 필요", blocked: "점검 필요", ready: "실행 전", queued: "대기 중", running: "실행 중",
                done: "완료", failed: "실패", stopped: "멈춤", error: "오류" };
const STEP = { done: "완료", running: "실행 중", pending: "대기", failed: "실패", stopped: "멈춤", off: "안 함", skipped: "안 함" };

const $ = (sel, el = document) => el.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const badge = (state) => `<span class="badge ${esc(state)}">${esc(STATE[state] || state)}</span>`;
// 진행 막대 하나: 끝난 단계의 비율만큼 채우고, 색은 차시 상태를 따른다
const pctOf = (done, total) => (total ? Math.round((done / total) * 100) : 0);
const meter = (done, total, state) => `<div class="meter ${esc(state)}" role="progressbar" aria-label="진행" aria-valuemin="0" aria-valuemax="${total}" aria-valuenow="${done}"><i style="width:${pctOf(done, total)}%"></i></div>`;

function clock(sec) {
  if (sec == null) return "";
  sec = Math.round(sec);
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  if (h) return `${h}시간 ${String(m).padStart(2, "0")}분`;
  if (m) return `${m}분 ${String(s).padStart(2, "0")}초`;
  return `${s}초`;
}

function size(n) {
  if (n == null) return "";
  if (n >= 2 ** 30) return (n / 2 ** 30).toFixed(2) + " GB";
  if (n >= 2 ** 20) return (n / 2 ** 20).toFixed(n >= 10 * 2 ** 20 ? 0 : 1) + " MB";
  return Math.max(1, Math.round(n / 1024)) + " KB";
}

// 내용이 바뀐 구역만 다시 그린다. (다시 읽을 때마다 전부 그리면 재생 중인 영상과 고른 파일이 사라진다)
const drawn = new WeakMap();
function setHTML(el, html) {
  if (el && drawn.get(el) !== html) {
    el.innerHTML = html;
    drawn.set(el, html);
  }
}

async function api(method, path, body) {
  const opt = { method, headers: { "X-Requested-With": "l10n-web" } };
  if (body !== undefined) {
    opt.headers["Content-Type"] = "application/json";
    opt.body = JSON.stringify(body);
  }
  const res = await fetch("/api" + path, opt);
  if (res.status === 401) location.reload();   // 로그인이 풀렸다. 같은 주소가 로그인 화면을 준다
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data.error || `요청이 실패했습니다 (${res.status})`), { data });
  return data;
}

// 파일(또는 글)을 본문 그대로 올린다. onProgress(보낸 바이트, 전체 바이트)
function upload(name, kind, body, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", `/api/lessons/${name}/inputs/${kind}`);
    xhr.setRequestHeader("X-Requested-With", "l10n-web");
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress && onProgress(e.loaded, e.total);
    xhr.onload = () => {
      let data = {};
      try { data = JSON.parse(xhr.responseText); } catch { /* 본문이 JSON이 아니면 상태 코드만 본다 */ }
      if (xhr.status < 300) resolve(data);
      else reject(new Error(data.error || `올리지 못했습니다 (${xhr.status})`));
    };
    xhr.onerror = () => reject(new Error("올리는 중에 연결이 끊겼습니다."));
    xhr.send(body);
  });
}

// ---------- 단계별 결과 ----------

const ROWS = 100;        // 표와 글은 앞부분만 보여 주고, 나머지는 내려받아 본다
const CHARS = 20000;

// CSV를 줄마다 칸으로 나눈다 (따옴표로 묶인 칸 안의 쉼표와 줄바꿈을 지킨다). limit 줄까지만 읽는다
function parseCSV(text, limit) {
  const rows = [];
  let row = [], cell = "", quoted = false;
  for (let i = text.charCodeAt(0) === 0xfeff ? 1 : 0; i < text.length && rows.length < limit; i++) {
    const c = text[i];
    if (quoted) {
      if (c !== '"') cell += c;
      else if (text[i + 1] === '"') { cell += c; i++; }
      else quoted = false;
    } else if (c === '"') quoted = true;
    else if (c === ",") { row.push(cell); cell = ""; }
    else if (c === "\n") { row.push(cell); rows.push(row); row = []; cell = ""; }
    else if (c !== "\r") cell += c;
  }
  if (rows.length < limit && (cell || row.length)) rows.push([...row, cell]);
  return rows;
}

function groupHTML(g, base) {
  const url = (f) => `${base}/files/${f.file.split("/").map(encodeURIComponent).join("/")}`;
  const file = (f) => f.file.split("/").pop();
  const down = (f) => `<span>${esc(file(f))} · ${size(f.size)}</span><a class="btn small" href="${url(f)}?download=1">내려받기</a>`;
  let body;
  if (g.kind === "image") {
    body = `<div class="shots">${g.files.map((f) => `<a href="${url(f)}" target="_blank" rel="noopener">
      <img src="${url(f)}" alt="${esc(g.label)} ${esc(file(f))}" loading="lazy"><span>${esc(file(f))}</span></a>`).join("")}</div>`;
  } else {
    body = g.files.map((f) => {
      const under = `<div class="under">${down(f)}</div>`;
      // 영상을 미리 읽으면 연결을 붙잡고 있어서, 여러 단계를 펼쳤을 때 그림과 상태 읽기가 막힌다. 누를 때 읽는다
      if (g.kind === "video") return `<video controls preload="none" src="${url(f)}"></video>${under}`;
      if (g.kind === "audio") return `<audio controls preload="none" src="${url(f)}"></audio>${under}`;
      if (g.kind === "file") return under;
      const peek = `<div class="peek" data-kind="${g.kind}" data-url="${url(f)}"></div>`;
      return g.files.length === 1 ? peek + under
        : `<details class="fold"><summary>${esc(file(f))}</summary>${peek}${under}</details>`;
    }).join("");
  }
  const count = g.files.length > 1 ? ` <span class="muted">${g.files.length}개</span>` : "";
  return `<div class="group"><h3>${esc(g.label)}${count}</h3><p class="muted">${esc(g.note)}</p>${body}</div>`;
}

// 표나 글 파일의 앞부분을 채운다
async function fillPeek(el) {
  if (el.dataset.filled) return;
  el.dataset.filled = "1";
  el.innerHTML = `<p class="muted">불러오는 중입니다.</p>`;
  try {
    const res = await fetch(el.dataset.url);
    if (!res.ok) throw new Error(`${res.status}`);
    const text = await res.text();
    let cut = "";
    if (el.dataset.kind === "table") {
      const rows = parseCSV(text, ROWS + 2);
      if (rows.length > ROWS + 1) { rows.pop(); cut = `앞의 ${ROWS}줄만 보입니다.`; }
      const line = (r, tag) => `<tr>${r.map((c) => `<${tag}>${esc(c)}</${tag}>`).join("")}</tr>`;
      el.innerHTML = `<div class="sheet" tabindex="0"><table><thead>${line(rows[0] || [], "th")}</thead>
        <tbody>${rows.slice(1).map((r) => line(r, "td")).join("")}</tbody></table></div>`;
    } else {
      if (text.length > CHARS) cut = "앞부분만 보입니다.";
      el.innerHTML = `<pre class="log" tabindex="0">${esc(text.slice(0, CHARS))}</pre>`;
    }
    if (cut) el.insertAdjacentHTML("beforeend", `<p class="muted cut">${cut} 전체는 내려받아 봅니다.</p>`);
  } catch (e) {
    delete el.dataset.filled;
    el.innerHTML = `<p class="error">파일을 읽지 못했습니다 (${esc(e.message)}).</p>`;
  }
}

// 단계 줄 아래에 결과를 펼치거나 접는다. 펼친 줄은 다시 그리지 않으므로 보던 영상이 끊기지 않는다
async function toggleResults(name, step) {
  const tr = $(`#steprows tr[data-step="${step}"]`);
  const shown = $(`#steprows tr[data-results="${step}"]`);
  if (shown) shown.remove();
  else {
    const base = `/api/lessons/${name}`;
    const row = document.createElement("tr");
    row.className = "results";
    row.dataset.results = step;
    row.innerHTML = `<td colspan="5"><div class="inside"><p class="muted">불러오는 중입니다.</p></div></td>`;
    tr.after(row);
    markOpen(step);
    const cell = row.firstElementChild.firstElementChild;
    try {
      const { groups } = await api("GET", `/lessons/${name}/steps/${step}`);
      cell.innerHTML = groups.map((g) => groupHTML(g, base)).join("");
      cell.querySelectorAll(".group > .peek").forEach(fillPeek);
      cell.querySelectorAll("details").forEach((d) => d.addEventListener("toggle", () => d.open && fillPeek($(".peek", d))));
    } catch (e) { cell.innerHTML = `<p class="error">${esc(e.message)}</p>`; }
  }
  markOpen(step);
}

function markOpen(step) {
  const btn = $(`#steprows tr[data-step="${step}"] [data-act="results"]`);
  const open = !!$(`#steprows tr[data-results="${step}"]`);
  if (!btn || btn.getAttribute("aria-expanded") === String(open)) return;
  btn.setAttribute("aria-expanded", open);
  btn.textContent = open ? "접기" : "결과 보기";
}

// ---------- 차시 목록 ----------

function showList() {
  const my = token;
  view.innerHTML = `
    <div class="head"><h1>차시</h1><a class="btn primary" href="#/new" data-admin>새 차시 만들기</a></div>
    <div id="demo"></div>
    <div id="list" class="card rows"><p class="muted pad">불러오는 중입니다.</p></div>`;
  const tick = async () => {
    let data = null, error = null;
    try { data = await api("GET", "/lessons"); } catch (e) { error = e; }
    if (my !== token) return;
    if (error) setHTML($("#list"), `<p class="error pad">서버에서 목록을 읽지 못했습니다: ${esc(error.message)}</p>`);
    else drawList(data);
    timer = setTimeout(tick, 3000);
  };
  tick();
}

// 지금 도는 단계. 서로 기다릴 필요가 없는 단계는 동시에 돈다
function nowText(running) {
  if (running.length === 1) return `${running[0].n}번째 단계 · ${running[0].title}`;
  return `${running.length}개 단계를 동시에 · ${running.map((s) => s.title.replace(/ \(.*\)$/, "")).join(", ")}`;
}

function drawList(data) {
  setHTML($("#demo"), data.demo ? `<div class="notice info">시험 모드입니다. 실제 단계 대신 몇 초짜리 가짜 단계가 돌고, 결과 파일은 올린 파일의 사본입니다.</div>` : "");
  foot.textContent = data.folder ? `차시 폴더: ${data.folder}` : "";
  if (!data.lessons.length) {
    setHTML($("#list"), `<p class="muted pad">${admin ? "아직 차시가 없습니다. 강의 영상과 한국어 강의자료를 올려 새 차시를 만듭니다." : "아직 볼 수 있는 차시가 없습니다."}</p>`);
    return;
  }
  setHTML($("#list"), data.lessons.map((l) => {
    let note = l.message;
    if (l.state === "running" && l.running.length) note = nowText(l.running);
    return `<a href="#/l/${esc(l.name)}">
      <span class="name">${esc(l.name)}</span>
      <span>${badge(l.state)}</span>
      ${meter(l.done, l.total, l.state)}
      <span class="note">${l.total ? `${l.done}/${l.total} 단계 · ` : ""}${esc(note)}</span>
    </a>`;
  }).join(""));
}

// ---------- 새 차시 ----------

function showNew() {
  foot.textContent = "";
  view.innerHTML = `
    <p class="crumb"><a href="#/">차시 목록</a> / 새 차시</p>
    <div class="head"><h1>새 차시 만들기</h1></div>
    <form id="new" class="card form" autocomplete="off">
      <label>차시 이름
        <input type="text" name="name" required maxlength="40" pattern="[A-Za-z0-9][A-Za-z0-9_\\-]*" placeholder="w01-2">
        <small>영문, 숫자, -, _ 만 씁니다. 이 이름으로 차시 폴더가 생깁니다.</small>
      </label>
      <label>강의 영상 (MP4)
        <input type="file" name="video" accept=".mp4,video/mp4" required>
        <small>한국어 강의를 녹화한 영상입니다.</small>
      </label>
      <label>한국어 강의자료 (PPTX)
        <input type="file" name="slides" accept=".pptx" required>
        <small>영상에 나오는 슬라이드의 원본입니다. 슬라이드 순서가 영상의 페이지 순서와 같아야 합니다.</small>
      </label>
      <label>용어 힌트 (없어도 됩니다)
        <textarea name="terms" rows="4" placeholder="한 줄에 용어 하나&#10;교수 이름, 과목 용어, 표기법"></textarea>
        <small>말소리를 글로 옮길 때 이 표기대로 받아쓸 가능성이 높아집니다.</small>
      </label>
      <label class="check"><input type="checkbox" name="run" checked> 올린 뒤 바로 실행</label>
      <div id="ups"></div>
      <div id="newmsg"></div>
      <button class="btn primary" type="submit">올리기</button>
    </form>`;
  $("#new").addEventListener("submit", submitNew);
}

async function submitNew(ev) {
  ev.preventDefault();
  const my = token;
  const form = ev.target;
  const name = form.elements.name.value.trim();
  const terms = form.elements.terms.value.trim();
  const jobs = [["video", "강의 영상", form.elements.video.files[0]], ["slides", "한국어 강의자료", form.elements.slides.files[0]]];
  if (terms) jobs.push(["terms", "용어 힌트", terms + "\n"]);
  const autorun = form.elements.run.checked;
  const prog = jobs.map(() => 0);
  const draw = () => setHTML($("#ups"), jobs.map(([, label, body], i) => `
    <div class="up"><div><span>${esc(label)}</span><span>${Math.round(prog[i] * 100)}%${body.size ? " · " + size(body.size) : ""}</span></div>
    <progress max="1" value="${prog[i]}"></progress></div>`).join(""));

  for (const el of form.elements) el.disabled = true;
  setHTML($("#newmsg"), "");
  let created = false;
  try {
    await api("POST", "/lessons", { name });
    created = true;
    draw();
    for (let i = 0; i < jobs.length; i++) {
      await upload(name, jobs[i][0], jobs[i][2], (sent, total) => { prog[i] = sent / total; if (my === token) draw(); });
      prog[i] = 1;
      if (my === token) draw();
    }
    if (autorun) await api("POST", `/lessons/${name}/run`).catch(() => {});   // 시작하지 못한 이유는 차시 화면에 나온다
    if (my === token) location.hash = `#/l/${name}`;
  } catch (e) {
    if (my !== token) return;
    for (const el of form.elements) el.disabled = false;
    const more = created ? ` 차시 폴더는 만들어졌습니다. <a href="#/l/${esc(name)}">차시 화면</a>에서 빠진 파일을 올릴 수 있습니다.` : "";
    setHTML($("#newmsg"), `<div class="notice bad">${esc(e.message)}${more}</div>`);
  }
}

// ---------- 차시 하나 ----------

function showLesson(name) {
  const my = token;
  const local = { version: null, confirmStop: false, busy: false, ups: {}, error: "", stick: true, data: null };
  foot.textContent = "";
  view.innerHTML = `
    <p class="crumb"><a href="#/">차시 목록</a> / ${esc(name)}</p>
    <div class="head">
      <div id="title"><p class="muted">불러오는 중입니다.</p></div>
      <div id="actions" class="actions"></div>
    </div>
    <div id="error"></div>
    <div id="problems"></div>
    <div class="progress">
      <p id="count" class="count"></p>
      <p id="now" class="now"></p>
      <div id="meter" class="meter" role="progressbar" aria-label="진행" aria-valuemin="0"><i></i></div>
      <p id="meta" class="meta"></p>
    </div>
    <div class="cols">
      <section id="inputs" class="card" data-admin></section>
      <section id="outputs" class="card"></section>
    </div>
    <section class="card">
      <h2>단계</h2>
      <table class="steps">
        <thead><tr><th></th><th>단계</th><th>상태</th><th>걸린 시간</th><th></th></tr></thead>
        <tbody id="steprows"></tbody>
      </table>
      <div id="runlog"></div>
    </section>
    <section id="logbox" class="card" hidden>
      <div class="loghead"><h2 id="logtitle"></h2><a id="loglink" target="_blank" rel="noopener">전체 보기</a></div>
      <pre id="log" class="log"></pre>
    </section>`;
  const pre = $("#log");
  pre.addEventListener("scroll", () => { local.stick = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 8; });

  const draw = () => local.data && drawLesson(name, local.data, local);
  const tick = async () => {
    clearTimeout(timer);
    let error = null;
    try { local.data = await api("GET", `/lessons/${name}`); } catch (e) { error = e; }
    if (my !== token) return;
    if (error && !local.data) setHTML($("#error"), `<div class="notice bad">${esc(error.message)}</div>`);
    draw();
    const busy = local.data && ["running", "queued"].includes(local.data.state);
    timer = setTimeout(tick, busy ? 2000 : 5000);
  };
  const act = async (path) => {
    local.busy = true; local.error = ""; draw();
    try { local.data = await api("POST", `/lessons/${name}/${path}`); }
    catch (e) { local.error = e.message; }
    if (my !== token) return;
    local.busy = false; local.confirmStop = false;
    tick();
  };

  view.onclick = (ev) => {
    const el = ev.target.closest("[data-act]");
    if (!el || el.disabled) return;
    const what = el.dataset.act;
    if (what === "run") act("run");
    else if (what === "stop") { local.confirmStop = true; draw(); }
    else if (what === "stop-yes") act("stop");
    else if (what === "stop-no") { local.confirmStop = false; draw(); }
    else if (what === "results") toggleResults(name, el.dataset.step);
    else if (what === "version") { local.version = el.dataset.file; draw(); }
  };
  view.onchange = async (ev) => {
    const kind = ev.target.dataset && ev.target.dataset.kind;
    const file = ev.target.files && ev.target.files[0];
    if (!kind || !file) return;
    local.ups[kind] = 0; local.error = ""; draw();
    try { await upload(name, kind, file, (sent, total) => { local.ups[kind] = sent / total; if (my === token) draw(); }); }
    catch (e) { local.error = e.message; }
    delete local.ups[kind];
    if (my === token) tick();
  };
  tick();
}

function drawLesson(name, d, local) {
  const base = `/api/lessons/${name}`;
  const can = !local.busy;

  // 머리: 상태, 단추, 단계 막대
  let buttons = "";
  if (d.state === "running" || d.state === "queued") {
    buttons = local.confirmStop
      ? `<span class="muted">${d.state === "queued" ? "대기 줄에서 뺄까요?" : "멈출까요? 지금 도는 단계는 다음에 처음부터 다시 합니다."}</span>
         <button class="btn danger" data-act="stop-yes" ${can ? "" : "disabled"}>${d.state === "queued" ? "줄에서 빼기" : "멈추기"}</button>
         <button class="btn" data-act="stop-no">계속 두기</button>`
      : `<button class="btn danger" data-act="stop">${d.state === "queued" ? "줄에서 빼기" : "멈추기"}</button>`;
  } else if (["ready", "stopped", "failed"].includes(d.state)) {
    const label = d.state === "failed" ? "다시 실행" : (d.state === "stopped" || d.done ? "이어서 실행" : "실행");
    buttons = `<button class="btn primary" data-act="run" ${can ? "" : "disabled"}>${label}</button>`;
  } else if (d.state === "blocked") {
    buttons = `<button class="btn primary" disabled title="아래 항목을 고치면 실행할 수 있습니다">실행</button>`;
  } else if (d.state === "need_input") {
    buttons = `<button class="btn primary" disabled title="빠진 입력 파일을 올리면 실행할 수 있습니다">실행</button>`;
  }
  const meta = [];
  if (d.running.length === 1) meta.push(`이 단계 ${clock(d.running[0].elapsed)}째`);
  if (d.run && d.state === "running") meta.push(`시작한 지 ${clock(d.run.seconds)}`);
  else if (d.run && d.run.finished) meta.push(`마지막 실행 ${d.run.finished.replace("T", " ")} 종료, ${clock(d.run.seconds)} 걸림`);
  // 구역마다 따로 그린다. 2초마다 바뀌는 것(걸린 시간)과 단추를 한 구역에 두면, 누르는 사이에 단추가 새로 그려져 누른 것이 사라진다
  setHTML($("#title"), `<h1>${esc(name)} ${badge(d.state)}</h1><p class="msg">${esc(d.message)}</p>`);
  setHTML($("#actions"), admin ? buttons : "");
  setHTML($("#error"), local.error ? `<div class="notice bad">${esc(local.error)}</div>` : "");
  // 진행: 막대는 같은 요소의 폭만 바꿔서, 단계가 끝날 때마다 부드럽게 차오르게 한다
  setHTML($("#count"), `<b>${d.done}</b> / ${d.total} 단계 완료`);
  setHTML($("#now"), d.running.length ? `지금 ${esc(nowText(d.running))}` : "");
  const m = $("#meter");
  m.className = `meter ${d.state}`;
  m.setAttribute("aria-valuemax", d.total);
  m.setAttribute("aria-valuenow", d.done);
  m.firstElementChild.style.width = pctOf(d.done, d.total) + "%";
  setHTML($("#meta"), meta.map(esc).join(" · "));

  const li = (p) => `<li>${esc(p)}</li>`;
  const more = d.problems.slice(2);
  setHTML($("#problems"), d.problems.length ? `
    <div class="notice"><h2>시작하기 전에 고쳐야 할 것</h2>
    <ul>${d.problems.slice(0, 2).map(li).join("")}</ul>
    ${more.length ? `<details><summary>${more.length}개 더 보기</summary><ul>${more.map(li).join("")}</ul></details>` : ""}</div>` : "");

  // 입력
  setHTML($("#inputs"), `<h2>입력</h2><ul class="files">${d.inputs.map((f) => {
    let side;
    if (f.present) side = size(f.size);
    else if (f.kind in local.ups) side = `올리는 중 ${Math.round(local.ups[f.kind] * 100)}%`;
    else if (d.editable && (f.required || !d.done)) side = `<input type="file" data-kind="${esc(f.kind)}" accept="${esc(f.accept)}" aria-label="${esc(f.label)} 올리기">`;
    else side = "없음";
    const hint = f.present ? f.file : (f.required ? "아직 없습니다" : "없어도 됩니다");
    return `<li><div class="what">${esc(f.label)}<small>${esc(hint)}</small></div><div class="side">${side}</div></li>`;
  }).join("")}</ul>`);

  // 결과: 영문 강의자료는 내려받기, 영상은 판 고르기 + 재생 + 내려받기
  const docs = d.outputs.filter((o) => o.kind !== "video");
  const videos = d.outputs.filter((o) => o.kind === "video");
  const picked = videos.find((o) => o.file === local.version && o.ready) || videos.find((o) => o.ready);
  const link = (o) => `${base}/files/${o.file}`;
  setHTML($("#outputs"), `<h2>결과</h2>
    <ul class="files">${docs.map((o) => `<li>
      <div class="what">${esc(o.label)}<small>${esc(o.note)}</small></div>
      <div class="side">${o.ready ? `${size(o.size)} &nbsp;<a class="btn small" href="${link(o)}?download=1">내려받기</a>` : "아직 없음"}</div>
    </li>`).join("")}</ul>
    <div class="tabs" role="tablist" aria-label="최종 영상의 판">${videos.map((o) => `
      <button role="tab" data-act="version" data-file="${esc(o.file)}" class="${o === picked ? "on" : ""}" ${o.ready ? "" : "disabled"}
        aria-selected="${o === picked}">${esc(o.label)}</button>`).join("")}</div>
    ${picked ? `
      <video controls preload="metadata" src="${link(picked)}"></video>
      <div class="under"><span>${esc(picked.note)} · ${size(picked.size)}</span>
        <a class="btn small" href="${link(picked)}?download=1">내려받기</a></div>`
    : `<div class="empty">최종 영상은 모든 단계가 끝나면 여기에 나옵니다.</div>`}`);

  // 단계 표: 줄마다 따로 그린다 (실행 중인 줄만 2초마다 바뀐다)
  const rows = $("#steprows");
  for (const s of d.steps) {
    let tr = rows.querySelector(`tr[data-step="${s.name}"]`);
    if (!tr) {
      tr = document.createElement("tr");
      tr.dataset.step = s.name;
      rows.appendChild(tr);
    }
    tr.className = s.state;
    setHTML(tr, `
      <td class="n">${s.n}</td>
      <td><span class="mono">${esc(s.name)}</span>${s.api ? `<span class="tag" title="Claude API를 쓰는 단계">API</span>` : ""}
        &nbsp;${esc(s.title)}${s.reason ? `<span class="why">${esc(s.reason)}</span>` : ""}</td>
      <td class="s">${s.state === "running" ? `<span class="spin"></span>` : ""}${esc(STEP[s.state] || s.state)}</td>
      <td class="t">${s.state === "running" ? clock(s.elapsed) + "째" : clock(s.seconds)}</td>
      <td class="l">${s.results ? `<button class="btn small" data-act="results" data-step="${esc(s.name)}" aria-expanded="false" aria-label="${esc(s.name)} 단계 결과">결과 보기</button>` : ""}
        ${s.log ? `<a href="${base}/logs/${esc(s.name)}" target="_blank" rel="noopener">로그</a>` : ""}</td>`);
    if (!s.results) rows.querySelector(`tr[data-results="${s.name}"]`)?.remove();   // 다시 도는 단계의 지난 결과는 접는다
    markOpen(s.name);
  }
  setHTML($("#runlog"), d.has_run_log
    ? `<p class="runlog"><a href="${base}/logs/run" target="_blank" rel="noopener">전체 실행 로그 보기</a></p>` : "");

  // 로그: 실행 중인 단계나 실패한 단계의 출력 끝부분
  const box = $("#logbox"), pre = $("#log");
  box.hidden = !d.log;
  if (d.log) {
    $("#logtitle").textContent = d.log.title;
    $("#loglink").href = `${base}/logs/${d.log.which}`;
    if (pre.textContent !== d.log.text) {
      pre.textContent = d.log.text;
      if (local.stick) pre.scrollTop = pre.scrollHeight;
    }
  }
}

// ---------- 화면 고르기 ----------

function route() {
  clearTimeout(timer);
  token++;
  view.onclick = view.onchange = null;
  const path = location.hash.replace(/^#\/?/, "");
  const lesson = path.match(/^l\/([A-Za-z0-9_-]+)$/);
  // 지금 보는 화면의 메뉴를 표시한다 (차시 하나는 목록 쪽)
  for (const a of document.querySelectorAll(".top nav a")) {
    const on = a.getAttribute("href") === (path === "new" ? "#/new" : "#/");
    if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  }
  if (path === "new" && admin) showNew();
  else if (lesson) showLesson(lesson[1]);
  else showList();
}

async function start() {
  let me = { role: "admin", login: false };
  try { me = await api("GET", "/me"); } catch { /* 서버에 닿지 않으면 아래 화면이 그 사실을 보여 준다 */ }
  admin = me.role === "admin";
  document.body.classList.toggle("viewer", !admin);
  const out = $("#logout");
  out.hidden = !me.login;
  out.addEventListener("click", async () => {
    await api("POST", "/logout").catch(() => {});
    location.reload();
  });
  window.addEventListener("hashchange", route);
  route();
}

start();
