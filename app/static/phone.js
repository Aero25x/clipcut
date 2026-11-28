// Phone uploader: sequential raw uploads, live progress, auto-retry after checking the connection.
const main = document.querySelector("main"), tok = main.dataset.t;
const list = document.getElementById("l"), inp = document.getElementById("f"), banner = document.getElementById("banner");
const hint = document.getElementById("hint"), pl = document.getElementById("pl");
const items = []; let working = false, expired = false;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function ping() {
  try {
    const c = new AbortController(); const t = setTimeout(() => c.abort(), 2500);
    const r = await fetch(`/u/${tok}/ping`, { cache: "no-store", signal: c.signal }); clearTimeout(t);
    const j = await r.json(); if (!j.ok) expired = true; return j.ok;
  } catch { return false; }
}
setInterval(ping, 3000);

function row(f) {
  const li = document.createElement("li"), name = document.createElement("span"), st = document.createElement("small"), bar = document.createElement("i"), fill = document.createElement("b");
  name.className = "n"; name.textContent = f.name; bar.append(fill); li.append(name, st, bar);
  list.append(li); return { li, st, fill };
}
function set(it, cls, text, pct) {
  it.ui.li.className = cls; it.ui.st.textContent = text; if (pct != null) it.ui.fill.style.width = pct + "%";
}
function summary() {
  const done = items.filter((i) => i.state === "done").length, bad = items.filter((i) => i.state === "fail").length;
  const left = items.length - done - bad;
  if (items.length && !left && !bad) {
    banner.hidden = false; banner.className = "banner ok";
    banner.replaceChildren(Object.assign(document.createElement("div"), { className: "check" }),
      Object.assign(document.createElement("b"), { textContent: `All ${done} video${done > 1 ? "s" : ""} uploaded` }),
      Object.assign(document.createElement("span"), { textContent: "You can close this page. They are on your computer now." }));
    hint.textContent = "Want to send more? Choose again."; if (navigator.vibrate) navigator.vibrate(120);
  } else if (items.length && !left && bad) {
    banner.hidden = false; banner.className = "banner warn"; banner.textContent = `${done} uploaded, ${bad} could not be sent (unsupported file).`;
  } else if (items.length) {
    banner.hidden = false; banner.className = "banner"; banner.textContent = `Uploading ${done + 1} of ${items.length}…`;
  }
}

function send(it) {
  return new Promise((resolve) => {
    const x = new XMLHttpRequest(); x.open("PUT", `/u/${tok}/file`);
    x.setRequestHeader("X-File-Name", encodeURIComponent(it.file.name));
    x.setRequestHeader("X-Upload-Id", it.id); x.setRequestHeader("X-Last-Modified", String(it.file.lastModified || ""));
    x.upload.onprogress = (e) => e.lengthComputable && set(it, "up", `${Math.round((e.loaded / e.total) * 100)}%`, (e.loaded / e.total) * 100);
    x.onload = () => resolve(x.status);
    x.onerror = x.ontimeout = x.onabort = () => resolve(0);
    x.send(it.file);
  });
}

async function work() {
  if (working) return; working = true;
  try { if (navigator.wakeLock) await navigator.wakeLock.request("screen"); } catch {}
  for (const it of items) {
    while (it.state !== "done" && it.state !== "fail") {
      set(it, "up", "0%", 0); summary();
      const s = await send(it);
      if (s >= 200 && s < 300) { it.state = "done"; set(it, "ok", "✓", 100); }
      else if (s === 400 || s === 413) { it.state = "fail"; set(it, "bad", s === 413 ? "too large" : "not a video", 0); }
      else if (s === 404) { expired = true; it.state = "fail"; set(it, "bad", "link expired", 0); }
      else {  // network trouble: wait for the server, then retry automatically in 3 s
        set(it, "retry", "connection lost", 100);
        while (!(await ping()) && !expired) { set(it, "retry", "waiting for connection…", 100); await sleep(3000); }
        if (expired) { it.state = "fail"; set(it, "bad", "link expired", 0); break; }
        for (let n = 3; n > 0; n--) { set(it, "retry", `retrying in ${n}…`, 100); await sleep(1000); }
      }
    }
    summary();
  }
  working = false; summary();
}

inp.addEventListener("change", () => {
  for (const file of inp.files) {
    const id = [file.name, file.size, file.lastModified].join("-").replace(/[^\w-]/g, "_").slice(0, 60);
    if (items.some((i) => i.id === id && i.state !== "fail")) continue;
    const it = { file, id, state: "wait", ui: row(file) }; set(it, "wait", "waiting", 0); items.push(it);
  }
  inp.value = ""; pl.textContent = "Add more videos"; summary(); work();
});
