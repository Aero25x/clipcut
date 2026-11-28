import hashlib
import json
import os
import re
import shutil
import time
from datetime import datetime
from urllib.parse import unquote
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import arrange as arr
from . import cleanup, graphics, media, production, shorts, stt, store, styleref, tokens, youtube

app = FastAPI(title="Clipcut", docs_url=None, redoc_url=None)
# ONE worker for every heavy job (speech-to-text, thumbnails, previews), run at low CPU priority:
# clips are processed strictly one after another so the PC stays responsive.
POOL = ThreadPoolExecutor(max_workers=1, initializer=lambda: os.nice(15))
POOL2 = POOL
# cloud speech-to-text (OpenRouter / ElevenLabs): up to 7 clips at once, nothing heavy runs on this PC
CLOUD = ThreadPoolExecutor(max_workers=stt.BATCH, initializer=lambda: os.nice(15))


def submit_stt(pid, cid):
    (CLOUD if stt.is_cloud() else POOL).submit(process_clip, pid, cid)
EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".mp3", ".wav", ".m4a", ".aac", ".ogg"}
HOSTS = {"localhost", "127.0.0.1", "[::1]"}
CSP = ("default-src 'self'; img-src 'self' data:; media-src 'self'; style-src 'self'; "
       "script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")


@app.middleware("http")
async def guard(request: Request, call_next):
    host = (request.headers.get("host") or "").rsplit(":", 1)[0] if not request.headers.get("host", "").startswith("[") \
        else "[::1]"
    if host not in HOSTS:  # blocks DNS rebinding
        return JSONResponse({"detail": "bad host"}, 403)
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD") and origin:  # blocks cross-site form posts
        if re.sub(r"^https?://", "", origin).rsplit(":", 1)[0] not in HOSTS:
            return JSONResponse({"detail": "bad origin"}, 403)
    resp = await call_next(request)
    resp.headers["Content-Security-Policy"] = CSP
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    if not request.url.path.startswith(("/api", "/media", "/assets")):   # the app itself: always revalidate, so a rebuild shows up without a hard refresh
        resp.headers["Cache-Control"] = "no-cache"
    return resp


def get_project(pid: str) -> dict:
    try:
        return store.load(pid)
    except (KeyError, ValueError):
        raise HTTPException(404, "project not found")


# Pure hesitation sounds only (never real words like "like", "so", "ну", "este"), matched as a whole token.
# English first; the rest are the common sounds of other languages. Stretched forms ("ummmm") are handled in is_junk_word.
FILLERS_BY_LANG = {
    "en": {"um", "umm", "uh", "uhh", "uhm", "uhmm", "er", "err", "erm", "ahm", "ah", "eh", "ehm", "hm", "hmm", "hmmm",
           "mm", "mmm", "mhm", "mmhm", "mmhmm", "uhhuh", "uhhm", "emm"},
    "de": {"äh", "ähm", "öh", "öhm", "ehm"},
    "fr": {"euh", "heu"},
    "es": {"eh", "ehm", "emm", "mmm", "eeh"},
    "pt": {"hã", "ahn", "éh", "ãh"},
    "it": {"ehm", "ehh", "mmm"},
    "nl": {"ehm", "uhm", "euh"},
    "pl": {"yyy", "yy", "eee", "yhm"},
    "uk": {"мм", "ммм", "хм"},
    "ru": {"э", "ээ", "эээ", "эм", "эмм", "мм", "ммм", "хм", "гм"},
    "tr": {"ıı", "ııı", "eee"},
    "sv": {"öh", "ähm"},
    "hi": {"अं", "उम", "उम्म", "हम्म"},
    "ja": {"えー", "えーと", "えっと", "あー", "あのー", "うーん", "んー"},
    "zh": {"嗯", "呃", "额", "唔"},
    "ko": {"음", "으"},
    "ar": {"ااا", "امم", "اه"},
}
FILLERS = set().union(*FILLERS_BY_LANG.values())
_squash = lambda x: re.sub(r"(.)\1+", r"\1", x)
FILLERS_SQUASHED = {_squash(f) for f in FILLERS}


def merge_runs(runs: list) -> list[list[int]]:
    out: list[list[int]] = []
    for x, y in sorted([min(c), max(c)] for c in runs):
        if out and x <= out[-1][1] + 1:
            out[-1][1] = max(out[-1][1], y)
        else:
            out.append([x, y])
    return out


def is_junk_word(t: str) -> bool:
    """um/uh/er... and cut-off word fragments like 'af--' or 'se-' (the speaker restarted the word)."""
    t = t.strip().lower()
    core = re.sub(r"[\W_]+", "", t)
    return core in FILLERS or (len(core) > 1 and _squash(core) in FILLERS_SQUASHED) or bool(re.fullmatch(r"[^\W\d_]{1,12}-{1,2}[.,!?]?", t))


def filler_indexes(w: list[dict], a: int, b: int) -> list[int]:
    return [i for i in range(a, min(b, len(w) - 1) + 1) if is_junk_word(w[i]["t"])]


def auto_cut_fillers(pid: str, timeline: list[dict]) -> int:
    """Mark um/uh/... inside every chosen range as cut (red). Words the user restored by hand
    (entry['keep']) are left alone. Returns how many words were newly cut."""
    cache: dict[str, list] = {}
    return sum(cut_entry(pid, e, cache) for e in timeline)


def cut_entry(pid: str, e: dict, cache: dict | None = None) -> int:
    """Same for one scene: used whenever its range changes, so newly selected words are cleaned too."""
    if not e.get("clip_id") or e.get("off"):
        return 0
    cache = cache if cache is not None else {}
    w = cache.setdefault(e["clip_id"], store.read_words(pid, e["clip_id"]))
    if not w:
        return 0
    keep, cuts = set(e.get("keep", [])), e.get("cuts", [])
    have = {i for x, y in cuts for i in range(x, y + 1)}
    new = [i for i in filler_indexes(w, e["a"], e["b"]) if i not in keep and i not in have]
    if new:
        e["cuts"] = merge_runs(cuts + [[i, i] for i in new])
    return len(new)



# ---------- compound words ("post-posting", "a-account"): split so a prefix / suffix can be cut alone ----------
_HY = re.compile(r"^(.*?[^\W_]-)(?=[^\W_])")


def split_compounds(words: list[dict]) -> tuple[list[dict], list[int]]:
    """Split words at inner hyphens. The hyphen stays on the first piece; time is shared by letter count
    (the STT only gives word-level times, so the cut point inside a word is an estimate).
    Returns (new words, map old index -> index of its first piece; one extra entry for len(words))."""
    out, idx = [], []
    for w in words:
        idx.append(len(out))
        parts, rest = [], w["t"]
        while (mt := _HY.match(rest)) and len(mt.group(1)) < len(rest):
            parts.append(mt.group(1)); rest = rest[len(mt.group(1)):]
        parts.append(rest)
        if len(parts) == 1:
            out.append(w); continue
        tot, t0 = sum(len(x) for x in parts), w["s"]
        for x in parts:
            t1 = t0 + (w["e"] - w["s"]) * len(x) / tot
            out.append({"t": x, "s": round(t0, 3), "e": round(t1, 3)}); t0 = t1
        out[-1]["e"] = w["e"]
    idx.append(len(out))
    return out, idx


def split_clip(pid: str, cid: str) -> bool:
    """Migrate one clip in place and remap every stored word index (timeline, alts, cuts, undo history)."""
    words = store.read_words(pid, cid)
    new, idx = split_compounds(words)
    if len(new) == len(words):
        return False

    def fix_tl(tl):
        for e in tl:
            def rng(a, b):
                return idx[a], idx[b + 1] - 1
            if e.get("clip_id") == cid:
                e["a"], e["b"] = rng(e["a"], e["b"])
                e["cuts"] = [list(rng(x, y)) for x, y in e.get("cuts", [])]
            for al in e.get("alts", []):
                if al.get("clip_id") == cid:
                    al["a"], al["b"] = rng(al["a"], al["b"])

    def f(p):
        fix_tl(p["timeline"])
        for snap in p["history"]:
            fix_tl(snap["timeline"])
        store.write_words(pid, cid, new)
        p["clips"][cid]["nwords"] = len(new)
    store.mutate(pid, f)
    return True


MAX_PAUSE = 1.7   # seconds: longer silences inside a chosen range are skipped (client has the same constant)


def play_segments(w: list[dict], a: int, b: int, cuts: list) -> list[list[float]]:
    """The range a..b minus the cut words, as [start, end] seconds of continuous speech."""
    cut = {i for x, y in cuts for i in range(x, y + 1)}
    runs, s = [], None
    for i in range(a, b + 1):
        if i in cut:
            if s is not None:
                runs.append((s, i - 1)); s = None
        elif s is None:
            s = i
    if s is not None:
        runs.append((s, b))
    split = []
    for s, e in runs:          # break a run wherever the speaker was silent for more than MAX_PAUSE
        start = s
        for i in range(s, e):
            if w[i + 1]["s"] - w[i]["e"] > MAX_PAUSE:
                split.append((start, i)); start = i + 1
        split.append((start, e))
    out = []
    for s, e in split:
        t0 = max(0.0, w[s]["s"] - 0.05)
        t1 = w[e]["e"] + 0.15
        if s > 0 and (s - 1) in cut:
            t0 = max(t0, w[s - 1]["e"])
        if e + 1 < len(w) and (e + 1) in cut:
            t1 = min(t1, w[e + 1]["s"])
        if t1 > t0:
            out.append([round(t0, 3), round(t1, 3)])
    return out


def view(p: dict) -> dict:
    """Project + transcripts + computed play times, ready for the UI / MCP."""
    clips = {}
    for c in ordered(p):
        clips[c["id"]] = {**c, "include": c.get("include", True), "shot_at": c.get("shot_at") or shot_at(c["name"], 0), "words": store.read_words(p["id"], c["id"])}
    tl = []
    for e in p["timeline"]:
        e = dict(e)
        w = clips.get(e["clip_id"], {}).get("words") if e["clip_id"] else None
        if w and e["b"] < len(w):
            e["t0"], e["t1"] = max(0, w[e["a"]]["s"] - 0.05), w[e["b"]]["e"] + 0.15
            e["cuts"] = e.get("cuts", [])
            e["segs"] = play_segments(w, e["a"], e["b"], e["cuts"])
            e["dur"] = round(sum(y - x for x, y in e["segs"]), 3)
            if e["segs"]:
                e["t0"], e["t1"] = e["segs"][0][0], e["segs"][-1][1]
        elif e["clip_id"] and not w and clips.get(e["clip_id"], {}).get("duration"):   # silent clip: plays whole
            dd = float(clips[e["clip_id"]]["duration"])
            e["t0"], e["t1"], e["cuts"], e["segs"], e["dur"] = 0.0, dd, [], [[0.0, dd]], round(dd, 3)
        tl.append(e)
    return {**{k: p[k] for k in ("id", "name", "format", "script", "lines", "updated")}, "missing": p.get("missing"),
            "graphics": p.get("graphics", {"style_id": None}), "requests": p.get("requests", []), "assets": p.get("assets", {}), "clips": clips, "timeline": tl, "can_undo": bool(p["history"]), "can_redo": bool(p.get("future")), "stt": stt.available()}


