// 강의 현지화 웹 틀의 화면. 빌드 없이 이 파일 그대로 쓴다.
// 화면은 세 가지다: 차시 목록(#/), 새 차시(#/new), 차시 하나(#/l/이름).
// 서버의 /api/lessons... 를 몇 초마다 다시 읽어 그린다. 상태는 서버가 차시 폴더의 파일에서 읽어 주는 것이 전부다.
"use strict";

const view = document.getElementById("view");
const foot = document.getElementById("foot");
let timer = null;   // 다음에 다시 읽기로 한 예약
let token = 0;      // 화면이 바뀔 때마다 올라간다. 늦게 온 응답이 다른 화면을 덮지 않게 한다
let admin = true;   // 올리기와 실행을 할 수 있는지. 보기 비밀번호로 들어왔으면 false (막는 것은 서버가 한다)

const STATE = { need_input: "입력 필요", fetching: "영상 받는 중", blocked: "점검 필요", ready: "실행 전", queued: "대기 중", running: "실행 중",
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
  return `<div class="group"><h3>${esc(g.label)}${count}</h3>${g.note ? `<p class="muted">${esc(g.note)}</p>` : ""}${body}</div>`;
}

// 표나 글 파일의 앞부분을 채운다
async function fillPeek(el) {
  if (el.dataset.filled) return;
  el.dataset.filled = "1";
  el.innerHTML = `<p class="muted">불러오는 중</p>`;
  try {
    const res = await fetch(el.dataset.url);
    if (!res.ok) throw new Error(`${res.status}`);
    const text = await res.text();
    let cut = "";
    if (el.dataset.kind === "table") {
      const rows = parseCSV(text, ROWS + 2);
      if (rows.length > ROWS + 1) { rows.pop(); cut = `앞 ${ROWS}줄만 표시`; }
      const line = (r, tag) => `<tr>${r.map((c) => `<${tag}>${esc(c)}</${tag}>`).join("")}</tr>`;
      el.innerHTML = `<div class="sheet" tabindex="0"><table><thead>${line(rows[0] || [], "th")}</thead>
        <tbody>${rows.slice(1).map((r) => line(r, "td")).join("")}</tbody></table></div>`;
    } else {
      if (text.length > CHARS) cut = "앞부분만 표시";
      el.innerHTML = `<pre class="log" tabindex="0">${esc(text.slice(0, CHARS))}</pre>`;
    }
    if (cut) el.insertAdjacentHTML("beforeend", `<p class="muted cut">${cut}</p>`);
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
    row.innerHTML = `<td colspan="5"><div class="inside"><p class="muted">불러오는 중</p></div></td>`;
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
    <div id="list" class="card rows"><p class="muted pad">불러오는 중</p></div>`;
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
  setHTML($("#demo"), data.demo ? `<div class="notice info">시험 모드</div>` : "");
  foot.textContent = data.folder ? `차시 폴더: ${data.folder}` : "";
  if (!data.lessons.length) {
    setHTML($("#list"), `<p class="muted pad">아직 차시가 없습니다.</p>`);
    return;
  }
  setHTML($("#list"), data.lessons.map((l) => {
    let note = l.message;
    if (l.state === "running" && l.running.length) note = nowText(l.running);
    return `<a href="#/l/${esc(l.name)}">
      <span class="name">${esc(l.name)}</span>
      <span>${badge(l.state)}</span>
      ${meter(l.done, l.total, l.state)}
      <span class="note">${[l.total ? `${l.done}/${l.total} 단계` : "", esc(note)].filter(Boolean).join(" · ")}</span>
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
        <small>영문, 숫자, -, _</small>
      </label>
      <fieldset class="source">
        <legend>강의 영상</legend>
        <div class="pick">
          <label><input type="radio" name="from" value="file" checked><span>MP4 파일</span></label>
          <label><input type="radio" name="from" value="link"><span>유튜브 링크</span></label>
        </div>
        <div data-from="file">
          <input type="file" name="video" accept=".mp4,video/mp4" aria-label="강의 영상 파일 (MP4)" required>
        </div>
        <div data-from="link" hidden>
          <input type="text" name="link" inputmode="url" maxlength="300" placeholder="https://www.youtube.com/watch?v=..." aria-label="유튜브 영상 링크">
        </div>
      </fieldset>
      <label>한국어 강의자료 (PPTX, 선택)
        <input type="file" name="slides" accept=".pptx">
      </label>
      <label>용어 힌트 (선택)
        <textarea name="terms" rows="4" placeholder="한 줄에 하나씩"></textarea>
      </label>
      <label class="check"><input type="checkbox" name="run" checked> 바로 실행</label>
      <div id="ups"></div>
      <div id="newmsg"></div>
      <button class="btn primary" type="submit">올리기</button>
    </form>`;
  const form = $("#new");
  form.addEventListener("submit", submitNew);
  // 고른 쪽의 칸만 보이고, 그쪽 칸만 꼭 채우게 한다
  const pick = () => {
    const from = form.elements.from.value;
    for (const el of form.querySelectorAll("[data-from]")) el.hidden = el.dataset.from !== from;
    form.elements.video.required = from === "file";
    form.elements.link.required = from === "link";
    $("button[type=submit]", form).textContent = from === "link" ? "가져오기" : "올리기";
  };
  for (const el of form.elements.from) el.addEventListener("change", pick);
}

async function submitNew(ev) {
  ev.preventDefault();
  const my = token;
  const form = ev.target;
  const name = form.elements.name.value.trim();
  const terms = form.elements.terms.value.trim();
  const link = form.elements.from.value === "link" ? form.elements.link.value.trim() : "";
  const jobs = link ? [] : [["video", "강의 영상", form.elements.video.files[0]]];
  if (form.elements.slides.files[0]) jobs.push(["slides", "한국어 강의자료", form.elements.slides.files[0]]);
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
    await api("POST", "/lessons", link ? { name, link } : { name });
    created = true;
    draw();
    for (let i = 0; i < jobs.length; i++) {
      await upload(name, jobs[i][0], jobs[i][2], (sent, total) => { prog[i] = sent / total; if (my === token) draw(); });
      prog[i] = 1;
      if (my === token) draw();
    }
    if (link) await api("POST", `/lessons/${name}/link`, { url: link, run: autorun });   // 영상은 서버가 받고, 다 받으면 스스로 실행한다
    else if (autorun) await api("POST", `/lessons/${name}/run`).catch(() => {});   // 시작하지 못한 이유는 차시 화면에 나온다
    if (my === token) location.hash = `#/l/${name}`;
  } catch (e) {
    if (my !== token) return;
    for (const el of form.elements) el.disabled = false;
    const more = created ? ` <a href="#/l/${esc(name)}">차시 화면</a>에서 이어서 올릴 수 있습니다.` : "";
    setHTML($("#newmsg"), `<div class="notice bad">${esc(e.message)}${more}</div>`);
  }
}

