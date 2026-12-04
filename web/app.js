/* ============================================================
   NCM Unlocker — 前端逻辑
   输出模型：后端直接写盘（原生文件夹对话框选择，默认桌面），
   不依赖浏览器沙箱 File System Access API。
   ============================================================ */
"use strict";

// ---------------- 全局状态 ----------------
const S = {
  queue: [],            // {id, file, name, size, status, outName, srcFmt, err, cardEl}
  format: "original",
  outdir: "",           // 绝对路径（默认桌面）
  running: false,
  stopped: false,
  idSeq: 1,
  t0: 0,
  timer: null,
};
const CONCURRENCY = 2;

// ---------------- DOM ----------------
const $ = (s) => document.querySelector(s);
const dropzone = $("#dropzone"), fileInput = $("#fileInput"),
      cardsEl = $("#cards"), emptyEl = $("#emptyState"),
      btnStart = $("#btnStart"), btnStop = $("#btnStop"), btnClear = $("#btnClear"),
      btnDir = $("#btnDir"), dirLabel = $("#dirLabel"), dirStatus = $("#dirStatus"),
      chipsEl = $("#formatChips"), fmtNote = $("#fmtNote"),
      globalFill = $("#globalFill"), globalText = $("#globalText"),
      statOk = $("#statOk"), statFail = $("#statFail"), statTime = $("#statTime"),
      queueCount = $("#queueCount"), toastsEl = $("#toasts"),
      dragOverlay = $("#dragOverlay"), pillFfmpeg = $("#pillFfmpeg"),
      optOverwrite = $("#optOverwrite"), optSound = $("#optSound");

