// Clipcut UI: vanilla JS, no build step, no dependencies.
const $ = (s, r = document) => r.querySelector(s);
const h = (tag, props = {}, ...kids) => {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (k === "class") el.className = v;
    else if (k === "style") el.style.cssText = v; // CSSOM: allowed under strict CSP
    else if (k === "html") el.innerHTML = v; // only used with static SVG constants
    else if (k === "dataset") Object.assign(el.dataset, v);
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v === true) el.setAttribute(k, "");
    else if (v !== false && v != null) el.setAttribute(k, v);
  }
  for (const kid of kids.flat(Infinity)) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(kid));
  return el;
};

async function api(path, { method = "GET", body } = {}) {
  const r = await fetch("/api" + path, {
    method, headers: body ? { "Content-Type": "application/json" } : {}, body: body ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) {
    let m = r.statusText;
    try { const j = await r.json(); m = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch {}
    throw new Error(m);
  }
  return r.json();
}
let toastT;
function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.classList.add("show");
  clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove("show"), 3200);
}
const guard = (fn) => async (...a) => { try { await fn(...a); } catch (e) { toast(e.message); } };

// ---------- theme ----------
const RENDER = new URLSearchParams(location.search).has("render");
const PORTRAIT = RENDER && new URLSearchParams(location.search).has("v");   // render=1&v=1: the same scenes drawn for a vertical 1080x1920 Short (see portraitSpec)   // the renderer container opens render.html: no editor, just exact-time overlay frames
const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch {} } };
const applyTheme = (t) => document.documentElement.setAttribute("data-theme", t);
applyTheme(store.get("theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
const themeBtn = $("#theme"); if (themeBtn) themeBtn.onclick = () => { const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark"; applyTheme(t); store.set("theme", t); };

// ---------- state ----------
let S = null, scriptDraft = null, poll = null, PLAYER = null;
const pend = {}; // unused-clip pending ranges
const FORMATS = [
  ["9:16", 1080, 1920, "Reels / TikTok / Shorts"], ["16:9", 1920, 1080, "YouTube HD"], ["16:9 2K", 2560, 1440, "YouTube 1440p"], ["16:9 4K", 3840, 2160, "YouTube 4K"],
  ["1:1", 1080, 1080, "Square"], ["4:5", 1080, 1350, "Feed"],
];
const fmtT = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const busy = (c) => ["queued", "probing", "transcribing"].includes(c.status) || ["queued", "building"].includes(c.proxy);
const fmtD = (t) => new Date(t * 1000).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const sig = (s) => s.timeline.map((e) => e.id + e.clip_id + e.a + e.b).join() + Object.values(s.clips).map((c) => c.status + c.proxy + c.nwords + c.include + !!c.thumb).join() + s.lines.length;

// ---------- routing ----------
async function route() {
  clearInterval(poll); S = null; scriptDraft = null; PLAYER?.destroy(); PLAYER = null; $("#app").classList.remove("wide");
  const m = location.hash.match(/^#\/p\/(p[0-9a-f]{8})(\/graphics)?$/);
  if (m && m[2]) await openGraphics(m[1]); else if (m) await openProject(m[1]); else await home();
}
addEventListener("hashchange", guard(route));

async function refreshStt() {
  const stt = S?.stt || (await api("/health")).stt;
  const el = $("#stt"); el.textContent = !stt.enabled ? "Voice detection · off" : stt.ready ? `Voice detection · ${stt.provider}` : "Set up voice detection"; el.classList.toggle("warn", !stt.enabled || !stt.ready);
  el.style.cursor = "pointer"; el.onclick = () => S && voiceDialog();
  el.title = !stt.enabled ? "Voice detection is off. Set STT_PROVIDER=local or elevenlabs in .env and restart ./run" : stt.ready ? "" : "Set ELEVENLABS_API_KEY in .env, or build with WITH_WHISPER=1";
}

// ---------- home ----------
async function home() {
  $("#app").classList.remove("wide");
  const list = await api("/projects");
  refreshStt().catch(() => {});
  const root = $("#app");
  root.replaceChildren(
    h("h1", {}, "Cut the takes. ", h("mark", {}, "Keep the story.")),
    h("p", { class: "lead" }, "Drop in your raw clips and script. AI finds the best take for every line — you just trim the text."),
    h("div", { class: "center" }, h("button", { class: "primary", onclick: () => $("#newp").showModal() }, "New project →")),
    h("div", { class: "projects" }, list.length ? list.map((p) =>
      h("a", { class: "pcard", href: "#/p/" + p.id }, p.cover ? h("img", { class: "pthumb", src: `/media/${p.id}/${p.cover}/thumb`, alt: "", loading: "lazy" }) : null, h("div", { style: "flex:1" }, h("b", {}, p.name), h("br"), h("span", {}, `${p.format.width}×${p.format.height} · ${p.format.fps}fps · ${p.clips} clips`)),
        h("button", { class: "icon pmenu", type: "button", "aria-label": "Project menu", title: "Rename, duplicate, move to trash", onclick: (e) => { e.preventDefault(); e.stopPropagation(); projectMenu(p, e.currentTarget); } }, "\u22ef"),
        h("span", { class: "chip" }, "Open"))) : h("p", { class: "empty" }, "No projects yet. Press \u201cNew project\u201d to start.")),
    trashBox(),
    newDialog(),
  );
}

// ---------- project menu: rename / duplicate / trash (soft delete, restorable) ----------
function askText(title, value, okLabel) {
  return new Promise((res) => {
    const input = h("input", { type: "text", value, maxlength: 120, "aria-label": title });
    const d = h("dialog", { class: "askdlg" }, h("h2", {}, title), input,
      h("div", { class: "row end" }, h("button", { type: "button", onclick: () => d.close() }, "Cancel"), h("button", { type: "button", class: "primary", onclick: () => { res(input.value.trim()); d.close(); } }, okLabel)));
    d.addEventListener("close", () => { res(null); d.remove(); });
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") { res(input.value.trim()); d.close(); } });
    document.body.append(d); d.showModal(); input.select();
  });
}
function projectMenu(p, btn) {
  document.querySelector(".popmenu")?.remove();
  const close = () => { m.remove(); removeEventListener("pointerdown", away, true); removeEventListener("keydown", esc); };
  const away = (e) => { if (!m.contains(e.target)) close(); }, esc = (e) => e.key === "Escape" && close();
  const item = (label, fn, cls = "") => h("button", { type: "button", class: "ghost " + cls, onclick: guard(async () => { close(); await fn(); }) }, label);
  const m = h("div", { class: "popmenu", role: "menu" },
    item("\u270e Rename", async () => { const n = await askText("Rename project", p.name, "Save"); if (n) { await api(`/projects/${p.id}/rename`, { method: "POST", body: { name: n } }); await home(); } }),
    item("\u29c9 Duplicate", async () => { await api(`/projects/${p.id}/duplicate`, { method: "POST" }); toast("Copy created"); await home(); }),
    item("\ud83d\uddd1 Move to trash", async () => { await api(`/projects/${p.id}/trash`, { method: "POST" }); toast("Moved to trash. You can restore it below the list."); await home(); }, "danger"));
  const r = btn.getBoundingClientRect();
  m.style.top = r.bottom + scrollY + 6 + "px"; m.style.left = Math.max(8, Math.min(innerWidth - 200, r.right + scrollX - 190)) + "px";
  document.body.append(m);
  setTimeout(() => { addEventListener("pointerdown", away, true); addEventListener("keydown", esc); }, 0);
}
function trashBox() {
  const box = h("details", { class: "trashbox", hidden: true }, h("summary", {}, "Trash"), h("div", { class: "trashlist" }));
  api("/projects?trashed=true").then((l) => {
    if (!l.length) return;
    box.hidden = false; box.querySelector("summary").textContent = `Trash (${l.length})`;
    box.querySelector(".trashlist").replaceChildren(...l.map((p) => h("div", { class: "row trashrow" }, h("span", { class: "grow" }, p.name, h("small", {}, ` \u00b7 ${p.clips} clips`)),
      h("button", { type: "button", class: "sm", onclick: guard(async () => { await api(`/projects/${p.id}/restore`, { method: "POST" }); toast("Restored"); await home(); }) }, "Restore"))));
  }).catch(() => {});
  return box;
}

function newDialog() {
  const FM = [
    ["Vertical", "9:16", 1080, 1920, "Shorts · Reels · TikTok"],
    ["YouTube", "16:9", 1920, 1080, "Full HD, the standard"],
    ["YouTube 2K", "16:9", 2560, 1440, "Sharper, still light"],
    ["YouTube 4K", "16:9", 3840, 2160, "Highest quality"],
    ["Square", "1:1", 1080, 1080, "Feed posts"],
    ["Portrait", "4:5", 1080, 1350, "Instagram feed"],
  ];
  let cur = FM[1], fpsV = 30;
  const name = h("input", { type: "text", placeholder: "e.g. How to get first customer", maxlength: 120 });
  const w = h("input", { type: "number", value: cur[2], min: 240, max: 7680 });
  const hh = h("input", { type: "number", value: cur[3], min: 240, max: 7680 });
  const summary = h("p", { class: "hint" });
  const sum = () => { summary.textContent = `${w.value} × ${hh.value} px · ${fpsV} fps`; };
  const cards = FM.map((f) => {
    const [t, r, fw, fh, d] = f; const k = fw / fh;
    const shape = h("span", { class: "shape" }); shape.style.width = (k >= 1 ? 34 : 34 * k) + "px"; shape.style.height = (k >= 1 ? 34 / k : 34) + "px";
    const c = h("button", { type: "button", class: "fmt" + (f === cur ? " on" : ""), onclick: () => {
      cur = f; cards.forEach((x) => x.classList.remove("on")); c.classList.add("on"); w.value = fw; hh.value = fh; sum(); } },
      h("span", { class: "shape-box" }, shape), h("span", { class: "ft" }, h("b", {}, t), h("small", {}, `${r} · ${fw}×${fh}`), h("small", {}, d)));
    return c;
  });
  const fpsBtns = [24, 30, 60].map((n) => { const b = h("button", { type: "button", class: "pill" + (n === fpsV ? " on" : ""), onclick: () => {
    fpsV = n; fpsBtns.forEach((x) => x.classList.remove("on")); b.classList.add("on"); sum(); } }, n + " fps"); return b; });
  w.oninput = hh.oninput = () => { cards.forEach((x) => x.classList.remove("on")); sum(); };
  sum();
  const create = guard(async () => {
    const p = await api("/projects", { method: "POST", body: { name: name.value.trim() || "Untitled video", width: +w.value, height: +hh.value, fps: fpsV } });
    dlg.close(); location.hash = "#/p/" + p.id; });
  name.addEventListener("keydown", (e) => e.key === "Enter" && create());
  const dlg = h("dialog", { id: "newp" },
    h("h2", {}, "New project"),
    h("label", { class: "f" }, "What is this video about?"), name,
    h("label", { class: "f" }, "Where will you publish it?"), h("div", { class: "fmts" }, cards),
    h("label", { class: "f" }, "Smoothness"), h("div", { class: "presets" }, fpsBtns, h("span", { class: "hint" }, "30 is fine for talking videos")),
    h("details", {}, h("summary", {}, "Custom size"), h("div", { class: "dims two" }, h("div", {}, h("label", { class: "f" }, "Width"), w), h("div", {}, h("label", { class: "f" }, "Height"), hh))),
    summary,
    h("div", { class: "row", style: "justify-content:flex-end;margin-top:18px" },
      h("button", { onclick: () => dlg.close() }, "Cancel"), h("button", { class: "primary", onclick: create }, "Create project →")));
  return dlg;
}

// ---------- project ----------
history.scrollRestoration = "manual";  // we restore the position ourselves
let scrollT = 0, userMoved = false;
addEventListener("scroll", () => {
  userMoved = true;
  if (!S || scrollT) return;
  scrollT = setTimeout(() => { scrollT = 0; if (S) store.set("scroll:" + S.id, String(Math.round(scrollY))); }, 150);
}, { passive: true });

async function openProject(pid) {
  S = await api("/projects/" + pid);
  const saved = +(store.get("scroll:" + pid) || 0);
  userMoved = false; render();
  if (saved) {  // back to where you were; images/thumbnails settle, so try again once
    scrollTo(0, saved);
    setTimeout(() => { if (!userMoved || Math.abs(scrollY - saved) < 5) scrollTo(0, saved); }, 400);
  }
  poll = setInterval(guard(async () => {
    if (!S || document.hidden || document.querySelector("dialog[open]") || PLAYER?.isPlaying()) return;   // never rebuild the page while the video plays: that is what made playback jerk
    if ((await api(`/projects/${S.id}/rev`)).updated === S.updated) return;
    const n = await api("/projects/" + S.id);
    const changed = sig(n) !== sig(S); S = n; if (changed) render();
  }), 2500);
}
function setState(n, silent) { S = n; if (!silent) render(); }

function render() {
  const y = scrollY, f = S.format, app = $("#app");
  app.style.minHeight = app.offsetHeight + "px";  // keep the page height while rebuilding so the scroll position is not clamped
  PLAYER?.destroy(); PLAYER = seqPlayer(); $("#app").classList.add("wide");
  const clips = Object.values(S.clips);
  const ready = clips.filter((c) => c.status === "ready" && c.include);
  const used = new Set(S.timeline.map((e) => e.clip_id));
  const unused = ready.filter((c) => !used.has(c.id));
  refreshStt().catch(() => {});
  const fileIn = h("input", { type: "file", multiple: true, accept: "video/*,audio/*", hidden: true, onchange: () => upload(fileIn.files) });
  const drop = h("div", { class: "drop", onclick: () => fileIn.click() }, "Drop clips here or click to choose", h("br"), h("span", { class: "hint" }, "mp4 · mov · mkv · webm · mp3 · wav — originals are never modified"));
  ["dragover", "dragenter"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => upload(e.dataTransfer.files));
  const ta = h("textarea", { placeholder: "Paste anything: a script, bullet points, rough notes, an outline — or leave it empty.\n\nIt is only a guide. Say it in your own words in the video; AI follows what you actually said.", oninput: () => (scriptDraft = ta.value) }); ta.value = scriptDraft ?? S.script;

  $("#app").replaceChildren(
    h("div", { class: "pagehead" },
      h("a", { href: "#/", class: "chip" }, "← Projects"), h("h1", {}, S.name),
      h("span", { class: "chip mono" }, `${f.width}×${f.height} · ${f.fps}fps`), h("div", { class: "grow" }),
      h("button", { id: "apBtn", class: "primary", title: "Your AI agent plans and edits the whole video: picks takes, order, graphics, Shorts and the YouTube text. Nothing is rendered.", onclick: guard(askAutopilot) }, "\u2726 Autopilot"),
      h("button", { id: "undoBtn", disabled: !S.can_undo, title: "Ctrl+Z", onclick: guard(async () => softTimeline(await api(`/projects/${S.id}/undo`, { method: "POST" }))) }, "↶ Undo"),
      h("button", { id: "redoBtn", disabled: !S.can_redo, title: "Ctrl+Shift+Z", onclick: guard(async () => softTimeline(await api(`/projects/${S.id}/redo`, { method: "POST" }))) }, "↷ Redo")),
    h("section", { class: "panel" },
      h("div", { class: "panel-h" }, h("h2", {}, "1 · Clips"), h("span", { class: "hint" }, `${ready.length}/${clips.length} transcribed`)),
      h("div", { class: "intake" }, drop, h("button", { class: "phonecard", onclick: guard(phoneDialog) }, h("span", { class: "ico", html: PHONE_SVG }), h("b", {}, "Upload from phone"), h("small", {}, "Same Wi-Fi · scan a QR code"))), fileIn,
      S.stt.enabled ? null : h("p", { class: "hint offnote" }, "Voice detection is off — previews and dates work. Turn it on later with STT_PROVIDER in .env."),
      errorBanner(clips),
      clips.length ? selBar(clips) : null,
      h("div", { class: "cgrid" }, clips.map((c, i) => clipCard(c, i, clips)))),
    h("section", { class: "panel" },
      h("div", { class: "panel-h" }, h("h2", {}, "2 · Script"), h("div", { class: "grow" }),
        h("button", { onclick: guard(saveScript) }, "Save"),
        h("button", { class: "primary" + (ready.length ? "" : " soft"), onclick: guard(() => (ready.length ? arrange() : voiceDialog())) }, "Quick draft ✦")),
      ta, h("p", { class: "hint" }, "Any text works, the script is optional. For the smart pass press Autopilot: your AI agent reads your transcripts and builds the timeline. Nothing is ever deleted; Undo restores the previous timeline."), h("div", { class: "row" }, h("button", { class: "sm", onclick: () => { navigator.clipboard.writeText(`Use the clipcut MCP. Project ${S.id} (${S.name}): read the script and all clip transcripts, treat the script as a loose guide (I may improvise), pick the best take for every beat, trim each to exact words and build the timeline with set_timeline.`).then(() => toast("Prompt copied. Paste it into your AI agent (or just press Autopilot).")); } }, "Copy prompt for my AI"))),
    h("section", {}, h("div", { class: "panel-h", style: "margin-top:26px" }, h("h2", {}, "3 · Timeline"), h("span", { class: "hint" }, "Press play to watch the whole video. Select text inside a clip to trim it."), h("div", { class: "grow" }),
      h("button", { class: "sm", title: "Search the words of all clips", onclick: findDialog }, "🔍 Find"),
      S.timeline.length ? h("a", { class: "btn sm", href: `/api/projects/${S.id}/subtitles.srt`, download: "", title: "Subtitles of the edited video for YouTube (SRT)" }, "\u2b07 Subtitles .srt") : null,
      S.timeline.length ? h("button", { class: "sm accent", title: "Put the scenes in the order of your script. Nothing is deleted; Undo restores the old order.", onclick: guard(async () => {
        if (!S.lines.length) return toast("Add a script first (section 2)");
        let r; await withOrderAnim(async () => (r = await api(`/projects/${S.id}/timeline/order-by-script`, { method: "POST" })));
        toast(r.moved || r.merged || r.added || r.fillers_cut ? `Ordered by script${r.fillers_cut ? ` · ${r.fillers_cut} um/uh marked red` : ""}${r.added ? ` · ${r.added} missing sentence${r.added === 1 ? "" : "s"} added` : ""}${r.merged ? ` · ${r.merged} duplicate${r.merged === 1 ? "" : "s"} moved into Other takes` : ""}` : "Already in script order");
      }) }, "✦ Order by script") : null),
      S.timeline.length ? [PLAYER.strip, h("div", { class: "tlgrid" }, h("div", { class: "tlcards" }, S.timeline.map((e, i) => entryCard(e, i))), h("aside", { class: "tlside" }, PLAYER.el))]
        : h("p", { class: "empty" }, "Upload clips, then press Arrange — a script is optional."),
      uncovered()),
    S.timeline.length ? h("div", { class: "nextbar" },
      h("button", { onclick: () => { toast("Saved: every change is stored automatically"); location.hash = "#/"; } }, "Save"),
      exportBtn(),
      h("button", { class: "primary", onclick: guard(async () => { if (S.graphics?.style_id) location.hash = `#/p/${S.id}/graphics`; else await graphicsDialog(); }) }, "Next: AI graphics \u2192")) : null,   // style already chosen: go straight to the graphics page
  );
  scrollTo(0, y); app.style.minHeight = "";
}

function uncovered() {
  if (!S.timeline.length) return null;
  const hit = new Set(S.timeline.map((e) => e.line_id));
  const miss = S.missing ? S.missing : S.lines.filter((l) => !hit.has(l.id)).map((l) => l.text);
  if (!miss.length) return null;
  return h("details", { class: "panel", open: miss.length <= 6 }, h("summary", {}, `${miss.length} script sentence${miss.length > 1 ? "s" : ""} not found in your videos`),
    h("p", { class: "hint" }, "Not recorded, or said very differently. Fine to skip — or record them and press Quick draft again."), h("ul", { class: "miss" }, miss.map((t) => h("li", {}, t))));
}

function errorBanner(clips) {
  const bad = clips.filter((c) => c.status === "error");
  if (!bad.length) return null;
  const noStt = bad.some((c) => /No STT|ELEVENLABS/.test(c.error));
  return h("div", { class: "errbox" }, h("b", {}, `${bad.length} clip${bad.length > 1 ? "s" : ""} could not be transcribed`),
    h("p", {}, noStt ? "Speech recognition is not ready. Restart Clipcut with ./run (it includes local recognition) or add ELEVENLABS_API_KEY to .env." : bad[0].error),
    h("button", { class: "primary sm", onclick: guard(async () => { await api(`/projects/${S.id}/retry-all`, { method: "POST" }); setState(await api("/projects/" + S.id)); toast("Retrying…"); }) }, "Retry all failed"));
}

function clipCard(c, i, all) {
  const st = c.status === "idle" ? ["", "Preview only"] : c.status === "error" ? ["bad", "Error"] : c.status === "ready" ? ["ok", `${c.nwords} words`] : ["busy", c.status === "transcribing" ? "Transcribing…" : "Queued…"];
  const img = c.thumb ? h("img", { src: `/media/${S.id}/${c.id}/thumb`, loading: "lazy", alt: "" }) : h("span", { class: "noimg" }, c.proxy === "building" ? "…" : "▶");
  const chk = h("input", { type: "checkbox", checked: c.include, "aria-label": "Use this clip", onchange: guard(async () => setState(await api(`/projects/${S.id}/clips/include`, { method: "POST", body: { include: chk.checked, ids: [c.id] } }))) });
  return h("div", { class: "ccard" + (c.status === "error" ? " err" : "") + (c.include ? "" : " off") },
    h("label", { class: "chk", title: "Use this clip in the video" }, chk, h("span", {})),
    h("button", { class: "copen", title: c.error || c.name, onclick: () => openPreview(i, all) },
      h("span", { class: "thumb" }, img, c.duration ? h("em", {}, fmtT(c.duration)) : null),
      h("span", { class: "cname" }, c.name.replace(/\.[^.]+$/, "")),
      h("span", { class: "cmeta" }, fmtD(c.shot_at), h("span", { class: "dot " + st[0] }), st[1])));
}

function selBar(clips) {
  const n = clips.filter((c) => c.include).length, set = (v) => guard(async () => setState(await api(`/projects/${S.id}/clips/include`, { method: "POST", body: { include: v } })));
  return h("div", { class: "selbar" }, h("b", {}, `${n} of ${clips.length} selected`), h("span", { class: "hint" }, "Untick clips you do not want in the video"),
    h("div", { class: "grow" }), h("button", { class: "sm accent", onclick: guard(cleanupDialog), title: "Finds failed, short and repeated bad takes" }, "✦ Clean up retakes"), h("button", { class: "sm", disabled: n === clips.length, onclick: set(true) }, "Select all"), h("button", { class: "sm", disabled: !n, onclick: set(false) }, "Select none"));
}

function openPreview(i, all) {
  const c = all[i];
  const src = c.proxy === "ready" ? `/media/${S.id}/${c.id}/proxy` : `/media/${S.id}/${c.id}/original`;
  const v = h("video", { src, controls: true, playsinline: true, autoplay: true });
  const words = h("div", { class: "words pv" }, c.words.length ? c.words.map((w, k) => [h("span", { class: "w", dataset: { i: k }, onclick: () => { v.currentTime = w.s; v.play(); } }, w.t), " "]) :
    h("span", { class: "hint" }, c.status === "error" ? c.error : "Transcript will appear here."));
  let now = -1;
  v.addEventListener("timeupdate", () => { let k = -1; for (let j = 0; j < c.words.length && c.words[j].s <= v.currentTime; j++) k = j;
    if (k !== now) { words.querySelector(".now")?.classList.remove("now"); words.querySelector(`[data-i="${k}"]`)?.classList.add("now"); now = k; } });
  const go = (d) => () => { dlg.close(); openPreview(i + d, all); };
  // --- insert this clip (or the words you select above) into the timeline at a chosen position ---
  let rng = null; const nWords = c.words.length;
  words.addEventListener("mouseup", () => {
    const s = getSelection(); if (!s || s.isCollapsed || !s.rangeCount || !nWords) return;
    const r = s.getRangeAt(0), hit = [...words.querySelectorAll(".w")].filter((el) => r.intersectsNode(el)).map((el) => +el.dataset.i);
    s.removeAllRanges(); if (!hit.length) return;
    rng = [Math.min(...hit), Math.max(...hit)];
    words.querySelectorAll(".w").forEach((el) => el.classList.toggle("sel", +el.dataset.i >= rng[0] && +el.dataset.i <= rng[1]));
    info.textContent = `${rng[1] - rng[0] + 1} words selected`; clr.hidden = false;
  });
  const info = h("span", { class: "hint" }, nWords ? "Select words above to insert only a part — or insert the whole clip." : "No transcript yet");
  const clr = h("button", { class: "linkbtn", hidden: true, onclick: () => { rng = null; words.querySelectorAll(".sel").forEach((el) => el.classList.remove("sel")); info.textContent = "Whole clip will be inserted"; clr.hidden = true; } }, "clear");
  const total = S.timeline.length, pos = h("input", { type: "number", min: 1, max: total + 1, value: total + 1, "aria-label": "Position" });
  const ins = S.timeline.length && nWords ? h("div", { class: "insbar" }, h("div", { class: "insrow" }, info, clr),
    h("div", { class: "insrow" }, h("span", {}, "Insert as scene №"), pos, h("span", { class: "hint" }, `of ${total + 1}`),
      h("button", { class: "primary sm", onclick: guard(async () => {
        const p = Math.max(1, Math.min(total + 1, +pos.value || total + 1)), [a, b] = rng || [0, nWords - 1];
        if (!c.include) await api(`/projects/${S.id}/clips/include`, { method: "POST", body: { include: true, ids: [c.id] } });
        const n = await api(`/projects/${S.id}/entries`, { method: "POST", body: { clip_id: c.id, a, b, index: p - 1 } });
        const id = n.timeline[p - 1]?.id; dlg.close(); setState(n); toast(`Inserted as scene ${p}`);
        requestAnimationFrame(() => { const card = document.querySelector(`.card[data-id="${id}"]`); card?.scrollIntoView({ block: "center", behavior: "smooth" }); card?.classList.add("landed"); });
      }) }, "Insert into timeline"))) : null;
  const useChk = h("input", { type: "checkbox", checked: c.include, onchange: guard(async () => {
    const n = await api(`/projects/${S.id}/clips/include`, { method: "POST", body: { include: useChk.checked, ids: [c.id] } });
    S = n; c.include = useChk.checked; useTxt.textContent = c.include ? "Used in the video" : "Turned off — not in the video"; useChk.closest(".usebar").classList.toggle("on", c.include);
  }) });
  const useTxt = h("span", {}, c.include ? "Used in the video" : "Turned off — not in the video");
  const dlg = h("dialog", { class: "pvdlg" },
    h("div", { class: "row" }, h("h2", { style: "flex:1;margin:0" }, c.name), h("span", { class: "chip mono" }, fmtD(c.shot_at)), h("button", { class: "icon sm", onclick: () => dlg.close() }, "✕")),
    h("label", { class: "usebar" + (c.include ? " on" : "") }, useChk, h("span", { class: "sw" }), h("b", {}, useTxt)),
    h("div", { class: "pvvid" }, v), words, ins,
    h("div", { class: "row", style: "justify-content:space-between;margin-top:12px" },
      h("button", { disabled: i === 0, onclick: go(-1) }, "← Previous"), h("span", { class: "hint" }, `${i + 1} / ${all.length}`), h("button", { disabled: i === all.length - 1, onclick: go(1) }, "Next →")));
  dlg.addEventListener("close", () => { v.pause(); v.removeAttribute("src"); dlg.remove(); if (S) render(); });
  document.body.append(dlg); dlg.showModal();
}

let upBusy = false;
async function upload(files) {
  files = [...files]; if (!files.length || upBusy) return;
  upBusy = true;
  try {
    for (let i = 0; i < files.length; i++) {
      const f = files[i], id = [f.name, f.size, f.lastModified].join("-").replace(/[^\w-]/g, "_").slice(0, 60);
      await new Promise((res) => {
        const x = new XMLHttpRequest(); x.open("PUT", `/api/projects/${S.id}/upload`);
        x.setRequestHeader("X-File-Name", encodeURIComponent(f.name)); x.setRequestHeader("X-Upload-Id", id); x.setRequestHeader("X-Last-Modified", String(f.lastModified));
        x.upload.onprogress = (e) => e.lengthComputable && toast(`Uploading ${i + 1}/${files.length} · ${Math.round((e.loaded / e.total) * 100)}%`);
        x.onload = () => { if (x.status >= 400) { let m = "upload failed"; try { m = JSON.parse(x.responseText).detail; } catch {} toast(f.name + ": " + m); } res(); };
        x.onerror = () => { toast("Upload failed: " + f.name); res(); }; x.send(f);
      });
    }
    toast("Uploaded — transcribing…"); setState(await api("/projects/" + S.id));
  } finally { upBusy = false; }
}

const PHONE_SVG = '<svg viewBox="0 0 48 80" width="100%" height="100%" fill="none" stroke="currentColor" stroke-width="3"><rect x="4" y="2" width="40" height="76" rx="9"/><rect x="17" y="8" width="14" height="4" rx="2" fill="currentColor" stroke="none"/><circle cx="24" cy="67" r="3" fill="currentColor" stroke="none"/></svg>';
const PC_SVG = '<svg viewBox="0 0 110 76" width="100%" height="100%" fill="none" stroke="currentColor" stroke-width="3"><rect x="14" y="3" width="82" height="52" rx="6"/><path d="M3 70h104l-9-15H12z"/></svg>';

async function phoneDialog() {
  const r = await api(`/projects/${S.id}/phone`, { method: "POST" });
  const t0 = Date.now() + r.expires_in * 1000;
  const pill = h("div", { class: "pstatus" }, h("span", { class: "pulse" }), h("span", {}, "Waiting for your phone…"));
  const count = h("div", { class: "pcount" });
  const list = h("ul", { class: "incoming" });
  const dots = [0, 1, 2, 3, 4].map((n) => h("i", { style: `animation-delay:${n * 0.28}s` }));
  const stage = h("div", { class: "stage", hidden: true },
    h("span", { class: "dev", html: PHONE_SVG }), h("div", { class: "flow" }, dots), h("span", { class: "dev pc", html: PC_SVG }));
  const left = h("span", { class: "hint mono" });
  const burst = h("div", { class: "burst" });
  const dlg = h("dialog", { class: "phonedlg" }, burst,
    h("div", { class: "pdh" }, h("h2", {}, "Send videos from your phone"), h("button", { class: "icon sm", onclick: () => dlg.close(), "aria-label": "Close" }, "✕")),
    h("div", { class: "pgrid" },
      h("div", { class: "pleft" },
        h("div", { class: "qrbox" }, h("img", { src: r.qr, alt: "QR code", width: 190, height: 190 }), h("span", { class: "cn a" }), h("span", { class: "cn b" }), h("span", { class: "cn c" }), h("span", { class: "cn d" })),
        pill, left),
      h("div", { class: "pright" },
        h("ol", { class: "steps2" },
          h("li", {}, h("b", {}, "Same Wi-Fi"), h("small", {}, "Connect your phone to the network this computer uses.")),
          h("li", {}, h("b", {}, "Scan the code"), h("small", {}, "Open the phone camera and tap the link.")),
          h("li", {}, h("b", {}, "Choose videos"), h("small", {}, "Pick as many as you like. They appear here instantly."))),
        stage, count)),
    list,
    h("p", { class: "hint mono", style: "word-break:break-all;text-align:center;margin:12px 0 0" }, r.url));
  let last = -1, finished = false, timer;
  const tick = guard(async () => {
    const st = await api(`/projects/${S.id}/phone/status`);
    pill.className = "pstatus" + (st.connected || st.uploads.length ? " on" : "");
    pill.lastChild.textContent = st.uploads.some((u) => u.state === "up") ? "Receiving videos…" : st.uploads.length ? "Phone connected" : st.connected ? "Phone connected — choose videos" : "Waiting for your phone…";
    const up = st.uploads, done = up.filter((u) => u.state === "done").length, active = up.some((u) => u.state === "up");
    stage.hidden = !up.length; stage.classList.toggle("go", active);
    count.replaceChildren(up.length ? h("div", {}, h("b", {}, `${done}`), ` of ${up.length} received`) : "");
    list.replaceChildren(...up.slice().reverse().map((u) => {
      const pct = u.state === "done" ? 100 : u.total ? Math.round((u.done / u.total) * 100) : 0;
      return h("li", { class: u.state }, h("span", { class: "n" }, u.name), h("small", {}, u.state === "done" ? "✓" : u.state === "failed" ? "retrying…" : pct + "%"), h("i", {}, h("b", { style: `width:${pct}%` })));
    }));
    if (done !== last) { last = done; if (done) setState(await api("/projects/" + S.id).then((n) => { n.__keep = 1; return n; }), true); }
    if (up.length && !active && done === up.length && !finished) { finished = true; pill.lastChild.textContent = `All ${done} video${done > 1 ? "s" : ""} received ✓`; celebrate(burst); }
    if (active) finished = false;
    const sec = Math.max(0, Math.round((t0 - Date.now()) / 1000));
    left.textContent = sec ? `Link valid for ${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}` : "Link expired — close and open again";
  });
  timer = setInterval(tick, 700); tick();
  dlg.addEventListener("close", () => { clearInterval(timer); dlg.remove(); render(); });
  document.body.append(dlg); dlg.showModal();
}

function celebrate(box) {
  box.replaceChildren(...Array.from({ length: 28 }, (_, n) => {
    const p = h("i", {}); const a = (n / 28) * Math.PI * 2, d = 120 + Math.random() * 160;
    p.style.setProperty("--x", Math.cos(a) * d + "px"); p.style.setProperty("--y", Math.sin(a) * d - 40 + "px");
    p.style.setProperty("--r", Math.random() * 540 + "deg"); p.style.background = n % 3 ? "#d9f24a" : "#111"; return p;
  }));
  box.classList.remove("go"); void box.offsetWidth; box.classList.add("go");
}

async function cleanupDialog() {
  if (!Object.values(S.clips).some((c) => c.include && c.status === "ready")) return voiceDialog();
  const r = await api(`/projects/${S.id}/cleanup`, { method: "POST" });
  const picked = new Set(r.suggestions.map((s) => s.id));
  const info = r.skipped_untranscribed ? `${r.skipped_untranscribed} clip${r.skipped_untranscribed > 1 ? "s" : ""} not transcribed yet were skipped.` : "";
  const btn = h("button", { class: "primary" }, ""), upd = () => { btn.textContent = `Turn off ${picked.size} clip${picked.size === 1 ? "" : "s"}`; btn.disabled = !picked.size; };
  const rows = r.suggestions.map((s) => {
    const c = S.clips[s.id], cb = h("input", { type: "checkbox", checked: true, onchange: () => { cb.checked ? picked.add(s.id) : picked.delete(s.id); upd(); } });
    return h("label", { class: "sugrow" }, cb, c.thumb ? h("img", { src: `/media/${S.id}/${c.id}/thumb`, alt: "" }) : h("span", { class: "noimg" }),
      h("span", { class: "sgt" }, h("b", {}, s.name.replace(/\.[^.]+$/, "")), h("small", {}, s.reason), h("small", { class: "tx" }, c.words.slice(0, 14).map((w) => w.t).join(" ") + (c.words.length > 14 ? "…" : ""))));
  });
  const dlg = h("dialog", { class: "cleandlg" }, h("h2", {}, r.suggestions.length ? "Bad takes found" : "Nothing to clean up"),
    h("p", { class: "hint", style: "font-size:15px" }, r.suggestions.length ? `Checked ${r.checked} clips. These look like failed attempts that you re-recorded later. Untick any you want to keep. ${info}` : `Checked ${r.checked} clips: every take looks fine. ${info}`),
    rows.length ? h("div", { class: "suglist" }, rows) : null,
    h("div", { class: "row", style: "justify-content:flex-end;margin-top:14px" }, h("button", { onclick: () => dlg.close() }, rows.length ? "Cancel" : "Close"),
      rows.length ? (upd(), btn) : null),
    rows.length ? h("p", { class: "hint" }, "Nothing is deleted: turned-off clips stay in the project and you can tick them again.") : null);
  btn.onclick = guard(async () => { setState(await api(`/projects/${S.id}/clips/include`, { method: "POST", body: { include: false, ids: [...picked] } })); dlg.close(); toast(`Turned off ${picked.size} clips`); });
  dlg.addEventListener("close", () => dlg.remove()); document.body.append(dlg); dlg.showModal();
}

// ---- Find: search every transcript, show where the words are (scene / turned off / not on the timeline) ----
function findDialog() {
  const clips = Object.values(S.clips).filter((c) => c.words.length);
  const input = h("input", { type: "text", placeholder: "Type a word or phrase you said, e.g. “brand”, “ten times”…", autofocus: true });
  const out = h("div", { class: "findres" });
  const scenesOf = (cid, i) => S.timeline.map((e, n) => ({ e, n })).filter(({ e }) => e.clip_id === cid && e.a <= i && i <= e.b);
  const run = () => {
    const q = input.value.trim().toLowerCase(); out.replaceChildren();
    if (q.length < 2) return out.append(h("p", { class: "hint" }, "Searches the words of all your clips, not only what is on the timeline."));
    let total = 0;
    clips.forEach((c, ci) => {
      const text = c.words.map((w) => w.t).join(" "), low = text.toLowerCase(), starts = []; let p = 0;
      c.words.forEach((w) => { starts.push(p); p += w.t.length + 1; });
      const hits = []; for (let at = low.indexOf(q); at >= 0 && hits.length < 3; at = low.indexOf(q, at + q.length)) hits.push(at);
      hits.forEach((at) => {
        total++;
        let wi = starts.findIndex((s, k) => s + c.words[k].t.length > at); wi = wi < 0 ? 0 : wi;
        const from = Math.max(0, at - 50), to = Math.min(text.length, at + q.length + 70);
        const sc = scenesOf(c.id, wi), used = sc.filter((x) => !x.e.off);
        const badge = used.length ? h("span", { class: "fb ok" }, "Scene " + used.map((x) => x.n + 1).join(", "))
          : sc.length ? h("span", { class: "fb" }, "Scene " + sc.map((x) => x.n + 1).join(", ") + " (turned off)")
          : h("span", { class: "fb no" }, c.include ? "Not on the timeline" : "Clip is turned off");
        out.append(h("button", { class: "frow", onclick: () => {
          dlg.close();
          if (used.length) { const card = document.querySelector(`.card[data-id="${used[0].e.id}"]`); card?.scrollIntoView({ block: "center", behavior: "smooth" }); card?.classList.remove("landed"); void card?.offsetWidth; card?.classList.add("landed"); }
          else openPreview(ci, clips);
        } }, h("span", { class: "fh" }, h("b", {}, c.name.replace(/\.[^.]+$/, "")), h("small", {}, fmtD(c.shot_at)), badge),
          h("span", { class: "fs" }, (from ? "… " : "") + text.slice(from, at), h("mark", {}, text.slice(at, at + q.length)), text.slice(at + q.length, to) + (to < text.length ? " …" : ""))));
      });
    });
    if (!total) out.append(h("p", { class: "hint" }, "Nothing found. It may be said differently, or in a clip that is not transcribed yet."));
  };
  input.addEventListener("input", run); run();
  const dlg = h("dialog", { class: "finddlg" }, h("div", { class: "pdh" }, h("h2", {}, "Find in your videos"), h("button", { class: "icon sm", onclick: () => dlg.close(), "aria-label": "Close" }, "✕")), input, out);
  dlg.addEventListener("close", () => dlg.remove()); document.body.append(dlg); dlg.showModal(); input.focus();
}

// ---- YouTube suggestion: title options, description (with chapters) and keywords, written by AI from the spoken words as soon as the page opens ----
const YT = { pid: null, at: 0, p: null, res: null, err: null };
function ytLabel() { return YT.err ? "\u2726 YouTube suggestion" : YT.res ? "\u2726 YouTube suggestion \u2713" : "\u2726 YouTube suggestion \u2026"; }
function ytLoad(force = false) {
  YT.pid = S.id; YT.at = Date.now(); YT.err = null; if (force) YT.res = null;
  const paint = () => { const b = document.querySelector("#ytbtn"); if (b) b.textContent = ytLabel(); };
  YT.p = api(`/projects/${S.id}/youtube-suggest`, { method: force ? "POST" : "GET" }).then((r) => { YT.res = r; paint(); return r; }).catch((e) => { YT.err = e; paint(); throw e; });
  YT.p.catch(() => {}); paint(); return YT.p;
}
function ytEnsure() { if (YT.pid !== S.id || Date.now() - YT.at > 60000) ytLoad(); }   // the server caches: the model is asked again only when the speech changed
function youtubeDialog() {
  const body = h("div", { class: "ytbody" }), dlg = h("dialog", { class: "finddlg ytdlg" },
    h("div", { class: "pdh" }, h("h2", {}, "YouTube suggestion"), h("button", { class: "icon sm", autofocus: true, onclick: () => dlg.close(), "aria-label": "Close" }, "\u2715")), body);
  dlg.addEventListener("close", () => dlg.remove()); document.body.append(dlg); dlg.showModal();
  const copy = (text, what) => navigator.clipboard.writeText(text).then(() => toast(what + " copied"));
  const field = (label, el, getText, counter) => {
    const cnt = h("span", { class: "hint mono" }), upd = () => { cnt.textContent = counter(el.value); };
    el.addEventListener("input", upd); upd();
    return h("div", { class: "ytf" }, h("div", { class: "row" }, h("b", { style: "flex:1" }, label), cnt, h("button", { class: "sm", onclick: () => copy(getText(), label) }, "Copy")), el);
  };
  const fail = (e) => body.replaceChildren(h("p", { class: "hint" }, String(e.message || e)), h("div", { class: "row", style: "justify-content:flex-end" }, h("button", { class: "primary", onclick: () => go(ytLoad(true)) }, "Try again")));
  const fit = (el) => { el.style.height = "auto"; el.style.height = Math.min(el.scrollHeight + 2, 900) + "px"; };   // grow with the text: the only scrollbar is the window's
  const show = (r) => {
    const title = h("input", { type: "text", value: r.titles[0] || "", maxlength: 100 });
    const opts = h("div", { class: "ytopts" }, r.titles.map((t) => h("button", { class: "sm", onclick: () => { title.value = t; title.dispatchEvent(new Event("input")); } }, t)));
    const desc = h("textarea", { rows: 16 }); desc.value = r.description;
    const kw = h("textarea", { rows: 3 }); kw.value = r.keywords.join(", ");
    body.replaceChildren(...[
      r.ai ? null : h("p", { class: "hint" }, "Basic draft without AI: set OPENROUTER_API_KEY in the .env file and restart for the AI version."),
      field("Title", title, () => title.value, (v) => `${v.length} / 100`), r.titles.length > 1 ? h("div", {}, h("small", { class: "hint" }, "Other options (click to use):"), opts) : null,
      field("Description", desc, () => desc.value, (v) => `${v.length} / 5000`),
      field("Keywords", kw, () => kw.value, (v) => `${v.length} / 500` + (v.length < 450 ? "  (aim for 450 or more)" : "")),
      h("div", { class: "row", style: "justify-content:space-between" }, h("small", { class: "hint" }, r.ai ? "Written by AI from the spoken words only. Check it before you publish." : ""), h("button", { class: "sm", onclick: () => go(ytLoad(true)) }, "Write again"))].filter(Boolean));   // replaceChildren(null) would print "null"
    requestAnimationFrame(() => body.querySelectorAll("textarea").forEach((t) => { fit(t); t.addEventListener("input", () => fit(t)); }));
  };
  const go = (p) => { body.replaceChildren(h("p", { class: "hint" }, "Reading what you say in the video and writing the suggestion\u2026")); p.then(show, fail); };
  if (YT.res) show(YT.res); else go(YT.p || ytLoad());
}

function voiceDialog() {
  const n = Object.values(S.clips).filter((c) => c.include && c.status !== "ready").length;
  const local = S.stt.local_installed, ok = S.stt.enabled && S.stt.ready;
  const go = (p) => guard(async () => {
    if (p) await api("/settings", { method: "POST", body: { stt: p } });
    const r = await api(`/projects/${S.id}/transcribe`, { method: "POST" });
    dlg.close(); setState(await api("/projects/" + S.id)); toast(`Transcribing ${r.queued} clip${r.queued === 1 ? "" : "s"}…`);
  });
  const dlg = h("dialog", {}, h("h2", {}, ok ? "Transcribe your clips" : "Voice detection is off"),
    h("p", { class: "hint", style: "font-size:15px" }, "Quick draft matches your script to what you said, so it needs the words from your videos. " + (ok ? `${n} selected clip${n === 1 ? " has" : "s have"} no transcript yet.` : "Turn it on and Clipcut transcribes the selected clips one at a time, using little CPU so your PC stays responsive.")),
    h("div", { class: "row", style: "justify-content:flex-end;margin-top:16px" },
      h("button", { onclick: () => dlg.close() }, "Not now"),
      ok ? h("button", { class: "primary", onclick: go() }, `Transcribe ${n} clip${n === 1 ? "" : "s"}`)
        : [S.stt.openrouter_key ? h("button", { class: "primary", onclick: go("openrouter") }, "Use OpenRouter · ElevenLabs Scribe (7 at once)") : null,
           local ? h("button", { class: S.stt.openrouter_key ? "" : "primary", onclick: go("local") }, "Local (free, slower)") : null,
           !local && !S.stt.openrouter_key ? h("button", { disabled: true }, "No engine available") : null]),
    ok ? null : h("p", { class: "hint" }, "Local runs on this computer: private, free, slower. OpenRouter is fast but uploads the audio of your clips to openrouter.ai. For ElevenLabs set STT_PROVIDER=elevenlabs and ELEVENLABS_API_KEY in .env."));
  dlg.addEventListener("close", () => dlg.remove()); document.body.append(dlg); dlg.showModal();
}

async function saveScript() { setState(await api(`/projects/${S.id}/script`, { method: "PUT", body: { text: scriptDraft ?? S.script } })); scriptDraft = null; toast("Script saved"); }
async function arrange() {
  if (scriptDraft != null && scriptDraft !== S.script) await saveScript();
  const go = async () => api(`/projects/${S.id}/arrange`, { method: "POST" });
  if (S.timeline.length) await withOrderAnim(go, "Building the draft and ordering it by your script…"); else setState(await go());
  toast("Draft built and ordered by your script ✓ · um/uh marked red");
}

// ---------- cards ----------
function pickMenu(box, lo, hi, cur, onRange, onAdd) {
  document.querySelector(".pickmenu")?.remove(); box.querySelectorAll(".pick").forEach((n) => n.classList.remove("pick"));
  const spans = [...box.querySelectorAll(".w,.sp")].filter((el) => +el.dataset.i >= lo && (+el.dataset.i < hi || (+el.dataset.i === hi && el.classList.contains("w"))));
  spans.forEach((el) => el.classList.add("pick"));
  const last = spans[spans.length - 1].getBoundingClientRect(), text = spans.filter((el) => el.classList.contains("w")).length;
  const close = () => { m.remove(); spans.forEach((el) => el.classList.remove("pick")); removeEventListener("pointerdown", away, true); removeEventListener("keydown", esc); removeEventListener("scroll", close, true); };
  const away = (e) => { if (!m.contains(e.target)) close(); }, esc = (e) => e.key === "Escape" && close();
  const act = (fn) => () => { close(); fn(); };
  const m = h("div", { class: "pickmenu" }, h("span", { class: "pm-t" }, `${text} word${text === 1 ? "" : "s"} selected`),
    onAdd ? h("button", { class: "primary sm", onclick: act(() => onAdd(lo, hi)) }, "Add as new scene ↓") : null,
    h("button", { class: "sm", onclick: act(() => onRange(cur[0] < 0 ? lo : Math.min(cur[0], lo), cur[1] < 0 ? hi : Math.max(cur[1], hi))) }, "Extend [ ]"),
    h("button", { class: "sm", onclick: act(() => onRange(lo, hi)) }, "Replace [ ]"),
    h("button", { class: "icon sm", "aria-label": "Cancel", onclick: close }, "✕"));
  m.style.left = Math.max(8, Math.min(last.left, innerWidth - 360)) + "px"; m.style.top = Math.min(last.bottom + 8, innerHeight - 60) + "px";
  document.body.append(m); setTimeout(() => { addEventListener("pointerdown", away, true); addEventListener("keydown", esc); addEventListener("scroll", close, true); }, 0);
}

let LAZY = null;
function lazyFill(el, fn) {
  LAZY ||= new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { LAZY.unobserve(e.target); e.target._lz?.(); } }), { rootMargin: "900px 0px" });
  el._lz = fn; LAZY.observe(el);
}
function wordsBox(words, a0, b0, onRange, onAdd, cuts0 = [], onCut = null) {
  const box = h("div", { class: "words", title: "Select text to choose a part. Drag the [ ] edges to resize, drag the highlight to move it." });
  let A = a0, B = b0, cuts = cuts0.map((c) => [...c]), rd = null;   // rd: right-button drag (cut)
  const isCut = (i) => cuts.some(([x, y]) => i >= x && i <= y);
  const paint = () => { box.querySelectorAll(".gapchip").forEach((el) => el.classList.toggle("on", A >= 0 && +el.dataset.i >= A && +el.dataset.i < B)); paintWords(); };
  const paintWords = () => box.querySelectorAll(".w,.sp").forEach((el) => {
    const i = +el.dataset.i, sel = A >= 0 && i >= A && i <= B, isW = el.classList.contains("w");
    const pv = rd && i >= Math.min(rd.from, rd.to) && i <= Math.max(rd.from, rd.to) && (isW || i < Math.max(rd.from, rd.to));
    el.classList.toggle("cut", isW ? isCut(i) || !!pv : (isCut(i) && isCut(i + 1)) || !!pv);
    el.classList.toggle("sel", isW ? sel : sel && i < B);
    if (isW) { el.classList.toggle("first", sel && i === A); el.classList.toggle("last", sel && i === B); }
  });
  // long transcripts: the thousands of word spans are built only when the card gets near the viewport (opening a project stays instant)
  let filled = false;
  const fill = () => {
    if (filled) return; filled = true; box.style.minHeight = "";
    const fr = document.createDocumentFragment();
    words.forEach((w, i) => {
      fr.append(h("span", { class: "w", dataset: { i } }, w.t));
      if (i < words.length - 1) {
        fr.append(h("span", { class: "sp", dataset: { i } }, " "));
        const gap = words[i + 1].s - w.e;
        if (gap > MAX_PAUSE) fr.append(h("span", { class: "gapchip", dataset: { i, t: `pause ${gap.toFixed(1)} s removed` } }, ""), " ");
      }
    });
    box.append(fr); paint();
  };
  box._fill = fill;
  if (words.length < 60 || !("IntersectionObserver" in window)) fill();
  else { box.style.minHeight = Math.ceil(words.length / 8) * 27 + "px"; lazyFill(box, fill); }
  // --- drag: resize from either bracket, or move the whole range ---
  let drag = null;
  const idxAt = (x, y) => { const el = document.elementFromPoint(x, y)?.closest?.(".w,.sp"); return el && box.contains(el) ? +el.dataset.i : null; };
  box.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || A < 0) return;
    const el = e.target.closest?.(".w,.sp"); if (!el) return;
    const i = +el.dataset.i, r = el.getBoundingClientRect(), edge = Math.min(16, r.width / 2);
    let mode = null;
    if (el.classList.contains("w") && i === A && e.clientX - r.left < edge) mode = "start";
    else if (el.classList.contains("w") && i === B && r.right - e.clientX < edge) mode = "end";
    else if (el.classList.contains("sp") && i === A - 1 && r.right - e.clientX < 14) mode = "start";   // the bracket is drawn just outside the word
    else if (el.classList.contains("sp") && i === B && e.clientX - r.left < 14) mode = "end";
    else if (i >= A && i <= B) mode = "move";
    if (!mode) return;   // outside the range: normal text selection starts a new one
    e.preventDefault(); box.setPointerCapture(e.pointerId);
    drag = { mode, from: i, a: A, b: B }; box.classList.add("dragging", mode);
  });
  box.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const rect = box.getBoundingClientRect();   // auto-scroll long texts while dragging
    if (e.clientY < rect.top + 26) box.scrollTop -= 14; else if (e.clientY > rect.bottom - 26) box.scrollTop += 14;
    const i = idxAt(e.clientX, Math.min(Math.max(e.clientY, rect.top + 4), rect.bottom - 4)); if (i == null) return;
    const n = words.length;
    if (drag.mode === "start") { A = Math.min(i, drag.b); B = drag.b; }
    else if (drag.mode === "end") { A = drag.a; B = Math.max(i, drag.a); }
    else { const d = Math.max(-drag.a, Math.min(n - 1 - drag.b, i - drag.from)); A = drag.a + d; B = drag.b + d; }
    paint();
  });
  const end = () => {
    if (!drag) return; const changed = A !== drag.a || B !== drag.b;
    box.classList.remove("dragging", "start", "end", "move"); drag = null;
    if (changed) onRange(A, B);
  };
  box.addEventListener("pointerup", end); box.addEventListener("pointercancel", end);
  // --- right button: cut words out of the scene (red). Click = one word, drag = several, click a red word = restore ---
  box.addEventListener("contextmenu", (e) => e.preventDefault());
  box.addEventListener("mousedown", (e) => { if (e.button === 1) e.preventDefault(); });   // no autoscroll cursor
  box.addEventListener("auxclick", (e) => {   // middle button on a word: play the whole video from that word
    if (e.button !== 1) return; const w = e.target.closest(".w"), card = box.closest(".card"); if (!w || !card) return;
    e.preventDefault(); PLAYER?.playAt(+card.dataset.idx, +w.dataset.i);
  });
  box.addEventListener("pointerdown", (e) => {
    if (e.button !== 2 || !onCut) return;
    const el = e.target.closest?.(".w,.sp"); if (!el) return;
    const i = +el.dataset.i;
    if (A < 0 || i < A || i > B) { toast("Cut inside the highlighted part"); return; }
    e.preventDefault(); box.setPointerCapture(e.pointerId); rd = { from: i, to: i, moved: false }; box.classList.add("cutting"); paint();
  });
  box.addEventListener("pointermove", (e) => {
    if (!rd) return; const i = idxAt(e.clientX, e.clientY); if (i == null) return;
    const to = Math.min(B, Math.max(A, i)); if (to !== rd.to) { rd.to = to; rd.moved = true; paint(); }
  });
  box.addEventListener("pointerup", (e) => {
    if (!rd || e.button !== 2) return;
    const lo = Math.min(rd.from, rd.to), hi = Math.max(rd.from, rd.to), moved = rd.moved; rd = null; box.classList.remove("cutting");
    if (!moved && isCut(lo)) cuts = cuts.filter(([x, y]) => !(lo >= x && lo <= y));          // restore that red part
    else cuts = [...cuts, [lo, hi]];
    paint(); onCut(cuts);
  });
  // --- long text: show the chosen part, not the start of the clip ---
  box.focusRange = (keep) => {
    fill();
    const first = box.querySelector(".w.sel.first") || box.querySelector(".w.sel"), last = box.querySelector(".w.sel.last") || first;
    if (!first || box.scrollHeight <= box.clientHeight + 2) return;
    const top = first.offsetTop, bottom = last.offsetTop + last.offsetHeight, view = box.clientHeight;
    if (keep != null && top >= keep - 4 && bottom <= keep + view + 4) box.scrollTop = keep;               // still visible: leave as is
    else box.scrollTop = bottom - top < view - 40 ? top - (view - (bottom - top)) / 2 : top - 24;         // centre it (or show its start)
  };
  const io = new IntersectionObserver((es) => { if (es.some((x) => x.isIntersecting)) { io.disconnect(); box.focusRange(box._keep); } });
  io.observe(box);
  // --- select text to pick a new range ---
  box.addEventListener("mouseup", () => {
    if (drag) return;
    const s = getSelection(); if (!s || s.isCollapsed || !s.rangeCount) return;
    const r = s.getRangeAt(0);
    const hit = [...box.children].filter((el) => el.classList.contains("w") && r.intersectsNode(el)).map((el) => +el.dataset.i);
    s.removeAllRanges(); if (!hit.length) return;
    const lo = Math.min(...hit), hi = Math.max(...hit);
    if (A < 0) onRange(lo, hi);                 // nothing chosen yet: just pick it
    else pickMenu(box, lo, hi, [A, B], onRange, onAdd);   // never overwrite silently
  });
  return box;
}