// ---------- 화면 영역과 펜 색 ----------

// 영상에서 찾은 슬라이드 영역(초록), 교수 화면 등에 가린 곳(주황), 펜 색을 그림 위에 보여 주고 고친다.
// 고치는 동안에는 local.screen에 고치던 값이 있고, 그동안은 서버에서 새로 읽은 것으로 덮지 않는다
const copyScreen = (s) => ({ slide: [...s.slide], cover: s.cover.map((r) => [...r]), pens: s.pens.map((p) => ({ name: p.name, color: [...p.color] })), picking: false, t: null });
const rgb = (c) => `rgb(${c.map(Number).join(",")})`;
const mmss = (t) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;

function rectsSVG(s, frame, editing) {
  const [W, H] = frame, grip = Math.round(W / 90);
  const one = (r, cls, id) => {
    const [x, y, w, h] = r;
    const corners = editing ? [[x, y, "nw"], [x + w, y, "ne"], [x, y + h, "sw"], [x + w, y + h, "se"]]
      .map(([a, b, at]) => `<circle class="grip ${cls}" data-rect="${id}" data-at="${at}" cx="${a}" cy="${b}" r="${grip}"/>`).join("") : "";
    return `<rect class="${cls}" data-rect="${id}" data-at="move" x="${x}" y="${y}" width="${w}" height="${h}"/>${corners}`;
  };
  return `<svg viewBox="0 0 ${W} ${H}" class="${editing ? "editing" : ""} ${s.picking ? "picking" : ""}">${one(s.slide, "slide", "slide")}${s.cover.map((r, i) => one(r, "cover", i)).join("")}</svg>`;
}