// ---------------- 工具 ----------------
function fmtSize(n) {
  if (n < 1024) return n + " B";
  if (n < 1048576) return (n / 1024).toFixed(1) + " KB";
  return (n / 1048576).toFixed(1) + " MB";
}
function toast(msg, type = "info", ms = 3600) {
  const el = document.createElement("div");
  el.className = "toast " + type;
  el.textContent = msg;
  toastsEl.appendChild(el);
  setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 260); }, ms);
}
function beep() {
  if (!optSound.checked) return;
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    [0, 0.14, 0.28].forEach((t, i) => {
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.connect(g); g.connect(ctx.destination);
      o.frequency.value = [660, 880, 1108][i];
      o.type = "sine";
      g.gain.setValueAtTime(0.0001, ctx.currentTime + t);
      g.gain.exponentialRampToValueAtTime(0.18, ctx.currentTime + t + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + t + 0.13);
      o.start(ctx.currentTime + t); o.stop(ctx.currentTime + t + 0.15);
    });
  } catch (e) { /* 忽略 */ }
}
function esc(s) { return String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

// ---------------- 输出目录 ----------------
function setOutdir(path) {
  S.outdir = path || "";
  const short = (S.outdir || "").split(/[\\/]/).filter(Boolean).pop() || "";
  dirLabel.textContent = short ? `📁 ${short}` : "选择文件夹…";
  dirStatus.textContent = S.outdir ? `输出 → ${S.outdir}` : "未选择";
  dirStatus.classList.toggle("ok", !!S.outdir);
  btnDir.title = S.outdir || "";
}
async function pickDir() {
  try {
    const r = await fetch("/api/pick_dir", { method: "POST" });
    const j = await r.json();
    if (j.path) { setOutdir(j.path); toast(`输出文件夹 → ${j.path}`, "ok"); }
  } catch (e) { toast("无法打开文件夹对话框", "err"); }
}

// ---------------- 文件队列 ----------------
function addFiles(fileList) {
  let added = 0, skipped = 0;
  for (const f of fileList) {
    if (!f.name.toLowerCase().endsWith(".ncm")) { skipped++; continue; }
    if (S.queue.some(q => q.name === f.name && q.size === f.size)) continue;
    S.queue.push({
      id: S.idSeq++, file: f, name: f.name, size: f.size,
      status: "wait", outName: "", srcFmt: "", err: "", cardEl: null,
    });
    added++;
  }
  if (skipped) toast(`已跳过 ${skipped} 个非 .ncm 文件`, "warn");
  if (added) { renderQueue(); toast(`已添加 ${added} 个文件`, "ok", 2000); }
  updateUI();
}

function removeFile(id) {
  const i = S.queue.findIndex(q => q.id === id);
  if (i >= 0 && S.queue[i].status === "wait") { S.queue.splice(i, 1); renderQueue(); updateUI(); }
}

function cardHTML(q) {
  const ext = (q.name.match(/\.([a-z0-9]+)$/i) || [, "NCM"])[1].toUpperCase();
  const cls = "fcard" + (q.status === "done" ? " done" : q.status === "error" ? " error"
    : ["working", "transcoding"].includes(q.status) ? " working" : "");
  return `
    <div class="${cls}">
      <div class="ficon">${q.status === "done" ? "✓" : q.status === "error" ? "✕" : ext}</div>
      <div class="fmain">
        <div class="fname" title="${esc(q.name)}">${esc(q.name)}</div>
        <div class="fmeta">
          <span>${fmtSize(q.size)}</span>
          ${q.srcFmt ? `<span class="fmt-tag">源 ${esc(q.srcFmt.toUpperCase())}</span>` : ""}
          ${q.outName ? `<span class="out-tag" title="${esc(q.outName)}">→ ${esc(q.outName)}</span>` : ""}
        </div>
        ${q.err ? `<div class="ferr">${esc(q.err)}</div>` : ""}
      </div>
      <div class="fright">
        ${badge(q)}
        ${q.status === "wait" ? `<button class="mini-btn" data-rm="${q.id}">移除</button>` : ""}
        ${q.status === "error" ? `<button class="mini-btn" data-retry="${q.id}">重试</button>` : ""}
      </div>
      <div class="fprogress"><div class="bar"></div></div>
    </div>`;
}
function renderQueue() {
  cardsEl.innerHTML = "";
  for (const q of S.queue) {
    const wrap = document.createElement("div");
    wrap.innerHTML = cardHTML(q);
    q.cardEl = wrap.firstChild;
    cardsEl.appendChild(q.cardEl);
  }
  emptyEl.classList.toggle("hide", S.queue.length > 0);
}
function badge(q) {
  switch (q.status) {
    case "wait": return `<span class="badge wait">等待中</span>`;
    case "working": return `<span class="badge working"><span class="bdot"></span>处理中</span>`;
    case "transcoding": return `<span class="badge working"><span class="bdot"></span>转码中</span>`;
    case "done": return `<span class="badge done">完成</span>`;
    case "error": return `<span class="badge error">失败</span>`;
  }
  return "";
}
function refreshCard(q) {
  if (!q.cardEl) return;
  const wrap = document.createElement("div");
  wrap.innerHTML = cardHTML(q);
  const newCard = wrap.firstChild;
  q.cardEl.replaceWith(newCard);
  q.cardEl = newCard;
}

// ---------------- 状态栏 ----------------
function updateUI() {
  const total = S.queue.length;
  const done = S.queue.filter(q => q.status === "done").length;
  const fail = S.queue.filter(q => q.status === "error").length;
  const wait = S.queue.filter(q => q.status === "wait").length;

  statOk.textContent = `✓ ${done}`;
  statFail.textContent = `✕ ${fail}`;
  queueCount.textContent = total ? `${total} 个文件 · ${wait} 待处理` : "";
  const pct = total ? Math.round((done + fail) / total * 100) : 0;
  globalFill.style.width = pct + "%";
  globalText.textContent = S.running ? `正在处理… ${done + fail}/${total}`
    : (total ? (wait ? `${pct}% · ${wait} 个待处理` : "全部完成") : "就绪");
  btnStart.disabled = S.running || wait === 0;
  btnStop.disabled = !S.running;
  btnStart.innerHTML = S.running
    ? `<span class="bdot" style="display:inline-block;width:7px;height:7px;border-radius:50%;background:#fff;animation:blink .9s infinite"></span> 转换中…`
    : `<svg viewBox="0 0 24 24" width="16" height="16"><path fill="currentColor" d="M8 5v14l11-7z"/></svg> 开始转换`;
}
function tickTimer() {
  if (!S.running) return;
  const s = Math.round((Date.now() - S.t0) / 1000);
  statTime.textContent = `⏱ ${s < 60 ? s + "s" : Math.floor(s / 60) + "m" + (s % 60) + "s"}`;
}

// ---------------- 核心：处理单个文件 ----------------
async function processOne(q) {
  q.status = "working"; q.err = ""; refreshCard(q); updateUI();
  const ctrl = new AbortController();
  q._ctrl = ctrl;
  try {
    if (!S.outdir) throw new Error("未选择输出文件夹");
    const url = `/api/decrypt?target=${encodeURIComponent(S.format)}`
      + `&name=${encodeURIComponent(q.name)}`
      + `&outdir=${encodeURIComponent(S.outdir)}`
      + `&overwrite=${optOverwrite.checked ? 1 : 0}`;
    const resp = await fetch(url, { method: "POST", body: q.file, signal: ctrl.signal });
    const j = await resp.json();
    if (!resp.ok || !j.ok) throw new Error(j.error || `HTTP ${resp.status}`);
    q.srcFmt = j.src_fmt || "";
    q.outName = j.name;
    q.status = "done";
  } catch (e) {
    if (e.name === "AbortError") { q.status = "wait"; q.err = "已取消"; }
    else { q.status = "error"; q.err = e.message || String(e); }
  } finally {
    q._ctrl = null;
    refreshCard(q); updateUI();
  }
}

// ---------------- 批处理调度 ----------------
async function runQueue() {
  if (S.running) return;
  if (!S.outdir) { toast("请先选择输出文件夹", "warn"); return; }
  S.running = true; S.stopped = false;
  S.t0 = Date.now();
  S.timer = setInterval(tickTimer, 500);
  updateUI();

  const workers = Array.from({ length: CONCURRENCY }, async () => {
    while (!S.stopped) {
      const q = S.queue.find(x => x.status === "wait");
      if (!q) break;
      await processOne(q);
    }
  });
  await Promise.all(workers);

  clearInterval(S.timer);
  S.running = false;
  updateUI();

  const done = S.queue.filter(q => q.status === "done").length;
  const fail = S.queue.filter(q => q.status === "error").length;
  if (S.stopped) {
    toast("已停止（未完成的可再次点击开始）", "warn");
  } else {
    if (fail === 0) toast(`全部完成！${done} 个文件已写入 ${S.outdir}`, "ok", 5000);
    else toast(`处理完毕：成功 ${done}，失败 ${fail}`, "warn", 5000);
    if (done > 0) beep();
  }
}

// ---------------- 事件绑定 ----------------
let dragDepth = 0;
window.addEventListener("dragenter", (e) => {
  e.preventDefault();
  if (++dragDepth === 1) dragOverlay.classList.add("show");
});
window.addEventListener("dragleave", (e) => {
  e.preventDefault();
  if (--dragDepth <= 0) { dragDepth = 0; dragOverlay.classList.remove("show"); }
});
window.addEventListener("dragover", (e) => e.preventDefault());
window.addEventListener("drop", (e) => {
  e.preventDefault();
  dragDepth = 0; dragOverlay.classList.remove("show");
  if (e.dataTransfer?.files?.length) addFiles(e.dataTransfer.files);
});

dropzone.addEventListener("click", () => fileInput.click());
dropzone.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileInput.click(); }
});
fileInput.addEventListener("change", () => {
  if (fileInput.files.length) addFiles(fileInput.files);
  fileInput.value = "";
});