function entryCard(e, i) {
  const idx = () => S.timeline.findIndex((x) => x.id === e.id);   // position can change without rebuilding the card
  const soft = (body) => guard(async () => softTimeline(await api(`/projects/${S.id}/entries/${e.id}`, { method: "PUT", body })));
  const line = S.lines.find((l) => l.id === e.line_id);
  const clip = e.clip_id ? S.clips[e.clip_id] : null;
  const head = h("div", { class: "card-h" }, h("span", { class: "tag" }, String(i + 1).padStart(2, "0")),
    h("span", { class: "line", title: e.unit || line?.text || "" }, line ? (e.unit || line.text) : h("i", {}, "your own words")),
    clip ? h("span", { class: "dur", title: "Length of the scene without the cut (red) parts" }, fmtT(Math.max(0, e.dur ?? e.t1 - e.t0))) : null,
    clip && e.score ? h("span", { class: "score", title: "Match with the script line" }, Math.round(e.score * 100) + "%") : null,
    h("button", { class: "sm offbtn" + (e.off ? " is-off" : ""), title: e.off ? "Use this scene in the video again" : "Do not use this scene in the video (it stays here)", onclick: soft({ off: !e.off }) }, e.off ? "Use again" : "Don't use"),
    h("button", { class: "icon sm mvup", title: "Move up", disabled: i === 0, onclick: guard(() => moveLocal(idx(), idx() - 1)) }, "↑"),
    h("button", { class: "icon sm mvdn", title: "Move down", disabled: i === S.timeline.length - 1, onclick: guard(() => moveLocal(idx(), idx() + 1)) }, "↓"));
  head.querySelectorAll(".mvup,.mvdn").forEach((b) => holdMenu(b, () => moveMenu(b, idx)));
  if (!clip) { const mc = h("article", { class: "card missing", dataset: { idx: i, id: e.id } }, head, h("p", { class: "hint" }, "No matching take found.")); dndCard(mc, head.querySelector(".tag"), idx); return mc; }
  const play = h("button", { class: "playbtn", onclick: () => PLAYER.playScene(idx()) }, h("span", { class: "tri" }), "Play from here");
  const box = wordsBox(clip.words, e.a, e.b, (a, b) => soft({ a, b })(),
    guard(async (a, b) => softTimeline(await api(`/projects/${S.id}/entries`, { method: "POST", body: { clip_id: clip.id, a, b, index: idx() + 1 } }))),
    e.cuts || [], (cuts) => soft({ cuts })());
  const put = soft;
  const alts = e.alts.filter((al) => S.clips[al.clip_id] && S.clips[al.clip_id].words[al.b]).map((al) => {
    const ac = S.clips[al.clip_id], txt = ac.words.slice(al.a, al.b + 1).map((w) => w.t).join(" ");
    return h("button", { class: "alt", title: txt, onclick: put({ clip_id: al.clip_id, a: al.a, b: al.b }) },
      h("small", {}, fmtD(ac.shot_at) + (al.score ? ` · ${Math.round(al.score * 100)}%` : "")), h("span", {}, txt.length > 48 ? txt.slice(0, 46) + "…" : txt));
  });
  const card = h("article", { class: "card" + (e.off ? " off" : ""), dataset: { idx: i, id: e.id } }, head, e.off ? h("div", { class: "offnote2" }, "Turned off — not in the video. Nothing is deleted.") : null, box,
    h("div", { class: "foot" }, play, h("span", { class: "src mono", title: clip.name }, `${clip.name.replace(/\.[^.]+$/, "")} · ${fmtD(clip.shot_at)}`),
      h("button", { class: "linkbtn", onclick: put({ a: 0, b: clip.words.length - 1 }) }, "Use whole clip")),
    proposalBox(e), gfxPanel(e),
    alts.length ? h("div", { class: "alts" }, h("span", { class: "altlabel" }, `${alts.length} other take${alts.length > 1 ? "s" : ""}`), h("div", { class: "altrow" }, alts)) : null);
  dndCard(card, head.querySelector(".tag"), idx);
  return card;
}