function drawScreen(name, d, local) {
  const box = $("#screen"), on = admin && !!d.screen;
  box.hidden = !on;
  if (!on) return;
  if (local.screen && !d.editable) local.screen = null;       // 고치는 사이에 실행이 시작됐다
  const e = local.screen, s = e || d.screen, base = `/api/lessons/${name}`;
  const src = e && e.t != null ? `${base}/frame?t=${e.t}` : `${base}/files/work/view/frame.jpg?v=${d.screen.mark}`;
  setHTML($("#screenhead"), `<h2>화면 영역과 펜 색 ${d.screen.checked ? "" : `<span class="badge blocked">확인 전</span>`}</h2>
    <p class="muted">초록: 슬라이드 · 주황: 가린 곳${d.editable ? "" : " · 실행 중에는 고칠 수 없음"}</p>`);
  const img = $("#shot img");
  if (img.getAttribute("src") !== src) img.src = src;
  setHTML($("#marks"), rectsSVG(s, d.screen.frame, !!e));
  setHTML($("#pens"), `<span class="lead">펜 색</span>${s.pens.map((p, i) => `<span class="pen"><i style="background:${rgb(p.color)}"></i>${esc(p.name || "새 펜")}${
    e ? `<button type="button" data-act="pen-del" data-i="${i}" aria-label="${esc(p.name || "새 펜")} 빼기">×</button>` : ""}</span>`).join("") || `<span class="muted">필기 없음</span>`}
    ${e ? `<button type="button" class="btn small" data-act="pen-add" aria-pressed="${e.picking}">${e.picking ? "그림에서 필기를 누르세요" : "펜 색 추가"}</button>` : ""}`);
  setHTML($("#covers"), e ? `<span class="lead">가린 곳</span>${s.cover.map((_, i) => `<span class="pen">${i + 1}번<button type="button" data-act="cover-del" data-i="${i}" aria-label="가린 곳 ${i + 1}번 빼기">×</button></span>`).join("") || `<span class="muted">없음</span>`}
    <button type="button" class="btn small" data-act="cover-add">가린 곳 추가</button>` : "");
  const seek = $("#seek");
  seek.hidden = !(e && d.screen.length);
  if (!seek.hidden) {
    $("input", seek).max = Math.floor(d.screen.length);
    setHTML($("output", seek), e.t == null ? "" : mmss(e.t));
  }
  setHTML($("#screenbtns"), !d.editable ? "" : e
    ? `<button class="btn primary" data-act="screen-save">저장</button><button class="btn" data-act="screen-cancel">취소</button>`
    : `${d.screen.checked ? "" : `<button class="btn primary" data-act="screen-ok">맞습니다</button>`}<button class="btn" data-act="screen-edit">고치기</button>`);
}

// 그림을 누르거나 끈 자리를 영상의 픽셀로 바꾼다
function framePoint(ev, frame) {
  const r = $("#shot").getBoundingClientRect();
  return [((ev.clientX - r.left) / r.width) * frame[0], ((ev.clientY - r.top) / r.height) * frame[1]];
}