chipsEl.addEventListener("click", (e) => {
  const chip = e.target.closest(".chip");
  if (!chip || chip.disabled) return;
  chipsEl.querySelectorAll(".chip").forEach(c => c.classList.remove("active"));
  chip.classList.add("active");
  S.format = chip.dataset.fmt;
  fmtNote.textContent = chip.title || "";
});

btnStart.addEventListener("click", runQueue);
btnStop.addEventListener("click", () => {
  S.stopped = true;
  for (const q of S.queue) q._ctrl?.abort();
});
btnClear.addEventListener("click", () => {
  if (S.running) { toast("处理中无法清空", "warn"); return; }
  S.queue = []; renderQueue(); updateUI();
});
btnDir.addEventListener("click", pickDir);

cardsEl.addEventListener("click", (e) => {
  const rm = e.target.closest("[data-rm]");
  if (rm) return removeFile(+rm.dataset.rm);
  const rt = e.target.closest("[data-retry]");
  if (rt) {
    const q = S.queue.find(x => x.id === +rt.dataset.retry);
    if (q) { q.status = "wait"; q.err = ""; refreshCard(q); updateUI(); runQueue(); }
  }
});

// ---------------- 初始化 ----------------
(async function init() {
  try {
    const info = await (await fetch("/api/info")).json();
    if (info.ffmpeg) {
      pillFfmpeg.classList.add("on");
      pillFfmpeg.querySelector(".pill-text").textContent = "ffmpeg 就绪";
      pillFfmpeg.title = info.ffmpeg_version || "";
    } else {
      pillFfmpeg.classList.add("off");
      pillFfmpeg.querySelector(".pill-text").textContent = "无 ffmpeg · 仅原格式";
      pillFfmpeg.title = "未找到 ffmpeg，无法转换格式（原格式直通仍可用）";
      chipsEl.querySelectorAll(".chip").forEach(c => {
        if (c.dataset.fmt !== "original") c.disabled = true;
      });
    }
    if (info.default_dir) setOutdir(info.default_dir);   // 默认输出 = 桌面
  } catch (e) {
    pillFfmpeg.classList.add("off");
    pillFfmpeg.querySelector(".pill-text").textContent = "状态未知";
  }
  fmtNote.textContent = chipsEl.querySelector(".chip.active")?.title || "";
  updateUI();
})();