// ---- ordering animation: scenes shuffle on the strip, then fly to their new places (FLIP) ----
const MAX_PAUSE = 1.7;   // seconds, same as the server: longer pauses inside a chosen range are skipped
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
function snapPos() {
  const m = new Map(), put = (k, el) => { const r = el.getBoundingClientRect(); m.set(k, [r.left + scrollX, r.top + scrollY]); };
  document.querySelectorAll(".card[data-id]").forEach((c) => put("c" + c.dataset.id, c));
  document.querySelectorAll(".tblk[data-id]").forEach((b) => put("b" + b.dataset.id, b));
  return m;
}
function flyToPlace(old) {
  let n = 0;
  document.querySelectorAll(".card[data-id],.tblk[data-id]").forEach((el) => {
    const o = old.get((el.classList.contains("card") ? "c" : "b") + el.dataset.id); if (!o) return;
    const r = el.getBoundingClientRect(), dx = o[0] - (r.left + scrollX), dy = o[1] - (r.top + scrollY);
    if (Math.abs(dx) + Math.abs(dy) < 3 || n > 70) return;
    if (el.classList.contains("card") && (r.bottom < -700 || r.top > innerHeight + 700)) return;   // off-screen: no need
    n++; el.style.transition = "none"; el.style.transform = `translate(${dx}px,${dy}px)`; el.style.zIndex = "4"; void el.offsetWidth;
    requestAnimationFrame(() => {
      el.style.transition = "transform .85s cubic-bezier(.2,.9,.2,1)"; el.style.transform = ""; el.classList.add("landed");
      setTimeout(() => { el.style.transition = el.style.zIndex = ""; el.classList.remove("landed"); }, 1100);
    });
  });
}
async function withOrderAnim(fn, label) {
  const strip = $(".tstrip"), cards = $(".tlcards");
  if (!strip) return setState(await fn());
  strip.dataset.label = label || "Ordering scenes by your script…"; strip.classList.add("ordering"); cards?.classList.add("shuffling");
  strip.querySelectorAll(".tblk").forEach((b, n) => b.style.setProperty("--n", String(n % 24)));
  strip.scrollIntoView({ block: "nearest", behavior: "smooth" });
  const old = snapPos();
  try {
    const [res] = await Promise.all([fn(), sleep(1400)]);   // minimum time so the animation is seen
    softTimeline(res, old);
  } finally { strip.classList.remove("ordering"); cards?.classList.remove("shuffling"); }
}

// ---- long press (or right-click) on ↑ / ↓ opens a small "move" menu ----
function holdMenu(btn, open) {
  let t = 0, fired = false;
  btn.addEventListener("pointerdown", (e) => { if (e.button !== 0) return; fired = false; t = setTimeout(() => { fired = true; open(); }, 450); });
  ["pointerup", "pointerleave", "pointercancel"].forEach((ev) => btn.addEventListener(ev, () => clearTimeout(t)));
  btn.addEventListener("click", (e) => { if (fired) { e.stopImmediatePropagation(); e.preventDefault(); fired = false; } }, true);
  btn.addEventListener("contextmenu", (e) => { e.preventDefault(); clearTimeout(t); open(); });
}
function moveMenu(btn, getIdx) {
  document.querySelector(".movemenu")?.remove();
  const n = S.timeline.length, from = getIdx();
  const close = () => { m.remove(); removeEventListener("pointerdown", away, true); removeEventListener("keydown", esc); removeEventListener("scroll", close, true); };
  const away = (e) => { if (!m.contains(e.target)) close(); }, esc = (e) => e.key === "Escape" && close();
  const go = (to) => () => { close(); moveLocal(from, Math.max(0, Math.min(n - 1, to))); };
  const item = (label, to, off) => h("button", { class: "mmi", disabled: off || to === from, onclick: go(to) }, label);
  const pos = h("input", { type: "number", min: 1, max: n, value: from + 1, "aria-label": "Position" });
  pos.addEventListener("keydown", (e) => e.key === "Enter" && go(+pos.value - 1)());
  const m = h("div", { class: "pickmenu movemenu" }, h("span", { class: "pm-t" }, `Scene ${from + 1} of ${n}`),
    item("⤒  Move to the top", 0), item("↑  Up 5 scenes", from - 5), item("↓  Down 5 scenes", from + 5), item("⤓  Move to the bottom", n - 1),
    h("div", { class: "mmpos" }, h("span", {}, "Go to position"), pos, h("button", { class: "primary sm", onclick: () => go(+pos.value - 1)() }, "Go")));
  const r = btn.getBoundingClientRect();
  m.style.left = Math.max(8, Math.min(r.right - 220, innerWidth - 236)) + "px"; m.style.top = Math.min(r.bottom + 8, innerHeight - 300) + "px";
  document.body.append(m); pos.select();
  setTimeout(() => { addEventListener("pointerdown", away, true); addEventListener("keydown", esc); addEventListener("scroll", close, true); }, 0);
}