function dragRect(ev, local, frame, redraw) {
  const e = local.screen, id = ev.target.dataset.rect, at = ev.target.dataset.at;
  const target = id === "slide" ? e.slide : e.cover[Number(id)];
  if (!target) return;
  ev.preventDefault();
  const [x0, y0, w0, h0] = target, from = framePoint(ev, frame), least = id === "slide" ? 100 : 16;
  const lim = (v, a, b) => Math.min(Math.max(v, a), b);
  const move = (m) => {
    const [mx, my] = framePoint(m, frame), dx = mx - from[0], dy = my - from[1];
    let a = x0, b = y0, c = x0 + w0, d = y0 + h0;
    if (at === "move") { a = lim(x0 + dx, 0, frame[0] - w0); b = lim(y0 + dy, 0, frame[1] - h0); c = a + w0; d = b + h0; }
    if (at.includes("w")) a = lim(x0 + dx, 0, c - least);
    if (at.includes("e") && at !== "move") c = lim(c + dx, a + least, frame[0]);
    if (at.startsWith("n")) b = lim(y0 + dy, 0, d - least);
    if (at.startsWith("s")) d = lim(d + dy, b + least, frame[1]);
    target.splice(0, 4, ...[a, b, c - a, d - b].map(Math.round));
    redraw();
  };
  const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); window.removeEventListener("pointercancel", up); };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", up);
  window.addEventListener("pointercancel", up);
}

// 누른 자리 둘레에서 펜 색을 고른다. 가는 선은 가장자리가 옅으므로, 바탕(둘레의 가운데값)과 많이 다르고
// 색이 진한 픽셀들의 가운데값을 쓴다. 색을 함께 보는 것은 바로 옆의 검은 글자나 표의 선을 고르지 않기 위해서다
function pickColor(ev, frame) {
  const img = $("#shot img"), [x, y] = framePoint(ev, frame), R = Math.max(3, Math.round(frame[0] / 300));
  const c = document.createElement("canvas"), n = 2 * R + 1;
  c.width = c.height = n;
  const g = c.getContext("2d", { willReadFrequently: true }), k = img.naturalWidth / frame[0];
  g.drawImage(img, (x - R) * k, (y - R) * k, n * k, n * k, 0, 0, n, n);
  const data = g.getImageData(0, 0, n, n).data, px = [];
  for (let i = 0; i < data.length; i += 4) if (data[i + 3]) px.push([data[i], data[i + 1], data[i + 2]]);
  if (!px.length) return null;
  const mid = (list, ch) => list.map((p) => p[ch]).sort((a, b) => a - b)[list.length >> 1];
  const back = [0, 1, 2].map((ch) => mid(px, ch)), far = (p) => Math.hypot(p[0] - back[0], p[1] - back[1], p[2] - back[2]) + 1.5 * (Math.max(...p) - Math.min(...p));
  px.sort((a, b) => far(b) - far(a));
  const top = px.slice(0, Math.max(3, px.length >> 4));
  return [0, 1, 2].map((ch) => mid(top, ch));
}

// ---------- 자막 위치 ----------

// 영상의 한 장면 위에 자막을 그대로 얹어 보여 주고, 끌거나 골라서 놓을 곳을 정한다. 길이는 모두 burn_subs.py처럼 세로 720 화면 기준이다.
// 고치는 동안에는 local.cap에 고치던 값이 있다
const PLACE = { bottom: "아래", top: "위", outside: "영상 밖" };
const SAMPLE = "English captions appear here,\nup to two lines at a time.";   // 영어 자막이 아직 없을 때

function parseSRT(text) {
  const sec = (s) => s.trim().split(/[:,.]/).reduce((sum, v, i) => sum + v * [3600, 60, 1, 0.001][i], 0);
  return text.replace(/\r/g, "").trim().split(/\n\s*\n/).map((block) => {
    const rows = block.split("\n"), at = rows.findIndex((r) => r.includes("-->"));
    if (at < 0) return null;
    const [start, end] = rows[at].split("-->").map(sec);
    return { start, end, mid: (start + end) / 2, text: rows.slice(at + 1).join("\n") };
  }).filter((c) => c && c.text);
}

// 고치기를 연다. 두 줄짜리 자막이 나오는 장면에서 시작한다
async function openCaptions(name, d, local) {
  const c = d.captions, cap = { place: c.place, margin: c.margin, t: Math.round((c.length || 0) * 0.3), cues: [] };
  if (d.steps.some((s) => s.name === "translate" && s.results)) {
    try {
      const res = await fetch(`/api/lessons/${name}/files/subs/en.srt`);
      if (res.ok) cap.cues = parseSRT(await res.text());
    } catch { /* 자막을 읽지 못하면 보기 글로 보여 준다 */ }
  }
  const two = cap.cues.find((q) => q.start >= cap.t && q.text.includes("\n"));
  if (two) cap.t = Math.round(two.mid * 10) / 10;
  local.cap = cap;
}

