// Editor-only helpers (see ui.css). Not hashed into the render cache; render.html does not load it.
// 1) entrance motion  2) GitHub star badge  3) "AI connected" chip  4) first-run guide (connect your AI in a few steps)
function agentFan(cur, pick) {
  const d = document.createElement("div"); d.className = "afan"; d.setAttribute("role", "tablist");
  d.innerHTML = '<button type="button" class="atile t0" data-i="0" title="Claude" aria-label="Claude"><svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="m4.7144 15.9555 4.7174-2.6471.079-.2307-.079-.1275h-.2307l-.7893-.0486-2.6956-.0729-2.3375-.0971-2.2646-.1214-.5707-.1215-.5343-.7042.0546-.3522.4797-.3218.686.0608 1.5179.1032 2.2767.1578 1.6514.0972 2.4468.255h.3886l.0546-.1579-.1336-.0971-.1032-.0972L6.973 9.8356l-2.55-1.6879-1.3356-.9714-.7225-.4918-.3643-.4614-.1578-1.0078.6557-.7225.8803.0607.2246.0607.8925.686 1.9064 1.4754 2.4893 1.8336.3643.3035.1457-.1032.0182-.0728-.164-.2733-1.3539-2.4467-1.445-2.4893-.6435-1.032-.17-.6194c-.0607-.255-.1032-.4674-.1032-.7285L6.287.1335 6.6997 0l.9957.1336.419.3642.6192 1.4147 1.0018 2.2282 1.5543 3.0296.4553.8985.2429.8318.091.255h.1579v-.1457l.1275-1.706.2368-2.0947.2307-2.6957.0789-.7589.3764-.9107.7468-.4918.5828.2793.4797.686-.0668.4433-.2853 1.8517-.5586 2.9021-.3643 1.9429h.2125l.2429-.2429.9835-1.3053 1.6514-2.0643.7286-.8196.85-.9046.5464-.4311h1.0321l.759 1.1293-.34 1.1657-1.0625 1.3478-.8804 1.1414-1.2628 1.7-.7893 1.36.0729.1093.1882-.0183 2.8535-.607 1.5421-.2794 1.8396-.3157.8318.3886.091.3946-.3278.8075-1.967.4857-2.3072.4614-3.4364.8136-.0425.0304.0486.0607 1.5482.1457.6618.0364h1.621l3.0175.2247.7892.522.4736.6376-.079.4857-1.2142.6193-1.6393-.3886-3.825-.9107-1.3113-.3279h-.1822v.1093l1.0929 1.0686 2.0035 1.8092 2.5075 2.3314.1275.5768-.3218.4554-.34-.0486-2.2039-1.6575-.85-.7468-1.9246-1.621h-.1275v.17l.4432.6496 2.3436 3.5214.1214 1.0807-.17.3521-.6071.2125-.6679-.1214-1.3721-1.9246L14.38 17.959l-1.1414-1.9428-.1397.079-.674 7.2552-.3156.3703-.7286.2793-.6071-.4614-.3218-.7468.3218-1.4753.3886-1.9246.3157-1.53.2853-1.9004.17-.6314-.0121-.0425-.1397.0182-1.4328 1.9672-2.1796 2.9446-1.7243 1.8456-.4128.164-.7164-.3704.0667-.6618.4008-.5889 2.386-3.0357 1.4389-1.882.929-1.0868-.0062-.1579h-.0546l-6.3385 4.1164-1.1293.1457-.4857-.4554.0608-.7467.2307-.2429 1.9064-1.3114Z"/></svg></button><button type="button" class="atile t1" data-i="1" title="Cursor" aria-label="Cursor"><svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M11.503.131 1.891 5.678a.84.84 0 0 0-.42.726v11.188c0 .3.162.575.42.724l9.609 5.55a1 1 0 0 0 .998 0l9.61-5.55a.84.84 0 0 0 .42-.724V6.404a.84.84 0 0 0-.42-.726L12.497.131a1.01 1.01 0 0 0-.996 0M2.657 6.338h18.55c.263 0 .43.287.297.515L12.23 22.918c-.062.107-.229.064-.229-.06V12.335a.59.59 0 0 0-.295-.51l-9.11-5.257c-.109-.063-.064-.23.061-.23"/></svg></button><button type="button" class="atile t2" data-i="2" title="Codex (OpenAI)" aria-label="Codex (OpenAI)"><svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M22.2819 9.8211a5.9847 5.9847 0 0 0-.5157-4.9108 6.0462 6.0462 0 0 0-6.5098-2.9A6.0651 6.0651 0 0 0 4.9807 4.1818a5.9847 5.9847 0 0 0-3.9977 2.9 6.0462 6.0462 0 0 0 .7427 7.0966 5.98 5.98 0 0 0 .511 4.9107 6.051 6.051 0 0 0 6.5146 2.9001A5.9847 5.9847 0 0 0 13.2599 24a6.0557 6.0557 0 0 0 5.7718-4.2058 5.9894 5.9894 0 0 0 3.9977-2.9001 6.0557 6.0557 0 0 0-.7475-7.0729zm-9.022 12.6081a4.4755 4.4755 0 0 1-2.8764-1.0408l.1419-.0804 4.7783-2.7582a.7948.7948 0 0 0 .3927-.6813v-6.7369l2.02 1.1686a.071.071 0 0 1 .038.052v5.5826a4.504 4.504 0 0 1-4.4945 4.4944zm-9.6607-4.1254a4.4708 4.4708 0 0 1-.5346-3.0137l.142.0852 4.783 2.7582a.7712.7712 0 0 0 .7806 0l5.8428-3.3685v2.3324a.0804.0804 0 0 1-.0332.0615L9.74 19.9502a4.4992 4.4992 0 0 1-6.1408-1.6464zM2.3408 7.8956a4.485 4.485 0 0 1 2.3655-1.9728V11.6a.7664.7664 0 0 0 .3879.6765l5.8144 3.3543-2.0201 1.1685a.0757.0757 0 0 1-.071 0l-4.8303-2.7865A4.504 4.504 0 0 1 2.3408 7.872zm16.5963 3.8558L13.1038 8.364 15.1192 7.2a.0757.0757 0 0 1 .071 0l4.8303 2.7913a4.4944 4.4944 0 0 1-.6765 8.1042v-5.6772a.79.79 0 0 0-.407-.667zm2.0107-3.0231l-.142-.0852-4.7735-2.7818a.7759.7759 0 0 0-.7854 0L9.409 9.2297V6.8974a.0662.0662 0 0 1 .0284-.0615l4.8303-2.7866a4.4992 4.4992 0 0 1 6.6802 4.66zM8.3065 12.863l-2.02-1.1638a.0804.0804 0 0 1-.038-.0567V6.0742a4.4992 4.4992 0 0 1 7.3757-3.4537l-.142.0805L8.704 5.459a.7948.7948 0 0 0-.3927.6813zm1.0976-2.3654l2.602-1.4998 2.6069 1.4998v2.9994l-2.5974 1.4997-2.6067-1.4997Z"/></svg></button><button type="button" class="atile t3" data-i="3" title="Gemini" aria-label="Gemini"><svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M11.04 19.32Q12 21.51 12 24q0-2.49.93-4.68.96-2.19 2.58-3.81t3.81-2.55Q21.51 12 24 12q-2.49 0-4.68-.93a12.3 12.3 0 0 1-3.81-2.58 12.3 12.3 0 0 1-2.58-3.81Q12 2.49 12 0q0 2.49-.96 4.68-.93 2.19-2.55 3.81a12.3 12.3 0 0 1-3.81 2.58Q2.49 12 0 12q2.49 0 4.68.96 2.19.93 3.81 2.55t2.55 3.81"/></svg></button><button type="button" class="atile t4" data-i="4" title="Windsurf" aria-label="Windsurf"><svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M23.55 5.067c-1.2038-.002-2.1806.973-2.1806 2.1765v4.8676c0 .972-.8035 1.7594-1.7597 1.7594-.568 0-1.1352-.286-1.4718-.7659l-4.9713-7.1003c-.4125-.5896-1.0837-.941-1.8103-.941-1.1334 0-2.1533.9635-2.1533 2.153v4.8957c0 .972-.7969 1.7594-1.7596 1.7594-.57 0-1.1363-.286-1.4728-.7658L.4076 5.1598C.2822 4.9798 0 5.0688 0 5.2882v4.2452c0 .2147.0656.4228.1884.599l5.4748 7.8183c.3234.462.8006.8052 1.3509.9298 1.3771.313 2.6446-.747 2.6446-2.0977v-4.893c0-.972.7875-1.7593 1.7596-1.7593h.003a1.798 1.798 0 0 1 1.4718.7658l4.9723 7.0994c.4135.5905 1.05.941 1.8093.941 1.1587 0 2.1515-.9645 2.1515-2.153v-4.8948c0-.972.7875-1.7594 1.7596-1.7594h.194a.22.22 0 0 0 .2204-.2202v-4.622a.22.22 0 0 0-.2203-.2203Z"/></svg></button>'; 
  const mark = (n) => d.querySelectorAll(".atile").forEach((b) => { b.classList.toggle("on", +b.dataset.i === n); b.setAttribute("aria-selected", String(+b.dataset.i === n)); b.setAttribute("role", "tab"); });
  mark(cur); d.addEventListener("click", (e) => { const b = e.target.closest(".atile"); if (!b) return; mark(+b.dataset.i); pick(+b.dataset.i); });
  return d;
}
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const h = (tag, attrs = {}, ...kids) => {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) { if (k === "class") e.className = v; else if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else if (v !== false && v != null) e.setAttribute(k, v); }
    e.append(...kids.flat().filter((x) => x != null && x !== false));
    return e;
  };
  const store = {
    get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
    set: (k, v) => { try { localStorage.setItem(k, v); } catch {} },
  };
  const get = async (u) => { const r = await fetch("/api" + u); if (!r.ok) throw new Error(r.status); return r.json(); };
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const app = $("#app");
  if (!app) return;

  // ---------- 1) motion ----------
  if (!reduce) {
    // entrance plays AFTER the new page is in the DOM (the heavy editor build blocks the thread; starting the animation before it would stutter)
    let t, pending = false, guardT;
    const play = () => { pending = false; clearTimeout(guardT); document.body.classList.remove("nav"); requestAnimationFrame(() => { app.classList.add("enter"); clearTimeout(t); t = setTimeout(() => app.classList.remove("enter"), 1100); }); };
    new MutationObserver(() => { if (pending) play(); }).observe(app, { childList: true });
    const nav = () => { pending = true; app.classList.remove("enter"); document.body.classList.add("nav"); clearTimeout(guardT); guardT = setTimeout(play, 4000); };
    play();
    addEventListener("hashchange", nav);
    addEventListener("pointermove", (e) => {   // spotlight on project cards follows the pointer
      const c = e.target.closest?.(".pcard");
      if (!c) return;
      const r = c.getBoundingClientRect();
      c.style.setProperty("--mx", e.clientX - r.left + "px");
      c.style.setProperty("--my", e.clientY - r.top + "px");
    }, { passive: true });
  }

  // ---------- 2) GitHub stars (the server fetches the count: the page's CSP blocks other hosts) ----------
  const countUp = (el, n) => {
    if (reduce || n < 2) { el.textContent = n.toLocaleString("en"); return; }
    const t0 = performance.now();
    const step = (t) => { const k = Math.min(1, (t - t0) / 900); el.textContent = Math.round(n * (1 - Math.pow(1 - k, 3))).toLocaleString("en"); if (k < 1) requestAnimationFrame(step); };
    requestAnimationFrame(step);
  };
  get("/github-stars").then((d) => {
    if (!d.repo) return;
    const a = $("#gh"); a.href = "https://github.com/" + d.repo; a.hidden = false;
    a.title = "Star Clipcut on GitHub";
    if (typeof d.stars === "number") countUp($("#ghn"), d.stars); else $(".ghstar", a).hidden = true;
  }).catch(() => {});

  // ---------- 3) AI connection ----------
  let agent = null;
  const pollAgent = async () => {
    try { agent = await get("/agent"); } catch { return; }
    const c = $("#aistat");
    const label = { listening: "AI · listening", working: "AI · working…", idle: "AI · not listening", offline: "AI · not connected" }[agent.state] || "AI · not connected";
    c.textContent = label;
    c.classList.toggle("ok", agent.state === "listening" || agent.state === "working");
    c.classList.toggle("busy", agent.state === "working");
    c.classList.toggle("warn", agent.state === "idle" || agent.state === "offline");
    c.title = { listening: "Your AI is waiting for your requests. Press any AI button on the site.", working: "Your AI is working on your request.",
      idle: "Your AI is connected but not in worker mode. Click to copy the one-time prompt.", offline: "Click to connect your AI agent." }[agent.state] || "";
    // the user pressed an AI button, but nobody is going to pick it up: say so, with the fix right there
    const b = $("#aibanner"), need = agent.open_requests > 0 && (agent.state === "idle" || agent.state === "offline");
    b.hidden = !need;
    if (need) {
      $(".aib-text", b).textContent = agent.state === "offline"
        ? `${agent.open_requests} request${agent.open_requests > 1 ? "s are" : " is"} waiting, but no AI agent is connected.`
        : `${agent.open_requests} request${agent.open_requests > 1 ? "s are" : " is"} waiting. Your AI is connected but not in worker mode: paste the prompt into it once.`;
      $(".aib-copy", b).hidden = agent.state === "offline";
      $(".aib-open", b).textContent = agent.state === "offline" ? "Connect my AI" : "How it works";
    }
    document.dispatchEvent(new CustomEvent("clipcut:agent", { detail: agent }));
  };
  pollAgent();
  document.addEventListener("clipcut:asked", () => setTimeout(pollAgent, 400));
  setInterval(() => { if (!document.hidden) pollAgent(); }, 5000);

  // ---------- 3b) live "your AI is doing this" strip ----------
  const KIND = { graphics: "Graphics", schedule: "Scheduling", short_suggestion: "Shorts ideas", autopilot: "Autopilot", style_reference: "Style study" };
  const work = h("div", { id: "aiwork", class: "aiwork", role: "status", "aria-live": "polite", hidden: true },
    h("span", { class: "aiw-orb" }), h("span", { class: "aiw-body" }, h("b", { class: "aiw-t" }), h("small", { class: "aiw-s" })), h("span", { class: "aiw-time mono" }));
  $("#aibanner")?.after(work);
  let wState = "off", wStart = 0, wDoneT, lastKinds = [];
  const fmt = (sec) => `${Math.floor(sec / 60)}:${String(Math.floor(sec % 60)).padStart(2, "0")}`;
  const setWork = (mode, title, sub) => {
    const was = !work.hidden;
    work.hidden = false; work.dataset.mode = mode;
    $(".aiw-t", work).textContent = title; $(".aiw-s", work).textContent = sub || "";
    if (!was) { work.classList.remove("in"); void work.offsetWidth; work.classList.add("in"); }
  };
  const hideWork = () => { if (work.hidden) return; work.classList.add("out"); setTimeout(() => { work.hidden = true; work.classList.remove("out", "in"); }, 260); };
  document.addEventListener("clipcut:agent", (ev) => {
    const a = ev.detail, act = a.active || [], live = act.length && (a.state === "listening" || a.state === "working");
    if (live) {
      clearTimeout(wDoneT);
      const first = act[0], t0 = first.at || Date.now() / 1000;
      if (wState !== "live") wStart = t0;
      wState = "live"; lastKinds = act.map((r) => KIND[r.kind] || r.kind);
      const busy = !!first.msg;
      setWork(busy ? "busy" : "queued", busy ? `Your AI is working: ${KIND[first.kind] || first.kind}` : `Sent to your AI: ${KIND[first.kind] || first.kind}`,
        busy ? first.msg : (act.length > 1 ? `${act.length} requests in the queue · ` : "") + "it picks this up in a moment");
    } else if (wState === "live" && !act.length) {
      wState = "done"; setWork("done", `Your AI finished: ${lastKinds[0] || "request"}`, "the page updates by itself");
      wDoneT = setTimeout(() => { wState = "off"; hideWork(); }, 3500);
    } else if (wState === "off") hideWork();
  });
  setInterval(() => { if (wState === "live") $(".aiw-time", work).textContent = fmt(Math.max(0, Date.now() / 1000 - wStart)); else if (wState !== "done") $(".aiw-time", work).textContent = ""; }, 500);
  // the instant a button asks the AI for something, show it (do not wait for the next poll)
  document.addEventListener("clipcut:asked", () => { if (wState === "off") { wState = "live"; wStart = Date.now() / 1000; setWork("queued", "Sent to your AI", "it picks this up in a moment"); } });

  // ---------- 3c) every dialog closes as smoothly as it opens ----------
  if (!reduce && window.HTMLDialogElement) {
    const realClose = HTMLDialogElement.prototype.close;
    HTMLDialogElement.prototype.close = function (rv) {
      if (!this.open || this.classList.contains("closing")) return realClose.call(this, rv);
      const d = this; d.classList.add("closing");
      let done = false;
      const fin = () => { if (done) return; done = true; d.classList.remove("closing"); realClose.call(d, rv); };
      d.addEventListener("animationend", (e) => { if (e.target === d) fin(); }, { once: true });
      setTimeout(fin, 320);
    };
    document.addEventListener("cancel", (e) => { if (e.target instanceof HTMLDialogElement) { e.preventDefault(); e.target.close(); } }, true);   // Esc
  }

  // ---------- 3d) button feedback: a ripple from the pointer on every button ----------
  if (!reduce) document.addEventListener("pointerdown", (e) => {
    const b = e.target.closest?.("button:not(:disabled), .btn, a.chip");
    if (!b || b.closest(".afan,.tblk,.gdot")) return;
    const r = b.getBoundingClientRect(), s = document.createElement("i"), d = Math.max(r.width, r.height) * 2.2;
    s.className = "rip"; s.style.setProperty("--d", d + "px"); s.style.left = e.clientX - r.left - d / 2 + "px"; s.style.top = e.clientY - r.top - d / 2 + "px";
    if (getComputedStyle(b).position === "static") b.style.position = "relative";
    b.classList.add("ripc"); b.append(s); setTimeout(() => s.remove(), 600);
  }, { passive: true });

  // ---------- 4) guide ----------
  const PROMPT = "Use the clipcut MCP in worker mode: call wait_for_request, do every request it returns completely, call resolve_request, then call wait_for_request again. Never stop until I say stop.";
  const copy = async (text, btn) => {
    try { await navigator.clipboard.writeText(text); } catch {
      const t = h("textarea", { class: "offscreen", "aria-hidden": "true" }); t.value = text; document.body.append(t); t.select(); try { document.execCommand("copy"); } catch {} t.remove();
    }
    const old = btn.textContent; btn.textContent = "Copied ✓"; btn.classList.add("done"); setTimeout(() => { btn.textContent = old; btn.classList.remove("done"); }, 1600);
  };
  const code = (text) => h("div", { class: "gcode" }, h("pre", {}, h("code", {}, text)), h("button", { type: "button", class: "sm gcopy", onclick: (e) => copy(text, e.currentTarget) }, "Copy"));
  const pill = () => { const p = h("div", { class: "gpill", role: "status", "aria-live": "polite" }, h("i"), h("span", {})); return p; };
  const setPill = (p, on, text) => { p.classList.toggle("on", on); $("span", p).textContent = text; };

  let dlg, step = 0, tab = 0, dir = 1;
  const STEPS = ["Welcome", "Connect your AI", "Voice", "First video"];

  const body = () => {
    if (step === 0) return [
      h("h2", {}, "Cut the takes. ", h("mark", {}, "AI does the rest.")),
      h("p", { class: "gsub" }, "Clipcut turns raw clips into a finished video. You never edit a timeline: you drop clips in and your AI agent does the work."),
      h("ol", { class: "gflow" },
        h("li", {}, h("b", {}, "Drop in clips"), h("small", {}, "from your computer or straight from your phone")),
        h("li", {}, h("b", {}, "AI picks the best takes"), h("small", {}, "speech-to-text matches your script to every take")),
        h("li", {}, h("b", {}, "AI adds graphics, Shorts and a YouTube text"), h("small", {}, "one Autopilot button, you only approve")),
        h("li", {}, h("b", {}, "You trim by selecting text"), h("small", {}, "nothing is ever deleted, every change has Undo"))),
    ];
    if (step === 1) {
      const a = agent;
      const pc = pill(); setPill(pc, !!a?.connected, a?.connected ? "AI connected" : "Waiting for your AI…");
      dlg._pill = pc;
      const J = (() => { try { return JSON.stringify(JSON.parse(a.json)); } catch { return a?.json || "…"; } })(), later = (t) => h("p", { class: "gsub" }, t);
      const tabs = [
        ["Claude Code", [later("1. Run this once in a terminal:"), code(a?.claude_code || "…"), later("2. Open Claude Code and paste this once. After that you only work on this site:"), code(PROMPT)]],
        ["Cursor", [later("1. Open Cursor Settings → MCP → Add new server and paste (or put it in .cursor/mcp.json):"), code(J), later("2. In Cursor chat paste this once. After that you only work on this site:"), code(PROMPT)]],
        ["Codex", [later("1. Run this once in a terminal:"), code(a?.codex || "…"), later("2. Open Codex and paste this once. After that you only work on this site:"), code(PROMPT)]],
        ["Gemini CLI", [later("1. Add this to ~/.gemini/settings.json:"), code(J), later("2. Open Gemini and paste this once. After that you only work on this site:"), code(PROMPT)]],
        ["Windsurf", [later("1. Add this to ~/.codeium/windsurf/mcp_config.json (Cascade → MCP):"), code(J), later("2. In Cascade paste this once. After that you only work on this site:"), code(PROMPT)]],
      ];
      const fan = agentFan(tab, (i) => { tab = i; const bd = dlg.querySelector(".gtabbody"); if (bd) { bd.replaceChildren(...tabs[i][1]); dlg.querySelector(".gagent").textContent = tabs[i][0]; } });
      const any = later("Any other app with MCP support: add the same server to its mcpServers settings, then paste the prompt once.");
      return [
        fan,
        h("h2", {}, "Connect your AI agent"),
        h("p", { class: "gsub" }, "Clipcut has no built-in model. Your own agent (Claude or any MCP client) does the editing through a secure local connection. Nothing leaves this computer except what your agent itself sends."),
        h("div", { class: "gagent" }, tabs[tab][0]),
        h("div", { class: "gtabbody" }, tabs[tab][1]),
        any,
        a && !a.path_known ? h("p", { class: "ghint warn" }, "Start Clipcut with ./run so this shows your exact folder path instead of /ABS/PATH.") : null,
        pc,
      ];
    }
    if (step === 2) {
      const pc = pill(); dlg._stt = pc;
      get("/health").then((d) => { const s = d.stt || {}; setPill(pc, !!(s.enabled && s.ready), s.enabled ? (s.ready ? `Voice detection ready · ${s.provider}` : `Voice detection (${s.provider}) needs setup`) : "Voice detection is off"); }).catch(() => setPill(pc, false, "Could not read the status"));
      return [
        h("h2", {}, "Voice detection"),
        h("p", { class: "gsub" }, "Speech-to-text gives every word a timestamp, so you can trim a take by selecting text. Pick one:"),
        h("ul", { class: "gopts" },
          h("li", {}, h("b", {}, "Local"), h("small", {}, "free and private, slower. Start with ", h("code", {}, "WITH_WHISPER=1 ./run"), ".")),
          h("li", {}, h("b", {}, "OpenRouter"), h("small", {}, "fast, 7 clips at once. Put ", h("code", {}, "OPENROUTER_API_KEY"), " in ", h("code", {}, ".env"), " (audio is uploaded).")),
          h("li", {}, h("b", {}, "ElevenLabs Scribe"), h("small", {}, "set ", h("code", {}, "STT_PROVIDER=elevenlabs"), " and ", h("code", {}, "ELEVENLABS_API_KEY"), "."))),
        pc,
        h("p", { class: "ghint" }, "You can skip this now and switch later by clicking the “Voice detection” chip at the top."),
      ];
    }
    return [
      h("h2", {}, "Make your first video"),
      h("ol", { class: "gflow" },
        h("li", {}, h("b", {}, "Create a project"), h("small", {}, "pick where you will publish it: YouTube, Shorts, square…")),
        h("li", {}, h("b", {}, "Drop in your clips and the script"), h("small", {}, "the script is optional, any text works")),
        h("li", {}, h("b", {}, "Press “Autopilot” and tell your AI to work"), h("small", {}, "it picks takes, adds graphics and prepares Shorts. You approve the result."))),
      h("p", { class: "gsub" }, "Paste this into your AI agent once per session. After that you never type in a terminal: every AI button on this site reaches the agent."), code(PROMPT),
      h("p", { class: "ghint" }, "Reopen this guide any time with the ? button at the top."),
    ];
  };

  const paint = (animate = 1) => {
    const main = $(".gmain", dlg);
    const h0 = animate && dlg.open ? dlg.getBoundingClientRect().height : 0;
    main.replaceChildren(...body().filter((x) => x != null && x !== false));
    if (animate && !reduce) { main.classList.remove("slide-l", "slide-r"); void main.offsetWidth; main.classList.add(dir > 0 ? "slide-r" : "slide-l"); }
    $(".gdots", dlg).replaceChildren(...STEPS.map((n, i) => h("button", { type: "button", class: "gdot" + (i === step ? " on" : i < step ? " past" : ""), "aria-label": `Step ${i + 1}: ${n}`, "aria-current": i === step ? "step" : null, onclick: () => go(i) }, String(i + 1))));
    const last = step === STEPS.length - 1;
    $(".gback", dlg).hidden = step === 0;
    const nx = $(".gnext", dlg); nx.textContent = last ? "Create my first project →" : "Next →";
    $(".gskip", dlg).hidden = last;
    if (dlg._pill && agent) setPill(dlg._pill, agent.connected, agent.connected ? "AI connected ✓" : "Waiting for your AI…");
    // steps differ in height: morph the window to the new height instead of snapping (the footer used to jump)
    if (h0 && !reduce && dlg.animate) {
      const h1 = dlg.getBoundingClientRect().height;
      if (Math.abs(h1 - h0) > 2) { dlg.style.overflow = "hidden"; dlg.animate({ height: [h0 + "px", h1 + "px"] }, { duration: 380, easing: "cubic-bezier(.2,.9,.2,1)" }).finished.catch(() => {}).finally(() => { dlg.style.overflow = ""; }); }
    }
  };
  const go = (i) => { dir = i >= step ? 1 : -1; step = Math.max(0, Math.min(STEPS.length - 1, i)); paint(); };
  const close = () => { store.set("clipcut.guided", "1"); dlg.close(); };
  const open = (at = 0) => {
    if (!dlg) {
      dlg = h("dialog", { class: "guide", "aria-label": "Quick start guide" },
        h("div", { class: "gdots", role: "group" }),
        h("div", { class: "gmain" }),
        h("div", { class: "gfoot" },
          h("button", { type: "button", class: "gskip ghost", onclick: close }, "Skip"),
          h("span", { class: "grow" }),
          h("button", { type: "button", class: "gback", onclick: () => go(step - 1) }, "← Back"),
          h("button", { type: "button", class: "primary gnext", onclick: () => { if (step === STEPS.length - 1) { close(); location.hash = "#/"; setTimeout(() => $("#newp")?.showModal?.(), 150); } else go(step + 1); } }, "Next →")));
      dlg.addEventListener("close", () => store.set("clipcut.guided", "1"));
      dlg.addEventListener("click", (e) => { if (e.target === dlg) close(); });
      document.body.append(dlg);
    }
    step = at; dir = 1; paint(0);
    if (!dlg.open) dlg.showModal();
  };
  // live status inside the open guide
  document.addEventListener("clipcut:agent", (e) => {
    if (dlg?.open && step === 1 && dlg._pill) setPill(dlg._pill, e.detail.connected, e.detail.connected ? "AI connected ✓" : "Waiting for your AI…");
  });
  $("#guide").addEventListener("click", () => open(0));
  $("#aistat").addEventListener("click", () => open(1));
  $(".aib-copy").addEventListener("click", (e) => copy(PROMPT, e.currentTarget));
  $(".aib-open").addEventListener("click", () => open(1));
  // keyboard: Ctrl/Cmd+Z undo, Ctrl/Cmd+Shift+Z or Ctrl+Y redo (not while typing)
  addEventListener("keydown", (e) => {
    if (!(e.ctrlKey || e.metaKey) || e.altKey) return;
    const t = e.target, typing = t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName);
    if (typing || document.querySelector("dialog[open]")) return;
    const k = e.key.toLowerCase(), btn = k === "z" && !e.shiftKey ? $("#undoBtn") : (k === "z" && e.shiftKey) || k === "y" ? $("#redoBtn") : null;
    if (btn && !btn.disabled) { e.preventDefault(); btn.click(); }
  });
  // first run: show the guide once, on the home page, when there are no projects yet
  // first visit in this browser: the lesson opens by itself (on any page, with or without projects), once
  if (!store.get("clipcut.guided")) setTimeout(() => { if (!document.querySelector("dialog[open]")) open(0); }, 600);
})();