// ---- drag & drop reordering (cards and timeline strip) ----
let dragFrom = null;
const clearMarks = () => document.querySelectorAll(".drop-before,.drop-after,.drop-l,.drop-r,.dragging-card,.dragging-blk").forEach((n) => n.classList.remove("drop-before", "drop-after", "drop-l", "drop-r", "dragging-card", "dragging-blk"));
const edgeScroll = (y) => { if (y < 90) scrollBy(0, -20); else if (y > innerHeight - 90) scrollBy(0, 20); };
const reorderTo = guard(async (from, j, after) => {
  let to = after ? j + 1 : j; if (from < to) to--; if (to === from) return;
  await moveLocal(from, to);
});
function dndCard(card, handle, getI) {
  handle.draggable = true; handle.title = "Drag to reorder";
  handle.addEventListener("dragstart", (e) => { dragFrom = getI(); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", String(dragFrom)); e.dataTransfer.setDragImage(card, 24, 24); setTimeout(() => card.classList.add("dragging-card"), 0); });
  handle.addEventListener("dragend", () => { dragFrom = null; clearMarks(); });
  card.addEventListener("dragover", (e) => { if (dragFrom == null) return; e.preventDefault(); const r = card.getBoundingClientRect(); clearMarks(); card.classList.add(e.clientY > r.top + r.height / 2 ? "drop-after" : "drop-before"); edgeScroll(e.clientY); });
  card.addEventListener("drop", (e) => { if (dragFrom == null) return; e.preventDefault(); const r = card.getBoundingClientRect(), from = dragFrom; dragFrom = null; clearMarks(); reorderTo(from, getI(), e.clientY > r.top + r.height / 2); });
}
function dndBlock(blk, i) {
  blk.draggable = true;
  blk.addEventListener("dragstart", (e) => { dragFrom = i; e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", String(i)); setTimeout(() => blk.classList.add("dragging-blk"), 0); });
  blk.addEventListener("dragend", () => { dragFrom = null; clearMarks(); });
  blk.addEventListener("dragover", (e) => { if (dragFrom == null) return; e.preventDefault(); const r = blk.getBoundingClientRect(); clearMarks(); blk.classList.add(e.clientX > r.left + r.width / 2 ? "drop-r" : "drop-l"); });
  blk.addEventListener("drop", (e) => { if (dragFrom == null) return; e.preventDefault(); const r = blk.getBoundingClientRect(), from = dragFrom; dragFrom = null; clearMarks(); reorderTo(from, i, e.clientX > r.left + r.width / 2); });
}

// Timeline edits patch only the cards that changed (no full page rebuild: no flicker, scroll and thumbnails stay put).
function syncTimelineDom() {
  const cards = [...document.querySelectorAll(".tlcards > .card")];
  cards.forEach((c, i) => {
    c.dataset.idx = i; c.querySelector(".tag").textContent = String(i + 1).padStart(2, "0");
    const up = c.querySelector(".mvup"), dn = c.querySelector(".mvdn"); if (up) up.disabled = i === 0; if (dn) dn.disabled = i === cards.length - 1;
  });
  PLAYER?.destroy(); PLAYER = seqPlayer();
  $(".tstrip")?.replaceWith(PLAYER.strip); $(".tlside")?.replaceChildren(PLAYER.el);
  const u = $("#undoBtn"); if (u) u.disabled = !S.can_undo;
  const rd = $("#redoBtn"); if (rd) rd.disabled = !S.can_redo;
}
async function askAutopilot() {
  await api(`/projects/${S.id}/requests`, { method: "POST", body: { kind: "autopilot", target: "video", text: "Autopilot: plan and edit the whole video" } });
  toast("Autopilot requested. Your AI picks it up from here.");
  document.dispatchEvent(new CustomEvent("clipcut:asked"));
}
function softTimeline(n, oldSnap) {
  const cont = $(".tlcards"), old = oldSnap || snapPos();
  const used = (s) => [...new Set(s.timeline.map((e) => e.clip_id))].sort().join();
  if (!cont || used(n) !== used(S) || n.script !== S.script || n.lines.length !== S.lines.length || Object.keys(n.clips).join() !== Object.keys(S.clips).join()) { setState(n); flyToPlace(old); return; }
  const prev = new Map(S.timeline.map((e) => [e.id, JSON.stringify(e)])), have = new Map([...cont.querySelectorAll(":scope > .card[data-id]")].map((c) => [c.dataset.id, c]));
  const kept = new Map([...have].map(([id, c]) => [id, c.querySelector(".words")?.scrollTop]));   // keep each text box where it was
  S = n;
  cont.replaceChildren(...S.timeline.map((e, i) => { const c = have.get(e.id); if (c && prev.get(e.id) === JSON.stringify(e)) return c; const nc = entryCard(e, i), wb = nc.querySelector(".words"); if (wb) wb._keep = kept.get(e.id); return nc; }));
  syncTimelineDom(); flyToPlace(old);
}
async function moveLocal(from, to) {
  if (from === to || from < 0 || to < 0 || to >= S.timeline.length) return;
  const e = S.timeline[from], old = snapPos();
  S.timeline.splice(to, 0, S.timeline.splice(from, 1)[0]);       // instant, optimistic
  const cont = $(".tlcards"), have = new Map([...cont.querySelectorAll(":scope > .card[data-id]")].map((c) => [c.dataset.id, c]));
  cont.replaceChildren(...S.timeline.map((x) => have.get(x.id))); syncTimelineDom(); flyToPlace(old);
  try { const n = await api(`/projects/${S.id}/entries/${e.id}/move`, { method: "POST", body: { index: to } }); S.updated = n.updated; S.can_undo = true; S.can_redo = false; $("#undoBtn") && ($("#undoBtn").disabled = false); $("#redoBtn") && ($("#redoBtn").disabled = true); }
  catch (err) { toast(err.message); setState(await api("/projects/" + S.id)); }
}

function unusedCard(c) {
  const p = pend[c.id];
  const box = wordsBox(c.words, p ? p[0] : -1, p ? p[1] : -1, (a, b) => { pend[c.id] = [a, b]; render(); });
  return h("article", { class: "card" }, h("div", { class: "card-h" }, h("span", { class: "tag" }, "UNUSED"), h("span", { class: "line" }, c.name), h("span", { class: "score" }, fmtT(c.duration))),
    box, p ? h("div", { class: "foot" }, h("button", { class: "primary sm", onclick: guard(async () => { delete pend[c.id]; setState(await api(`/projects/${S.id}/entries`, { method: "POST", body: { clip_id: c.id, a: p[0], b: p[1] } })); }) }, "Add as scene ↓")) : null);
}

// auto-follow: while playing, the page scrolls with the scene and the current word (paused for a few seconds after you scroll yourself)
let FOLLOW = store.get("follow") !== "0", userScrollAt = 0;
["wheel", "touchmove"].forEach((ev) => addEventListener(ev, () => { userScrollAt = Date.now(); }, { passive: true }));
addEventListener("keydown", (e) => { if (["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End", " "].includes(e.key) && !/INPUT|TEXTAREA|BUTTON/.test(e.target.tagName)) userScrollAt = Date.now(); });
function followTo(el, anchor = 0.35) {
  if (!FOLLOW || Date.now() - userScrollAt < 3500 || !el) return;
  const r = el.getBoundingClientRect();
  if (r.top < innerHeight * 0.16 || r.bottom > innerHeight * 0.72) scrollTo({ top: scrollY + r.top - innerHeight * anchor, behavior: "smooth" });
}

let LASTPOS = null;   // {id, t}: where the whole-video player was last stopped
addEventListener("pagehide", () => { if (LASTPOS) store.set("pos", JSON.stringify(LASTPOS)); });
function seqPlayer() {
  const ent = S.timeline.map((e, i) => ({ e, i })).filter(({ e }) => e.clip_id && e.t1 != null && !e.off && (e.segs ? e.segs.length : true));
  const ok = (x) => x && S.clips[x.e.clip_id].proxy === "ready";
  const dur = (x) => Math.max(0.3, x.e.dur ?? x.e.t1 - x.e.t0), total = ent.reduce((s, x) => s + dur(x), 0);
  const before = (k) => ent.slice(0, k).reduce((s, x) => s + dur(x), 0);
  const ar = S.format.width / S.format.height;
  const vids = [0, 1].map(() => h("video", { playsinline: true, preload: "auto" }));
  let cur = 0, k = -1, sg = 0, playing = false, raf = 0, wbox = null, wnow = -1, quiet = false;
  const stage = h("div", { class: "pstage" }, vids); stage.style.aspectRatio = String(ar); stage.style.width = `min(100%, calc(58vh * ${ar}))`;
  const cap = h("div", { class: "pcap" }, "Press play to watch the assembled video.");
  const gfx = h("div", { class: "gfxlayer" }); let capEl = null, capWords = [], capIdx = -2, gfxAnims = [], gfxTickFn = null, morphFrom = null;
  stage.classList.toggle("vert", ar < 1); stage.append(gfx);
  const time = h("span", { class: "mono" }, `0:00 / ${fmtT(total)}`);
  const ICON = { play: '<svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor"><path d="M8 5.2v13.6L19.5 12z"/></svg>', pause: '<svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor"><path d="M7 5h3.6v14H7zM13.4 5H17v14h-3.6z"/></svg>',
    skip: '<svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M6 5h2.2v14H6zM19 5.4v13.2L9.6 12z"/></svg>' };
  const pbtn = h("button", { class: "pplay", "aria-label": "Play / pause", onclick: () => toggle(), html: ICON.play });
  const prev = h("button", { class: "pskip", title: "Previous scene", "aria-label": "Previous scene", onclick: () => go(Math.max(0, k - 1), playing), html: ICON.skip });
  const next = h("button", { class: "pskip flip", title: "Next scene", "aria-label": "Next scene", onclick: () => go(k + 1, playing), html: ICON.skip });
  const big = h("button", { class: "bigplay", "aria-label": "Play", onclick: () => toggle(), html: ICON.play });
  stage.append(big); stage.addEventListener("click", (e) => { if (e.target.tagName === "VIDEO") toggle(); });
  const fill = h("div", { class: "pfill" }), prog = h("div", { class: "pprog", title: "Click to jump" }, fill);
  prog.addEventListener("click", (e) => {
    if (!ent.length) return; const r = prog.getBoundingClientRect(); let t = ((e.clientX - r.left) / r.width) * total;
    for (let n = 0; n < ent.length; n++) { if (t <= dur(ent[n]) || n === ent.length - 1) return go(n, true, Math.max(0, t)); t -= dur(ent[n]); }
  });
  const fchk = h("input", { type: "checkbox", checked: FOLLOW, onchange: () => { FOLLOW = fchk.checked; store.set("follow", FOLLOW ? "1" : "0"); if (FOLLOW) userScrollAt = 0; } });
  const follow = h("label", { class: "followsw", title: "Scroll the page along with the video" }, fchk, h("span", { class: "sw" }), "Follow");
  const el = h("div", { class: "pplayer" }, stage, prog, h("div", { class: "pctrl" }, time, h("div", { class: "pbtns" }, prev, pbtn, next), follow), cap);
  const head = h("div", { class: "tshead" }, h("b", {}, fmtT(total)), h("span", { class: "hint" }, `${ent.length} scene${ent.length === 1 ? "" : "s"}`));
  const ph = h("div", { class: "playhead" });
  const spoken = (x) => {   // only what stays in the video: no cut words (um/uh, manual cuts)
    const ws = S.clips[x.e.clip_id].words.slice(x.e.a, x.e.b + 1), sg = x.e.segs;
    return (sg?.length ? ws.filter((w) => sg.some(([s, e]) => w.s >= s - 0.02 && w.e <= e + 0.02)) : ws).map((w) => w.t).join(" ");
  };
  const blocks = ent.map((x, n) => {
    const c = S.clips[x.e.clip_id], txt = spoken(x);
    const b = h("div", { class: "tblk" + (ok(x) ? "" : " nop"), role: "button", tabindex: "0", dataset: { id: x.e.id }, title: `${x.i + 1}. ${txt}  (drag to reorder)`, onclick: () => go(n) }, h("b", {}, String(x.i + 1).padStart(2, "0")), h("span", {}, txt));
    dndBlock(b, x.i);
    b.style.flexGrow = String(dur(x)); return b;
  });
  const strip = h("div", { class: "tstrip" }, head, h("div", { class: "tscroll" }, h("div", { class: "trow" }, blocks, ph)));
  const url = (x) => `/media/${S.id}/${x.e.clip_id}/proxy`;
  const nextOk = (n) => { while (n < ent.length && !ok(ent[n])) n++; return n < ent.length ? n : -1; };
  function prep(v, n, target) {
    const x = ent[n]; if (!x || !ok(x)) { v.dataset.k = -1; return; }
    const u = url(x); if (v.dataset.u !== u) { v.dataset.u = u; v.src = u; }
    v.dataset.k = n; const seek = () => { v.currentTime = target ?? x.e.t0; };
    v.readyState >= 1 ? seek() : v.addEventListener("loadedmetadata", seek, { once: true });
  }
  function mark() {
    document.querySelectorAll(".card.active,.tblk.active").forEach((n) => n.classList.remove("active"));
    if (k < 0) return; blocks[k].classList.add("active");
    const card = document.querySelector(`.card[data-idx="${ent[k].i}"]`); card?.classList.add("active");
    if (card && !quiet) { const dt = card.closest("details"); if (dt && !dt.open) dt.open = true; if (card.getBoundingClientRect().height < innerHeight * 0.7) followTo(card, 0.3); }   // Follow also works on the graphics page (opens the collapsed list when needed)
    wbox?.querySelector(".now")?.classList.remove("now"); wbox = card?.querySelector(".words") || null; wnow = -1;
    const sc = blocks[k].closest(".tscroll"); sc?.scrollTo({ left: blocks[k].offsetLeft - sc.clientWidth / 2, behavior: quiet ? "auto" : "smooth" }); // horizontal only: never jumps the page
    cap.textContent = spoken(ent[k]); showGfx();
  }
  const go = (...a) => { userScrollAt = 0; return start(...a); };   // a click on the player/strip always brings the page along, up or down
  function start(n, play = true, off = 0) {
    n = n < 0 ? -1 : nextOk(n); if (n < 0) return stop(true);
    sg = 0; let target; const old = vids[cur];
    if (off > 0) {   // start inside the scene (clicked on the progress bar), skipping cut parts
      const segs = ent[n].e.segs || [[ent[n].e.t0, ent[n].e.t1]]; let rem = off;
      for (let q = 0; q < segs.length; q++) { const len = segs[q][1] - segs[q][0]; if (rem <= len || q === segs.length - 1) { sg = q; target = segs[q][0] + Math.min(rem, len); break; } rem -= len; }
    }
    let flipped = false; const fromScene = k >= 0;
    if (+vids[1 - cur].dataset.k === n) { old.pause(); cur = 1 - cur; flipped = true; if (target != null) vids[cur].currentTime = target; } else prep(vids[cur], n, target);
    let tr = flipped && fromScene && (playing || play) ? sceneTransition(n) : null;
    const prevSp = stage.dataset.sp || "full", nextSp = ent[n]?.e.gfx?.speaker || "full";
    morphFrom = null;
    if (flipped && fromScene && prevSp !== nextSp) { morphFrom = prevSp; tr = { type: "dissolve", d: 380 }; }   // layout changes: the speaker glides to the new place instead of jumping
    vids.forEach((v, i) => v.classList.toggle("on", i === cur || (!!tr && v === old))); k = n;
    if (tr) smooth(old, vids[cur], tr); else vids.forEach((v) => v.getAnimations().forEach((a) => a.id === "tr" && a.cancel()));
    prep(vids[1 - cur], nextOk(n + 1)); mark(); if (off > 0) gfxTime(off);
    if (play) { vids[cur].play().catch(() => {}); setPlaying(true); }
  }
  // smooth hand-over between scenes: the style's transition (dissolve / dip-black / whip), 0.35 s dissolve when the style says nothing
  function sceneTransition(n) {
    const own = ent[n]?.e.gfx?.transition, t = own ? { type: own.in, duration: own.dur } : styleOf()?.params?.transition || {}; let type = t.type || "dissolve", d = Math.min(0.5, t.duration || 0.35);   // only a plain crossfade, like the render: never slide/wipe/push/zoom
    if (type === "cut" || type === "none") return null; type = "dissolve"; return { type, d: Math.min(1.2, Math.max(0.12, d)) * 1000 };
  }
  function smooth(oldV, newV, { type, d }) {
    const o = { fill: "both", easing: "cubic-bezier(.4,0,.2,1)", id: "tr" }, done = () => { oldV.classList.remove("on"); oldV.style.zIndex = newV.style.zIndex = ""; oldV.getAnimations().forEach((a) => a.id === "tr" && a.cancel()); };
    oldV.style.zIndex = "1"; newV.style.zIndex = "2"; let last;
    if (type === "dip-black") { oldV.animate([{ opacity: 1 }, { opacity: 0 }], { ...o, duration: d / 2 }); last = newV.animate([{ opacity: 0 }, { opacity: 1 }], { ...o, duration: d / 2, delay: d / 2 }); }
    else if (type === "whip") { oldV.animate([{ translate: "0 0", filter: "blur(0)" }, { translate: "-18% 0", filter: "blur(8px)" }], { ...o, duration: d }); last = newV.animate([{ translate: "22% 0", opacity: 0, filter: "blur(8px)" }, { translate: "0 0", opacity: 1, filter: "blur(0)" }], { ...o, duration: d }); }
    else if (type === "glide") { oldV.animate([{ opacity: 1, translate: "0 0" }, { opacity: 0, translate: "-2.5% 0" }], { ...o, duration: d }); last = newV.animate([{ opacity: 0, translate: "3% 0" }, { opacity: 1, translate: "0 0" }], { ...o, duration: d }); }
    else if (type === "zoom") { oldV.animate([{ scale: 1, opacity: 1 }, { scale: 0.86, opacity: 0 }], { ...o, duration: d }); last = newV.animate([{ scale: 1.3, opacity: 0 }, { scale: 1, opacity: 1 }], { ...o, duration: d }); }
    else if (type === "wipe") last = newV.animate([{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0 0 0)" }], { ...o, duration: d });
    else if (type === "slide-up") { oldV.animate([{ translate: "0 0" }, { translate: "0 -22%", opacity: 0.4 }], { ...o, duration: d }); last = newV.animate([{ translate: "0 100%" }, { translate: "0 0" }], { ...o, duration: d }); }
    else if (type === "push") { oldV.animate([{ translate: "0 0" }, { translate: "-100% 0" }], { ...o, duration: d }); last = newV.animate([{ translate: "100% 0" }, { translate: "0 0" }], { ...o, duration: d }); }
    else if (type === "spin") { oldV.animate([{ opacity: 1, scale: 1, rotate: "0deg" }, { opacity: 0, scale: 1.4, rotate: "10deg" }], { ...o, duration: d }); last = newV.animate([{ opacity: 0, scale: 0.6, rotate: "-12deg" }, { opacity: 1, scale: 1, rotate: "0deg" }], { ...o, duration: d }); }
    else if (type === "blur") { last = newV.animate([{ opacity: 0, filter: "blur(10px)" }, { opacity: 1, filter: "blur(0)" }], { ...o, duration: d }); }
    else if (type === "glitch") { last = newV.animate([{ opacity: 0.2, translate: "-3% 0", filter: "hue-rotate(90deg) saturate(3)" }, { opacity: 1, translate: "2% 0", filter: "hue-rotate(-60deg) saturate(2)", offset: 0.3 }, { translate: "-1% 0", filter: "none", offset: 0.6 }, { translate: "0 0", filter: "none" }], { ...o, easing: "steps(6,end)", duration: d }); }
    else if (type === "flash") { const f = h("div", { class: "ce-flash" }); stage.append(f); f.style.zIndex = "5"; f.animate([{ opacity: 0 }, { opacity: 0.9, offset: 0.35 }, { opacity: 0 }], { duration: d, easing: "ease-out" }).onfinish = () => f.remove(); last = newV.animate([{ opacity: 0 }, { opacity: 1 }], { ...o, duration: d * 0.5 }); }
    else last = newV.animate([{ opacity: 0 }, { opacity: 1 }], { ...o, duration: d });
    last.onfinish = done; last.oncancel = () => {};
  }
  function setPlaying(p) { playing = p; pbtn.innerHTML = p ? ICON.pause : ICON.play; el.classList.toggle("playing", p); cancelAnimationFrame(raf); if (p) loop(); }
  function stop(end) { vids.forEach((v) => v.pause()); setPlaying(false); savePos(); if (end) { LASTPOS = null; savePos(); k = -1; mark(); ph.style.left = "0px"; fill.style.width = "0%"; time.textContent = `0:00 / ${fmtT(total)}`; } }
  function toggle() { if (playing) stop(); else if (k < 0) go(0); else { vids[cur].play().catch(() => {}); setPlaying(true); } }
  const spokenWords = (x) => {
    const ws = S.clips[x.e.clip_id].words.slice(x.e.a, x.e.b + 1), sg = x.e.segs;
    return sg?.length ? ws.filter((w) => sg.some(([s, e]) => w.s >= s - 0.02 && w.e <= e + 0.02)) : ws;
  };
  function showGfx() {   // per scene: the custom graphics + the style's automatic layer (captions, camera, number cards)
    vids.forEach((v) => { v.style.transformOrigin = ""; });   // a zoom origin belongs to one scene only
    const x = ent[k]; let g = x?.e.gfx; gfx.replaceChildren(); capEl = null; capIdx = -2; gfxAnims.forEach((a) => a.cancel()); gfxAnims = []; gfxTickFn = null;
    const want = g ? g.speaker : "full"; stage.dataset.lay = g ? g.layout : "";
    if (morphFrom && morphFrom !== want) { stage.dataset.sp = morphFrom; void stage.offsetWidth; requestAnimationFrame(() => requestAnimationFrame(() => { stage.dataset.sp = want; })); } else stage.dataset.sp = want;
    morphFrom = null;
    if (!x) return;
    const auto = styleOf()?.params?.auto; capWords = spokenWords(x);
    const segs = x.e.segs?.length ? x.e.segs : [[x.e.t0, x.e.t1]], relT = (ts) => segs.reduce((s, [a, b]) => s + Math.max(0, Math.min(b, ts) - a), 0);   // clip time -> seconds since the scene start
    const norm = (s) => s.toLowerCase().replace(/[^\p{L}\p{N}$%]/gu, "");
    const timeOf = (kw, nth = 1) => { const k = norm(kw.split(" ")[0]); let c = 0; for (const w of capWords) { const n = norm(w.t); if (n === k || (k.length > 3 && n.startsWith(k))) if (++c === nth) return relT(w.s); } return null; };
    let tick = null;
    if (g) {
      const r = gfxDom(g, capWords, x.e.dur, timeOf); gfx.append(r.el); capEl = r.cap || null; tick = r.tick || null;
      if (r.anims) gfxAnims.push(...r.anims);
      if (r.effects?.length) gfxAnims.push(...speakerFx(vids[cur], r.effects, gfx));
    }
    if (auto && (!g || g.speaker === "full")) {
      const lay = h("div", { class: "gfx lay-auto" }); gfx.append(lay); for (const [k2, v2] of Object.entries(gfxTheme())) if (typeof v2 === "string") lay.style.setProperty("--g-" + k2, v2);
      if (auto.numbers && !g?.spec?.no_numbers) { const nt = numberCards(capWords, lay, relT); const prev = tick; tick = (t) => { prev?.(t); nt(t); }; }
      if (auto.camera && !(g?.spec?.effects || []).some((f) => f.type === "zoom" || f.type === "punch")) {
        const z = auto.camera.zoom || 0.05, dir = x.i % 2 ? -1 : 1, a = vids[cur].animate([{ scale: 1, translate: "0 0" }, { scale: 1 + z, translate: `${dir * 1.2}% -0.6%` }], { duration: Math.max(1, x.e.dur || 4) * 1000, fill: "both", easing: "linear" });
        a.pause(); gfxAnims.push(a);
      }
    }
    gfxTickFn = tick; gfxTime(0);
  }
  const gfxTime = (t) => { if (!Number.isFinite(t)) return; for (const a of gfxAnims) { try { a.currentTime = t * 1000; } catch { /* a broken animation must never stop playback */ } } try { gfxTickFn?.(t); } catch (err) { console.error("graphics tick", err); } };
  function capTick(t) {
    let idx = -1; for (let n = 0; n < capWords.length && capWords[n].s <= t; n++) idx = n;
    if (idx === capIdx) return; capIdx = idx;
    const pill = capEl.dataset.mode === "pill", line = capEl.dataset.mode === "line", n = +capEl.dataset.n || (line ? 7 : 4), st = Math.floor(Math.max(idx, 0) / n) * n, clean = (w) => w.t.replace(/[.,!?;:]+$/, "");
    if (pill) {   // modern captions: the whole phrase is visible, the spoken word sits in a lime pill
      if (capEl.dataset.st !== String(st)) { capEl.dataset.st = st; capEl.replaceChildren(...capWords.slice(st, st + n).map((w, q) => h("span", { class: "cw on", dataset: { i: st + q } }, clean(w)))); }
      capEl.querySelectorAll(".cw").forEach((sp) => { const i = +sp.dataset.i; sp.classList.toggle("cur", i === idx); sp.classList.toggle("fut", i > idx); });
      return;
    }
    capEl.replaceChildren(...capWords.slice(st, st + n).map((w, q) => { const i = st + q; return h("span", { class: (line || i <= idx ? "cw on" : i === idx + 1 ? "cw next" : "cw") + (i === idx && !line ? " cur" : "") }, clean(w) + " "); }));
  }
  function savePos() { if (LASTPOS) store.set("pos", JSON.stringify(LASTPOS)); else store.set("pos", ""); }
  function loop() { try { loopBody(); } catch (err) { console.error("player loop", err); raf = requestAnimationFrame(loop); } }
  function loopBody() {
    const v = vids[cur], x = ent[k];
    const segs = x.e.segs || [[x.e.t0, x.e.t1]];
    if (v.currentTime >= segs[sg][1] - 0.03 || v.ended) {
      if (sg + 1 < segs.length && !v.ended) { sg++; v.currentTime = segs[sg][0]; }   // jump over the cut (red) words
      else return start(k + 1);
    }
    let el = v.currentTime - segs[sg][0]; for (let q = 0; q < sg; q++) el += segs[q][1] - segs[q][0];
    LASTPOS = { id: x.e.id, t: v.currentTime }; if (capEl) capTick(v.currentTime);
    if (gfxAnims.length || gfxTickFn) gfxTime(el);
    const frac = Math.min(1, Math.max(0, el / dur(x))), b = blocks[k];
    ph.style.left = b.offsetLeft + frac * b.offsetWidth + "px";
    if (wbox) {  // current word: dark box that follows the voice
      const ws = S.clips[x.e.clip_id].words; let idx = x.e.a;
      for (let n = x.e.a; n <= x.e.b && ws[n].s <= v.currentTime; n++) idx = n;
      if (idx !== wnow) {
        wbox.querySelector(".now")?.classList.remove("now"); wnow = idx;
        const w = wbox.querySelector(`[data-i="${idx}"]`);
        if (w) { w.classList.add("now"); followTo(w, 0.4); if (w.offsetTop < wbox.scrollTop || w.offsetTop > wbox.scrollTop + wbox.clientHeight - 40) wbox.scrollTo({ top: w.offsetTop - wbox.clientHeight / 2, behavior: "smooth" }); }
      }
    }
    time.textContent = `${fmtT(before(k) + frac * dur(x))} / ${fmtT(total)}`; fill.style.width = ((before(k) + frac * dur(x)) / total) * 100 + "%";
    raf = requestAnimationFrame(loop);
  }
  const playAt = (entryIdx, wi) => {   // start inside a scene at word wi (a cut word snaps to the next played part)
    const n = ent.findIndex((x) => x.i === entryIdx); if (n < 0 || !ok(ent[n])) return;
    const x = ent[n], t = S.clips[x.e.clip_id].words[wi]?.s ?? x.e.t0, segs = x.e.segs || [[x.e.t0, x.e.t1]]; let off = 0;
    for (const [s, e] of segs) { if (t >= e - 0.03) off += e - s; else { off += Math.max(0, t - s); break; } }
    go(n, true, off);
  };
  const playScene = (entryIdx) => { const n = ent.findIndex((x) => x.i >= entryIdx); go(n < 0 ? 0 : n); };
  if (ent.length) prep(vids[0], nextOk(0)), vids[0].classList.add("on");
  try {   // resume where the viewer stopped (also after the timeline was edited or the page reloaded)
    const p = LASTPOS || JSON.parse(store.get("pos") || "null"), n = p ? ent.findIndex((x) => x.e.id === p.id) : -1;
    if (n >= 0 && ok(ent[n])) {
      const x = ent[n], segs = x.e.segs || [[x.e.t0, x.e.t1]]; let off = 0, t = p.t;
      for (const [s, e] of segs) { if (t >= e) off += e - s; else { off += Math.max(0, t - s); break; } }
      quiet = true; start(n, false, off); quiet = false; LASTPOS = p;
      const f = Math.min(1, off / dur(x)); ph.style.left = blocks[n].offsetLeft + f * blocks[n].offsetWidth + "px";
      time.textContent = `${fmtT(before(n) + off)} / ${fmtT(total)}`; fill.style.width = ((before(n) + off) / total) * 100 + "%";
    }
  } catch { quiet = false; }
  return { el, strip, playScene, playAt, isPlaying: () => playing, destroy() { cancelAnimationFrame(raf); vids.forEach((v) => { v.pause(); v.removeAttribute("src"); v.load(); }); } };
}

if (!RENDER) route().catch((e) => toast(e.message));

// Export: renders the timeline to one mp4 on the server. While it runs the button turns into a live
// progress pill (moving stripes, percent, time left) with a Stop button; the file downloads when done.
// Renders ONE scene (with graphics) and downloads it: a quick way to check the result without exporting the whole project.
function sceneRenderBtn(i) {
  const b = h("button", { class: "sm", title: "Render only this scene with graphics and download it" }, "⬇ Render scene");
  b.onclick = guard(async () => {
    if (b.disabled) return; b.disabled = true;
    try {
      let st = await api(`/projects/${S.id}/export?scene=${i + 1}`, { method: "POST" });
      while (st.state === "running") { b.textContent = `Rendering… ${st.pct || 0}%`; await sleep(1000); st = await api(`/projects/${S.id}/export`); }
      if (st.state === "done") { toast("Scene ready"); location.href = `/api/projects/${S.id}/export/file?scene=true`; } else toast(st.error || "Render " + st.state);
    } finally { b.disabled = false; b.textContent = "⬇ Render scene"; }
  });
  return b;
}
function exportBtn(render = false) {
  const go = h("button", { class: "primary" }, render ? "Render project" : "Export video");
  const fill = h("i", { class: "xfill" }), pct = h("b", {}, "0%"), eta = h("span", {}, "starting…");
  const stop = h("button", { class: "xstop", title: "Stop the export" }, "Stop");
  const bar = h("div", { class: "xbar" }, fill, h("div", { class: "xtxt" }, pct, eta)), run = h("div", { class: "xrun", hidden: true }, bar, stop);
  const box = h("div", { class: "xwrap" }, go, run);
  let busy = false;
  const left = (s) => s == null ? "calculating…" : s < 8 ? "a few seconds left" : s < 90 ? `about ${Math.round(s / 5) * 5} s left` : `about ${Math.ceil(s / 60)} min left`;
  const show = (st) => {
    const on = st.state === "running"; run.hidden = !on; go.hidden = on; box.classList.toggle("busy", on);
    fill.style.width = (st.pct || 0) + "%"; pct.textContent = (st.pct || 0) + "%"; eta.textContent = `${st.done}/${st.total || "…"} parts · ${left(st.eta)}`;
  };
  async function poll() {
    for (;;) {
      const st = await api(`/projects/${S.id}/export`); show(st);
      if (st.state === "done") { busy = false; fill.style.width = "100%"; toast("Export ready"); resultDialog({ kind: "video", title: S.name }); return; }
      if (st.state === "cancelled") { busy = false; toast("Export stopped"); return; }
      if (st.state === "error") { busy = false; toast(st.error || "Export failed"); return; }
      if (st.state !== "running") return;
      await new Promise((r) => setTimeout(r, 1000));
    }
  }
  go.onclick = guard(async () => { if (busy) return; busy = true; show(await api(`/projects/${S.id}/export`, { method: "POST" })); await poll(); });
  stop.onclick = guard(async () => { stop.disabled = true; eta.textContent = "stopping…"; await api(`/projects/${S.id}/export/cancel`, { method: "POST" }); stop.disabled = false; });
  api(`/projects/${S.id}/export`).then((st) => { if (st.state === "running") { busy = true; show(st); poll(); } }).catch(() => {});
  return box;
}

// ---- AI graphics: pick a reference style (or design your own); Claude can do the same through MCP ----
const TRANS = ["cut", "dissolve"], CAPS = ["line", "word", "keywords", "none"], POS = ["bottom", "center-low", "center"];
function styleSample(st) {   // a tiny still of how captions look in this style
  const c = st.params.caption || {}, box = h("div", { class: "ssample" }), cap = h("span", { class: "scap" });
  cap.append("make ", h("em", {}, "your"), " point");
  cap.style.color = c.color || "#fff"; if (c.box) cap.style.background = c.box; if (c.mode === "none") cap.style.display = "none";
  cap.style.fontWeight = String(c.weight || 600); cap.style.fontSize = Math.max(9, Math.round((c.size || 0.045) * 190)) + "px";
  cap.querySelector("em").style.color = c.highlight || "inherit";
  box.dataset.pos = c.position || "bottom"; box.append(cap); return box;
}
async function graphicsDialog() {
  let styles = await api("/styles"), cur = S.graphics?.style_id || null, making = false;
  const dlg = h("dialog", { class: "gfxdlg" }), list = h("div", { class: "gfxgrid" }), formBox = h("div", {});
  const next = h("div", { class: "gfxnext" });
  const showNext = () => next.replaceChildren(h("b", {}, cur ? "Style: " + styles.find((s) => s.id === cur)?.name : "Pick a style"),
    h("p", {}, "Press Done: Claude is asked to add graphics (split screens, numbers, lists, screenshots) to the scenes that need them, and you land on the graphics page, where its suggestions appear."));
  const pick = guard(async (id) => {
    await api(`/projects/${S.id}/graphics`, { method: "PUT", body: { style_id: id } }); S.graphics = { style_id: id }; cur = id; draw(); showNext();
    if (PLAYER) syncTimelineDom();   // rebuild the player so the new style shows at once
  });
  const draw = () => {
    list.replaceChildren(...styles.map((st) => {
      const tr = st.params.transition || {}, c = h("button", { class: "gfxcard" + (st.id === cur ? " on" : ""), onclick: () => pick(st.id) },
        styleSample(st), h("b", {}, st.name, st.builtin ? "" : h("small", {}, " · yours")), h("span", {}, st.description || ""),
        h("small", {}, `${tr.type || "cut"}${tr.duration ? ` ${tr.duration}s` : ""} · captions: ${(st.params.caption || {}).mode || "none"}`));
      return c;
    }), h("button", { class: "gfxcard gfxnew", onclick: () => { making = !making; form(); } }, h("b", {}, "+ Create my own"), h("span", {}, "Start from any style and change it")));
  };
  const form = () => {
    if (!making) return formBox.replaceChildren();
    const sel = (opts, v) => h("select", {}, opts.map((o) => h("option", { value: o, selected: o === v }, o)));
    const name = h("input", { type: "text", placeholder: "Style name", maxlength: 60 }), base = h("select", {}, styles.map((s) => h("option", { value: s.id, selected: s.id === (cur || "clean") }, "Based on: " + s.name)));
    const tr = sel(TRANS, "cut"), cm = sel(CAPS, "line"), ps = sel(POS, "bottom"), zoom = h("input", { type: "range", min: 0, max: 10, value: 0 }), acc = h("input", { type: "color", value: "#d9f24a" });
    const load = () => { const p = styles.find((s) => s.id === base.value).params; tr.value = p.transition?.type || "cut"; cm.value = p.caption?.mode || "line"; ps.value = p.caption?.position || "bottom"; zoom.value = Math.round((p.zoom || 0) * 100); acc.value = p.colors?.accent || "#d9f24a"; };
    base.onchange = load; load();
    const save = h("button", { class: "primary" }, "Save style");
    save.onclick = guard(async () => {
      const b = styles.find((s) => s.id === base.value), p = JSON.parse(JSON.stringify(b.params)), nm = name.value.trim() || "My style";
      p.transition = { type: tr.value, duration: tr.value === "cut" ? 0 : p.transition?.duration || 0.3 }; p.caption = { ...p.caption, mode: cm.value, position: ps.value };
      p.zoom = +zoom.value / 100; p.colors = { ...p.colors, accent: acc.value };
      const id = nm.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 36) || "my-style";
      const rec = await api("/styles", { method: "POST", body: { id: styles.some((s) => s.id === id && s.builtin) ? id + "-2" : id, name: nm, description: `Based on ${b.name}`, params: p, based_on: b.id } });
      styles = await api("/styles"); making = false; form(); await pick(rec.id);
    });
    const row = (l, el) => h("label", { class: "gfxrow" }, h("span", {}, l), el);
    formBox.replaceChildren(h("div", { class: "gfxform" }, name, base, row("Transition", tr), row("Captions", cm), row("Position", ps), row("Slow zoom", zoom), row("Accent color", acc), h("div", { class: "row", style: "justify-content:flex-end" }, save)));
  };
  draw();
  dlg.append(h("h2", {}, "AI graphics"), h("p", { class: "hint", style: "font-size:15px" }, "Pick how the video should feel. You can also tell Claude in your chat: it will show these same styles and ask which one you prefer, or design a new one with you."),
    refBox(), list, formBox, (showNext(), next), h("p", { class: "hint" }, "Your choice is saved in the project. The exported video does not include graphics yet, only the preview."),
    h("div", { class: "row", style: "justify-content:flex-end;margin-top:10px" }, h("button", { class: "primary", onclick: guard(async () => {
      dlg.close(); if (!cur) return;
      if (!(S.requests || []).some((r) => r.state === "open")) setState(await api(`/projects/${S.id}/requests`, { method: "POST", body: {} }), true);
      location.hash = `#/p/${S.id}/graphics`;
    }) }, "Done")));
  dlg.addEventListener("close", () => dlg.remove()); document.body.append(dlg); dlg.showModal();
}

// ---- style from a reference video: paste a link, everything else happens under the hood ----
function refBox() {
  const inp = h("input", { type: "url", placeholder: "Paste a link to a video whose look you like (YouTube, Instagram, TikTok)", style: "flex:1;min-width:0" });
  const msg = h("small", { class: "hint" }), go = h("button", { class: "sm primary" }, "Use this look");
  const poll = async (id) => {
    try {
      const st = await api(`/style-refs/${id}`);
      if (st.state === "error") { msg.textContent = st.msg; go.disabled = false; return; }
      if (st.state === "done") { msg.textContent = "Learned. Claude now writes the style and applies it to this video (through MCP: it appears in the list above)."; go.disabled = false; return; }
      msg.textContent = "Learning the look: " + (st.msg || "working") + "\u2026"; setTimeout(() => poll(id), 2000);
    } catch (e) { msg.textContent = e.message; go.disabled = false; }
  };
  go.onclick = guard(async () => {
    if (!inp.value.trim()) return;
    go.disabled = true; msg.textContent = "Starting\u2026";
    try { const r = await api("/style-refs", { method: "POST", body: { url: inp.value.trim(), project_id: S.id, apply: true } }); poll(r.id); }
    catch (e) { msg.textContent = e.message; go.disabled = false; }
  });
  return h("div", { class: "refbox", style: "margin:12px 0" }, h("div", { class: "row", style: "gap:8px" }, inp, go), msg);
}

// ---- scene graphics: layouts drawn in HTML/CSS (the same pieces the AI agent fills through MCP) ----
let STYLES = [], LAYOUTS = [];
const loadGfxLists = () => Promise.all([api("/styles").then((s) => { STYLES = s; }), api("/layouts").then((l) => { LAYOUTS = l; })]).catch(() => {});
const THEME0 = { bg: "#f4f4ef", ink: "#111114", muted: "#6b6b75", accent: "#d9f24a", line: "#e4e4dc" };
const styleOf = () => STYLES.find((s) => s.id === S.graphics?.style_id);
const styleCaption = () => styleOf()?.params?.caption || null;
function gfxTheme() {
  const st = STYLES.find((s) => s.id === S.graphics?.style_id) || STYLES.find((s) => s.id === "persocia");
  return { ...THEME0, ...(st?.params?.theme || {}) };
}
function assetEl(id, cls) {
  const a = S.assets?.[id]; if (!a) return null; const u = `/assets/${S.id}/${id}`;
  return a.kind === "video" ? h("video", { class: cls, src: u, muted: true, autoplay: true, loop: true, playsinline: true }) : h("img", { class: cls, src: u, alt: "" });
}
function gfxDom(g, words, sceneDur = 0, timeOf = null) {
  if (g.layout === "custom") return customDom(g, sceneDur, timeOf);
  const p = g.props || {}, th = gfxTheme(), d = (n) => ({ "--d": n }), el = h("div", { class: "gfx lay-" + g.layout });
  for (const [k, v] of Object.entries({ bg: th.bg, ink: th.ink, muted: th.muted, accent: th.accent, line: th.line })) el.style.setProperty("--g-" + k, v);
  el.style.setProperty("--g-hw", th.headline_weight || 900);
  const mark = (txt, hl) => { const i = hl ? txt.indexOf(hl) : -1; return i < 0 ? txt : [txt.slice(0, i), h("mark", {}, hl), txt.slice(i + hl.length)]; };
  const slot = (id, cls) => { const f = assetEl(g.assets?.[id], cls); return f || h("div", { class: cls + " empty" }, (g.needs || []).find((n) => n.slot === id)?.label || "Add a file"); };
  let cap = null;
  if (g.layout === "captions") {
    const c = styleCaption() || {}; cap = h("div", { class: "g-cap", dataset: { pos: p.position || "center-low", mode: c.mode || "word" } });
    cap.style.setProperty("--cap-size", String(Math.round((c.size || 0.06) * 80) / 10)); cap.style.setProperty("--cap-w", c.weight || 800); cap.style.setProperty("--cap-color", c.color || "#fff");
    cap.style.setProperty("--cap-bg", c.box || "transparent"); cap.style.setProperty("--cap-hl", c.highlight || "inherit"); cap.style.setProperty("--cap-blur", c.blur_next === false || c.mode === "line" ? "0" : "1"); el.append(cap);
  }
  else if (g.layout === "showcase") el.append(h("h3", { class: "g-title" }, p.title || ""), slot("image", "g-media"), h("p", { class: "g-line" }, p.caption || ""));
  else if (g.layout === "stat") el.append(h("div", { class: "g-stat" }, h("b", {}, p.value || ""), h("span", {}, p.label || "")), g.assets?.image || (g.needs || []).length ? slot("image", "g-phone") : null);
  else if (g.layout === "agenda") el.append(h("div", { class: "g-agenda" }, p.kicker ? h("small", {}, p.kicker) : null, h("h3", {}, p.title || ""),
    h("ol", {}, (p.items || []).map((t, i) => h("li", { class: p.active === i ? "act" : "", style: `--d:${i + 2}` }, h("i", {}, String(i + 1).padStart(2, "0")), t)))));
  else if (g.layout === "title") el.append(h("div", { class: "g-hero" }, p.kicker ? h("span", { class: "g-chip" }, p.kicker) : null, h("h2", {}, mark(p.title || "", p.highlight)),
    p.subtitle ? h("p", {}, p.subtitle) : null, h("div", { class: "g-btns" }, p.button ? h("b", { class: "g-pill" }, p.button) : null, p.button2 ? h("b", { class: "g-pill alt" }, p.button2) : null)));
  return { el, cap };
}

// "Graphics" block on a scene card: layout, texts, add/replace pictures, note for Claude: all editable in place.
function proposalBox(e) {   // Claude needs a file from you for this scene: add it and the graphics are applied
  const pr = e.gfx_proposal, spec = pr && LAYOUTS.find((l) => l.id === pr.layout); if (!spec) return null;
  const ans = (a, body) => guard(async () => gfxApply(await api(`/projects/${S.id}/timeline/${e.id}/proposal/${a}`, { method: "POST", body })));
  const txt = Object.values(pr.props || {}).flat().filter(Boolean).slice(0, 3).join(" · ");
  const slots = (pr.needs || []).map((n) => {
    const file = h("input", { type: "file", accept: "image/*,video/mp4,video/webm", hidden: true });
    const send = guard(async (f) => {
      const r = await fetch(`/api/projects/${S.id}/assets`, { method: "PUT", headers: { "X-File-Name": encodeURIComponent(f.name) }, body: f });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "upload failed");
      await ans("accept", { assets: { [n.slot]: (await r.json()).id } })();
    });
    file.onchange = () => file.files[0] && send(file.files[0]);
    return slotZone(h("div", { class: "gfxslot need", title: "Click Add file, drop a file here, or hover and press Ctrl+V to paste a screenshot" }, h("span", { class: "gfxplus" }, "+"), h("div", {}, h("b", {}, "Add: " + n.label), n.hint ? h("small", {}, n.hint) : null), h("button", { class: "sm accent", onclick: () => file.click() }, "Add file"), file), send);
  });
  return h("div", { class: "gfxprop" }, h("div", {}, h("b", {}, "Claude needs a file for: " + spec.name), h("small", {}, pr.why || ""), txt ? h("small", { class: "mono" }, txt) : null, slots),
    h("div", { class: "gfxpropbtns" }, h("button", { class: "sm", onclick: ans("dismiss") }, "Skip"), h("button", { class: "sm", onclick: ans("accept", {}) }, "Use without file")));
}
function gfxPanel(e) {
  const g = e.gfx, spec = g && LAYOUTS.find((l) => l.id === g.layout);
  if (!g || !spec) {
    const sel = h("select", {}, h("option", { value: "" }, "+ Add graphics"), LAYOUTS.map((l) => h("option", { value: l.id }, l.name)));
    sel.onchange = guard(async () => { if (!sel.value) return; const l = LAYOUTS.find((x) => x.id === sel.value); gfxApply(await api(`/projects/${S.id}/timeline/${e.id}/gfx`, { method: "PUT", body: { layout: l.id, props: l.example } })); });
    return h("div", { class: "gfxadd" }, sel);
  }
  const put = guard(async (body) => gfxApply(await api(`/projects/${S.id}/timeline/${e.id}/gfx`, { method: "PUT", body })));
  const inputs = {}, custom = g.layout === "custom", cels = custom ? (g.spec?.elements || []) : [];
  const cfields = cels.filter((x) => x.type === "list" || (x.text && x.type !== "image")).map((x) => {
    const inp = x.type === "list" ? h("textarea", { rows: 3 }, (x.items || []).join("\n")) : h("input", { type: "text", value: x.text });
    inputs["el:" + x.id] = inp; return h("label", { class: "gfxrow2" }, h("span", {}, x.id), inp);
  });
  const fields = Object.keys(spec.props).map((k) => {
    const v = g.props[k], multi = k === "items";
    const inp = multi ? h("textarea", { rows: 4 }, (v || []).join("\n")) : h("input", { type: k === "active" ? "number" : "text", value: v ?? "", placeholder: spec.props[k] });
    inputs[k] = inp; return h("label", { class: "gfxrow2" }, h("span", {}, k), inp);
  });
  const slotList = custom ? cels.filter((x) => x.type === "image").map((x) => ({ id: x.slot, label: x.label, hint: x.hint })) : spec.slots;
  const slots = slotList.map((s) => {
    const need = (g.needs || []).find((n) => n.slot === s.id), id = g.assets?.[s.id], file = h("input", { type: "file", accept: "image/*,video/mp4,video/webm", hidden: true });
    const send = guard(async (f) => {
      const r = await fetch(`/api/projects/${S.id}/assets`, { method: "PUT", headers: { "X-File-Name": encodeURIComponent(f.name) }, body: f });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "upload failed");
      put({ assets: { [s.id]: (await r.json()).id } });
    });
    file.onchange = () => file.files[0] && send(file.files[0]);
    const label = need?.label || s.label;
    return slotZone(h("div", { class: "gfxslot" + (id ? "" : " need"), title: "Click the button, drop a file here, or hover and press Ctrl+V to paste a screenshot" }, id ? assetEl(id, "gfxthumb") : h("span", { class: "gfxplus" }, "+"),
      h("div", {}, h("b", {}, id ? label : "Add: " + label), need?.hint && !id ? h("small", {}, need.hint) : null),
      h("button", { class: "sm", onclick: () => file.click() }, id ? "Replace" : "Add file"), file), send);
  });
  const sp = h("select", {}, ["full", "left", "right", "card", "hidden"].map((s) => h("option", { value: s, selected: s === g.speaker }, "speaker: " + s)));
  const note = h("textarea", { rows: 2, placeholder: "Not happy? Write what to change, Claude reads this" }, g.note || "");
  const waiting = (S.requests || []).find((r) => r.state === "open" && r.kind === "note" && r.entry_id === e.id);
  const noteState = waiting ? h("div", { class: "notework" }, h("span", { class: "gdots" }, h("i"), h("i"), h("i")), "Claude is working on your note…") : null;
  const save = h("button", { class: "sm accent" }, "Save");
  save.onclick = () => {
    if (custom) { const sp2 = JSON.parse(JSON.stringify(g.spec)); for (const x of sp2.elements) { const inp = inputs["el:" + x.id]; if (!inp) continue; if (x.type === "list") x.items = inp.value.split("\n").map((v) => v.trim()).filter(Boolean); else x.text = inp.value; } return put({ spec: sp2, speaker: sp.value, note: note.value }); }
    const props = {}; for (const [k, inp] of Object.entries(inputs)) props[k] = k === "items" ? inp.value.split("\n").map((x) => x.trim()).filter(Boolean) : k === "active" ? (inp.value === "" ? undefined : +inp.value) : inp.value; for (const k of Object.keys(props)) if (props[k] === undefined) delete props[k]; put({ props, speaker: sp.value, note: note.value }); };
  const del = h("button", { class: "linkbtn", onclick: () => put({ clear: true }) }, "Remove graphics");
  return h("details", { class: "gfxbox", open: slots.some((x) => x.classList.contains("need")) },
    h("summary", {}, h("b", {}, "Graphics"), h("span", { class: "chip" }, spec.name), g.auto ? h("span", { class: "chip" }, "added by Claude") : null, slots.some((x) => x.classList.contains("need")) ? h("span", { class: "needchip" }, "needs a file") : null),
    h("p", { class: "hint" }, spec.description), cfields, fields, slots, h("div", { class: "gfxrow2" }, sp), note, noteState, h("div", { class: "row", style: "justify-content:space-between" }, del, save));
}
loadGfxLists();

// ---- result window: preview of a finished video or Short, with Schedule / Download / recommendations. Scheduling and recommendations are done by Claude through MCP (inbox requests), never by the app itself ----
const NETS = [["youtube", "YouTube Shorts"], ["tiktok", "TikTok"], ["instagram", "Instagram Reels"], ["x", "X"]];
function resultDialog({ kind, sid, title }) {
  const pid = S.id, isShort = kind === "short", target = isShort ? sid : "video";
  const src = isShort ? `/api/projects/${pid}/shorts/${sid}/file` : `/api/projects/${pid}/export/file?inline=true`;
  const dl = isShort ? `${src}?dl=true` : `/api/projects/${pid}/export/file`;
  const info = h("div", { class: "resinfo" }), form = h("div", { class: "resform" }), vid = h("video", { src, controls: true, autoplay: true, playsinline: true, class: "resvid" + (isShort ? " vert" : "") });
  const close = () => { clearTimeout(timer); dlg.close(); };
  const dlg = h("dialog", { class: "finddlg resdlg" }, h("div", { class: "pdh" }, h("h2", {}, title || (isShort ? "Short" : "Video")), h("button", { class: "icon sm", onclick: close, "aria-label": "Close" }, "\u2715")),
    h("div", { class: "reslay" + (isShort ? " vert" : "") }, vid, h("div", { class: "resside" }, info, form)));
  dlg.addEventListener("close", () => { clearTimeout(timer); vid.pause(); dlg.remove(); });
  let timer = 0, showSched = false, data = null;
  const localIn = (d0) => { const p2 = (x) => String(x).padStart(2, "0"); return `${d0.getFullYear()}-${p2(d0.getMonth() + 1)}-${p2(d0.getDate())}T${p2(d0.getHours())}:${p2(d0.getMinutes())}`; };
  const at = (days, hh, mm = 0) => { const d0 = new Date(); d0.setDate(d0.getDate() + days); d0.setHours(hh, mm, 0, 0); return d0; };
  const nextMonday = () => { const d0 = at(0, 10); d0.setDate(d0.getDate() + ((8 - d0.getDay()) % 7 || 7)); return d0; };
  const sched = { nets: new Set(isShort ? ["youtube", "tiktok", "instagram"] : ["youtube"]), mode: "at", when: localIn(at(1, 10)) };   // preselected: tomorrow 10:00, change or pick "draft"
  const ask = (kind2, text, params = {}) => guard(async () => { await api(`/projects/${pid}/requests`, { method: "POST", body: { kind: kind2, target, text, params } }); await refresh(); });
  const copy = (t, w) => navigator.clipboard.writeText(t).then(() => toast(w + " copied"));
  async function refresh() {
    const [p, d] = await Promise.all([api("/projects/" + pid), api(`/projects/${pid}/shorts`)]);
    data = { reqs: (p.requests || []).filter((r) => r.target === target), item: isShort ? d.items.find((x) => x.id === sid) : null, posts: isShort ? (d.items.find((x) => x.id === sid)?.posts || []) : d.video_posts };
    paint(); clearTimeout(timer); if (data.reqs.some((r) => r.state === "open")) timer = setTimeout(() => { if (dlg.isConnected) refresh().catch(() => {}); }, 2500);
  }
  function paint() {
    const open = (k) => data.reqs.find((r) => r.state === "open" && r.kind === k), last = (k) => [...data.reqs].reverse().find((r) => r.state === "done" && r.kind === k);
    const sug = data.item?.suggestion, fileName = data.item?.file_name || "";
    const working = (r) => {   // honest state: a request is only a note in the inbox until Claude works through it (MCP); say so, and show Claude's own progress message when there is one
      const pr = r.progress || {}, mins = Math.max(0, Math.round((Date.now() / 1000 - r.at) / 60)), busy = !!(pr.msg || pr.done);
      const cancel = h("button", { class: "sm", onclick: guard(async () => { await api(`/projects/${pid}/requests/${r.id}/cancel`, { method: "POST" }); await refresh(); }) }, "Cancel");
      return busy ? h("div", { class: "reswork" }, h("span", { class: "gdots" }, h("i"), h("i"), h("i")), h("span", {}, "Claude is working: " + (pr.msg || "…")), cancel)
        : h("div", { class: "reswait" }, h("b", {}, "Waiting for Claude" + (mins ? ` for ${mins} min` : "")),
          h("p", { class: "hint" }, "Nothing happens by itself. Claude handles this request through MCP when you ask it in Claude Code (the project folder, clipcut and persocia-scheduler MCP connected). Say:"),
          h("div", { class: "row", style: "gap:8px;align-items:center" }, h("code", { class: "resprompt" }, "check the Clipcut inbox"), h("button", { class: "sm", onclick: () => copy("check the Clipcut inbox", "Prompt") }, "Copy"), cancel));
    };
    const rows = [];
    if (isShort && data.item?.stale) rows.push(h("div", { class: "ressec stale" }, h("b", {}, "The scenes of this Short changed after it was rendered."), h("p", { class: "hint" }, "The video, the title and the recommendations below describe the old content. Render it again from the Shorts panel and ask for new recommendations.")));
    if (isShort) {
      rows.push(h("div", { class: "ressec" }, h("div", { class: "reshead" }, h("b", {}, "Recommendations"), sug ? h("span", { class: "chip lime" }, "ready") : null),
        sug ? h("div", { class: "ressug" }, h("div", { class: "resf" }, h("small", {}, "Title"), h("div", {}, sug.title), h("button", { class: "sm", onclick: () => copy(sug.title, "Title") }, "Copy")),
          h("div", { class: "resf" }, h("small", {}, "Description"), h("div", { class: "pre" }, sug.description), h("button", { class: "sm", onclick: () => copy(sug.description, "Description") }, "Copy")),
          h("div", { class: "resf" }, h("small", {}, "Hashtags"), h("div", {}, sug.hashtags.join(" ")), h("button", { class: "sm", onclick: () => copy(sug.hashtags.join(" "), "Hashtags") }, "Copy")),
          (sug.keywords || []).length ? h("div", { class: "resf" }, h("small", {}, "Keywords (YouTube tags)"), h("div", {}, sug.keywords.join(", ")), h("button", { class: "sm", onclick: () => copy(sug.keywords.join(","), "Keywords") }, "Copy")) : null,
          sug.first_comment ? h("div", { class: "resf" }, h("small", {}, "First comment"), h("div", {}, sug.first_comment), h("button", { class: "sm", onclick: () => copy(sug.first_comment, "Comment") }, "Copy")) : null) : null,
        open("short_suggestion") ? working(open("short_suggestion")) : h("button", { class: "sm", onclick: ask("short_suggestion", "Write the title, description, keywords and hashtags for this Short") }, sug ? "Write again" : "\u2726 Get recommendations")));
    } else rows.push(h("div", { class: "ressec" }, h("div", { class: "reshead" }, h("b", {}, "YouTube title and description")), h("button", { class: "sm", onclick: youtubeDialog }, ytLabel())));
    const posts = data.posts || [];
    rows.push(h("div", { class: "ressec" }, h("div", { class: "reshead" }, h("b", {}, "Schedule"), posts.length ? h("span", { class: "chip lime" }, `${posts.length} post${posts.length > 1 ? "s" : ""}`) : null),
      posts.length ? h("ul", { class: "respost" }, posts.map((q) => h("li", {}, h("b", {}, q.network + (q.format ? " \u00b7 " + q.format : "")), h("span", {}, q.status === "scheduled" && q.scheduled_at ? " scheduled " + new Date(q.scheduled_at).toLocaleString() : " " + q.status)))) : null,
      last("schedule") ? h("p", { class: "hint" }, last("schedule").summary) : null,
      open("schedule") ? working(open("schedule")) : showSched ? schedForm(fileName) : h("button", { class: "sm", onclick: () => { showSched = true; paint(); } }, "Schedule in Persocia Scheduler\u2026")));
    info.replaceChildren(...rows);
  }
  function schedForm(fileName) {
    const nets = h("div", { class: "resnets" }, NETS.map(([id, n]) => { const c = h("input", { type: "checkbox" }); c.checked = sched.nets.has(id); c.onchange = () => { c.checked ? sched.nets.add(id) : sched.nets.delete(id); }; return h("label", { class: "shsw" }, c, h("span", {}, n)); }));
    const presets = [["Today 18:00", at(0, 18)], ["Tomorrow 10:00", at(1, 10)], ["Tomorrow 19:00", at(1, 19)], ["Next Monday", nextMonday()]].filter(([, d0]) => d0 > new Date());
    const chips = h("div", { class: "resnets" }, presets.map(([l, d0]) => h("button", { type: "button", class: "sm" + (sched.mode === "at" && sched.when === localIn(d0) ? " on pick" : ""), onclick: () => { sched.mode = "at"; sched.when = localIn(d0); paint(); } }, l)),
      h("button", { type: "button", class: "sm" + (sched.mode === "draft" ? " on pick" : ""), onclick: () => { sched.mode = "draft"; sched.when = ""; paint(); } }, "No time: draft"));
    const when = h("input", { type: "datetime-local", value: sched.when, min: localIn(new Date()) }); when.onchange = () => { sched.when = when.value; sched.mode = when.value ? "at" : "draft"; paint(); };
    const go = h("button", { class: "primary sm", onclick: guard(async () => {
      if (!sched.nets.size) throw new Error("Pick at least one network");
      if (sched.mode === "at" && !sched.when) throw new Error("Pick the date and time");
      showSched = false;
      await ask("schedule", `Schedule on ${[...sched.nets].join(", ")}` + (sched.mode === "at" ? " at " + sched.when : " as a draft"), { networks: [...sched.nets], when: sched.mode === "at" ? new Date(sched.when).toISOString() : "", file_name: isShort ? fileName : "export.mp4" })();
    }) }, sched.mode === "at" ? "Ask Claude to schedule" : "Ask Claude to save drafts");
    return h("div", { class: "schedform" }, h("small", { class: "shl" }, "Networks"), nets, h("small", { class: "shl" }, "When"), chips, when,
      h("p", { class: "hint" }, "Your local time. Nothing is posted by itself: at that time the post shows up in the Scheduler's publish queue."),
      h("p", { class: "hint" }, isShort ? `The Scheduler cannot take files from Claude: download the Short and add "${fileName}" to its media library, then press the button. Claude finds it by that name and writes the posts in your voice.` : "Add the downloaded video to the Scheduler media library first; Claude finds it by name and writes the posts in your voice."),
      h("div", { class: "row", style: "justify-content:flex-end;gap:8px" }, h("button", { class: "sm", onclick: () => { showSched = false; paint(); } }, "Back"), go));
  }
  const acts = h("div", { class: "resacts" },
    isShort ? null : h("button", { class: "primary", onclick: () => { close(); SH.open = true; if (location.hash.endsWith("/graphics")) { const b = document.querySelector("details.shorts"); if (b) { b.open = true; b.scrollIntoView({ behavior: "smooth", block: "start" }); } } else location.hash = `#/p/${pid}/graphics`; } }, "Make Shorts"),
    h("a", { class: "btn" + (isShort ? " primary" : ""), href: dl, download: "" }, "Download"));
  dlg.querySelector(".resside").append(acts);
  document.body.append(dlg); dlg.showModal(); refresh().catch((e) => toast(e.message));
}

// ---- Shorts: cut vertical 9:16 clips (word captions burned in) from runs of scenes, ready for Shorts / TikTok / Reels ----
const SH = { open: false, pick: {} };
function shortsPanel() {
  const body = h("div", { class: "shbody" }), box = h("details", { class: "shorts" }, h("summary", {}, h("b", {}, "Shorts"), h("span", { class: "hint" }, "9:16 clips with captions, cut from this video")), body);
  box.open = SH.open; box.addEventListener("toggle", () => { SH.open = box.open; });
  const pid = S.id;
  let lastKey = "";   // while a render runs only the progress bar is updated: rebuilding the whole panel every second made the preview pictures and videos flicker
  const load = async () => { try { paint(await api(`/projects/${pid}/shorts`)); } catch (e) { body.replaceChildren(h("p", { class: "hint" }, "Connection lost, retrying\u2026 " + e.message)); setTimeout(() => { if (box.isConnected) load(); }, 3000); } };   // after a restart a stale "rendering" bar must never stay
  const seg = (opts, get, set) => { const wrap = h("div", { class: "seg" }); const draw = () => wrap.replaceChildren(...opts.map(([v, label]) => h("button", { type: "button", class: "sm" + (get() === v ? " on" : ""), onclick: () => { set(v); draw(); } }, label))); draw(); return wrap; };
  const paint = (d) => {
    const key = JSON.stringify([d.job.state, d.items.map((x) => x.id + x.stale + (x.suggestion ? 1 : 0) + (x.posts || []).length), d.plan.state, d.plan.by, d.scenes.length, d.suggestions.length, d.renderer, d.export_running, d.error || ""]);
    const pbar = body.querySelector(".shprog");
    if (key === lastKey && pbar && d.job.state === "running" && !d.export_running) {
      pbar.querySelector(".xfill").style.width = d.pct + "%"; pbar.querySelector(".xtxt b").textContent = d.pct + "%"; pbar.querySelector(".xtxt span").textContent = `rendering ${d.job.done}/${d.job.total || "\u2026"} parts`;
      setTimeout(() => { if (box.isConnected) load(); }, 1000); return;
    }
    lastKey = key;
    const run = d.job.state === "running" && !d.export_running, idx = (id) => d.scenes.findIndex((x) => x.id === id), dur = (a, b) => d.scenes.slice(Math.min(a, b), Math.max(a, b) + 1).reduce((t, x) => t + x.dur, 0);
    const opt = (x, i) => h("option", { value: x.id }, `${i + 1} · ${x.text.slice(0, 34) || "(no text)"} · ${x.dur}s`);
    const form = (sg, key, n) => {
      const st = SH.pick[key] ||= { first: sg.first, last: sg.last, title: "", name: sg.title || "", mode: "fill", x: 0.5, captions: true, style: "pop", graphics: true, intro: "off" };
      const a = h("select", {}, d.scenes.map(opt)), z = h("select", {}, d.scenes.map(opt));
      const tt = h("input", { type: "text", maxlength: 100, placeholder: "Extra hook at the top (optional)", title: "The scene graphics already carry the title", value: st.title });
      const xr = h("input", { type: "range", min: 0, max: 1, step: 0.01, value: st.x });
      const xl = h("label", { class: "shx" }, h("span", {}, "Crop position"), xr);
      // live phone preview: the real first frame, the chosen framing, the chosen caption look
      const thumbImg = (c) => h("img", { src: `/media/${pid}/${d.scenes[Math.max(0, idx(st.first))]?.clip}/thumb`, alt: "", class: c });
      const img = (c) => { const f = d.scenes[Math.max(0, idx(st.first))]; return f?.proxy ? h("video", { src: `/media/${pid}/${f.clip}/proxy#t=${((f.t0 || 0) + 0.4).toFixed(1)}`, muted: true, preload: "metadata", playsinline: true, class: c }) : h("img", { src: `/media/${pid}/${f?.clip}/thumb`, alt: "", class: c }); };   // a real frame of the first scene (540p proxy, sharper than the thumbnail)
      const prev = h("div", { class: "shprev" }), pHook = h("div", { class: "shph" }), pCap = h("div", { class: "shpc" });
      const nameEl = h("div", { class: "shname" }), whyEl = h("div", { class: "shwhy" });
      const info = h("span", { class: "shdur mono" }), go = h("button", { class: "primary", disabled: run }, "Render Short");
      const sw = h("input", { type: "checkbox" }); sw.checked = st.captions;
      const gw = h("input", { type: "checkbox" }); gw.checked = st.graphics && d.renderer; gw.disabled = !d.renderer;
      const drawPrev = () => {
        prev.className = `shprev ${st.mode} s-${st.style}` + (st.captions ? "" : " nocap");
        const first = d.scenes[Math.max(0, idx(st.first))];
        prev.replaceChildren(...(first?.thumb ? (st.mode === "blur" ? [thumbImg("bg"), img("bg"), thumbImg("fg"), img("fg")] : [thumbImg("fill"), img("fill")]) : []), pHook, pCap);   // the sharp frame sits on top of the thumbnail, which stays as the fallback
        prev.querySelectorAll(".fill").forEach((i) => { i.style.objectPosition = `${st.x * 100}% 50%`; });
        pHook.textContent = st.title || (st.graphics ? "" : first?.text.slice(0, 40)) || ""; pHook.hidden = !pHook.textContent; pCap.replaceChildren(h("span", {}, "first "), h("b", {}, "customer"), h("span", {}, " for"));
      };
      const upd = () => {
        Object.assign(st, { first: a.value, last: z.value, title: tt.value, x: +xr.value, captions: sw.checked, graphics: gw.checked });
        const t = dur(idx(a.value), idx(z.value)), bad = idx(a.value) > idx(z.value) || t > d.limits.max;
        info.textContent = bad ? "first scene must come before the last" : t > d.limits.soft ? `${fmtT(t)} · long, under 60 s performs better` : `${fmtT(t)} · good length`;
        info.className = "shdur mono" + (bad ? " bad" : t > d.limits.soft ? " warn" : " ok"); go.disabled = run || bad || d.export_running; xl.hidden = st.mode !== "fill"; drawPrev();
        // title and reason belong to the scenes they were written for: another range gets a title from what is said in its first scene
        const same = st.first === sg.first && st.last === sg.last, f0 = d.scenes[Math.max(0, idx(st.first))];
        st.name = same && sg.title ? sg.title : (f0?.text || "").replace(/\s+/g, " ").slice(0, 70) || "Short";
        nameEl.textContent = st.name; whyEl.textContent = same ? (sg.why || "") : "Other scenes than the suggestion: the title follows the first scene. Press \"Pick topics again\" for a fresh title and reason.";
        nameEl.hidden = !st.name; whyEl.hidden = !whyEl.textContent;
      };
      [a, z, tt, xr, sw, gw].forEach((el) => el.addEventListener("input", upd)); a.value = st.first; z.value = st.last;
      const frame = seg([["fill", "Crop sides"], ["blur", "Fit on blur"]], () => st.mode, (v) => { st.mode = v; upd(); });
      const introSeg = seg([["off", "Off"], ["overlay", "Over first frames"], ["before", "Before the video"]], () => st.intro, (v) => { st.intro = v; upd(); });
      const look = seg(d.styles.map((x) => [x.id, x.name]), () => st.style, (v) => { st.style = v; upd(); });
      upd();
      go.onclick = guard(async () => { go.disabled = true; paint(await api(`/projects/${pid}/shorts`, { method: "POST", body: st })); });
      const sec = (label, ...kids) => h("div", { class: "shsec" + (label === "Scenes" ? " sc" : "") }, h("span", { class: "shl" }, label), h("div", { class: "shctl" }, kids));
      const formEl = h("div", { class: "shform" },
        h("div", { class: "shhead" }, h("span", { class: "shtag" }, n === "own range" ? "Your own range" : `Short ${n}`), info), nameEl, whyEl, tt,
        sec("Scenes", a, h("i", { class: "shto" }, "→"), z), sec("Framing", frame, xl), sec("Captions", look, h("label", { class: "shsw" }, sw, h("span", {}, "on"))),
        sec("Graphics", h("label", { class: "shsw" }, gw, h("span", {}, d.renderer ? "icons, texts and animations from the video, fitted to 9:16" : "off: the render container is not running")),
          d.renderer ? null : h("small", { class: "hint" }, "Start it: docker compose --profile render up -d")),
        sec("Intro", introSeg, h("small", { class: "hint" }, d.renderer ? "title card with the Short's title (or your extra hook), 1.6 s" : "needs the render container")),
        h("div", { class: "shfoot" }, d.export_running ? h("small", { class: "hint" }, "The project is rendering. Render a Short when it is finished.") : null, go));
      new ResizeObserver(() => { const hh = formEl.offsetHeight; if (hh) { prev.style.height = hh + "px"; prev.style.width = Math.round(hh * 9 / 16) + "px"; } }).observe(formEl);   // the phone preview is as tall as the card, always 9:16
      return h("div", { class: "shcard" }, prev, formEl);
    };
    const sug = d.suggestions.map((sg, n) => form(sg, sg.first + ">" + sg.last, String(n + 1)));
    const custom = d.scenes.length ? form({ first: d.scenes[0].id, last: d.scenes[Math.min(2, d.scenes.length - 1)].id, title: "" }, "custom", "own range") : null;
    const prog = run && !d.export_running ? h("div", { class: "shprog" }, h("div", { class: "xbar" }, h("i", { class: "xfill", style: `width:${d.pct}%` }), h("div", { class: "xtxt" }, h("b", {}, d.pct + "%"), h("span", {}, `rendering ${d.job.done}/${d.job.total || "…"} parts`))),
      h("button", { class: "xstop sm", onclick: guard(async () => { await api(`/projects/${pid}/shorts/cancel`, { method: "POST" }); }) }, "Stop")) : d.job.state === "error" ? h("p", { class: "hint warn" }, d.job.error) : null;
    const done = d.items.slice().reverse().map((it) => h("div", { class: "shdone" }, h("video", { src: `/api/projects/${pid}/shorts/${it.id}/file#t=0.5`, preload: "metadata", muted: true, playsinline: true, onclick: () => resultDialog({ kind: "short", sid: it.id, title: it.title }) }),
      h("div", { class: "shdinfo" }, h("b", {}, it.title || "Short"), h("div", { class: "hint mono" }, `${fmtT(it.dur)} \u00b7 1080\u00d71920 \u00b7 ${it.style || "pop"}${it.graphics ? " \u00b7 with graphics" : ""}`),
        h("div", { class: "shchips" }, it.stale ? h("span", { class: "chip err" }, "scenes changed: render again") : null, it.suggestion ? h("span", { class: "chip lime" }, "recommendations") : null, (it.posts || []).length ? h("span", { class: "chip lime" }, `${it.posts.length} scheduled/draft`) : null),
        h("div", { class: "row", style: "gap:8px;margin-top:8px" }, h("button", { class: "primary sm", onclick: () => resultDialog({ kind: "short", sid: it.id, title: it.title }) }, "Open"), h("a", { class: "btn sm", href: `/api/projects/${pid}/shorts/${it.id}/file?dl=true`, download: "" }, "Download")))));
    if (SH.wasRun && !run && d.job.state === "done" && d.items.length) { const nw = d.items[d.items.length - 1]; setTimeout(() => resultDialog({ kind: "short", sid: nw.id, title: nw.title }), 150); }   // a finished Short opens in the result window
    SH.wasRun = run;
    const more = sug.slice(3);
    body.replaceChildren(...[d.scenes.length ? h("p", { class: "hint" }, "Each Short is a run of whole scenes in 1080×1920 with the spoken words burned in. Icons, texts and animations of each scene are carried over and fitted to the vertical frame automatically. Post it with a link to the full video in the description.") : h("p", { class: "hint" }, "No scenes on the timeline yet."),
      h("div", { class: "shplan" }, h("span", { class: "hint" }, d.plan.state === "running" ? "Reading the video and choosing the best topics…" : d.plan.by === "basic" ? "Picked by length only. Let Claude choose by topic:" : `Topics chosen by ${d.plan.by === "agent" ? "Claude" : "AI"} from what is said, not by length.`),
        h("button", { class: "sm", disabled: d.plan.state === "running", onclick: guard(async () => { paint(await api(`/projects/${pid}/shorts/plan`, { method: "POST" })); }) }, "Pick topics again")),
      d.plan.error ? h("p", { class: "hint warn" }, d.plan.error) : null,
      prog, h("div", { class: "shgrid" }, ...sug.slice(0, 3)), more.length ? h("details", { class: "shmore" }, h("summary", {}, `${more.length} more suggestions`), h("div", { class: "shgrid" }, ...more)) : null,
      custom ? h("div", { class: "shgrid" }, custom) : null, done.length ? h("h3", { class: "shh" }, "Ready") : null, ...done].filter(Boolean));   // replaceChildren(null) would print "null"
    if (run || d.export_running || d.plan.state === "running") setTimeout(() => { if (box.isConnected) load(); }, run ? 1000 : 2000);
  };
  body.append(h("p", { class: "hint" }, "Loading…")); load();
  return box;
}

// ---- footer of the graphics page: what the final video is, plus the three things you do with it ----
function renderBar(TM) {
  const total = [...TM.values()].reduce((t, [a, b]) => Math.max(t, b), 0), n = TM.size;
  const last = h("button", { class: "sm", hidden: true, title: "Open the last finished render", onclick: () => resultDialog({ kind: "video", title: S.name }) }, "\u25b6 Last render");
  api(`/projects/${S.id}/export`).then((st) => { if (st.file) last.hidden = false; }).catch(() => {});
  return h("div", { class: "renderbar" }, h("div", { class: "rbinfo" }, h("b", {}, "Final video"), h("span", {}, `${n} scenes \u00b7 ${fmtT(total)}`)),
    h("div", { class: "rbact" }, last, h("button", { id: "aubtn", class: "sm", title: "Claude plans and edits the whole video for you: filter, duplicates, order, graphics with jokes and memes, Shorts, YouTube text. Nothing is rendered.", onclick: guard(askAutopilot) }, "\u2726 Autopilot"), h("button", { id: "ytbtn", class: "sm", title: "AI writes a title, description with chapters and keywords from what you say in the video", onclick: youtubeDialog }, ytLabel()),
      h("button", { class: "sm", title: "Cut vertical clips with captions and the same graphics", onclick: () => { SH.open = true; const b = document.querySelector("details.shorts"); if (b) { b.open = true; b.scrollIntoView({ behavior: "smooth", block: "start" }); } } }, "\u2702 Shorts"), exportBtn(true)));
}

// ---- graphics page: Claude's suggestions (via MCP) appear here; accept, edit text, add screenshots ----
const gfxApply = (n) => { if (location.hash.endsWith("/graphics")) { S = n; renderGraphics(); } else softTimeline(n); };
async function openGraphics(pid) {
  S = await api("/projects/" + pid); await loadGfxLists(); renderGraphics();
  poll = setInterval(guard(async () => {
    if (!S || document.hidden || document.querySelector("dialog[open]") || PLAYER?.isPlaying() || document.activeElement?.closest?.(".gfxbox")) return;
    if ((await api(`/projects/${S.id}/rev`)).updated === S.updated) return;
    S = await api("/projects/" + S.id); renderGraphics();
  }), 2000);
}
const GSEEN = new Set();   // scenes already shown, so only new suggestions play the entrance animation
function renderGraphics() {
  ytEnsure();   // the AI starts writing the YouTube title, description and keywords as soon as this page opens
  const app = $("#app"), y = scrollY; PLAYER?.destroy(); PLAYER = seqPlayer(); app.classList.add("wide"); refreshStt().catch(() => {});
  const gr = (S.requests || []).filter((r) => !r.kind || r.kind === "graphics"), open = gr.find((r) => r.state === "open"), done = [...gr].reverse().find((r) => r.state === "done");
  const props = S.timeline.filter((e) => e.gfx_proposal).length, withG = S.timeline.filter((e) => e.gfx), missing = withG.filter((e) => (e.gfx.needs || []).some((n) => !e.gfx.assets?.[n.slot])).length;
  const st = STYLES.find((s) => s.id === S.graphics?.style_id);
  const banner = open ? h("div", { class: "gbanner working" }, h("span", { class: "gdots" }, h("i"), h("i"), h("i")), h("div", { class: "gwork" }, h("b", {}, "Claude is working on your graphics"),
      h("small", {}, open.progress?.msg || (open.progress?.done ? "Adding suggestions to your scenes…" : "The request is sent. Claude picks it up through MCP; suggestions appear below by themselves. You can leave this page open.")),
      h("div", { class: "gbar" + (open.progress?.total ? "" : " wait") }, h("i", { style: `width:${open.progress?.total ? Math.min(100, Math.round(100 * open.progress.done / open.progress.total)) : 100}%` })),
      open.progress?.stages?.length ? h("div", { class: "gsteps" }, open.progress.stages.map((n, i) => h("span", { class: "gstep" + (i < (open.progress.stage || 0) ? " done" : i === (open.progress.stage || 0) ? " now" : "") }, h("i", {}, i < (open.progress.stage || 0) ? "✓" : String(i + 1)), n))) : null,
      h("small", { class: "gcount" }, open.progress?.total ? `${open.progress.done} of ${open.progress.total} scenes` : "waiting for Claude to start…")),
      h("button", { class: "sm", style: "background:#fff", onclick: guard(async () => { S = await api(`/projects/${S.id}/requests/${open.id}/cancel`, { method: "POST" }); renderGraphics(); }) }, "Stop"))
    : h("div", { class: "gbanner" }, h("div", {}, h("b", {}, props ? `${props} scene${props > 1 ? "s" : ""} waiting for your file` : missing ? `${missing} scene${missing > 1 ? "s need" : " needs"} a screenshot` : withG.length ? `${withG.length} scene${withG.length > 1 ? "s have" : " has"} graphics` : "No graphics yet"),
      h("small", {}, done?.summary || (withG.length || props ? "Claude applied them. Edit texts, add pictures, remove a scene's graphics, or write a note: Claude reads it." : "Ask Claude again, or add graphics to a scene by hand below."))),
      h("button", { class: "primary sm", onclick: guard(async () => { S = await api(`/projects/${S.id}/requests`, { method: "POST", body: {} }); renderGraphics(); }) }, "Ask Claude again"));
  const TM = new Map(); { let acc = 0; for (const e of S.timeline) { if (!(e.clip_id && e.t1 != null && !e.off && (e.segs ? e.segs.length : true))) continue; const d = Math.max(0.3, e.dur ?? e.t1 - e.t0); TM.set(e.id, [acc, acc + d]); acc += d; } }   // where each scene sits in the final video
  const span = (e) => { const t = TM.get(e.id); return t ? h("span", { class: "tspan mono", title: "Position in the final video: from – to" }, `${fmtT(t[0])} – ${fmtT(t[1])}`) : null; };
  const row = (e, i) => h("article", { class: "card gfxcardrow" + (GSEEN.has(e.id + (e.gfx_proposal ? "p" : e.gfx ? "g" : "")) || !(e.gfx_proposal || e.gfx) ? "" : " gnew"), dataset: { idx: i, id: e.id } }, h("div", { class: "card-h" }, h("span", { class: "tag" }, String(i + 1).padStart(2, "0")),
      h("span", { class: "line" }, e.unit || S.lines.find((l) => l.id === e.line_id)?.text || ""), span(e), h("button", { class: "sm", onclick: () => PLAYER.playScene(i) }, "▶ Play"), sceneRenderBtn(i)),
    proposalBox(e), gfxPanel(e));
  const withAny = S.timeline.map((e, i) => [e, i]).filter(([e]) => e.gfx || e.gfx_proposal), none = S.timeline.map((e, i) => [e, i]).filter(([e]) => !e.gfx && !e.gfx_proposal && e.clip_id && !e.off);
  const rows = [h("div", { class: "gfxhead" }, h("a", { class: "linkbtn", href: "#/p/" + S.id }, "← Back to editor"), h("h1", {}, "AI graphics"), h("span", { class: "grow" }),
      st ? h("span", { class: "chip" }, "Style · " + st.name) : null, h("button", { class: "sm", onclick: guard(graphicsDialog) }, "Change style")),
    banner,
    h("div", { class: "gfxpage" }, h("div", { class: "gfxlist" }, withAny.length ? withAny.map(([e, i]) => row(e, i)) : h("p", { class: "empty" }, "Nothing here yet."),
      none.length ? h("details", { class: "gfxnone" }, h("summary", {}, `Scenes without graphics (${none.length})`), none.map(([e, i]) => row(e, i))) : null),
      h("aside", { class: "gfxside" }, PLAYER.el)),
    shortsPanel(),
    renderBar(TM)];
  app.replaceChildren(...rows);
  S.timeline.forEach((e) => { if (e.gfx_proposal || e.gfx) GSEEN.add(e.id + (e.gfx_proposal ? "p" : "g")); });
  scrollTo(0, y);
}

// ---- custom motion: any scene described as data (elements + animations + speaker effects), played live, no rendering ----
const CE = { out: "cubic-bezier(.2,.8,.2,1)", inout: "cubic-bezier(.65,0,.35,1)", linear: "linear", spring: "cubic-bezier(.34,1.56,.64,1)", expo: "cubic-bezier(.16,1,.3,1)" };
const mv = (p, a, b) => [{ opacity: a, transform: p }, { opacity: b, transform: "none" }];
const KF_IN = {
  fade: [{ opacity: 0 }, { opacity: 1 }], rise: mv("translateY(4cqw)", 0, 1), fall: mv("translateY(-4cqw)", 0, 1), "slide-left": mv("translateX(-10cqw)", 0, 1),
  "slide-right": mv("translateX(10cqw)", 0, 1), scale: mv("scale(.85)", 0, 1), blur: [{ opacity: 0, filter: "blur(14px)" }, { opacity: 1, filter: "blur(0)" }],
  pop: [{ opacity: 0, transform: "scale(.4)" }, { opacity: 1, transform: "scale(1.08)", offset: 0.7 }, { opacity: 1, transform: "scale(1)" }],
  "wipe-right": [{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0 0 0)" }], "wipe-up": [{ clipPath: "inset(100% 0 0 0)" }, { clipPath: "inset(0 0 0 0)" }],
  "zoom-blur": [{ opacity: 0, transform: "scale(1.5)", filter: "blur(22px)" }, { opacity: 1, transform: "none", filter: "blur(0)" }],
  flip: [{ opacity: 0, transform: "perspective(60cqw) rotateX(80deg) translateY(3cqw)" }, { opacity: 1, transform: "none" }],
  drop: [{ opacity: 0, transform: "translateY(-9cqw)" }, { opacity: 1, transform: "translateY(0)", offset: 0.55 }, { transform: "translateY(-1.2cqw)", offset: 0.75 }, { transform: "translateY(0)", offset: 0.9 }, { transform: "none" }],
  draw: [{ transform: "scaleX(0)" }, { transform: "scaleX(1)" }],
};
const rv = (p) => [{ opacity: 1, transform: "none" }, { opacity: 0, transform: p }];
const KF_OUT = { fade: [{ opacity: 1 }, { opacity: 0 }], fall: rv("translateY(4cqw)"), rise: rv("translateY(-4cqw)"), "slide-left": rv("translateX(-10cqw)"), "slide-right": rv("translateX(10cqw)"),
  scale: rv("scale(.85)"), blur: [{ opacity: 1, filter: "blur(0)" }, { opacity: 0, filter: "blur(14px)" }], zoom: rv("scale(1.35)"),
  wipe: [{ clipPath: "inset(0 0 0 0)" }, { clipPath: "inset(0 0 0 100%)" }] };
const LOOP_KF = { swing: [{ transform: "rotate(-2.5deg)" }, { transform: "rotate(2.5deg)" }, { transform: "rotate(-2.5deg)" }], float: [{ transform: "translateY(0)" }, { transform: "translateY(-.9cqw)" }, { transform: "translateY(0)" }], pulse: [{ transform: "scale(1)" }, { transform: "scale(1.05)" }, { transform: "scale(1)" }], spin: [{ transform: "rotate(0)" }, { transform: "rotate(360deg)" }] };
const ccol = (c) => !c ? null : c === "glass" ? "rgba(255,255,255,.16)" : c === "glass-dark" ? "rgba(0,0,0,.38)" : c === "scrim-bottom" ? "linear-gradient(to top, rgba(0,0,0,.62), rgba(0,0,0,0))" : c === "scrim-top" ? "linear-gradient(to bottom, rgba(0,0,0,.55), rgba(0,0,0,0))" : ["accent", "ink", "bg", "muted", "line"].includes(c) ? `var(--g-${c})` : c;


// ---- animated line icons: own paths (no third-party code), each draws itself in and then loops a small motion ----
const IC = {
  check: { d: ["M5 12.5l4.5 4.5L19 7.5"], a: "pulse" },
  sparkles: { d: ["M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z", "M19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8z"], a: "twinkle" },
  smile: { d: ["M8.5 14.5c.9 1.4 2.2 2.1 3.5 2.1s2.6-.7 3.5-2.1", "M9 9.5v.01", "M15 9.5v.01"], c: [[12, 12, 9]], a: "bounce" },
  coin: { d: ["M14.6 9.2c-.6-.7-1.5-1-2.6-1-1.4 0-2.5.7-2.5 1.8s1 1.5 2.5 1.8 2.5.7 2.5 1.8-1.1 1.8-2.5 1.8c-1.1 0-2-.3-2.6-1", "M12 6.5V8M12 16v1.5"], c: [[12, 12, 9]], a: "flip" },
  bell: { d: ["M6 9.5a6 6 0 0 1 12 0c0 5.5 2 7 2 7H4s2-1.5 2-7", "M10 20a2 2 0 0 0 4 0"], a: "ring" },
  plane: { d: ["M21 3L3 10.5l7 3 3 7z", "M10 13.5L21 3"], a: "fly" },
  globe: { d: ["M3 12h18", "M12 3c2.6 2.6 3.8 5.6 3.8 9S14.6 18.4 12 21c-2.6-2.6-3.8-5.6-3.8-9S9.4 5.6 12 3z"], c: [[12, 12, 9]], a: "sway" },
  search: { d: ["M20 20l-4.9-4.9"], c: [[10.5, 10.5, 6.5]], a: "orbit" },
  bolt: { d: ["M13 2.5L5 13.5h6.5L10.5 21.5 19 10.5h-6.5z"], a: "flicker" },
  rocket: { d: ["M12 3c3.2 2.3 5 5.6 5 9.5l-2 3.2H9L7 12.5C7 8.6 8.8 5.3 12 3z", "M9 18.5L7.5 21M12 19v2.5M15 18.5l1.5 2.5"], c: [[12, 10, 1.6]], a: "lift" },
  phone: { d: ["M9.5 2.5h5A2.5 2.5 0 0 1 17 5v14a2.5 2.5 0 0 1-2.5 2.5h-5A2.5 2.5 0 0 1 7 19V5a2.5 2.5 0 0 1 2.5-2.5z", "M11 18.5h2"], a: "shake" },
  lock: { d: ["M6 11h12v9H6z", "M8.5 11V8a3.5 3.5 0 0 1 7 0v3"], a: "pulse" },
  mail: { d: ["M3.5 6h17v12h-17z", "M3.5 7l8.5 6 8.5-6"], a: "bounce" },
  clock: { d: ["M12 7v5l3 2"], c: [[12, 12, 9]], a: "pulse" },
  heart: { d: ["M12 20s-7.5-4.6-7.5-10.2A4.3 4.3 0 0 1 12 7.3a4.3 4.3 0 0 1 7.5 2.5C19.5 15.4 12 20 12 20z"], a: "beat" },
  user: { d: ["M5 20c0-3.9 3.1-6.5 7-6.5s7 2.6 7 6.5"], c: [[12, 8, 3.5]], a: "bounce" },
  fire: { d: ["M12 3c.8 3.4 5 5.2 5 10a5 5 0 0 1-10 0c0-2 .9-3.3 2.2-4.3.1 1.8.9 2.8 1.8 2.8C11 8.3 10.5 6 12 3z"], a: "flicker" },
  chart: { d: ["M4 4v16h16", "M8 16v-4", "M12 16V8", "M16 16v-6"], a: "pulse" },
  trend: { d: ["M3 17l6-6 4 4 8-8", "M15 7h6v6"], a: "fly" },
  target: { d: [], c: [[12, 12, 9], [12, 12, 5], [12, 12, 1]], a: "pulse" },
  calendar: { d: ["M4 6h16v14H4z", "M4 10h16", "M8 3v4M16 3v4"], a: "bounce" },
  bulb: { d: ["M9 18h6", "M10 21h4", "M12 3a6 6 0 0 0-3.5 10.9c.7.5 1 1.3 1 2.1h5c0-.8.3-1.6 1-2.1A6 6 0 0 0 12 3z"], a: "glow" },
  play: { d: ["M10 8.5l5.5 3.5-5.5 3.5z"], c: [[12, 12, 9]], a: "pulse" },
  video: { d: ["M3 7a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z", "M16 10.5l5-3v9l-5-3"], a: "bounce" },
  camera: { d: ["M4 8h3l1.5-2h7L17 8h3v11H4z"], c: [[12, 13, 3.5]], a: "bounce" },
  chat: { d: ["M4 5h16v11H9l-5 4z"], a: "bounce" },
  alert: { d: ["M12 3.5L2.5 20h19z", "M12 10v4", "M12 17v.01"], a: "shake" },
  signal: { d: ["M5 19v-3", "M10 19v-6", "M15 19V9", "M20 19V5"], a: "pulse" },
  layers: { d: ["M12 3l9 5-9 5-9-5z", "M3 13l9 5 9-5"], a: "bounce" },
  file: { d: ["M6 3h8l4 4v14H6z", "M14 3v4h4", "M9 12h6M9 16h6"], a: "bounce" },
  star: { d: ["M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z"], a: "twinkle" },
};
IC.wake = { d: [], a: "ring" }; IC.eat = { d: [], a: "bounce" }; IC.repeat = { d: [], a: "spin" }; IC.arrow = { d: [], a: "sway" }; IC.bot = { d: [], a: "bounce" }; IC.network = { d: [], a: "pulse" }; IC.megaphone = { d: [], a: "shake" }; IC.eye = { d: [], a: "pulse" }; IC.like = { d: [], a: "bounce" }; IC.link = { d: [], a: "sway" }; IC.shield = { d: [], a: "pulse" }; IC.checklist = { d: [], a: "bounce" }; IC.pin = { d: [], a: "bounce" }; IC.brain = { d: [], a: "glow" };
const IA = {   // looped motion of the whole icon (keyframes over ~2 s, with a rest at the end)
  ring: [{ transform: "rotate(0)" }, { transform: "rotate(-16deg)", offset: 0.1 }, { transform: "rotate(14deg)", offset: 0.2 }, { transform: "rotate(-10deg)", offset: 0.3 }, { transform: "rotate(7deg)", offset: 0.4 }, { transform: "rotate(0)", offset: 0.5 }, { transform: "rotate(0)" }],
  flip: [{ transform: "scaleX(1)" }, { transform: "scaleX(.05)", offset: 0.25 }, { transform: "scaleX(1)", offset: 0.5 }, { transform: "scaleX(1)" }],
  bounce: [{ transform: "translateY(0)" }, { transform: "translateY(-12%)", offset: 0.2 }, { transform: "translateY(0)", offset: 0.4 }, { transform: "translateY(0)" }],
  fly: [{ transform: "translate(0,0)", opacity: 1 }, { transform: "translate(14%,-14%)", opacity: 0, offset: 0.35 }, { transform: "translate(-14%,14%)", opacity: 0, offset: 0.36 }, { transform: "translate(0,0)", opacity: 1, offset: 0.6 }, { opacity: 1 }],
  pulse: [{ transform: "scale(1)" }, { transform: "scale(1.12)", offset: 0.25 }, { transform: "scale(1)", offset: 0.5 }, { transform: "scale(1)" }],
  beat: [{ transform: "scale(1)" }, { transform: "scale(1.16)", offset: 0.12 }, { transform: "scale(1)", offset: 0.24 }, { transform: "scale(1.12)", offset: 0.36 }, { transform: "scale(1)", offset: 0.5 }, { transform: "scale(1)" }],
  twinkle: [{ transform: "scale(1) rotate(0)" }, { transform: "scale(1.15) rotate(12deg)", offset: 0.25 }, { transform: "scale(1) rotate(0)", offset: 0.5 }, { transform: "scale(1)" }],
  sway: [{ transform: "scaleX(1)" }, { transform: "scaleX(.82)", offset: 0.3 }, { transform: "scaleX(1)", offset: 0.6 }, { transform: "scaleX(1)" }],
  orbit: [{ transform: "translate(0,0)" }, { transform: "translate(8%,-6%)", offset: 0.25 }, { transform: "translate(-4%,6%)", offset: 0.5 }, { transform: "translate(0,0)", offset: 0.75 }, { transform: "translate(0,0)" }],
  flicker: [{ transform: "scale(1)", opacity: 1 }, { transform: "scale(1.08,1.12)", opacity: 0.8, offset: 0.15 }, { transform: "scale(.96,.94)", opacity: 1, offset: 0.3 }, { transform: "scale(1.05,1.08)", opacity: 0.85, offset: 0.45 }, { transform: "scale(1)", opacity: 1, offset: 0.6 }, { opacity: 1 }],
  lift: [{ transform: "translateY(0)" }, { transform: "translateY(-10%)", offset: 0.3 }, { transform: "translateY(0)", offset: 0.6 }, { transform: "translateY(0)" }],
  shake: [{ transform: "translateX(0)" }, { transform: "translateX(-6%)", offset: 0.05 }, { transform: "translateX(6%)", offset: 0.1 }, { transform: "translateX(-5%)", offset: 0.15 }, { transform: "translateX(5%)", offset: 0.2 }, { transform: "translateX(0)", offset: 0.25 }, { transform: "translateX(0)" }],
  glow: [{ opacity: 1 }, { opacity: 0.55, offset: 0.25 }, { opacity: 1, offset: 0.5 }, { opacity: 1 }],
};

// Brand logos (path data from Simple Icons, CC0, version 13.15.0; the logos themselves belong to their owners)
const LOGOS = {"tiktok": "M12.525.02c1.31-.02 2.61-.01 3.91-.02.08 1.53.63 3.09 1.75 4.17 1.12 1.11 2.7 1.62 4.24 1.79v4.03c-1.44-.05-2.89-.35-4.2-.97-.57-.26-1.1-.59-1.62-.93-.01 2.92.01 5.84-.02 8.75-.08 1.4-.54 2.79-1.35 3.94-1.31 1.92-3.58 3.17-5.91 3.21-1.43.08-2.86-.31-4.08-1.03-2.02-1.19-3.44-3.37-3.65-5.71-.02-.5-.03-1-.01-1.49.18-1.9 1.12-3.72 2.58-4.96 1.66-1.44 3.98-2.13 6.15-1.72.02 1.48-.04 2.96-.04 4.44-.99-.32-2.15-.23-3.02.37-.63.41-1.11 1.04-1.36 1.75-.21.51-.15 1.07-.14 1.61.24 1.64 1.82 3.02 3.5 2.87 1.12-.01 2.19-.66 2.77-1.61.19-.33.4-.67.41-1.06.1-1.79.06-3.57.07-5.36.01-4.03-.01-8.05.02-12.07z", "instagram": "M7.0301.084c-1.2768.0602-2.1487.264-2.911.5634-.7888.3075-1.4575.72-2.1228 1.3877-.6652.6677-1.075 1.3368-1.3802 2.127-.2954.7638-.4956 1.6365-.552 2.914-.0564 1.2775-.0689 1.6882-.0626 4.947.0062 3.2586.0206 3.6671.0825 4.9473.061 1.2765.264 2.1482.5635 2.9107.308.7889.72 1.4573 1.388 2.1228.6679.6655 1.3365 1.0743 2.1285 1.38.7632.295 1.6361.4961 2.9134.552 1.2773.056 1.6884.069 4.9462.0627 3.2578-.0062 3.668-.0207 4.9478-.0814 1.28-.0607 2.147-.2652 2.9098-.5633.7889-.3086 1.4578-.72 2.1228-1.3881.665-.6682 1.0745-1.3378 1.3795-2.1284.2957-.7632.4966-1.636.552-2.9124.056-1.2809.0692-1.6898.063-4.948-.0063-3.2583-.021-3.6668-.0817-4.9465-.0607-1.2797-.264-2.1487-.5633-2.9117-.3084-.7889-.72-1.4568-1.3876-2.1228C21.2982 1.33 20.628.9208 19.8378.6165 19.074.321 18.2017.1197 16.9244.0645 15.6471.0093 15.236-.005 11.977.0014 8.718.0076 8.31.0215 7.0301.0839m.1402 21.6932c-1.17-.0509-1.8053-.2453-2.2287-.408-.5606-.216-.96-.4771-1.3819-.895-.422-.4178-.6811-.8186-.9-1.378-.1644-.4234-.3624-1.058-.4171-2.228-.0595-1.2645-.072-1.6442-.079-4.848-.007-3.2037.0053-3.583.0607-4.848.05-1.169.2456-1.805.408-2.2282.216-.5613.4762-.96.895-1.3816.4188-.4217.8184-.6814 1.3783-.9003.423-.1651 1.0575-.3614 2.227-.4171 1.2655-.06 1.6447-.072 4.848-.079 3.2033-.007 3.5835.005 4.8495.0608 1.169.0508 1.8053.2445 2.228.408.5608.216.96.4754 1.3816.895.4217.4194.6816.8176.9005 1.3787.1653.4217.3617 1.056.4169 2.2263.0602 1.2655.0739 1.645.0796 4.848.0058 3.203-.0055 3.5834-.061 4.848-.051 1.17-.245 1.8055-.408 2.2294-.216.5604-.4763.96-.8954 1.3814-.419.4215-.8181.6811-1.3783.9-.4224.1649-1.0577.3617-2.2262.4174-1.2656.0595-1.6448.072-4.8493.079-3.2045.007-3.5825-.006-4.848-.0608M16.953 5.5864A1.44 1.44 0 1 0 18.39 4.144a1.44 1.44 0 0 0-1.437 1.4424M5.8385 12.012c.0067 3.4032 2.7706 6.1557 6.173 6.1493 3.4026-.0065 6.157-2.7701 6.1506-6.1733-.0065-3.4032-2.771-6.1565-6.174-6.1498-3.403.0067-6.156 2.771-6.1496 6.1738M8 12.0077a4 4 0 1 1 4.008 3.9921A3.9996 3.9996 0 0 1 8 12.0077", "youtube": "M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z", "producthunt": "M13.604 8.4h-3.405V12h3.405c.995 0 1.801-.806 1.801-1.801 0-.993-.805-1.799-1.801-1.799zM12 0C5.372 0 0 5.372 0 12s5.372 12 12 12 12-5.372 12-12S18.628 0 12 0zm1.604 14.4h-3.405V18H7.801V6h5.804c2.319 0 4.2 1.88 4.2 4.199 0 2.321-1.881 4.201-4.201 4.201z"};
LOGOS.persocia = "";
const LOGO_COL = { youtube: "#ff0000", producthunt: "#da552f" };
function logoSvg(name) {   // app-icon style logos: solid tile + clean glyph, nothing see-through
  const ns = "http://www.w3.org/2000/svg", mk = (d, fill, tr) => { const p = document.createElementNS(ns, "path"); p.setAttribute("d", d); p.setAttribute("fill", fill); if (tr) p.setAttribute("transform", tr); return p; };
  const rect = (fill) => { const r = document.createElementNS(ns, "rect"); r.setAttribute("width", 24); r.setAttribute("height", 24); r.setAttribute("rx", 5.4); r.setAttribute("fill", fill); return r; };
  const svg = document.createElementNS(ns, "svg"), g = document.createElementNS(ns, "g"); svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("class", "ic brandlogo");
  g.style.transformBox = "fill-box"; g.style.transformOrigin = "center"; const d = LOGOS[name];
  if (name === "persocia") {   // the real Persocia mark (taken from persocia.com's own favicon), purple, no tile
    g.innerHTML = '<svg x="0" y="0" width="24" height="24" viewBox="-70.75 -70.75 141.5 141.5"><mask id="pcm" maskUnits="userSpaceOnUse" x="-90" y="-90" width="200" height="200"><rect x="-90" y="-90" width="200" height="200" fill="#fff"/><rect x="32.75" y="-10.5" width="43.5" height="21" fill="#000"/></mask><path d="M7.95 -14.04L-7.95 14.04A28.5 28.5 0 1 1 -7.95 -14.04L7.95 14.04A28.5 28.5 0 1 0 7.95 -14.04Z" fill="none" stroke="#7c6cff" stroke-width="15" stroke-linejoin="round" stroke-linecap="round" mask="url(#pcm)"/></svg>';
    svg.append(g); return { svg, g, shapes: [], motion: IA.pulse, logo: true };
  }
  if (name === "tiktok") { const t = "translate(4.6 4.4) scale(.62)"; g.append(rect("#000"), mk(d, "#25f4ee", t + " translate(-.8 -.6)"), mk(d, "#fe2c55", t + " translate(.8 .6)"), mk(d, "#fff", t)); }
  else if (name === "instagram") {
    const defs = document.createElementNS(ns, "defs"), gr = document.createElementNS(ns, "linearGradient"); gr.setAttribute("id", "igr"); gr.setAttribute("x1", "0"); gr.setAttribute("y1", "1"); gr.setAttribute("x2", "1"); gr.setAttribute("y2", "0");
    [["0", "#feda75"], [".3", "#fa7e1e"], [".55", "#d62976"], [".8", "#962fbf"], ["1", "#4f5bd5"]].forEach(([o, c]) => { const s = document.createElementNS(ns, "stop"); s.setAttribute("offset", o); s.setAttribute("stop-color", c); gr.append(s); });
    defs.append(gr); svg.append(defs); g.append(rect("url(#igr)"), mk(d, "#fff", "translate(3.6 3.6) scale(.7)"));
  } else if (name === "youtube") g.append(mk("M9.545 15.568V8.432L15.818 12l-6.273 3.568z", "#fff"), mk(d, "#ff0000"));
  else if (name === "producthunt") g.append(mk("M13.604 14.4h-3.405V18H7.801V6h5.804c2.319 0 4.2 1.88 4.2 4.199 0 2.321-1.881 4.201-4.201 4.201z", "#fff"), mk(d, "#da552f"));
  else g.append(mk(d, "#fff"));
  svg.append(g); return { svg, g, shapes: [], motion: IA.pulse, logo: true };
}
// Line icons: path data from Lucide (ISC license, lucide-static 0.468.0), vendored here, nothing is loaded at runtime
const LU = {"wake":[["circle",{"cx":"12","cy":"13","r":"8"}],["path",{"d":"M12 9v4l2 2"}],["path",{"d":"M5 3 2 6"}],["path",{"d":"m22 6-3-3"}],["path",{"d":"M6.38 18.7 4 21"}],["path",{"d":"M17.64 18.67 20 21"}]],"eat":[["path",{"d":"M3 2v7c0 1.1.9 2 2 2h4a2 2 0 0 0 2-2V2"}],["path",{"d":"M7 2v20"}],["path",{"d":"M21 15V2a5 5 0 0 0-5 5v6c0 1.1.9 2 2 2h3Zm0 0v7"}]],"repeat":[["path",{"d":"m17 2 4 4-4 4"}],["path",{"d":"M3 11v-1a4 4 0 0 1 4-4h14"}],["path",{"d":"m7 22-4-4 4-4"}],["path",{"d":"M21 13v1a4 4 0 0 1-4 4H3"}]],"arrow":[["path",{"d":"M5 12h14"}],["path",{"d":"m12 5 7 7-7 7"}]],"check":[["circle",{"cx":"12","cy":"12","r":"10"}],["path",{"d":"m9 12 2 2 4-4"}]],"sparkles":[["path",{"d":"M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z"}],["path",{"d":"M20 3v4"}],["path",{"d":"M22 5h-4"}],["path",{"d":"M4 17v2"}],["path",{"d":"M5 18H3"}]],"smile":[["circle",{"cx":"12","cy":"12","r":"10"}],["path",{"d":"M8 14s1.5 2 4 2 4-2 4-2"}],["line",{"x1":"9","x2":"9.01","y1":"9","y2":"9"}],["line",{"x1":"15","x2":"15.01","y1":"9","y2":"9"}]],"coin":[["circle",{"cx":"12","cy":"12","r":"10"}],["path",{"d":"M16 8h-6a2 2 0 1 0 0 4h4a2 2 0 1 1 0 4H8"}],["path",{"d":"M12 18V6"}]],"bell":[["path",{"d":"M10.268 21a2 2 0 0 0 3.464 0"}],["path",{"d":"M22 8c0-2.3-.8-4.3-2-6"}],["path",{"d":"M3.262 15.326A1 1 0 0 0 4 17h16a1 1 0 0 0 .74-1.673C19.41 13.956 18 12.499 18 8A6 6 0 0 0 6 8c0 4.499-1.411 5.956-2.738 7.326"}],["path",{"d":"M4 2C2.8 3.7 2 5.7 2 8"}]],"plane":[["path",{"d":"M17.8 19.2 16 11l3.5-3.5C21 6 21.5 4 21 3c-1-.5-3 0-4.5 1.5L13 8 4.8 6.2c-.5-.1-.9.1-1.1.5l-.3.5c-.2.5-.1 1 .3 1.3L9 12l-2 3H4l-1 1 3 2 2 3 1-1v-3l3-2 3.5 5.3c.3.4.8.5 1.3.3l.5-.2c.4-.3.6-.7.5-1.2z"}]],"globe":[["circle",{"cx":"12","cy":"12","r":"10"}],["path",{"d":"M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"}],["path",{"d":"M2 12h20"}]],"search":[["circle",{"cx":"11","cy":"11","r":"8"}],["path",{"d":"m21 21-4.3-4.3"}]],"bolt":[["path",{"d":"M4 14a1 1 0 0 1-.78-1.63l9.9-10.2a.5.5 0 0 1 .86.46l-1.92 6.02A1 1 0 0 0 13 10h7a1 1 0 0 1 .78 1.63l-9.9 10.2a.5.5 0 0 1-.86-.46l1.92-6.02A1 1 0 0 0 11 14z"}]],"rocket":[["path",{"d":"M4.5 16.5c-1.5 1.26-2 5-2 5s3.74-.5 5-2c.71-.84.7-2.13-.09-2.91a2.18 2.18 0 0 0-2.91-.09z"}],["path",{"d":"m12 15-3-3a22 22 0 0 1 2-3.95A12.88 12.88 0 0 1 22 2c0 2.72-.78 7.5-6 11a22.35 22.35 0 0 1-4 2z"}],["path",{"d":"M9 12H4s.55-3.03 2-4c1.62-1.08 5 0 5 0"}],["path",{"d":"M12 15v5s3.03-.55 4-2c1.08-1.62 0-5 0-5"}]],"phone":[["rect",{"width":"14","height":"20","x":"5","y":"2","rx":"2","ry":"2"}],["path",{"d":"M12 18h.01"}]],"lock":[["rect",{"width":"18","height":"11","x":"3","y":"11","rx":"2","ry":"2"}],["path",{"d":"M7 11V7a5 5 0 0 1 10 0v4"}]],"mail":[["rect",{"width":"20","height":"16","x":"2","y":"4","rx":"2"}],["path",{"d":"m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"}]],"clock":[["circle",{"cx":"12","cy":"12","r":"10"}],["polyline",{"points":"12 6 12 12 16 14"}]],"heart":[["path",{"d":"M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"}]],"user":[["circle",{"cx":"12","cy":"8","r":"5"}],["path",{"d":"M20 21a8 8 0 0 0-16 0"}]],"fire":[["path",{"d":"M8.5 14.5A2.5 2.5 0 0 0 11 12c0-1.38-.5-2-1-3-1.072-2.143-.224-4.054 2-6 .5 2.5 2 4.9 4 6.5 2 1.6 3 3.5 3 5.5a7 7 0 1 1-14 0c0-1.153.433-2.294 1-3a2.5 2.5 0 0 0 2.5 2.5z"}]],"chart":[["path",{"d":"M3 3v16a2 2 0 0 0 2 2h16"}],["path",{"d":"M18 17V9"}],["path",{"d":"M13 17V5"}],["path",{"d":"M8 17v-3"}]],"trend":[["polyline",{"points":"22 7 13.5 15.5 8.5 10.5 2 17"}],["polyline",{"points":"16 7 22 7 22 13"}]],"target":[["circle",{"cx":"12","cy":"12","r":"10"}],["circle",{"cx":"12","cy":"12","r":"6"}],["circle",{"cx":"12","cy":"12","r":"2"}]],"calendar":[["path",{"d":"M8 2v4"}],["path",{"d":"M16 2v4"}],["rect",{"width":"18","height":"18","x":"3","y":"4","rx":"2"}],["path",{"d":"M3 10h18"}],["path",{"d":"M8 14h.01"}],["path",{"d":"M12 14h.01"}],["path",{"d":"M16 14h.01"}],["path",{"d":"M8 18h.01"}],["path",{"d":"M12 18h.01"}],["path",{"d":"M16 18h.01"}]],"bulb":[["path",{"d":"M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"}],["path",{"d":"M9 18h6"}],["path",{"d":"M10 22h4"}]],"play":[["circle",{"cx":"12","cy":"12","r":"10"}],["polygon",{"points":"10 8 16 12 10 16 10 8"}]],"video":[["path",{"d":"m16 13 5.223 3.482a.5.5 0 0 0 .777-.416V7.87a.5.5 0 0 0-.752-.432L16 10.5"}],["rect",{"x":"2","y":"6","width":"14","height":"12","rx":"2"}]],"camera":[["path",{"d":"M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z"}],["circle",{"cx":"12","cy":"13","r":"3"}]],"chat":[["path",{"d":"M7.9 20A9 9 0 1 0 4 16.1L2 22Z"}]],"alert":[["path",{"d":"m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"}],["path",{"d":"M12 9v4"}],["path",{"d":"M12 17h.01"}]],"signal":[["path",{"d":"M2 20h.01"}],["path",{"d":"M7 20v-4"}],["path",{"d":"M12 20v-8"}],["path",{"d":"M17 20V8"}],["path",{"d":"M22 4v16"}]],"layers":[["path",{"d":"M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83z"}],["path",{"d":"M2 12a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 12"}],["path",{"d":"M2 17a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 17"}]],"file":[["path",{"d":"M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"}],["path",{"d":"M14 2v4a2 2 0 0 0 2 2h4"}],["path",{"d":"M10 9H8"}],["path",{"d":"M16 13H8"}],["path",{"d":"M16 17H8"}]],"star":[["path",{"d":"M11.525 2.295a.53.53 0 0 1 .95 0l2.31 4.679a2.123 2.123 0 0 0 1.595 1.16l5.166.756a.53.53 0 0 1 .294.904l-3.736 3.638a2.123 2.123 0 0 0-.611 1.878l.882 5.14a.53.53 0 0 1-.771.56l-4.618-2.428a2.122 2.122 0 0 0-1.973 0L6.396 21.01a.53.53 0 0 1-.77-.56l.881-5.139a2.122 2.122 0 0 0-.611-1.879L2.16 9.795a.53.53 0 0 1 .294-.906l5.165-.755a2.122 2.122 0 0 0 1.597-1.16z"}]],"bot":[["path",{"d":"M12 8V4H8"}],["rect",{"width":"16","height":"12","x":"4","y":"8","rx":"2"}],["path",{"d":"M2 14h2"}],["path",{"d":"M20 14h2"}],["path",{"d":"M15 13v2"}],["path",{"d":"M9 13v2"}]],"network":[["rect",{"x":"16","y":"16","width":"6","height":"6","rx":"1"}],["rect",{"x":"2","y":"16","width":"6","height":"6","rx":"1"}],["rect",{"x":"9","y":"2","width":"6","height":"6","rx":"1"}],["path",{"d":"M5 16v-3a1 1 0 0 1 1-1h12a1 1 0 0 1 1 1v3"}],["path",{"d":"M12 12V8"}]],"megaphone":[["path",{"d":"m3 11 18-5v12L3 14v-3z"}],["path",{"d":"M11.6 16.8a3 3 0 1 1-5.8-1.6"}]],"eye":[["path",{"d":"M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"}],["circle",{"cx":"12","cy":"12","r":"3"}]],"like":[["path",{"d":"M7 10v12"}],["path",{"d":"M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z"}]],"link":[["path",{"d":"M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"}],["path",{"d":"M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"}]],"shield":[["path",{"d":"M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"}],["path",{"d":"m9 12 2 2 4-4"}]],"checklist":[["path",{"d":"m3 17 2 2 4-4"}],["path",{"d":"m3 7 2 2 4-4"}],["path",{"d":"M13 6h8"}],["path",{"d":"M13 12h8"}],["path",{"d":"M13 18h8"}]],"pin":[["path",{"d":"M20 10c0 4.993-5.539 10.193-7.399 11.799a1 1 0 0 1-1.202 0C9.539 20.193 4 14.993 4 10a8 8 0 0 1 16 0"}],["circle",{"cx":"12","cy":"10","r":"3"}]],"brain":[["path",{"d":"M12 5a3 3 0 1 0-5.997.125 4 4 0 0 0-2.526 5.77 4 4 0 0 0 .556 6.588A4 4 0 1 0 12 18Z"}],["path",{"d":"M9 13a4.5 4.5 0 0 0 3-4"}],["path",{"d":"M6.003 5.125A3 3 0 0 0 6.401 6.5"}],["path",{"d":"M3.477 10.896a4 4 0 0 1 .585-.396"}],["path",{"d":"M6 18a4 4 0 0 1-1.967-.516"}],["path",{"d":"M12 13h4"}],["path",{"d":"M12 18h6a2 2 0 0 1 2 2v1"}],["path",{"d":"M12 8h8"}],["path",{"d":"M16 8V5a2 2 0 0 1 2-2"}],["circle",{"cx":"16","cy":"13","r":".5"}],["circle",{"cx":"18","cy":"3","r":".5"}],["circle",{"cx":"20","cy":"21","r":".5"}],["circle",{"cx":"20","cy":"8","r":".5"}]]};
function iconSvg(name) {
  if (LOGOS[name] !== undefined) return logoSvg(name);
  const def = IC[name] || IC.sparkles, ns = "http://www.w3.org/2000/svg", mk = (t, at) => { const n = document.createElementNS(ns, t); for (const [k, v] of Object.entries(at)) n.setAttribute(k, v); return n; };
  const svg = mk("svg", { viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": 1.75, "stroke-linecap": "round", "stroke-linejoin": "round", class: "ic" }), g = mk("g", {});
  g.style.transformBox = "fill-box"; g.style.transformOrigin = def.a === "ring" ? "50% 10%" : "center";
  const shapes = LU[name] ? LU[name].map(([t, at]) => mk(t, { ...at, pathLength: 1 }))
    : [...(def.c || []).map(([cx, cy, r]) => mk("circle", { cx, cy, r, pathLength: 1 })), ...def.d.map((d) => mk("path", { d, pathLength: 1 }))];
  shapes.forEach((s) => { s.setAttribute("stroke-dasharray", 1); s.setAttribute("stroke-dashoffset", 1); g.append(s); }); svg.append(g);
  return { svg, g, shapes, motion: IA[def.a] || IA.pulse };
}
// draws the icon in at `at` seconds, then loops its motion; `play` registers paused animations that follow the scene clock
function iconPlay(ic, at, play, anims) {
  ic.shapes.forEach((s, i) => play(s, [{ strokeDashoffset: 1 }, { strokeDashoffset: 0 }], { at: at + i * 0.08, dur: 0.7, ease: "out" }, "both"));
  play(ic.svg, [{ transform: "scale(.6)", opacity: 0 }, { transform: "scale(1.08)", opacity: 1, offset: 0.6 }, { transform: "scale(1)", opacity: 1 }], { at, dur: 0.5, ease: "spring" }, "both");
  const an = ic.g.animate(ic.motion, { delay: (at + 1.1) * 1000, duration: 2200, iterations: Infinity, easing: "ease-in-out" }); an.pause(); anims.push(an);
}

// word anchors -> scene time: "emails" shows an element when that word is spoken (live from the transcript, follows trims and cuts)
function resolveSpec(sp, timeOf) {
  const out = JSON.parse(JSON.stringify(sp || { elements: [] })); if (!timeOf) return out;
  for (const e of out.elements || []) {
    for (const k of ["anim_in", "anim_out"]) { const a = e[k]; if (a?.word) { const t = timeOf(a.word, a.nth || 1); if (t != null) a.at = Math.max(0, t + (a.lead ?? (k === "anim_in" ? -0.1 : 0.8))); } }
    if (e.time_words?.length) e.times = (e.times || []).concat([]).map((tv, i) => { const w = e.time_words[i], t = w ? timeOf(w, 1) : null; return t != null ? Math.max(0.3, t - 0.15) : tv; });
  }
  return out;
}
// ---- vertical (Shorts): the SAME graphics, re-laid for 9:16 automatically. Never drop or redraw them by hand: every icon, text, chip, counter and picture of a scene is carried over.
// over   = speaker fills the frame: icons stay at the sides, text/cards go to a free band above (y 8-24 %) or below (y 50-70 %) the face, scrims cover the bottom
// band   = speaker sits in the top 44 %, the graphics fill the lower 56 % (scenes whose speaker is left/right/card)
// full   = no speaker: the graphics use the whole frame
const BAND_Y = 44;
function portraitMode(sp) { return !sp || sp === "full" ? "over" : sp === "hidden" ? "full" : "band"; }
function portraitEl(e, mode) {
  const o = { ...e }, t = e.type, h0 = e.h || 0;
  if (mode !== "over") {   // band: pictures big and centred, everything above the caption line (captions sit at about 57 % of the band)
    const pic = t === "image" || t === "tile" || t === "check";
    o.w = Math.min(90, e.w * (pic ? 1.7 : 1.15)); o.x = pic ? (100 - o.w) / 2 : Math.min(96 - o.w, Math.max(4, 5 + e.x * 0.9));
    if (mode === "band") { o.y = 3 + e.y * 0.5; if (e.h) o.h = e.h * 0.55; } return o; }
  if (t === "icon" || t === "circle") { o.w = e.w * 1.7; o.x = e.x < 50 ? 3 + e.x * 0.3 : 97 - o.w - (100 - e.x - e.w) * 0.3; o.y = 10 + e.y * 0.6; return o; }
  if (t === "shape" && String(e.style?.bg || "").startsWith("scrim")) { const bottom = e.y > 30; o.x = 0; o.w = 100; o.y = bottom ? 40 : 0; o.h = bottom ? 60 : 30; return o; }
  if (t === "text" && e.w < 50 && e.x < 20) { o.y = 10 + e.y * 0.6; o.w = Math.min(70, e.w * 1.8); o.x = 17; return o; }   // a label in the icon column (WAKE / EAT / ...): same row as its icon
  const top = e.y + h0 / 2 < 45;
  o.y = top ? 8 + e.y * 0.32 : e.w >= 50 ? 7 + Math.min(20, (e.y - 45) * 0.3) : Math.min(70, 50 + (e.y - 45) * 0.4);   // text meant for the lower part never lands on the face or the captions: it goes to the free band above the head if (h0) o.h = h0 * 0.55;
  if (e.w >= 50) { o.x = 5; o.w = 90; } else { o.w = Math.min(90, e.w * 1.8); o.x = e.x < 50 ? 5 : 95 - o.w; }
  return o;
}
const portraitSpec = (sp, speaker) => ({ ...sp, elements: (sp.elements || []).map((e) => portraitEl(e, portraitMode(speaker))) });

function customDom(g, sceneDur, timeOf) {
  const sp0 = resolveSpec(g.spec, timeOf) || { elements: [], effects: [] }, sp = PORTRAIT ? portraitSpec(sp0, g.speaker) : sp0, th = gfxTheme(), root = h("div", { class: "gfx lay-custom" }), anims = [], texts = [], T = [];
  for (const [k, v] of Object.entries({ bg: th.bg, ink: th.ink, muted: th.muted, accent: th.accent, line: th.line })) root.style.setProperty("--g-" + k, v);
  root.style.setProperty("--g-hw", th.headline_weight || 900);
  if (sp.bg && g.speaker !== "full") root.style.background = ccol(sp.bg);
  const play = (target, frames, a, fill) => { const an = target.animate(frames, { delay: a.at * 1000, duration: a.dur * 1000, easing: CE[a.ease] || CE.out, fill }); an.pause(); anims.push(an); };
  for (const e of sp.elements) {
    const s = e.style || {}, box = h("div", { class: "ce ce-" + e.type }), inner = h("div", { class: "cei" });
    box.style.left = e.x + "%"; box.style.top = e.y + "%"; box.style.width = e.w + "%"; if (e.h) box.style.height = e.h + "%";
    if (s.rotate) box.style.rotate = s.rotate + "deg";
    // over the speaker text stays small and easy to read, never covering the face; headlines extra bold, body semi-bold
    const st = inner.style; st.fontSize = s.size ? `calc(var(--u)*${(s.size * (g.speaker === "full" ? 0.6 : 0.8)).toFixed(2)})` : "";
    st.fontWeight = (s.size || 0) >= 3.5 ? 900 : Math.max(s.weight || 600, 700); if (s.color) st.color = ccol(s.color);
    if (s.bg) { st.background = ccol(s.bg); if (String(s.bg).startsWith("glass")) inner.classList.add("glass"); } if (s.radius != null) st.borderRadius = `calc(var(--u)*${s.radius})`; if (s.border) st.border = "1px solid " + ccol(s.border);
    if (s.shadow) st.boxShadow = "calc(var(--u)*.35) calc(var(--u)*.35) 0 #111"; if (s.align) st.textAlign = s.align; if (s.spacing != null) st.letterSpacing = s.spacing + "em"; if (s.opacity != null) st.opacity = s.opacity;
    if (s.mono) st.fontFamily = "ui-monospace,monospace";
    const mark = (t) => { const i = s.marker ? t.indexOf(s.marker) : -1; return i < 0 ? t : [t.slice(0, i), h("mark", {}, s.marker), t.slice(i + s.marker.length)]; };
    let targets = [box];
    box.style.transformOrigin = "left center";
    if (e.type === "circle") { st.borderRadius = "50%"; st.display = "grid"; st.placeItems = "center"; }
    const split = (e.type === "text" || e.type === "chip" || e.type === "pill") && (e.anim_in?.name === "words" || e.anim_in?.name === "chars");
    if (split) {   // kinetic typography: every word (or letter) arrives on its own
      const parts = e.anim_in.name === "words" ? e.text.split(/(\s+)/) : [...e.text], pieces = [];
      for (const p of parts) { if (/^\s+$/.test(p) && e.anim_in.name === "words") { inner.append(" "); continue; } const sp = h("span", { class: "kw" }, p === " " ? "\u00a0" : p); if (s.marker && p.trim() && s.marker.toLowerCase().split(/\s+/).includes(p.trim().toLowerCase().replace(/[^\w$%-]/g, ""))) sp.classList.add("km"); inner.append(sp); pieces.push(sp); }
      targets = pieces;
    } else if (e.type === "text" || e.type === "chip" || e.type === "pill" || e.type === "counter") inner.append(...[e.type === "counter" || e.anim_in.name === "typewriter" ? "" : mark(e.text)].flat());   // mark() may return an array: spread it, otherwise it prints [object HTMLElement]
    if (e.type === "chip") inner.classList.add("g-chip"); if (e.type === "pill") inner.classList.add("g-pill");
    if (e.type === "list") {
      const ol = h("ol", { class: "ce-list" }, (e.items || []).map((t, i) => h("li", {}, h("i", {}, String(i + 1).padStart(2, "0")), t))); inner.append(ol); targets = [...ol.children];
    }
    if (e.type === "image") { const f = assetEl(g.assets?.[e.slot], "ce-img") || h("div", { class: "ce-img empty" }, e.label || "Add a file"); f.style.objectFit = e.fit || "contain"; if (s.radius != null) f.style.borderRadius = st.borderRadius;
      if (!f.classList.contains("empty")) { inner.style.display = "flex"; inner.style.alignItems = "center"; inner.style.border = ""; f.style.height = "auto"; f.style.maxHeight = "100%"; f.classList.add("ce-framed"); }   // media keeps its own shape, centered, no empty frame around it
      inner.append(f); }
    if (e.type === "checklist") {   // frosted card, rows tick in one by one with a drawn check mark
      inner.classList.add("ce-check", "glass", "dark"); inner.append(h("div", { class: "cc-h" }, e.text));
      (e.items || []).forEach((t, i) => {
        const at = (e.times && e.times[i] != null) ? e.times[i] : (e.anim_in?.at || 0) + 0.7 + i * 0.9;
        const ic = iconSvg((e.icons && e.icons[i]) || "check"), tile = h("div", { class: "cc-tile" }, ic.svg); const row = h("div", { class: "cc-row" }, tile, h("span", {}, t)); inner.append(row);
        play(row, [{ opacity: 0, transform: "translateX(-2cqw)" }, { opacity: 1, transform: "none" }], { at, dur: 0.5, ease: "expo" }, "both");
        iconPlay(ic, at + 0.1, play, anims);
      });
    }
    if (e.type === "icon") {
      const ic = iconSvg(e.icon); ic.svg.style.height = "auto"; ic.svg.style.aspectRatio = "1"; ic.svg.style.color = ccol(s.color) || "var(--g-accent)"; if (s.frame) { Object.assign(ic.svg.style, { boxSizing: "border-box", border: "calc(var(--u)*.4) solid currentColor", borderRadius: "20%", padding: "11%", strokeWidth: "2.3" }); } inner.append(ic.svg);
      iconPlay(ic, e.anim_in?.at || 0, play, anims);
      if (e.text) { const cap = h("div", { class: "ic-cap" }, e.text); inner.append(cap); play(cap, [{ opacity: 0, transform: "translateY(.8cqw)" }, { opacity: 1, transform: "none" }], { at: (e.anim_in?.at || 0) + 0.35, dur: 0.5, ease: "out" }, "both"); }
    }
    if (e.type === "tile") {   // icon + title + line in one frosted card
      inner.classList.add("ce-tile", "glass", "dark"); const ic = iconSvg(e.icon);
      inner.append(h("div", { class: "cc-tile big" }, ic.svg), h("div", { class: "ct-t" }, h("b", {}, e.text), e.label ? h("span", {}, e.label) : null));
      iconPlay(ic, (e.anim_in?.at || 0) + 0.25, play, anims);
    }
    if (e.type === "stat") {
      const plain = s.bg === "transparent"; inner.classList.add("ce-stat"); if (plain) inner.classList.add("plain"); else inner.classList.add("glass", "dark");
      const b = h("b", {}, e.text), sp = h("span", {}, e.label || ""); if (s.size) b.style.fontSize = `calc(var(--u)*${(s.size * (g.speaker === "full" ? 0.6 : 0.8)).toFixed(2)})`; inner.append(b, sp);
      const m = e.text.match(/^(\D*)([\d.,]+)(.*)$/); if (m) texts.push({ el: b, kind: "count", pre: m[1], num: parseFloat(m[2].replace(/,/g, "")), dec: (m[2].split(".")[1] || "").length, comma: m[2].includes(","), post: m[3], at: (e.anim_in?.at || 0) + 0.2, dur: 1 });
    }
    if (e.type === "bar") {
      const fill = h("div", { class: "ce-fill" }); fill.style.background = ccol(s.bg) || "var(--g-accent)"; fill.style.width = (e.value || 0) + "%";
      inner.append(e.text ? h("div", { class: "ce-barlabel" }, e.text) : null, h("div", { class: "ce-track" }, fill));
      play(fill, [{ width: "0%" }, { width: (e.value || 0) + "%" }], { at: e.anim_in?.at || 0, dur: e.anim_in?.dur || 1, ease: e.anim_in?.ease || "out" }, "both");
    }
    if (e.type === "line") st.borderTop = "1px solid " + (ccol(s.color) || "var(--g-line)");
    box.append(inner); root.append(box);
    const ai = e.anim_in || { name: "none" }, ao = e.anim_out || { name: "none" };
    if (ai.name === "typewriter") texts.push({ el: inner, full: e.text, at: ai.at, dur: ai.dur, kind: "type" });
    else if (ai.name === "count") { const m = e.text.match(/^(\D*)([\d.,]+)(.*)$/); if (m) texts.push({ el: inner, kind: "count", pre: m[1], num: parseFloat(m[2].replace(/,/g, "")), dec: (m[2].split(".")[1] || "").length, comma: m[2].includes(","), post: m[3], at: ai.at, dur: ai.dur }); else inner.textContent = e.text; }
    else if (split) { const fr = ai.name === "words" ? KF_IN["zoom-blur"].map((k) => ({ ...k, transform: k.transform === "none" ? "none" : "translateY(2.5cqw) scale(1.12)" })) : mv("translateY(2cqw)", 0, 1); targets.forEach((t, i) => play(t, fr, { ...ai, dur: ai.dur, at: ai.at + i * (ai.stagger || (ai.name === "chars" ? 0.03 : 0.1)) }, "both")); }
    else if (KF_IN[ai.name] && e.type !== "bar") targets.forEach((t, i) => play(t, KF_IN[ai.name], { ...ai, at: ai.at + i * (ai.stagger || 0) }, "both"));
    if (KF_OUT[ao.name]) { const at = ao.at < 0 ? Math.max(0, (sceneDur || 4) - ao.dur) : ao.at; targets.forEach((t) => play(t, KF_OUT[ao.name], { ...ao, at }, "forwards")); }
    if (e.loop && e.loop !== "none") { const an = inner.animate(LOOP_KF[e.loop], { duration: 2600, iterations: Infinity, easing: "ease-in-out" }); an.pause(); anims.push(an); }
  }
  const fmt = (t, v) => { const n = t.dec ? v.toFixed(t.dec) : String(Math.round(v)); return t.pre + (t.comma ? n.replace(/\B(?=(\d{3})+(?!\d))/g, ",") : n) + t.post; };
  const tick = (t) => { for (const x of texts) { const p = Math.min(1, Math.max(0, (t - x.at) / x.dur)); x.el.textContent = x.kind === "type" ? x.full.slice(0, Math.round(x.full.length * p)) : fmt(x, x.num * (1 - Math.pow(1 - p, 3))); } };
  return { el: root, anims, tick, effects: sp.effects };
}
// effects on the speaker video itself: push-in, shake, flash, dim, blur (synced to the scene time like the rest)
function speakerFx(video, effects, layer) {
  const out = [];
  for (const f of effects) {
    const o = { delay: f.at * 1000, duration: f.dur * 1000, fill: "both", easing: CE.inout };
    let an = null, a = f.amount;
    if (f.type === "zoom") { video.style.transformOrigin = f.origin === "top" ? "50% 0%" : f.origin === "bottom" ? "50% 100%" : ""; an = video.animate([{ scale: f.from || 1 }, { scale: a > 0 ? a : 1.1 }], o); }
    else if (f.type === "shake") an = video.animate([0, 1, 2, 3, 4, 5, 6, 0].map((i) => ({ translate: `${i % 2 ? a : -a}px ${i % 3 ? a / 2 : 0}px` })), { ...o, easing: "linear" });
    else if (f.type === "pan") an = video.animate([{ translate: "0 0" }, { translate: `${a}% 0` }], o);
    else if (f.type === "punch") an = video.animate([{ scale: 1 }, { scale: a > 0 ? a : 1.08, offset: 0.3 }, { scale: 1 }], { ...o, easing: "ease-out" });
    else if (f.type === "dim") an = video.animate([{ filter: "brightness(1)" }, { filter: `brightness(${1 - Math.min(a, 1)})` }], o);
    else if (f.type === "blur") an = video.animate([{ filter: "blur(0)" }, { filter: `blur(${a}px)` }], o);
    else if (f.type === "flash") { const d = h("div", { class: "ce-flash" }); layer.append(d); an = d.animate([{ opacity: 0 }, { opacity: 0.85, offset: 0.2 }, { opacity: 0 }], { ...o, easing: "ease-out" }); }
    if (an) { an.pause(); out.push(an); }
  }
  return out;
}

// ---- automatic number cards: when the speaker says a figure, a frosted card pops up and counts to it ----
const NUMW = { eleven: 11, twelve: 12, thirteen: 13, fourteen: 14, sixteen: 16, seventeen: 17, eighteen: 18, nineteen: 19, forty: 40, sixty: 60, seventy: 70, eighty: 80, ninety: 90, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, fifteen: 15, twenty: 20, thirty: 30, fifty: 50, hundred: 100, thousand: 1000 };
function numberCards(words, layer, relT = (t) => t) {
  const found = [], clean = (w) => (w?.t || "").replace(/[.,!?;:]+$/, "").toLowerCase();
  const readNum = (w) => { const r = (w?.t || "").replace(/[.,!?;:]+$/, ""); if (/^\$?\d[\d,.]*(%|[kKmM]|x|×)?$/.test(r)) return r; const v = NUMW[r.toLowerCase()]; return v && v < 100 ? String(v) : null; };   // "hundred" / "thousand" alone are multipliers, never a figure
  const UNITS = /^(minutes?|days?|hours?|seconds?|weeks?|months?|years?|emails?|videos?|channels?|accounts?|times|followers?|views|likes|posts|ideas|people|users)$/;
  for (let i = 0; i < words.length && found.length < 3; i++) {
    let a = readNum(words[i]); if (!a) continue;
    let j = i + 1, disp = a, ranged = false;
    const wn = (w) => NUMW[(w?.t || "").toLowerCase().replace(/[.,!?;:]+$/, "")];
    if ((wn(words[i]) === 19 || wn(words[i]) === 20) && wn(words[i + 1]) >= 20 && wn(words[i + 1]) % 10 === 0 && !/,$/.test(words[i].t)) { disp = String(wn(words[i])) + String(wn(words[i + 1])); j = i + 2; ranged = true; }   // "twenty twenty" -> 2020
    if (clean(words[j]) === "to" && readNum(words[j + 1])) { disp = a + "–" + readNum(words[j + 1]); j += 2; ranged = true; }                 // "18 to 45"
    else if (/,$/.test(words[i].t) && readNum(words[j])) { disp = a + "–" + readNum(words[j]); j += 1; ranged = true; }                        // "fifteen, twenty"
    else if (/^(hundreds?|thousands?)$/.test(clean(words[j])) && NUMW[words[i].t.toLowerCase().replace(/[.,!?;:]+$/, "")]) { disp = (NUMW[words[i].t.toLowerCase().replace(/[.,!?;:]+$/, "")] * (clean(words[j]).startsWith("hundred") ? 100 : 1000)).toLocaleString("en-US"); j += 1; ranged = true; }   // "one thousand" -> 1,000 (always a figure)
    if (clean(words[j]) === "of") j += 1;   // "one thousand of followers"
    const u = clean(words[j]); let label = "", unitUsed = false;
    if (/^dollars?$/.test(u)) { disp = "$" + disp; unitUsed = true; }
    else if (u === "percent") { disp += "%"; unitUsed = true; }
    else if (u === "times") { disp = "×" + disp; unitUsed = true; }   // "ten times" -> ×10
    else if (UNITS.test(u)) { label = u + (clean(words[j + 1]) === "old" ? " old" : ""); unitUsed = true; }
    const strong = /^\$/.test(a) || /%$/.test(a) || a.replace(/\D/g, "").length > 1;   // a bare "one" / "two" in a sentence is not a figure
    if (!(strong || unitUsed || ranged)) continue;
    if (found.some((f) => relT(words[i].s) - f.t < 3.5)) continue;
    const b = h("b", {}, disp), card = h("div", { class: "numcard" }, b, label ? h("span", {}, label) : null); layer.append(card);
    found.push({ t: relT(words[i].s), disp, card, b }); i = j - 1;
  }
  const m = (d) => d.match(/^(\D*)([\d.,]+)(.*)$/);
  return (t) => { for (const f of found) {
    const on = t >= f.t - 0.05 && t <= f.t + 3.2; f.card.classList.toggle("on", on); const mm = m(f.disp);
    if (mm) { const p = Math.min(1, Math.max(0, (t - f.t) / 0.9)), v = parseFloat(mm[2].replace(/,/g, "")) * (1 - Math.pow(1 - p, 3)), dec = (mm[2].split(".")[1] || "").length; let s = dec ? v.toFixed(dec) : String(Math.round(v)); if (mm[2].includes(",")) s = s.replace(/\B(?=(\d{3})+(?!\d))/g, ","); f.b.textContent = mm[1] + s + mm[3]; }
  } };
}

// Paste / drop a picture or video onto a file slot: hover the slot and press Ctrl+V (or drop a file on it).
let HOVER_SLOT = null;
function slotZone(el, send) {
  const ok = (f) => f && /^(image|video)\//.test(f.type);
  el.addEventListener("mouseenter", () => { HOVER_SLOT = send; el.classList.add("hot"); });
  el.addEventListener("mouseleave", () => { if (HOVER_SLOT === send) HOVER_SLOT = null; el.classList.remove("hot"); });
  el.addEventListener("dragover", (e) => { e.preventDefault(); el.classList.add("hot"); });
  el.addEventListener("dragleave", () => el.classList.remove("hot"));
  el.addEventListener("drop", (e) => { e.preventDefault(); el.classList.remove("hot"); const f = [...(e.dataTransfer?.files || [])].find(ok); if (f) send(f); });
  return el;
}
addEventListener("paste", (e) => {
  if (!HOVER_SLOT || /^(INPUT|TEXTAREA)$/.test(document.activeElement?.tagName)) return;
  const f = [...(e.clipboardData?.files || [])].find((x) => /^(image|video)\//.test(x.type)); if (!f) return;
  e.preventDefault(); const name = f.name && f.name !== "image.png" ? f.name : `pasted-${Date.now()}.${(f.type.split("/")[1] || "png").replace("jpeg", "jpg")}`;
  HOVER_SLOT(new File([f], name, { type: f.type }));
});

// ---- render mode: the renderer container draws ONE scene's overlay at an exact time (transparent background) ----
if (RENDER) {
  let SCENE = null;
  window.__R = {
    async init(pid) { S = await api("/projects/" + pid); if (PORTRAIT) document.body.classList.add("portrait"); await loadGfxLists(); document.documentElement.style.background = "transparent"; document.body.style.background = "transparent"; document.body.classList.add("render"); },
    async scene(i) {
      let e;
      if (i && typeof i === "object" && i.spec) {   // an opening card for a Short: no speaker, only graphics ({dur, spec}); drawn on a solid background by the renderer
        S.clips.__card = { words: [] };
        e = { clip_id: "__card", a: 0, b: -1, t0: 0, t1: i.dur, dur: i.dur, segs: [[0, i.dur]], gfx: { layout: "custom", props: {}, speaker: "hidden", needs: [], assets: {}, note: "", spec: i.spec, transition: null } };
      } else if (i && typeof i === "object") {   // {n: scene index, hide: [element ids]}: the scene without some elements (e.g. the chapter hook when the Short opens with its own title card)
        const e0 = S.timeline[i.n]; e = e0.gfx ? { ...e0, gfx: { ...e0.gfx, spec: { ...e0.gfx.spec, elements: (e0.gfx.spec.elements || []).filter((x) => !(i.hide || []).includes(x.id)) } } } : e0;
      } else e = S.timeline[i];
      const clip = S.clips[e.clip_id], g = e.gfx, style = STYLES.find((s) => s.id === S.graphics?.style_id), auto = style?.params?.auto;
      document.body.replaceChildren();
      const stage = h("div", { class: "pstage" + (PORTRAIT ? " vert" : ""), dataset: { sp: g ? g.speaker : "full", lay: g ? g.layout : "" } }), layer = h("div", { class: "gfxlayer" }); stage.append(layer);
      stage.style.cssText = `position:relative;width:${innerWidth}px;height:${innerHeight}px;background:transparent;border-radius:0;margin:0;min-height:0;box-shadow:none;overflow:hidden`; document.body.append(stage);
      const segs = e.segs?.length ? e.segs : [[e.t0, e.t1]], relT = (ts) => segs.reduce((s, [a, b]) => s + Math.max(0, Math.min(b, ts) - a), 0);
      const all = clip.words.slice(e.a, e.b + 1), words = e.segs?.length ? all.filter((w) => e.segs.some(([s, en]) => w.s >= s - 0.02 && w.e <= en + 0.02)) : all;
      const norm = (s) => s.toLowerCase().replace(/[^\p{L}\p{N}$%]/gu, "");
      const timeOf = (kw, nth = 1) => { const k = norm(kw.split(" ")[0]); let c = 0; for (const w of words) { const n = norm(w.t); if (n === k || (k.length > 3 && n.startsWith(k))) if (++c === nth) return relT(w.s); } return null; };
      const anims = []; let ticks = [], slots = [], effects = [];
      if (g) {
        const r = gfxDom(g, words, e.dur, timeOf); layer.append(r.el); if (PORTRAIT && portraitMode(g.speaker) === "band") Object.assign(r.el.style, { inset: "auto", left: "0", right: "0", top: BAND_Y + "%", height: (100 - BAND_Y) + "%" }); anims.push(...(r.anims || [])); if (r.tick) ticks.push(r.tick);
        if (r.effects?.length) { effects = r.effects; anims.push(...speakerFx(document.createElement("video"), r.effects.filter((f) => f.type === "flash"), layer)); }
        if (g.layout === "custom") for (const el0 of (PORTRAIT ? portraitSpec(resolveSpec(g.spec, timeOf), g.speaker) : resolveSpec(g.spec, timeOf)).elements) { const bandY = PORTRAIT && portraitMode(g.speaker) === "band", el = bandY ? { ...el0, y: BAND_Y + el0.y * (100 - BAND_Y) / 100, h: (el0.h || 0) * (100 - BAND_Y) / 100 } : el0; const a = S.assets?.[g.assets?.[el.slot]]; if (el.type === "image" && a?.kind === "video") slots.push({ asset: g.assets[el.slot], ext: a.ext, speed: a.speed || 1, trim: a.trim_start || 0, x: el.x, y: el.y, w: el.w, h: el.h, at: el.anim_in?.at || 0, fit: el.fit }); }
        layer.querySelectorAll("video").forEach((v) => { v.style.visibility = "hidden"; });   // asset videos are composited by ffmpeg
      }
      if (auto && (!g || g.speaker === "full")) {
        const lay = h("div", { class: "gfx lay-auto" }); layer.append(lay);
        for (const [k2, v2] of Object.entries(gfxTheme())) if (typeof v2 === "string") lay.style.setProperty("--g-" + k2, v2);
        if (auto.numbers && !g?.spec?.no_numbers) ticks.push(numberCards(words, lay, relT));
      }
      await Promise.all([...stage.querySelectorAll("img")].map((im) => im.decode().catch(() => {}))); await document.fonts.ready;
      SCENE = { anims, ticks }; return { dur: e.dur, effects, slots, speaker: g ? g.speaker : "full", transition: g?.transition || null, camera: !!auto?.camera && !(effects || []).some((f) => f.type === "zoom" || f.type === "punch"), active: !!g || !!(auto?.numbers) };
    },
    t(sec) {
      for (const f of SCENE.ticks) f(sec);   // ticks may create elements, so they run before the animations are seeked
      // CSS @keyframes animations (gin, ...) run on the wall clock: pause and seek every animation in the document, not only the collected ones
      for (const a of new Set([...SCENE.anims, ...document.getAnimations()])) { try { a.pause(); a.currentTime = sec * 1000; } catch { /* ignore */ } }
    },
  };
}