function captionAt({ cues, t }) {
  let best = null;
  for (const q of cues) if (!best || Math.abs(q.mid - t) < Math.abs(best.mid - t)) best = q;
  return best ? best.text : SAMPLE;
}

function drawCaptions(name, d, local) {
  const box = $("#captions"), c = d.captions;
  box.hidden = !(admin && c);
  if (box.hidden) return;
  if (local.cap && !c.editable) local.cap = null;       // 고치는 사이에 자막을 입히기 시작했다
  const e = local.cap;
  setHTML($("#caphead"), `<h2>자막 위치</h2>${e ? "" : `<span>${PLACE[c.place]}</span>${
    c.editable ? `<button class="btn small" data-act="cap-edit">바꾸기</button>` : ""}`}`);
  $("#capedit").hidden = !e;
  if (!e) return;
  setHTML($("#captabs"), Object.entries(PLACE).map(([k, label]) =>
    `<button type="button" data-act="cap-place" data-place="${k}" class="${k === e.place ? "on" : ""}" aria-pressed="${k === e.place}">${label}</button>`).join(""));
  const shot = $("#capshot"), img = $("img", shot), cap = $("#cap"), src = `/api/lessons/${name}/frame?t=${e.t}${c.made ? `&made=${c.made}` : ""}`;
  const seek = $("#capseek");
  seek.hidden = !c.length;
  if (img.getAttribute("src") !== src) {       // 막대는 장면이 바뀔 때만 맞춘다. 끄는 사이에 다시 읽어도 제자리로 돌아가지 않게
    img.src = src;
    $("input", seek).max = Math.max(0, Math.floor(c.length || 0) - 1);      // 맨 끝에는 화면이 없을 수 있다
    $("input", seek).value = e.t;
    setHTML($("output", seek), mmss(e.t));
  }
  shot.dataset.place = e.place;
  for (const [k, v] of [["margin", e.margin], ["size", c.size], ["gap", c.gap]]) shot.style.setProperty(`--${k}`, v);
  const text = captionAt(e);
  if (cap.textContent !== text) cap.textContent = text;
  cap.setAttribute("aria-valuenow", e.place === "top" ? 720 - e.margin : e.place === "bottom" ? e.margin : 0);
  cap.setAttribute("aria-valuetext", PLACE[e.place]);
  setHTML($("#capbtns"), `<button class="btn primary" data-act="cap-save" ${local.busy ? "disabled" : ""}>${d.state === "done" ? "저장하고 다시 만들기" : "저장"}</button>
    <button class="btn" data-act="cap-cancel">취소</button>`);
}

// 자막 상자의 위쪽이 y, 높이가 h일 때의 위치. 가까운 쪽 끝에서 띄우고, 영상 아래로 끌어 내리면 영상 밖이다
function placeAt(e, y, h, most) {
  const lim = (v) => Math.round(Math.min(Math.max(v, 0), most)), mid = y + h / 2;
  if (mid > 720) e.place = "outside";
  else if (mid >= 360) Object.assign(e, { place: "bottom", margin: lim(720 - y - h) });
  else Object.assign(e, { place: "top", margin: lim(y) });
}

function captionBox() {       // 지금 보이는 자막 상자의 위쪽과 높이, 720 화면의 1픽셀이 화면에서 몇 픽셀인지
  const cap = $("#cap").getBoundingClientRect(), img = $("#capshot img").getBoundingClientRect(), k = img.height / 720;
  return { y: (cap.top - img.top) / k, h: cap.height / k, k };
}

function dragCaption(ev, local, most, redraw) {
  const { y, h, k } = captionBox(), from = ev.clientY;
  if (!$("#capshot img").naturalWidth) return;       // 화면이 없으면 위치를 잴 수 없다
  ev.preventDefault();
  $("#cap").focus();
  const move = (m) => { if (local.cap) { placeAt(local.cap, y + (m.clientY - from) / k, h, most); redraw(); } };
  const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); window.removeEventListener("pointercancel", up); };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", up);
  window.addEventListener("pointercancel", up);
}