# ---------- projects ----------
class NewProject(BaseModel):
    name: str = Field(max_length=120)
    width: int = Field(ge=240, le=7680)
    height: int = Field(ge=240, le=7680)
    fps: int = Field(30, ge=12, le=120)


@app.get("/api/health")
def health():
    return {"ok": True, "stt": stt.available()}


# ---------- AI agent connection: status, copy-paste setup, star count ----------
AGENT = {"seen": 0.0}                       # the MCP process pings /api/agent/ping every few seconds while an AI agent has it open
REPO = re.sub(r"[^A-Za-z0-9._/-]", "", os.environ.get("CLIPCUT_REPO", ""))   # "owner/name", set in .env once the project is public
_STARS = {"at": 0.0, "n": None}


@app.post("/api/agent/ping")
def agent_ping():
    AGENT["seen"] = time.time()
    return {"ok": True}


def inbox_open() -> list[dict]:
    """open requests of all projects (what the user asked for by pressing buttons on the site)"""
    out = []
    for pr in store.list_projects():
        try:
            p = store.load(pr["id"])
        except Exception:
            continue
        for r in p.get("requests", []):
            if r.get("state") == "open":
                out.append({"project_id": p["id"], "project": p["name"], "request_id": r["id"], "text": r["text"], "kind": r.get("kind", "graphics"),
                            "entry_id": r.get("entry_id"), "target": r.get("target"), "params": r.get("params", {}), "at": r.get("at"), "progress": r.get("progress") or {}})
    return sorted(out, key=lambda x: x.get("at") or 0)


@app.get("/api/inbox")
def inbox(wait: float = 0):
    """long-poll: with ?wait=N (max 55 s) the call returns as soon as the user asks for something on the site, or empty after N seconds.
    This is how an AI agent can sit in 'worker mode' and the user never has to type in a terminal."""
    wait = max(0.0, min(55.0, wait))
    AGENT["seen"] = time.time()
    end = time.time() + wait
    AGENT["listening_until"] = end + 8
    if wait:
        AGENT["worker_seen"] = time.time()
    try:
        while True:
            items = inbox_open()
            if items or time.time() >= end:
                return {"requests": items, "waited": wait > 0}
            time.sleep(1.0)
            AGENT["seen"] = time.time()
    finally:
        if wait:
            AGENT["listening_until"] = 0          # not waiting any more: either it got work (working) or it is about to ask again
            AGENT["worker_seen"] = time.time()


@app.get("/api/agent")
def agent_info():
    """Everything the 'connect your AI' screen needs. The compose path comes from ./run (CLIPCUT_HOST_DIR); without it a placeholder is shown."""
    host = os.environ.get("CLIPCUT_HOST_DIR", "").rstrip("/") or "/ABS/PATH/clipcut"
    args = ["compose", "-f", f"{host}/compose.yaml", "exec", "-T", "clipcut", "python", "-m", "app.mcp_server"]
    quote = lambda a: a if re.fullmatch(r"[A-Za-z0-9_./:=@%+-]+", a) else "'" + a.replace("'", "'\\''") + "'"
    cmd = "docker " + " ".join(quote(a) for a in args)
    cfg = json.dumps({"mcpServers": {"clipcut": {"command": "docker", "args": args}}}, indent=2)
    ago = time.time() - AGENT["seen"] if AGENT["seen"] else None
    connected = ago is not None and ago < 45
    waiting = len(inbox_open())
    # offline | idle (connected, but not waiting for work: the user has to tell it once) | listening (worker mode: it takes requests from the site) | working
    worker = time.time() - AGENT.get("worker_seen", 0) < 1200      # it used the waiting call within the last 20 minutes
    waiting_now = time.time() < AGENT.get("listening_until", 0) - 8
    state = "offline" if not connected else "idle" if not worker else "listening" if waiting_now and not waiting else "working"
    return {"connected": connected, "state": state, "open_requests": waiting,
            "active": [{"kind": r["kind"], "project": r["project"], "project_id": r["project_id"], "at": r.get("at"), "msg": (r.get("progress") or {}).get("msg") or ""} for r in inbox_open()[:6]],
            "seen_ago": None if ago is None else round(ago), "path_known": host != "/ABS/PATH/clipcut",
            "command": cmd, "claude_code": f"claude mcp add clipcut -- {cmd}", "codex": f"codex mcp add clipcut -- {cmd}", "json": cfg, "repo": REPO or None}