function nudgeCaption(ev, local, most, redraw) {
  const step = { ArrowUp: -10, ArrowDown: 10 }[ev.key], e = local.cap;
  if (!step || !e || !$("#capshot img").naturalWidth) return;
  ev.preventDefault();
  if (e.place === "outside") { if (step < 0) Object.assign(e, { place: "bottom", margin: 0 }); }
  else if (e.place === "bottom" && step > 0 && e.margin === 0) e.place = "outside";
  else if (e.margin >= most && (step < 0) === (e.place === "bottom")) e.place = step < 0 ? "top" : "bottom";      // 가운데를 넘어간다
  else { const { y, h } = captionBox(); placeAt(e, Math.min(y + step, 720 - h), h, most); }
  redraw();
}

// ---------- 차시 하나 ----------

function showLesson(name) {
  const my = token;
  const local = { version: null, confirmStop: false, busy: false, ups: {}, error: "", stick: true, data: null, screen: null, cap: null };
  foot.textContent = "";
  view.innerHTML = `
    <p class="crumb"><a href="#/">차시 목록</a> / ${esc(name)}</p>
    <div class="head">
      <div id="title"><p class="muted">불러오는 중</p></div>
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
    <section id="screen" class="card" hidden>
      <div id="screenhead"></div>
      <div id="shot"><img alt="강의 영상의 한 장면" draggable="false"><div id="marks"></div></div>
      <label id="seek" class="seek" hidden>다른 장면 <input type="range" min="0" step="1" value="0"><output></output></label>
      <div id="pens" class="chips"></div>
      <div id="covers" class="chips"></div>
      <div id="screenbtns" class="actions"></div>
    </section>
    <div class="cols">
      <section id="inputs" class="card" data-admin></section>
      <section id="outputs" class="card"></section>
    </div>
    <section id="captions" class="card" hidden>
      <div id="caphead"></div>
      <div id="capedit" hidden>
        <div id="captabs" class="tabs" role="group" aria-label="자막 위치"></div>
        <div id="capshot"><img alt="영상의 한 장면" draggable="false"><div class="band"></div><div id="cap" tabindex="0" role="slider" aria-label="자막" aria-orientation="vertical" aria-valuemin="0" aria-valuemax="720"></div></div>
        <label id="capseek" class="seek" hidden>다른 장면 <input type="range" min="0" step="any" value="0"><output></output></label>
        <div id="capbtns" class="actions"></div>
      </div>
    </section>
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
    if (local.screen && (!local.data || !local.data.screen)) local.screen = null;
    if (error && !local.data) setHTML($("#error"), `<div class="notice bad">${esc(error.message)}</div>`);
    draw();
    const busy = local.data && ["running", "queued", "fetching"].includes(local.data.state);
    timer = setTimeout(tick, busy ? 2000 : 5000);
  };
  const act = async (path, body) => {
    local.busy = true; local.error = ""; draw();
    let ok = true;
    try { local.data = await api("POST", `/lessons/${name}/${path}`, body); }
    catch (e) { local.error = e.message; ok = false; }
    if (my !== token) return;
    if (ok && path === "screen") local.screen = null;
    if (ok && path === "captions") local.cap = null;
    local.busy = false; local.confirmStop = false;
    tick();
  };

  view.onclick = (ev) => {
    const el = ev.target.closest("[data-act]");
    if (!el || el.disabled) return;
    const what = el.dataset.act;
    if (what === "run") act("run");
    else if (what === "link") act("link", { url: local.data.link.url, run: local.data.link.run });
    else if (what === "stop") { local.confirmStop = true; draw(); }
    else if (what === "stop-yes") act("stop");
    else if (what === "stop-no") { local.confirmStop = false; draw(); }
    else if (what === "results") toggleResults(name, el.dataset.step);
    else if (what === "version") { local.version = el.dataset.file; draw(); }
    else if (what === "screen-ok") act("screen", copyScreen(local.data.screen));
    else if (what === "screen-edit") { local.screen = copyScreen(local.data.screen); $("#seek input").value = 0; draw(); }
    else if (what === "screen-cancel") { local.screen = null; draw(); }
    else if (what === "screen-save") act("screen", local.screen);
    else if (what === "pen-add") { local.screen.picking = !local.screen.picking; draw(); }
    else if (what === "pen-del") { local.screen.pens.splice(Number(el.dataset.i), 1); draw(); }
    else if (what === "cover-del") { local.screen.cover.splice(Number(el.dataset.i), 1); draw(); }
    else if (what === "cover-add") {     // 교수 화면이 흔히 있는 오른쪽 아래에 놓고 끌어서 맞추게 한다
      const [x, y, w, h] = local.screen.slide;
      local.screen.cover.push([x + w * 0.75, y + h * 0.75, w * 0.25, h * 0.25].map(Math.round));
      draw();
    } else if (what === "cap-edit") openCaptions(name, local.data, local).then(() => my === token && draw());
    else if (what === "cap-place") { Object.assign(local.cap, { place: el.dataset.place, margin: local.data.captions.usual }); draw(); }
    else if (what === "cap-cancel") { local.cap = null; draw(); }
    else if (what === "cap-save") act("captions", { place: local.cap.place, margin: local.cap.margin, run: local.data.state === "done" });
  };
  $("#shot").addEventListener("pointerdown", (ev) => {
    if (!local.screen || !local.data) return;
    const { frame } = local.data.screen;
    if (local.screen.picking) {
      const color = pickColor(ev, frame);
      if (color) local.screen.pens.push({ name: "", color });
      local.screen.picking = false;
      draw();
    } else if (ev.target.dataset.rect) dragRect(ev, local, frame, draw);
  });
  $("#seek input").addEventListener("input", (ev) => setHTML($("#seek output"), mmss(ev.target.value)));
  $("#seek input").addEventListener("change", (ev) => { if (local.screen) { local.screen.t = Number(ev.target.value); draw(); } });
  const capimg = $("#capshot img");
  capimg.addEventListener("load", () => $("#capshot").style.setProperty("--ratio", capimg.naturalHeight / capimg.naturalWidth));
  $("#cap").addEventListener("pointerdown", (ev) => local.cap && dragCaption(ev, local, local.data.captions.most, draw));
  $("#cap").addEventListener("keydown", (ev) => nudgeCaption(ev, local, local.data.captions.most, draw));
  $("#capseek input").addEventListener("input", (ev) => setHTML($("#capseek output"), mmss(ev.target.value)));
  $("#capseek input").addEventListener("change", (ev) => { if (local.cap) { local.cap.t = Math.round(ev.target.value * 10) / 10; draw(); } });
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
  if (["running", "queued", "fetching"].includes(d.state)) {
    const [ask, stop] = { queued: ["대기 줄에서 뺄까요?", "줄에서 빼기"], fetching: ["그만 받을까요?", "그만 받기"],
                          running: ["멈출까요? 지금 단계는 처음부터 다시 합니다.", "멈추기"] }[d.state];
    buttons = local.confirmStop
      ? `<span class="muted">${ask}</span>
         <button class="btn danger" data-act="stop-yes" ${can ? "" : "disabled"}>${stop}</button>
         <button class="btn" data-act="stop-no">계속 두기</button>`
      : `<button class="btn danger" data-act="stop">${stop}</button>`;
  } else if (["ready", "stopped", "failed"].includes(d.state)) {
    const label = d.state === "failed" ? "다시 실행" : (d.state === "stopped" || d.done ? "이어서 실행" : "실행");
    buttons = `<button class="btn primary" data-act="run" ${can ? "" : "disabled"}>${label}</button>`;
  } else if (d.state === "blocked") {
    buttons = `<button class="btn primary" disabled>실행</button>`;
  } else if (d.state === "need_input" && d.link) {
    buttons = `<button class="btn primary" data-act="link" ${can ? "" : "disabled"}>링크에서 다시 받기</button>`;
  } else if (d.state === "need_input") {
    buttons = `<button class="btn primary" disabled>실행</button>`;
  }
  const meta = [];
  if (d.running.length === 1) meta.push(`이 단계 ${clock(d.running[0].elapsed)}째`);
  if (d.run && d.state === "running") meta.push(`시작한 지 ${clock(d.run.seconds)}`);
  else if (d.run && d.run.finished) meta.push(`마지막 실행 ${d.run.finished.slice(0, 16).replace("T", " ")} · ${clock(d.run.seconds)}`);
  // 구역마다 따로 그린다. 2초마다 바뀌는 것(걸린 시간)과 단추를 한 구역에 두면, 누르는 사이에 단추가 새로 그려져 누른 것이 사라진다
  setHTML($("#title"), `<h1>${esc(name)} ${badge(d.state)}</h1>${d.message ? `<p class="msg">${esc(d.message)}</p>` : ""}`);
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
    <div class="notice"><h2>고쳐야 할 것</h2>
    <ul>${d.problems.slice(0, 2).map(li).join("")}</ul>
    ${more.length ? `<details><summary>${more.length}개 더 보기</summary><ul>${more.map(li).join("")}</ul></details>` : ""}</div>` : "");

  drawScreen(name, d, local);
  drawCaptions(name, d, local);

  // 입력. 유튜브 링크로 받는 차시는 영상 줄 아래에 제목과 링크를 보인다
  const from = d.link ? `<small>${d.link.title ? esc(d.link.title) + (d.link.channel ? ` (${esc(d.link.channel)})` : "") + (d.link.length ? `, ${clock(d.link.length)}` : "") + "<br>" : ""}
    <a href="${esc(d.link.url)}" target="_blank" rel="noopener">${esc(d.link.url)}</a></small>` : "";
  setHTML($("#inputs"), `<h2>입력</h2><ul class="files">${d.inputs.map((f) => {
    let side;
    if (f.present) side = size(f.size);
    else if (f.kind === "video" && d.state === "fetching") side = d.link.got ? size(d.link.got) + (d.link.total ? ` / ${size(d.link.total)}` : "") : "기다리는 중";
    else if (f.kind in local.ups) side = `올리는 중 ${Math.round(local.ups[f.kind] * 100)}%`;
    else if (d.editable && (f.required || !d.done)) side = `<input type="file" data-kind="${esc(f.kind)}" accept="${esc(f.accept)}" aria-label="${esc(f.label)} 올리기">`;
    else side = "없음";
    const hint = f.present ? f.file : !f.required && d.editable && !d.done ? "선택" : "";
    return `<li><div class="what">${esc(f.label)}${hint ? `<small>${esc(hint)}</small>` : ""}${f.kind === "video" ? from : ""}</div><div class="side">${side}</div></li>`;
  }).join("")}</ul>`);

  // 결과: 영문 강의자료는 내려받기, 영상은 판 고르기 + 재생 + 내려받기
  const docs = d.outputs.filter((o) => o.kind !== "video");
  const videos = d.outputs.filter((o) => o.kind === "video");
  const picked = videos.find((o) => o.file === local.version && o.ready) || videos.find((o) => o.ready);
  const link = (o) => `${base}/files/${o.file}`;
  setHTML($("#outputs"), `<h2>결과</h2>
    <ul class="files">${docs.map((o) => `<li>
      <div class="what">${esc(o.label)}${o.note ? `<small>${esc(o.note)}</small>` : ""}</div>
      <div class="side">${o.ready ? `${size(o.size)} &nbsp;<a class="btn small" href="${link(o)}?download=1">내려받기</a>` : "아직 없음"}</div>
    </li>`).join("")}</ul>
    <div class="tabs" role="tablist" aria-label="최종 영상의 판">${videos.map((o) => `
      <button role="tab" data-act="version" data-file="${esc(o.file)}" class="${o === picked ? "on" : ""}" ${o.ready ? "" : "disabled"}
        aria-selected="${o === picked}">${esc(o.label)}</button>`).join("")}</div>
    ${picked ? `
      <video controls preload="metadata" src="${link(picked)}"></video>
      <div class="under"><span>${size(picked.size)}</span>
        <a class="btn small" href="${link(picked)}?download=1">내려받기</a></div>`
    : `<div class="empty">아직 영상이 없습니다.</div>`}`);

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