@app.get("/api/github-stars")
def github_stars():
    """Star count for the header badge. Fetched by the server (the page's CSP blocks other hosts), cached for an hour, nothing about the user is sent."""
    if not REPO:
        return {"repo": None, "stars": None}
    if time.time() - _STARS["at"] > 3600:
        _STARS["at"] = time.time()          # also on failure: do not hammer GitHub
        try:
            import urllib.request
            req = urllib.request.Request(f"https://api.github.com/repos/{REPO}", headers={"User-Agent": "clipcut", "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=5) as r:
                _STARS["n"] = int(json.load(r).get("stargazers_count"))
        except Exception:
            pass
    return {"repo": REPO, "stars": _STARS["n"]}


class Setting(BaseModel):
    stt: str = Field(pattern="^(off|local|elevenlabs|openrouter|auto)$")


@app.post("/api/settings")
def settings(b: Setting):
    stt.set_provider(b.stt)
    return stt.available()


@app.post("/api/projects/{pid}/transcribe")
def transcribe_selected(pid: str):
    """Queue every ticked clip that has no transcript yet (one at a time, low priority)."""
    p = get_project(pid)
    if not stt.available()["ready"]:
        raise HTTPException(400, "Voice detection is off or not set up")
    n = 0
    for c in ordered(p):
        if c.get("include", True) and c["status"] in ("idle", "error"):
            set_clip(pid, c["id"], status="queued", error="")
            submit_stt(pid, c["id"])
            n += 1
    return {"queued": n}


@app.get("/api/projects")
def projects(trashed: bool = False):
    return store.list_projects(trashed)


@app.post("/api/projects")
def new_project(b: NewProject):
    return view(store.create_project(b.name, b.width, b.height, b.fps))


@app.get("/api/projects/{pid}")
def project(pid: str):
    return view(get_project(pid))


_YT_LOCKS: dict = {}


def _youtube(pid: str, force: bool) -> dict:
    """cached per project: the model is asked again only when the spoken words changed (or on 'Write again')"""
    import threading
    store.check(pid)
    lock = _YT_LOCKS.setdefault(pid, threading.Lock())
    with lock:   # the page asks on every visit: never two model calls at once
        d = view(get_project(pid))
        key, f = youtube.fingerprint(d), store.pdir(pid) / "youtube.json"
        if not force and f.exists():
            try:
                c = json.loads(f.read_text())
                if c.get("key") == key and (c["result"].get("ai") or not os.environ.get("OPENROUTER_API_KEY")):
                    return {**c["result"], "cached": True, "problems": youtube.problems(c["result"]), "scenes": youtube.scenes(d)}
            except (ValueError, KeyError):
                pass
        try:
            res = youtube.suggest(d)
        except ValueError as ex:
            raise HTTPException(400, str(ex))
        except Exception as ex:  # noqa: BLE001 - shown in the dialog
            raise HTTPException(502, f"Could not write the suggestion: {str(ex)[:200]}")
        tmp = f.with_suffix(".tmp"); tmp.write_text(json.dumps({"key": key, "result": res}, ensure_ascii=False)); tmp.replace(f)
        return {**res, "cached": False, "problems": youtube.problems(res), "scenes": youtube.scenes(d)}


@app.get("/api/projects/{pid}/youtube-suggest")
def youtube_suggest(pid: str):
    """title options, description (with chapters) and keywords for the YouTube upload, written from the spoken words of the cut"""
    return _youtube(pid, False)


@app.post("/api/projects/{pid}/youtube-suggest")
def youtube_suggest_again(pid: str):
    return _youtube(pid, True)


class YoutubeBody(BaseModel):
    titles: list[str] = Field(max_length=5)
    description: str = Field(max_length=5000)
    keywords: list[str] = Field(max_length=60)


class StyleRefIn(BaseModel):
    url: str = Field(max_length=300)
    project_id: str
    apply: bool = True            # also use the learned style for this project


@app.post("/api/style-refs")
def style_ref_start(b: StyleRefIn):
    """The user pasted a link to a video whose look they like: download, measure, then Claude writes the style (inbox kind style_reference)"""
    try:
        return {"id": styleref.start(b.url, b.project_id, b.apply)}
    except ValueError as e:
        raise HTTPException(422, str(e))
    except KeyError:
        raise HTTPException(404, "project not found")


@app.get("/api/style-refs/{ref}")
def style_ref_get(ref: str):
    try:
        return styleref.status(ref)
    except ValueError:
        raise HTTPException(404, "not found")


@app.post("/api/style-refs/{ref}/strip")
def style_ref_strip(ref: str, at: float = 0.0):
    try:
        return {"file": styleref.strip(ref, at)}
    except (ValueError, RuntimeError) as e:
        raise HTTPException(422, str(e))


class StepIn(BaseModel):
    state: str = Field(pattern="^(todo|doing|done|blocked)$")
    note: str = Field("", max_length=300)


@app.get("/api/projects/{pid}/production")
def production_get(pid: str):
    """the producer's plan (what each clip is for, structure, graphics, Shorts) and the editor's step states"""
    return {"plan": store.load(pid).get("production")}


@app.put("/api/projects/{pid}/production")
def production_set(pid: str, plan: dict):
    """the PRODUCER stores/replaces the plan; the editor's step states survive for steps with the same id"""
    if len(json.dumps(plan)) > production.MAX_BYTES:
        raise HTTPException(413, "plan too large")
    ids = set(store.load(pid)["clips"])
    try:
        def f(p):
            new = production.clean(plan, p.get("production"))
            unknown = [c["clip_id"] for c in new["clips"] if c["clip_id"] not in ids]
            if unknown:
                raise ValueError("unknown clip_id: " + ", ".join(unknown[:5]))
            p["production"] = new
            return new
        return {"plan": store.mutate(pid, f)}
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.put("/api/projects/{pid}/production/steps/{step_id}")
def production_step(pid: str, step_id: str, b: StepIn):
    """the EDITOR marks one step todo/doing/done/blocked"""
    def f(p):
        st = next((x for x in (p.get("production") or {}).get("steps", []) if x["id"] == step_id), None)
        if not st:
            raise HTTPException(404, "no such step")
        st.update(state=b.state, note=b.note.strip())
        return st
    return {"step": store.mutate(pid, f)}


@app.put("/api/projects/{pid}/youtube-suggest")
def youtube_save(pid: str, b: YoutubeBody):
    """an agent (MCP) or the user stores a finished suggestion; the answer lists what still breaks the YouTube rules"""
    d = view(get_project(pid))
    res = {**youtube._clean(b.model_dump()), "ai": True, "words": len(" ".join(x["text"] for x in youtube.scenes(d)).split()), "by": "agent"}
    f = store.pdir(pid) / "youtube.json"
    tmp = f.with_suffix(".tmp"); tmp.write_text(json.dumps({"key": youtube.fingerprint(d), "result": res}, ensure_ascii=False)); tmp.replace(f)
    return {"saved": True, "problems": youtube.problems(res), **res}


# ---------- clips ----------
DATE_RE = re.compile(r"(20\d{2})[-_.]?(\d{2})[-_.]?(\d{2})[-_.T ]?(\d{2})[-_.:]?(\d{2})[-_.:]?(\d{2})")


def shot_at(name: str, fallback: float | None) -> float:
    """Phone files carry their date in the name (VID20261124214614.mp4): use it to order clips."""
    m = DATE_RE.search(name)
    if m:
        try:
            return datetime(*map(int, m.groups())).timestamp()
        except ValueError:
            pass
    return fallback if fallback is not None else time.time()


def ordered(p: dict) -> list[dict]:
    return sorted(p["clips"].values(), key=lambda c: (c.get("shot_at") or shot_at(c["name"], 0), c["name"]))


def set_clip(pid, cid, **kw):
    store.mutate(pid, lambda p: p["clips"][cid].update(kw))


def process_clip(pid: str, cid: str):
    """Speech-to-text job (one at a time)."""
    try:
        d = store.cdir(pid, cid)
        src = next(d.glob("original.*"))
        set_clip(pid, cid, status="probing", error="")
        info = media.probe(src)
        set_clip(pid, cid, duration=info["duration"], width=info["width"], height=info["height"],
                 video=info["video"], status="transcribing")
        set_clip(pid, cid, audio=info["audio"])
        if not info["audio"]:   # a silent clip (screen recording, animation): nothing to transcribe, it is used as a whole
            store.write_words(pid, cid, [])
            set_clip(pid, cid, status="ready", nwords=0)
            return
        audio = d / "audio.mp3"
        media.extract_audio(src, audio)
        words = split_compounds(stt.transcribe(audio))[0]
        store.write_words(pid, cid, words)
        audio.unlink(missing_ok=True)
        set_clip(pid, cid, status="ready", nwords=len(words))
    except Exception as e:  # noqa: BLE001 - surfaced to UI
        try:
            set_clip(pid, cid, status="error", error=str(e)[:300])
        except Exception:
            pass


def proxy_job(pid: str, cid: str):
    """Thumbnail + light preview (runs beside STT so previews work even if STT is not set up)."""
    try:
        d = store.cdir(pid, cid)
        src = next(d.glob("original.*"))
        set_clip(pid, cid, proxy="building")
        info = media.probe(src)
        if not info["video"]:
            return set_clip(pid, cid, proxy="none", audio_only=True)
        media.make_thumb(src, d / "thumb.jpg", min(1.0, info["duration"] / 2))
        set_clip(pid, cid, thumb=True, duration=info["duration"])
        media.make_proxy(src, d / "proxy.mp4")
        set_clip(pid, cid, proxy="ready")
    except Exception as e:  # noqa: BLE001
        try:
            set_clip(pid, cid, proxy="error", proxy_error=str(e)[:200])
        except Exception:
            pass


def queue_clip(pid, cid, stt_on=True):
    if stt_on:
        submit_stt(pid, cid)
    POOL2.submit(proxy_job, pid, cid)


async def save_stream(pid: str, request: Request, name: str, upid: str, last_mod: str | None) -> str:
    """Stream the raw request body straight to disk (no multipart temp files, live progress,
    idempotent by upload id so a retried upload never duplicates a clip)."""
    name = os.path.basename(unquote(name or ""))[:160] or "clip"
    ext = Path(name).suffix.lower()
    if ext not in EXT:
        raise HTTPException(400, f"unsupported file type: {ext or 'none'}")
    p = get_project(pid)
    upid = re.sub(r"[^\w-]", "", upid or "")[:64] or store.nid("u")
    for c in p["clips"].values():
        if c.get("upid") == upid:
            tokens.progress(pid, upid, name=name, done=1, total=1, state="done")
            return c["id"]
    total = int(request.headers.get("content-length") or 0)
    if total > MAX_BYTES:
        raise HTTPException(413, "file too large (4 GB max)")
    cid = store.nid("c")
    d = store.cdir(pid, cid)
    d.mkdir(parents=True)
    size, tick = 0, 0.0
    tokens.progress(pid, upid, name=name, total=total, done=0, state="up")
    try:
        with (d / "incoming.part").open("wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_BYTES:
                    raise HTTPException(413, "file too large (4 GB max)")
                out.write(chunk)
                if time.time() - tick > 0.25:
                    tick = time.time()
                    tokens.progress(pid, upid, done=size)
        if total and size < total:
            raise RuntimeError("incomplete upload")
    except BaseException:
        shutil.rmtree(d, ignore_errors=True)  # never keep half a file
        tokens.progress(pid, upid, state="failed")
        raise
    (d / "incoming.part").replace(d / f"original{ext}")
    try:
        lm = float(last_mod) / 1000 if last_mod else None
    except ValueError:
        lm = None
    on = stt.available()["enabled"]
    meta = {"id": cid, "name": name, "status": "queued" if on else "idle", "error": "", "duration": 0, "nwords": 0,
            "proxy": "queued", "upid": upid, "shot_at": shot_at(name, lm), "size": size}
    store.mutate(pid, lambda q: q["clips"].update({cid: meta}))
    tokens.progress(pid, upid, done=size, total=size, state="done")
    queue_clip(pid, cid, on)
    return cid


MAX_BYTES = 4 << 30


@app.put("/api/projects/{pid}/upload")
async def upload(pid: str, request: Request):
    h = request.headers
    return {"id": await save_stream(pid, request, h.get("x-file-name", ""), h.get("x-upload-id", ""), h.get("x-last-modified"))}


@app.get("/api/projects/{pid}/rev")
def rev(pid: str):
    return {"updated": get_project(pid)["updated"]}


@app.get("/api/projects/{pid}/phone/status")
def phone_status(pid: str):
    get_project(pid)
    return tokens.status(pid)


@app.post("/api/projects/{pid}/phone")
def phone_link(pid: str):
    """Create a 30-minute upload link for phones on the same Wi-Fi."""
    import segno
    get_project(pid)
    ip = os.environ.get("CLIPCUT_LAN_IP", "")
    if not ip:
        raise HTTPException(400, "LAN address unknown: start Clipcut with ./run (it detects your Wi-Fi IP)")
    tok, ttl = tokens.create(pid)
    url = f"http://{ip}:8766/u/{tok}"
    return {"url": url, "expires_in": ttl, "qr": segno.make(url, error="m").svg_data_uri(scale=6, border=2, dark="#111")}


@app.post("/api/projects/{pid}/cleanup")
def cleanup_suggest(pid: str):
    """Suggest ticked clips to turn off (failed retakes, empty, foreign, too short). Changes nothing."""
    p = get_project(pid)
    ready = [{"id": c["id"], "name": c["name"], "words": store.read_words(pid, c["id"])}
             for c in ordered(p) if c["status"] == "ready" and c.get("include", True)]
    pending = sum(1 for c in p["clips"].values() if c.get("include", True) and c["status"] != "ready")
    names = {c["id"]: c["name"] for c in ready}
    return {"suggestions": [{**s, "name": names[s["id"]]} for s in cleanup.suggest(ready)],
            "checked": len(ready), "skipped_untranscribed": pending}


class Include(BaseModel):
    include: bool
    ids: list[str] | None = None  # None = all clips


@app.post("/api/projects/{pid}/clips/include")
def set_include(pid: str, b: Include):
    """Tick/untick clips for the edit. Nothing is deleted: unticked clips just stay out of the timeline."""
    def f(p):
        for cid, c in p["clips"].items():
            if b.ids is None or cid in b.ids:
                c["include"] = b.include
    store.mutate(pid, f)
    return view(get_project(pid))


@app.post("/api/projects/{pid}/clips/{cid}/retry")
def retry(pid: str, cid: str):
    p = get_project(pid)
    if cid not in p["clips"]:
        raise HTTPException(404, "clip not found")
    if not stt.available()["enabled"]:
        raise HTTPException(400, "Voice detection is off (set STT_PROVIDER in .env)")
    set_clip(pid, cid, status="queued", error="")
    submit_stt(pid, cid)
    return {"ok": True}


@app.post("/api/projects/{pid}/retry-all")
def retry_all(pid: str):
    p = get_project(pid)
    n = 0
    on = stt.available()["enabled"]
    for c in p["clips"].values():
        if c["status"] == "error" and on:
            set_clip(pid, c["id"], status="queued", error="")
            submit_stt(pid, c["id"])
            n += 1
        if c.get("proxy") == "error":
            set_clip(pid, c["id"], proxy="queued")
            POOL2.submit(proxy_job, pid, c["id"])
    return {"retried": n}


@app.get("/media/{pid}/{cid}/{kind}")
def media_file(pid: str, cid: str, kind: str):
    try:
        d = store.cdir(pid, cid)
    except ValueError:
        raise HTTPException(404)
    f = {"proxy": d / "proxy.mp4", "thumb": d / "thumb.jpg"}.get(kind) or next(d.glob("original.*"), None)
    if f is None or not f.exists():
        raise HTTPException(404, "not ready")
    return FileResponse(f)


# ---------- script + timeline ----------
class Script(BaseModel):
    text: str = Field(max_length=200_000)


@app.put("/api/projects/{pid}/script")
def set_script(pid: str, b: Script):
    def f(p):
        p["script"] = b.text
        p["lines"] = [{"id": store.nid("l"), "text": t} for t in arr.split_script(b.text)]
    store.mutate(pid, f, history=True)
    return view(get_project(pid))


@app.post("/api/projects/{pid}/arrange")
def arrange(pid: str):
    """Quick local draft (no AI, no network). The smart pass is done by the agent through MCP."""
    p = get_project(pid)
    ready = [(c["id"], store.read_words(pid, c["id"])) for c in ordered(p) if c["status"] == "ready" and c.get("include", True)]
    if not ready:
        raise HTTPException(400, "no transcribed clips yet")
    tl, missing = arr.arrange(p["lines"], ready, store.nid)
    auto_cut_fillers(pid, tl)
    store.mutate(pid, lambda q: q.update(timeline=tl, missing=missing), history=True)  # old timeline stays in history
    return view(get_project(pid))


class Scene(BaseModel):
    clip_id: str
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    line: int | None = None


class Scenes(BaseModel):
    scenes: list[Scene] = Field(max_length=500)


@app.post("/api/projects/{pid}/timeline/cut-fillers")
def cut_fillers(pid: str):
    """Mark every um/uh inside the chosen ranges as cut (red). One Undo restores."""
    p = get_project(pid)
    tl = [dict(e) for e in p["timeline"]]
    n = auto_cut_fillers(pid, tl)
    store.mutate(pid, lambda q: q.update(timeline=tl), history=True)
    return {**view(get_project(pid)), "fillers_cut": n}


@app.post("/api/projects/{pid}/timeline/order-by-script")
def order_by_script(pid: str):
    """Reorder existing scenes to follow the script. Nothing is removed; one Undo restores the old order."""
    p = get_project(pid)
    if not p["lines"]:
        raise HTTPException(400, "Add a script first")
    words = {cid: store.read_words(pid, cid) for cid in {e["clip_id"] for e in p["timeline"] if e["clip_id"]}}
    order = {c["id"]: i for i, c in enumerate(ordered(p))}
    ready = [(c["id"], store.read_words(pid, c["id"])) for c in ordered(p) if c["status"] == "ready" and c.get("include", True)]
    ready = [(cid, w) for cid, w in ready if w]
    new, moved, merged, missing, added = arr.order_by_script(p["lines"], p["timeline"], words, order, ready, store.nid)
    unmatched = sum(1 for e in new if not e.get("line_id"))
    cut = auto_cut_fillers(pid, new)
    store.mutate(pid, lambda q: q.update(timeline=new, missing=missing), history=True)
    return {**view(get_project(pid)), "fillers_cut": cut, "moved": moved, "unmatched": unmatched, "merged": merged, "added": added}


@app.put("/api/projects/{pid}/timeline")
def set_timeline(pid: str, s: Scenes):
    """Replace the whole timeline in one undoable step (used by the MCP agent)."""
    p = get_project(pid)
    for sc in s.scenes:
        _check_range(pid, p, sc.clip_id, sc.start, sc.end)
    tl = [{"id": store.nid("e"), "line_id": p["lines"][sc.line - 1]["id"] if sc.line and 1 <= sc.line <= len(p["lines"]) else None,
           "clip_id": sc.clip_id, "a": sc.start, "b": sc.end, "score": 0, "alts": [], "note": ""} for sc in s.scenes]
    store.mutate(pid, lambda q: q.update(timeline=tl), history=True)
    return view(get_project(pid))


class Take(BaseModel):
    clip_id: str | None = None
    a: int | None = Field(None, ge=0)
    b: int | None = Field(None, ge=0)
    note: str | None = Field(None, max_length=500)
    cuts: list[list[int]] | None = None   # word ranges removed from the scene (red in the UI), original untouched
    off: bool | None = None   # turn the scene off/on (kept in the project, skipped in playback/export)


def _check_range(pid, p, cid, a, b):
    if cid not in p["clips"]:
        raise HTTPException(404, "clip not found")
    n = len(store.read_words(pid, cid))
    if n == 0 and a == 0 and b == 0 and p["clips"][cid].get("audio") is False:   # silent clip: the scene is the whole clip
        return
    if a > b or b >= n:
        raise HTTPException(400, f"range must satisfy 0 <= a <= b < {n}")


@app.put("/api/projects/{pid}/entries/{eid}")
def edit_entry(pid: str, eid: str, t: Take):
    p = get_project(pid)
    e = next((x for x in p["timeline"] if x["id"] == eid), None)
    if not e:
        raise HTTPException(404, "entry not found")
    if t.cuts is not None and t.clip_id is None and t.a is None and t.b is None and t.off is None and e["clip_id"]:
        n = len(store.read_words(pid, e["clip_id"]))
        runs = sorted([min(c), max(c)] for c in t.cuts if len(c) == 2)
        if any(x < 0 or y >= n for x, y in runs):
            raise HTTPException(400, f"cut ranges must be inside 0..{n - 1}")
        merged = []
        for x, y in runs:
            if merged and x <= merged[-1][1] + 1:
                merged[-1][1] = max(merged[-1][1], y)
            else:
                merged.append([x, y])
        w = store.read_words(pid, e["clip_id"])
        covered = {i for x, y in merged for i in range(x, y + 1)}
        keep = [i for i in filler_indexes(w, e["a"], e["b"]) if i not in covered]   # fillers the user chose to keep
        store.mutate(pid, lambda q: next(z for z in q["timeline"] if z["id"] == eid).update(cuts=merged, keep=keep), history=True)
        return view(get_project(pid))
    if t.off is not None and t.clip_id is None and t.a is None and t.b is None:
        store.mutate(pid, lambda q: next(y for y in q["timeline"] if y["id"] == eid).update(off=t.off), history=True)
        return view(get_project(pid))
    cid = t.clip_id or e["clip_id"]
    if cid is None:
        raise HTTPException(400, "clip_id required")
    a, b = (t.a, t.b) if t.a is not None and t.b is not None else (e["a"], e["b"])
    _check_range(pid, p, cid, a, b)

    def f(q):
        x = next(y for y in q["timeline"] if y["id"] == eid)
        if x["clip_id"] and x["clip_id"] != cid:
            # swapped to another clip: keep the previous take as an alternative (never lose it)
            x["alts"] = [{"clip_id": x["clip_id"], "a": x["a"], "b": x["b"], "score": x["score"]}] + \
                        [al for al in x["alts"] if (al["clip_id"], al["a"], al["b"]) != (cid, a, b)][:6]
        x.update(clip_id=cid, a=a, b=b)
        cut_entry(pid, x)          # um/uh and half-words inside the new range are marked red automatically
        if t.note is not None:
            x["note"] = t.note
        if t.off is not None:
            x["off"] = t.off
    store.mutate(pid, f, history=True)
    return view(get_project(pid))


class NewEntry(BaseModel):
    clip_id: str
    a: int = Field(ge=0)
    b: int = Field(ge=0)
    index: int | None = None


@app.post("/api/projects/{pid}/entries")
def add_entry(pid: str, n: NewEntry):
    p = get_project(pid)
    _check_range(pid, p, n.clip_id, n.a, n.b)

    def f(q):
        e = {"id": store.nid("e"), "line_id": None, "clip_id": n.clip_id, "a": n.a, "b": n.b,
             "score": 0, "alts": [], "note": ""}
        cut_entry(pid, e)
        q["timeline"].insert(len(q["timeline"]) if n.index is None else n.index, e)
    store.mutate(pid, f, history=True)
    return view(get_project(pid))


class Move(BaseModel):
    index: int = Field(ge=0)


@app.post("/api/projects/{pid}/entries/{eid}/move")
def move_entry(pid: str, eid: str, m: Move):
    def f(q):
        i = next((k for k, x in enumerate(q["timeline"]) if x["id"] == eid), None)
        if i is None:
            raise HTTPException(404, "entry not found")
        q["timeline"].insert(min(m.index, len(q["timeline"]) - 1), q["timeline"].pop(i))
    store.mutate(pid, f, history=True)
    return view(get_project(pid))


@app.post("/api/projects/{pid}/undo")
def undo(pid: str):
    get_project(pid)
    store.undo(pid)
    return view(get_project(pid))


def _srt_time(t: float) -> str:
    t = max(0.0, t)
    ms = round(t * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def build_srt(p: dict) -> str:
    """Subtitles of the edited video (SRT): the words of every kept scene on the timeline of the final cut (cut words and long pauses left out)."""
    v = view(p)
    cues, off = [], 0.0
    for e in v["timeline"]:
        if e.get("off") or not e.get("clip_id") or not e.get("segs"):
            continue
        w = v["clips"].get(e["clip_id"], {}).get("words") or []
        cut = {i for x, y in e.get("cuts", []) for i in range(x, y + 1)}
        segs, acc = e["segs"], []
        t = 0.0
        for x, y in segs:
            acc.append(t); t += y - x
        words = []
        for i in range(e["a"], min(e["b"], len(w) - 1) + 1):
            if i in cut:
                continue
            for k, (x, y) in enumerate(segs):
                if x - 0.01 <= w[i]["s"] <= y:
                    words.append((off + acc[k] + max(0.0, w[i]["s"] - x), off + acc[k] + min(w[i]["e"], y) - x, w[i]["t"]))
                    break
        cur = []
        for j, wd in enumerate(words):
            cur.append(wd)
            text = " ".join(x[2] for x in cur)
            last = j + 1 == len(words)
            gap = (words[j + 1][0] - wd[1]) > 0.7 if not last else True
            if last or gap or wd[2].rstrip().endswith((".", "?", "!", "…")) or len(text) >= 38 or wd[1] - cur[0][0] > 4.5:
                cues.append((cur[0][0], max(wd[1], cur[0][0] + 0.4), text)); cur = []
        off += e["dur"]
    return "\n".join(f"{i}\n{_srt_time(a)} --> {_srt_time(b)}\n{t}\n" for i, (a, b, t) in enumerate(cues, 1))


@app.get("/api/projects/{pid}/subtitles.srt")
def subtitles(pid: str, download: bool = True):
    """SRT file for YouTube / any player, built from the same cut as the video"""
    from fastapi.responses import Response
    p = get_project(pid)
    name = re.sub(r"[^\w .-]", "", p["name"])[:60].strip() or "clipcut"
    hdr = {"Content-Disposition": f'attachment; filename="{name}.srt"'} if download else {}
    return Response(build_srt(p), media_type="text/plain; charset=utf-8", headers=hdr)


@app.post("/api/projects/{pid}/redo")
def redo(pid: str):
    get_project(pid)
    store.redo(pid)
    return view(get_project(pid))


class RenameIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


@app.post("/api/projects/{pid}/rename")
def rename_project(pid: str, b: RenameIn):
    get_project(pid)
    try:
        return view(store.rename(pid, b.name))
    except ValueError:
        raise HTTPException(422, "name must not be empty")


@app.post("/api/projects/{pid}/duplicate")
def duplicate_project(pid: str):
    """independent copy (script, clips, timeline, graphics); big media files are hard-linked, so it is instant and costs no disk"""
    get_project(pid)
    return view(store.duplicate(pid))


@app.post("/api/projects/{pid}/trash")
def trash_project(pid: str):
    """soft delete: hidden from the list, files stay on disk, restore brings it back (nothing is ever really deleted)"""
    get_project(pid)
    if export_running(pid) or SHORTS.get(pid, {}).get("state") == "running":
        raise HTTPException(409, "The project is rendering: move it to the trash when the render is finished")
    return {"ok": True, "project": store.trash(pid, True)["id"]}


@app.post("/api/projects/{pid}/restore")
def restore_project(pid: str):
    get_project(pid)
    return {"ok": True, "project": store.trash(pid, False)["id"]}



# ---------- export: render the timeline to one mp4 (originals untouched, one job at a time) ----------
EXPORT: dict[str, dict] = {}


def export_job(pid: str):
    st = EXPORT[pid]
    d = store.pdir(pid) / "export"
    try:
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
        p = store.load(pid)
        W, H, F = p["format"]["width"], p["format"]["height"], p["format"]["fps"]
        parts = []
        for e in view(p)["timeline"]:
            if e.get("off") or not e.get("clip_id"):
                continue
            src = next(store.cdir(pid, e["clip_id"]).glob("original.*"), None)
            if src:
                has_a = p["clips"][e["clip_id"]].get("audio", True) is not False
                parts += [(src, s, t, has_a) for s, t in e.get("segs", [])]
        if not parts:
            raise RuntimeError("Nothing to export: the timeline is empty")
        st.update(total=len(parts), done=0, sec_total=round(sum(t - s for _, s, t, _a in parts), 1), sec_done=0.0, t0=time.time())
        vf = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black,fps={F},setsar=1,format=yuv420p"
        lst = d / "list.txt"
        with lst.open("w") as fh:
            for n, (src, s, t, has_a) in enumerate(parts):
                if st.get("cancel"):
                    st.update(state="cancelled")
                    return
                out = d / f"s{n:05d}.mp4"
                silent = [] if has_a else ["-f", "lavfi", "-t", f"{t - s:.3f}", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v:0", "-map", "1:a:0", "-shortest"]
                media._run(["ffmpeg", "-y", "-v", "error", "-ss", f"{s:.3f}", "-to", f"{t:.3f}", "-i", str(src), *silent,
                            "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac",
                            "-ar", "48000", "-ac", "2", "-b:a", "160k", "-threads", "2", str(out)])
                fh.write(f"file '{out.name}'\n")
                st["done"] = n + 1
                st["sec_done"] += t - s
        final = store.pdir(pid) / "export.mp4"
        tmp = store.pdir(pid) / "export.part.mp4"
        media._run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    "-movflags", "+faststart", str(tmp)])
        if st.get("cancel"):
            st.update(state="cancelled")
            return
        tmp.replace(final)
        st.update(state="done")
    except Exception as ex:  # noqa: BLE001 - shown in the UI
        st.update(state="error", error=str(ex)[:300])
    finally:
        shutil.rmtree(d, ignore_errors=True)


RDIR = Path(os.environ.get("CLIPCUT_DATA", "/data")) / "render"


def worker_alive() -> bool:
    """The renderer container (graphics baked in) touches a heartbeat file; without it we fall back to the plain cut."""
    if os.environ.get("CLIPCUT_RENDER_GRAPHICS") != "1":   # the graphics renderer is unfinished: off unless explicitly enabled
        return False
    try:
        return time.time() - float((RDIR / "heartbeat").read_text()) < 15
    except (OSError, ValueError):
        return False


def worker_up() -> bool:
    """The render container is running (heartbeat), whatever CLIPCUT_RENDER_GRAPHICS says: Shorts use it to carry the graphics over."""
    try:
        if time.time() - float((RDIR / "heartbeat").read_text()) < 15:
            return True
    except (OSError, ValueError):
        pass
    try:   # the worker only beats between jobs: a job that reported progress in the last 5 minutes means it is alive and busy
        return any(time.time() - f.stat().st_mtime < 300 and '"state": "running"' in f.read_text() for f in (RDIR / "status").glob("*.json"))
    except OSError:
        return False


def worker_status(pid: str) -> dict | None:
    try:
        return json.loads((RDIR / "status" / f"{pid}.json").read_text())
    except (OSError, ValueError):
        return None


@app.post("/api/projects/{pid}/export")
def export_start(pid: str, plain: bool = False, scene: int | None = None, to: int | None = None):
    """scene..to = 1-based timeline numbers (to defaults to scene; switched-off scenes are skipped): render only those scenes (with graphics) to export-scene.mp4, for quick checks."""
    store.load(pid)
    if scene is not None and not worker_alive():
        raise HTTPException(409, "Single-scene render needs the graphics renderer (start with CLIPCUT_RENDER_GRAPHICS=1 and the render profile)")
    if worker_alive() and not plain:
        st = worker_status(pid)
        if st and st.get("state") == "running":
            return export_status(pid)
        (RDIR / "queue").mkdir(parents=True, exist_ok=True)
        (RDIR / "queue" / f"{pid}.cancel").unlink(missing_ok=True)
        (RDIR / "status").mkdir(parents=True, exist_ok=True)
        (RDIR / "status" / f"{pid}.json").write_text(json.dumps({"state": "running", "done": 0, "total": 0, "sec_done": 0.0, "sec_total": 0.0, "msg": "queued", "t0": time.time(), "error": ""}))
        job = RDIR / "queue" / f"{pid}.json"
        job.write_text(json.dumps({"pid": pid} if scene is None else {"pid": pid, "first": scene - 1, "last": (to or scene) - 1,
                                                                    "out": str(store.pdir(pid) / "export-scene.mp4")}))
        return export_status(pid)
    if EXPORT.get(pid, {}).get("state") == "running":
        return EXPORT[pid]
    EXPORT[pid] = {"state": "running", "done": 0, "total": 0, "error": "", "sec_done": 0.0, "sec_total": 0.0, "t0": time.time(), "cancel": False}
    POOL.submit(export_job, pid)
    return EXPORT[pid]


@app.get("/api/projects/{pid}/export")
def export_status(pid: str):
    store.load(pid)
    ws = worker_status(pid)
    if ws and (not EXPORT.get(pid) or ws.get("t0", 0) >= EXPORT[pid].get("t0", 0)):
        st = ws
    else:
        st = EXPORT.get(pid) or {"state": "idle", "done": 0, "total": 0, "error": ""}
    eta = None
    if st["state"] == "running" and st.get("sec_done", 0) > 0:   # seconds left, from the speed so far
        eta = round((time.time() - st["t0"]) * (st["sec_total"] - st["sec_done"]) / st["sec_done"])
    pct = round(100 * st["sec_done"] / st["sec_total"]) if st.get("sec_total") else 0
    return {**{k: v for k, v in st.items() if k != "t0"}, "eta": eta, "pct": pct, "file": (store.pdir(pid) / "export.mp4").exists(), "graphics": bool(ws and st is ws)}


@app.post("/api/projects/{pid}/export/cancel")
def export_cancel(pid: str):
    store.load(pid)
    ws = worker_status(pid)
    if ws and ws.get("state") == "running":
        (RDIR / "queue").mkdir(parents=True, exist_ok=True)
        (RDIR / "queue" / f"{pid}.cancel").write_text("1")
    if EXPORT.get(pid, {}).get("state") == "running":
        EXPORT[pid]["cancel"] = True
    return {"ok": True}


@app.get("/api/projects/{pid}/export/file")
def export_file(pid: str, scene: bool = False, inline: bool = False):
    f = store.pdir(pid) / ("export-scene.mp4" if scene else "export.mp4")
    if not f.exists():
        raise HTTPException(404, "not exported yet")
    return FileResponse(f, filename=None if inline else f"{store.load(pid)['name'][:60] or 'clipcut'}.mp4", media_type="video/mp4")



# ---------- Shorts: vertical 1080x1920 clips (captions burned in) cut from runs of scenes of the timeline ----------
SHORTS: dict[str, dict] = {}


def _playable(p: dict) -> list[dict]:
    lines = {l["id"]: l.get("text", "") for l in p.get("lines", [])}
    out = []
    for n, e in enumerate(view(p)["timeline"]):
        if e.get("off") or not e.get("clip_id") or not e.get("segs"):
            continue
        out.append({**e, "idx": n, "text": (e.get("unit") or lines.get(e.get("line_id"), "") or "").strip()})   # idx = position in the timeline the renderer page uses
    return out


def export_running(pid: str) -> bool:
    if EXPORT.get(pid, {}).get("state") == "running":
        return True
    ws = worker_status(pid)
    return bool(ws and ws.get("state") == "running" and worker_up() and time.time() - float(ws.get("t0", 0)) < 6 * 3600)


def _short_file_name(it: dict) -> str:
    """the name of the downloaded file: the Scheduler media library is searched by it, so it is stable and readable"""
    slug = re.sub(r"[^\w]+", "-", (it.get("title") or "short").lower(), flags=re.A).strip("-")[:50] or "short"
    return f"{slug}-{it['id']}.mp4"


def _short_update(pid: str, sid: str, fn) -> dict:
    with store.LOCK:
        d = store.pdir(pid) / "shorts"
        idx = _shorts_index(pid)
        it = next((i for i in idx if i["id"] == sid), None)
        if it is None:
            raise HTTPException(404, "Short not found")
        fn(it)
        store._write(d / "index.json", idx)
        return it


def _shorts_index(pid: str) -> list[dict]:
    f = store.pdir(pid) / "shorts" / "index.json"
    try:
        return json.loads(f.read_text())
    except (OSError, ValueError):
        return []


def _clean_title(t: str) -> str:
    return " ".join(str(t).split())[:90]


class ShortIn(BaseModel):
    first: str = Field(max_length=20)
    last: str = Field(max_length=20)
    title: str = Field("", max_length=100)      # extra hook drawn at the top (optional)
    name: str = Field("", max_length=100)       # the Short's own title (file name, list)
    mode: str = "fill"            # fill = crop the sides around x, blur = whole picture over a blurred copy
    x: float = Field(0.5, ge=0, le=1)
    captions: bool = True
    style: str = "pop"            # caption look, see shorts.STYLES
    graphics: bool = True         # carry over the scene graphics (icons, texts, animations): needs the render container
    intro: str = "off"            # title card: off | overlay (over the first frames) | before (a separate card before the video); needs the render container
    intro_sec: float = Field(1.6, ge=0.8, le=3.0)
    intro_icons: str = Field("", max_length=120)   # card intro: comma separated icon / brand logo names (see list_motion)
    intro_mark: str = Field("", max_length=60)    # card intro: the part of the title painted in the accent colour


def shorts_job(pid: str, sid: str, b: ShortIn):
    st = SHORTS[pid]
    try:
        p = store.load(pid)
        sc = _playable(p)
        ids = [e["id"] for e in sc]
        if b.first not in ids or b.last not in ids or ids.index(b.first) > ids.index(b.last):
            raise RuntimeError("Pick a first and last scene that are on the timeline (switched-off scenes are skipped)")
        parts = []
        for e in sc[ids.index(b.first):ids.index(b.last) + 1]:
            src = next(store.cdir(pid, e["clip_id"]).glob("original.*"), None)
            if not src:
                continue
            has_a = p["clips"][e["clip_id"]].get("audio", True) is not False
            words = store.read_words(pid, e["clip_id"])
            parts += [(src, s, t, has_a, words) for s, t in e["segs"]]
        total = sum(t - s for _, s, t, _a, _w in parts)
        if not parts or total <= 0:
            raise RuntimeError("Nothing to render in these scenes")
        if total > shorts.MAX_SEC:
            raise RuntimeError(f"Too long: {total:.0f} s, a Short is at most {shorts.MAX_SEC:.0f} s")
        st.update(total=len(parts), done=0, sec_total=round(total, 1), sec_done=0.0, t0=time.time())
        d = store.pdir(pid) / "shorts"
        d.mkdir(exist_ok=True)
        run = sc[ids.index(b.first):ids.index(b.last) + 1]
        hook = b.title or run[0]["text"]
        if b.graphics and worker_up():   # the render container draws the scene graphics for 9:16 and composites everything (see render/worker.py render_short)
            st["graphics"] = True
            adir = RDIR / "shorts" / sid
            shutil.rmtree(adir, ignore_errors=True)
            adir.mkdir(parents=True)
            scenes = []
            for k, e in enumerate(run):
                af = adir / f"s{k:03d}.ass"
                af.write_text(shorts.ass(store.read_words(pid, e["clip_id"]), [tuple(x) for x in e["segs"]], b.title.strip(), hook=(k == 0 and bool(b.title.strip())), style=b.style), encoding="utf-8")   # the scene graphics already carry the title: a hook only when you typed one
                scenes.append({"i": e["idx"], "ass": str(af)})
            intro = None
            if b.intro == "card":   # animated opening card without the face: logo(s) pop, the title appears word by word, an accent bar draws under it
                itext = _clean_title(b.title.strip() or b.name.strip() or hook)
                icons = [x.strip() for x in b.intro_icons.split(",") if x.strip()][:3]
                els = [{"id": "bg", "type": "shape", "x": 0, "y": 0, "w": 100, "h": 100, "style": {"bg": "#0d0d11"}},
                       {"id": "g1", "type": "circle", "x": -25, "y": 4, "w": 95, "h": 53, "style": {"bg": "#d9f24a2b"}, "anim_in": {"name": "scale", "at": 0, "dur": 1.0, "ease": "out"}, "loop": "float"},
                       {"id": "g2", "type": "circle", "x": 40, "y": 58, "w": 95, "h": 53, "style": {"bg": "#d9f24a1c"}, "anim_in": {"name": "scale", "at": 0.15, "dur": 1.0, "ease": "out"}, "loop": "pulse"},
                       {"id": "fr", "type": "shape", "x": 4, "y": 2.5, "w": 92, "h": 95, "style": {"bg": "transparent", "border": "#d9f24a55", "radius": 2.5}, "anim_in": {"name": "draw", "at": 0.05, "dur": 0.9, "ease": "expo"}}]
                wi = 24 if len(icons) < 2 else 18
                x0 = 50 - (wi * len(icons) + 3 * (len(icons) - 1)) / 2
                for q, nm in enumerate(icons):
                    els.append({"id": f"ic{q}", "type": "icon", "x": round(x0 + q * (wi + 3), 1), "y": 30, "w": wi, "text": "", "style": {"color": "accent"}, "anim_in": {"name": "pop", "at": 0.1 + q * 0.12, "dur": 0.5, "ease": "spring"}, "loop": "float", "icon": nm})
                els.append({"id": "title", "type": "text", "x": 5, "y": 46, "w": 80, "text": itext, "style": {"size": 7.6, "weight": 900, "color": "white", "align": "center"}, "anim_in": {"name": "words", "at": 0.35, "dur": 0.45, "stagger": 0.09, "ease": "out"}})
                els.append({"id": "bar", "type": "shape", "x": 30, "y": 76, "w": 40, "h": 0.9, "style": {"bg": "accent", "radius": 1}, "anim_in": {"name": "draw", "at": 0.9, "dur": 0.6, "ease": "expo"}})
                intro = {"mode": "card", "spec": {"bg": "#111114", "effects": [], "elements": els}, "sec": b.intro_sec}
            elif b.intro in ("overlay", "before"):
                itext = (b.title.strip() or b.name.strip() or hook)
                (adir / "intro.ass").write_text(shorts.intro_ass(itext, b.style, b.intro_sec, cover=(b.intro == "before")), encoding="utf-8")
                intro = {"mode": b.intro, "ass": str(adir / "intro.ass"), "sec": b.intro_sec}
            name = f"{pid}-{sid}"
            (RDIR / "status").mkdir(parents=True, exist_ok=True)
            (RDIR / "queue").mkdir(parents=True, exist_ok=True)
            (RDIR / "queue" / f"{name}.cancel").unlink(missing_ok=True)
            (RDIR / "status" / f"{name}.json").write_text(json.dumps({"state": "running", "done": 0, "total": len(scenes), "sec_done": 0.0, "sec_total": round(total, 1), "msg": "queued", "t0": time.time(), "error": ""}))
            (RDIR / "queue" / f"{name}.json").write_text(json.dumps({"pid": pid, "short": {"sid": sid, "out": str(d / f"{sid}.mp4"), "mode": b.mode, "x": b.x, "captions": b.captions, "graphics": True, "intro": intro, "scenes": scenes}}))
            last_beat = time.time()
            while True:
                time.sleep(1)
                if st.get("cancel"):
                    (RDIR / "queue" / f"{name}.cancel").write_text("1")
                ws = worker_status(name) or {}
                st.update(done=ws.get("done", 0), sec_done=ws.get("sec_done", 0.0), msg=ws.get("msg", ""))
                if worker_up():
                    last_beat = time.time()
                elif time.time() - last_beat > 60:
                    raise RuntimeError("The render container stopped")
                if ws.get("state") in ("done", "error", "cancelled"):
                    break
            shutil.rmtree(adir, ignore_errors=True)
            if ws["state"] == "error":
                raise RuntimeError(ws.get("error") or "render failed")
            if ws["state"] == "cancelled":
                st["cancel"] = True
                raise RuntimeError("cancelled")
        else:
            st["graphics"] = False

        def prog(n, sec):
            st["done"] = n
            st["sec_done"] += sec
        if not st.get("graphics"):   # plain cut: no render container (or graphics switched off)
            shorts.render(parts, d / f"{sid}.mp4", d / f"work-{sid}", hook, b.mode, b.x, b.captions, p["format"]["fps"], prog, lambda: bool(st.get("cancel")), style=b.style)
        with store.LOCK:
            idx = _shorts_index(pid) + [{"id": sid, "title": b.name or b.title, "first": b.first, "last": b.last, "dur": round(total, 1), "mode": b.mode, "style": b.style, "graphics": bool(st.get("graphics")), "sig": _sig(_spoken(p), b.first, b.last), "created": time.time()}]
            store._write(d / "index.json", idx)
        st.update(state="done")
    except Exception as ex:  # noqa: BLE001 - shown in the UI
        st.update(state="cancelled" if st.get("cancel") else "error", error=str(ex)[:300])


PLANNING: dict[str, dict] = {}


def _items_view(pid: str, sc: list[dict]) -> list[dict]:
    """rendered Shorts + what Claude added through MCP (recommendations, posts) + the words spoken in them"""
    ids = [x["id"] for x in sc]
    out = []
    for it in _shorts_index(pid):
        i, j = (ids.index(it["first"]), ids.index(it["last"])) if it.get("first") in ids and it.get("last") in ids else (0, -1)
        out.append({**it, "file_name": _short_file_name(it), "transcript": " ".join(x["text"] for x in sc[i:j + 1])[:3000],
                    "stale": bool(it.get("sig")) and it.get("sig") != _sig(sc, it.get("first", ""), it.get("last", ""))})   # the scenes changed since this Short was rendered
    return out


def _video_posts(pid: str) -> list[dict]:
    try:
        return json.loads((store.pdir(pid) / "publish.json").read_text()).get("posts", [])
    except (OSError, ValueError):
        return []


def _plan_file(pid: str) -> Path:
    return store.pdir(pid) / "shorts" / "plan.json"


def _sig(sc: list[dict], first: str, last: str) -> str:
    """fingerprint of what is said in a run of scenes: when the clips or the cut change, titles and recommendations made for the old content are stale"""
    ids = [x["id"] for x in sc]
    if first not in ids or last not in ids:
        return ""
    i, j = ids.index(first), ids.index(last)
    return hashlib.sha1("|".join(f'{x["id"]}:{x["text"]}:{round(x["dur"], 1)}' for x in sc[i:j + 1]).encode()).hexdigest()[:10]


def _plan_load(pid: str, sc: list[dict]) -> dict | None:
    try:
        pl = json.loads(_plan_file(pid).read_text())
    except (OSError, ValueError):
        return None
    raw = pl.get("items", [])
    items = shorts.valid_items(raw, sc)
    sigs = {(r.get("first"), r.get("last")): r.get("sig") for r in raw}
    fresh = [i for i in items if not sigs.get((i["first"], i["last"])) or sigs[(i["first"], i["last"])] == _sig(sc, i["first"], i["last"])]
    if not fresh or len(fresh) < len(raw):
        return None          # the scenes or their words changed: the picks (titles, reasons) are made again
    if any(not sigs.get((i["first"], i["last"])) for i in fresh):
        _plan_save(pid, fresh, pl.get("by", "ai"), sc)   # plans from before signatures: sign them now
    return {"by": pl.get("by", "ai"), "items": fresh}


def _plan_save(pid: str, items: list[dict], by: str, sc: list[dict]) -> None:
    f = _plan_file(pid)
    f.parent.mkdir(exist_ok=True)
    store._write(f, {"by": by, "items": [{**{k: i.get(k, "") for k in ("first", "last", "title", "why")}, "sig": _sig(sc, i["first"], i["last"])} for i in items]})


def _plan_ai(pid: str):
    st = PLANNING[pid]
    try:
        p = store.load(pid)
        sc = _spoken(p)
        items = shorts.pick_ai([{"id": e["id"], "dur": e["dur"], "text": e["text"]} for e in sc], p["name"])
        if not items:
            raise RuntimeError("the model found no self-contained topic")
        _plan_save(pid, items, "ai", sc)
        st.update(state="done")
    except Exception as ex:  # noqa: BLE001 - shown in the UI
        st.update(state="error", error=str(ex)[:200])


def _spoken(p: dict) -> list[dict]:
    """playable scenes with what is SAID in them (the script line is often a heading or empty)"""
    out = []
    for e in _playable(p):
        w = store.read_words(p["id"], e["clip_id"])[e["a"]:e["b"] + 1]
        out.append({**e, "text": " ".join(x["t"] for x in w if any(x["s"] >= s - 0.02 and x["e"] <= t + 0.02 for s, t in e["segs"])).strip() or e["text"]})
    return out


@app.get("/api/projects/{pid}/shorts")
def shorts_list(pid: str):
    p = get_project(pid)
    sc = _spoken(p)
    st = SHORTS.get(pid) or {"state": "idle"}
    pct = round(100 * st.get("sec_done", 0) / st["sec_total"]) if st.get("sec_total") else 0
    plan = _plan_load(pid, sc)
    pl = PLANNING.get(pid, {})
    if plan is None and pl.get("state") == "done":
        PLANNING.pop(pid, None); pl = {}        # the finished picks went stale (clips changed): pick again
    if plan is None and pl.get("state") != "running" and os.environ.get("OPENROUTER_API_KEY") and len(sc) > 2 and pl.get("state") != "error":
        PLANNING[pid] = {"state": "running"}      # pick the topics in the background; the panel polls until they arrive
        import threading
        threading.Thread(target=_plan_ai, args=(pid,), daemon=True).start()
        pl = PLANNING[pid]
    if plan is None:
        basic = [{**x, "why": "Basic pick by length only: ask Claude (MCP) or set OPENROUTER_API_KEY to choose by topic."} for x in shorts.plan([{"id": e["id"], "dur": e["dur"], "text": e["text"]} for e in sc])[:3]]
        plan = {"by": "basic", "items": basic}
    return {"scenes": [{"id": e["id"], "clip": e["clip_id"], "thumb": bool(p["clips"].get(e["clip_id"], {}).get("thumb")), "proxy": p["clips"].get(e["clip_id"], {}).get("proxy") == "ready", "t0": round(float(e.get("t0") or 0), 2), "dur": round(e["dur"], 1), "text": e["text"][:120]} for e in sc],
            "styles": [{"id": k, "name": v["name"]} for k, v in shorts.STYLES.items()],
            "suggestions": plan["items"], "plan": {"by": plan["by"], "state": pl.get("state", "idle"), "error": pl.get("error", "")},
            "renderer": worker_up(), "export_running": export_running(pid), "video_posts": _video_posts(pid), "items": _items_view(pid, sc), "job": {k: v for k, v in st.items() if k not in ("t0", "cancel")}, "pct": pct,
            "limits": {"soft": shorts.SOFT_SEC, "max": shorts.MAX_SEC}}


class SuggestionIn(BaseModel):
    title: str = Field(max_length=100)
    description: str = Field(max_length=5000)
    hashtags: list[str] = Field(default_factory=list, max_length=15)
    keywords: list[str] = Field(default_factory=list, max_length=40)   # YouTube "Tags" field (no #), 500 characters in total
    first_comment: str = Field("", max_length=500)


@app.put("/api/projects/{pid}/shorts/{sid}/suggestion")
def short_suggestion_set(pid: str, sid: str, b: SuggestionIn):
    """Claude (MCP) stores the recommendations of one Short: title, description, hashtags, first comment"""
    store.load(pid)
    if not shorts.SID_RE.match(sid):
        raise HTTPException(404, "not found")
    tags = [("#" + t.lstrip("#").replace(" ", "")) for t in b.hashtags if t.strip("# ")]
    kws, used = [], 0
    for k in b.keywords:
        k = " ".join(k.replace("#", " ").replace(",", " ").split())
        if k and used + len(k) + 1 <= 500 and k.lower() not in [x.lower() for x in kws]:
            kws.append(k); used += len(k) + 1
    if len(kws) < 8:
        raise HTTPException(422, "keywords are required: 8-15 YouTube tag phrases (no #, most important first, max 500 characters in total); the window shows them with a Copy button")
    # RULE: the first 200 characters of the description (all YouTube shows before "more") must carry the search keywords: enforced here, not only in the instructions
    head = b.description.strip()[:200].lower()
    stop = {"how", "the", "and", "for", "your", "with", "from", "that", "this", "what", "you", "are", "not", "get", "use"}
    pool = [k.lower() for k in kws] or [w for w in re.findall(r"[a-z0-9.]+", b.title.lower()) if len(w) > 3 and w not in stop]
    hits = [k for k in pool if k in head or (" " in k and all(w in head for w in k.split() if w not in stop))]
    if len(hits) < min(2, len(pool)):
        raise HTTPException(422, "The first 200 characters of the description must contain the main search keywords (at least 2 of the title/keyword phrases). Rewrite the description so the opening sentence carries them, then save again.")
    _short_update(pid, sid, lambda it: it.__setitem__("suggestion", {"title": b.title.strip(), "description": b.description.strip(), "hashtags": tags, "keywords": kws, "first_comment": b.first_comment.strip(), "at": time.time()}))
    return {"saved": True}


class PostRec(BaseModel):
    network: str = Field(max_length=20)
    format: str = Field("", max_length=20)
    status: str = Field("draft", max_length=12)          # draft | scheduled | published
    scheduled_at: str = Field("", max_length=40)
    post_id: str = Field("", max_length=80)
    note: str = Field("", max_length=300)


class PostsIn(BaseModel):
    target: str = Field(max_length=20)                   # "video" or a Short id
    posts: list[PostRec] = Field(max_length=12)


@app.put("/api/projects/{pid}/published")
def posts_set(pid: str, b: PostsIn):
    """Claude (MCP) records the Scheduler posts it created for the video or a Short, so the editor can show them"""
    store.load(pid)
    rec = [{**p.model_dump(), "at": time.time()} for p in b.posts]
    if b.target == "video":
        f = store.pdir(pid) / "publish.json"
        store._write(f, {"posts": _video_posts(pid) + rec})
    elif shorts.SID_RE.match(b.target):
        _short_update(pid, b.target, lambda it: it.__setitem__("posts", it.get("posts", []) + rec))
    else:
        raise HTTPException(422, "target must be 'video' or a Short id")
    return {"saved": len(rec)}


class PlanItem(BaseModel):
    first: str = Field(max_length=20)
    last: str = Field(max_length=20)
    title: str = Field("", max_length=90)
    why: str = Field("", max_length=240)


class PlanIn(BaseModel):
    items: list[PlanItem] = Field(max_length=6)


@app.put("/api/projects/{pid}/shorts/plan")
def shorts_plan_set(pid: str, b: PlanIn):
    """an agent (MCP) stores its own picks: runs of consecutive scenes, one idea each, chosen by what is said"""
    sc = _spoken(get_project(pid))
    items = shorts.valid_items([i.model_dump() for i in b.items], sc)
    if not items:
        raise HTTPException(422, f"No valid pick: scenes must exist, be in order, not overlap and last {shorts.MIN_SEC:.0f}-{shorts.MAX_SEC:.0f} s")
    _plan_save(pid, items, "agent", sc)
    PLANNING.pop(pid, None)
    return {"saved": len(items), "dropped": len(b.items) - len(items), "items": items}


@app.post("/api/projects/{pid}/shorts/plan")
def shorts_plan_again(pid: str):
    store.load(pid)
    if PLANNING.get(pid, {}).get("state") != "running":
        PLANNING[pid] = {"state": "running"}
        import threading
        threading.Thread(target=_plan_ai, args=(pid,), daemon=True).start()
    return shorts_list(pid)


@app.post("/api/projects/{pid}/shorts")
def shorts_start(pid: str, b: ShortIn):
    store.load(pid)
    if b.mode not in shorts.MODES or b.style not in shorts.STYLES:
        raise HTTPException(422, "mode must be fill or blur, style one of " + ", ".join(shorts.STYLES))
    if export_running(pid):
        raise HTTPException(409, "The project is rendering: start a Short when it is finished")
    if SHORTS.get(pid, {}).get("state") == "running":
        raise HTTPException(409, "A Short is already rendering")
    sid = "s" + store.nid("p")[1:]
    SHORTS[pid] = {"state": "running", "id": sid, "done": 0, "total": 0, "sec_done": 0.0, "sec_total": 0.0, "error": "", "t0": time.time(), "cancel": False}
    POOL.submit(shorts_job, pid, sid, b)
    return shorts_list(pid)


@app.post("/api/projects/{pid}/shorts/cancel")
def shorts_cancel(pid: str):
    store.load(pid)
    if SHORTS.get(pid, {}).get("state") == "running":
        SHORTS[pid]["cancel"] = True
    return {"ok": True}


@app.get("/api/projects/{pid}/shorts/{sid}/file")
def shorts_file(pid: str, sid: str, dl: bool = False):
    store.load(pid)
    if not shorts.SID_RE.match(sid):
        raise HTTPException(404, "not found")
    f = store.pdir(pid) / "shorts" / f"{sid}.mp4"
    if not f.exists():
        raise HTTPException(404, "not rendered")
    item = next((i for i in _shorts_index(pid) if i["id"] == sid), {})
    return FileResponse(f, filename=_short_file_name(item or {"id": sid}) if dl else None, media_type="video/mp4")


# ---------- graphics styles (stage 2): reusable styles + per-scene choice ----------
class StyleIn(BaseModel):
    id: str = Field(max_length=40)
    name: str = Field("", max_length=60)
    description: str = Field("", max_length=400)
    params: dict
    based_on: str | None = None


class StyleChoice(BaseModel):
    style_id: str | None = None
    overrides: dict = Field(default_factory=dict)


@app.get("/api/styles")
def styles_list():
    return graphics.all_styles()


@app.post("/api/styles")
def styles_save(b: StyleIn):
    try:
        return graphics.save(b.model_dump())
    except ValueError as ex:
        raise HTTPException(400, str(ex))


@app.put("/api/projects/{pid}/graphics")
def graphics_set(pid: str, b: StyleChoice):
    if b.style_id and not graphics.get(b.style_id):
        raise HTTPException(400, "unknown style id (see list_styles)")
    store.mutate(pid, lambda q: q.update(graphics={"style_id": b.style_id}))
    return {"style_id": b.style_id}


@app.put("/api/projects/{pid}/timeline/{eid}/fx")
def scene_fx(pid: str, eid: str, b: StyleChoice):
    if b.style_id and not graphics.get(b.style_id):
        raise HTTPException(400, "unknown style id (see list_styles)")
    if len(str(b.overrides)) > 4000:
        raise HTTPException(400, "overrides too large")

    def f(q):
        e = next((z for z in q["timeline"] if z["id"] == eid), None)
        if e is None:
            raise HTTPException(404, "scene not found")
        e["fx"] = {"style_id": b.style_id, "overrides": b.overrides} if (b.style_id or b.overrides) else None
    store.mutate(pid, f)
    return {"ok": True}



class GfxIn(BaseModel):
    layout: str | None = None
    props: dict | None = None
    spec: dict | None = None
    transition: dict | None = None
    speaker: str | None = None
    needs: list[dict] | None = None
    assets: dict | None = None
    note: str | None = None
    clear: bool = False


@app.get("/api/motion")
def motion_ref():
    return graphics.MOTION


@app.get("/api/layouts")
def layouts_list():
    return graphics.LAYOUTS


@app.put("/api/projects/{pid}/timeline/{eid}/gfx")
def scene_gfx(pid: str, eid: str, b: GfxIn):
    def f(q):
        e = next((z for z in q["timeline"] if z["id"] == eid), None)
        if e is None:
            raise HTTPException(404, "scene not found")
        old_note = (e.get("gfx") or {}).get("note", "")
        new = graphics.clean_gfx(b.model_dump(exclude_none=True), e.get("gfx"))
        if new and new.get("note") and new["note"] != old_note:   # a note on a scene is a request: the agent picks it up
            i = q["timeline"].index(e)
            q.setdefault("requests", []).append({"id": store.nid("r"), "kind": "note", "entry_id": eid, "state": "open", "at": time.time(), "summary": "",
                                                 "text": f"Note on scene {i + 1}: {new['note']}", "progress": {"done": 0, "total": 1, "msg": ""}})
        for aid in (new or {}).get("assets", {}).values():
            if aid not in q.get("assets", {}):
                raise HTTPException(400, "unknown asset id")
        e["gfx"] = new
    try:
        store.mutate(pid, f)
    except ValueError as ex:
        raise HTTPException(400, str(ex))
    return view(store.load(pid))


ASSET_EXT = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif",
             ".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime"}


@app.put("/api/projects/{pid}/assets")
async def asset_upload(pid: str, request: Request):
    """A screenshot or short video for a graphics slot (raw body, like clip uploads)."""
    name = os.path.basename(unquote(request.headers.get("x-file-name", "")))[:120] or "image"
    ext = Path(name).suffix.lower()
    if ext not in ASSET_EXT:
        raise HTTPException(400, "use png, jpg, webp, gif, mp4, webm or mov")
    store.load(pid)
    aid = store.nid("a")
    d = store.pdir(pid) / "assets"
    d.mkdir(exist_ok=True)
    size = 0
    try:
        with (d / f"{aid}{ext}.part").open("wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > 300 * 1024 * 1024:
                    raise HTTPException(413, "asset too large (300 MB max)")
                out.write(chunk)
        (d / f"{aid}{ext}.part").replace(d / f"{aid}{ext}")
    except BaseException:
        (d / f"{aid}{ext}.part").unlink(missing_ok=True)
        raise
    kind = "video" if ASSET_EXT[ext].startswith("video") else "image"
    store.mutate(pid, lambda q: q.setdefault("assets", {}).__setitem__(aid, {"name": name, "kind": kind, "ext": ext}))
    return {"id": aid, "kind": kind, "name": name}


ASSET_IMPORT_PREFIXES = ("https://api.persocia.com/media/scheduler/",)   # only the user's own Scheduler media library: the server never fetches arbitrary URLs


class AssetImportIn(BaseModel):
    url: str = Field(max_length=800)
    name: str = Field("", max_length=120)


@app.post("/api/projects/{pid}/assets/import")
def asset_import(pid: str, b: AssetImportIn):
    """Pull a picture/video (a meme, a reaction, a logo) from the Scheduler media library into the project, so the AI can fill a graphics slot without the user adding a file"""
    import httpx
    from urllib.parse import urlparse
    if not b.url.startswith(ASSET_IMPORT_PREFIXES):
        raise HTTPException(422, "only Scheduler media links (https://api.persocia.com/media/scheduler/...) can be imported")
    store.load(pid)
    m = re.search(r"\.(png|jpe?g|webp|gif|mp4|webm|mov)(?:\.|$)", urlparse(b.url).path, re.I) or re.search(r"\.(png|jpe?g|webp|gif|mp4|webm|mov)$", b.name, re.I)
    if not m:
        raise HTTPException(422, "cannot tell the file type: pass a name with the extension")
    ext = "." + m.group(1).lower()
    aid = store.nid("a")
    d = store.pdir(pid) / "assets"
    d.mkdir(exist_ok=True)
    part = d / f"{aid}{ext}.part"
    size = 0
    try:
        with httpx.stream("GET", b.url, timeout=60, follow_redirects=False) as r:
            if r.status_code != 200 or not r.headers.get("content-type", "").startswith(("image/", "video/")):
                raise HTTPException(422, f"the link did not return a picture or video ({r.status_code})")
            with part.open("wb") as out:
                for chunk in r.iter_bytes():
                    size += len(chunk)
                    if size > 60 * 1024 * 1024:
                        raise HTTPException(413, "file too large (60 MB max)")
                    out.write(chunk)
        part.replace(d / f"{aid}{ext}")
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    name = (b.name.strip() or f"scheduler{ext}")[:120]
    kind = "video" if ASSET_EXT[ext].startswith("video") else "image"
    store.mutate(pid, lambda q: q.setdefault("assets", {}).__setitem__(aid, {"name": name, "kind": kind, "ext": ext}))
    return {"id": aid, "kind": kind, "name": name}


@app.get("/assets/{pid}/{aid}")
def asset_file(pid: str, aid: str):
    try:
        a = store.load(pid).get("assets", {}).get(aid)
        f = store.pdir(pid) / "assets" / f"{store.check(aid)}{a['ext']}" if a else None
    except (ValueError, KeyError):
        raise HTTPException(404)
    if not f or not f.exists():
        raise HTTPException(404)
    return FileResponse(f, media_type=ASSET_EXT[a["ext"]])



# ---------- requests to the AI agent + its suggestions (everything goes through MCP, the UI only shows and approves) ----------
class ReqIn(BaseModel):
    text: str = Field("Add professional graphics to the scenes that need them", max_length=300)
    kind: str = "graphics"        # graphics | schedule | short_suggestion | autopilot (producer + editor do the whole video) (the schedule/short ones are handled by Claude through MCP, see mcp_server.py)
    target: str = Field("", max_length=20)   # "video" or a Short id
    params: dict = Field(default_factory=dict)


class ProposalIn(GfxIn):
    why: str = Field("", max_length=300)


@app.post("/api/projects/{pid}/requests")
def request_add(pid: str, b: ReqIn):
    if b.kind not in ("graphics", "schedule", "short_suggestion", "autopilot", "style_reference"):
        raise HTTPException(422, "unknown request kind")
    if b.kind != "graphics" and b.target != "video" and not shorts.SID_RE.match(b.target):
        raise HTTPException(422, "target must be 'video' or a Short id")
    if len(json.dumps(b.params)) > 2000:
        raise HTTPException(422, "params too large")

    def f(q):
        rs = q.setdefault("requests", [])
        if b.kind == "graphics":
            if not any(r["state"] == "open" and r.get("kind") in (None, "graphics") for r in rs):   # one open graphics request at a time
                rs.append({"id": store.nid("r"), "text": b.text, "state": "open", "at": time.time(), "summary": "", "progress": {"done": 0, "total": 0, "msg": ""}})
        elif not any(r["state"] == "open" and r.get("kind") == b.kind and r.get("target") == b.target for r in rs):
            rs.append({"id": store.nid("r"), "kind": b.kind, "target": b.target, "params": b.params, "text": b.text[:300], "state": "open", "at": time.time(), "summary": "", "progress": {"done": 0, "total": 0, "msg": ""}})
    store.mutate(pid, f)
    return view(store.load(pid))


@app.post("/api/projects/{pid}/requests/{rid}/cancel")
def request_cancel(pid: str, rid: str):
    def f(q):
        for r in q.get("requests", []):
            if r["id"] == rid and r["state"] == "open":
                r.update(state="done", summary="Stopped by you")
    store.mutate(pid, f)
    return view(store.load(pid))


@app.post("/api/projects/{pid}/requests/{rid}/done")
def request_done(pid: str, rid: str, summary: str = ""):
    def f(q):
        for r in q.get("requests", []):
            if r["id"] == rid:
                r.update(state="done", summary=summary[:300])
    store.mutate(pid, f)
    return {"ok": True}


@app.post("/api/projects/{pid}/requests/{rid}/progress")
def request_progress(pid: str, rid: str, total: int = 0, msg: str = "", done: int | None = None, stage: int | None = None, stages: str = ""):
    def f(q):
        for r in q.get("requests", []):
            if r["id"] == rid and r["state"] == "open":
                pr = r.setdefault("progress", {"done": 0, "total": 0, "msg": ""})
                pr.update(total=max(0, min(total, 500)) or pr["total"], msg=msg[:120])
                if done is not None:
                    pr["done"] = max(0, min(done, 500))
                if stages:   # "Read scenes|Pick scenes|Design|Done" (pipe separated)
                    pr["stages"] = [x[:30] for x in stages.split("|")[:8]]
                if stage is not None:
                    pr["stage"] = max(0, min(stage, 8))
    store.mutate(pid, f)
    return {"ok": True}


@app.put("/api/projects/{pid}/timeline/{eid}/proposal")
def proposal_set(pid: str, eid: str, b: ProposalIn):
    def f(q):
        e = next((z for z in q["timeline"] if z["id"] == eid), None)
        if e is None:
            raise HTTPException(404, "scene not found")
        g = graphics.clean_gfx({k: v for k, v in b.model_dump(exclude_none=True).items() if k != "why"}, None)
        g["why"] = b.why
        if g["needs"]:   # waits only when the user must add a file
            e["gfx_proposal"] = g
        else:            # nothing needed from the user: apply right away, the user can still edit or remove it
            g["auto"] = True
            e["gfx"] = g
            e.pop("gfx_proposal", None)
        for r in q.get("requests", []):   # every suggestion moves the progress bar of the open request
            if r["state"] == "open":
                pr = r.setdefault("progress", {"done": 0, "total": 0, "msg": ""})
                pr["done"] += 1
                pr["total"] = max(pr["total"], pr["done"])
    try:
        store.mutate(pid, f)
    except ValueError as ex:
        raise HTTPException(400, str(ex))
    return {"ok": True}


@app.post("/api/projects/{pid}/timeline/{eid}/proposal/{action}")
def proposal_answer(pid: str, eid: str, action: str, b: GfxIn | None = None):
    if action not in ("accept", "dismiss"):
        raise HTTPException(404)

    def f(q):
        e = next((z for z in q["timeline"] if z["id"] == eid), None)
        if e is None:
            raise HTTPException(404, "scene not found")
        g = e.pop("gfx_proposal", None)
        if g and action == "accept":
            g.pop("why", None)
            g["assets"] = {**g.get("assets", {}), **((b.assets if b else None) or {})}
            g["needs"] = [n for n in g["needs"] if n["slot"] not in g["assets"]]
            g["auto"] = True
            e["gfx"] = g
    store.mutate(pid, f)
    return view(store.load(pid))


# ---------- startup: resume interrupted jobs ----------
@app.on_event("startup")
def resume():
    store.DATA.mkdir(parents=True, exist_ok=True)
    on = stt.available()["enabled"]
    for pj in store.list_projects():
        p = store.load(pj["id"])
        for cid in list(p["clips"]):
            try:
                split_clip(p["id"], cid)
            except Exception:  # noqa: BLE001 - a bad clip must not block startup
                pass
        p = store.load(pj["id"])
        for cid, c in p["clips"].items():
            if not on:  # voice detection disabled: drop pending/failed speech jobs, keep the clips
                if c["status"] in ("queued", "probing", "transcribing", "error"):
                    set_clip(p["id"], cid, status="idle", error="")
            elif c["status"] in ("queued", "probing", "transcribing") or \
                    (c["status"] == "error" and c["error"].startswith(("No STT", "ELEVENLABS", "Voice detection"))):
                set_clip(p["id"], cid, status="queued", error="")
                submit_stt(p["id"], cid)
            if c.get("proxy") in ("none", "queued", "building") and not c.get("audio_only") and \
                    not (store.cdir(p["id"], cid) / "proxy.mp4").exists():
                POOL2.submit(proxy_job, p["id"], cid)


app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="static")
