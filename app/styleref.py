"""Style from a reference video: the user pastes a link to a video whose look they like; everything else happens under the hood.
The server downloads it (yt-dlp, only YouTube / Instagram / TikTok links), measures it (cuts, rhythm, palette) and cuts contact sheets and MOTION STRIPS
(dense frames around a cut: you can SEE how text and objects enter). Then an inbox request `style_reference` asks Claude to read it and save a reusable style
(colours, fonts, caption look, ANIMATIONS, pacing, rules). The video itself is deleted after a day; sheets + numbers stay."""
import json
import os
import re
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

from . import graphics, store

ROOT = Path(os.environ.get("CLIPCUT_DATA", "/data")) / "style-refs"
REL = "data/style-refs"           # as the host sees it (./data is mounted at /data), relative to the Clipcut folder
HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "www.instagram.com", "instagram.com", "www.tiktok.com", "tiktok.com", "vm.tiktok.com"}
ID_RE = re.compile(r"^x[0-9a-f]{8}$")
MAX_SEC = 1200
KEEP_VIDEO_SEC = 24 * 3600

GUIDE = """Read this reference like a director, then write the style (save_style). Look at EVERY sheet (Read the image files) and every motion strip.
1. TYPE: how many fonts, thin/bold/serif, one accent word per line? Sizes, position, case. Caption look (none / lines / one word / karaoke).
2. COLOUR: take `palette.dominant`, make 4 shades (dark, mid, light, tint) + the accent; light or dark theme (`avg_luma`). One brand, not ransom notes.
3. ANIMATION (look at the MOTION STRIPS, 14 frames 0.1 s apart): how does text enter (fade, rise, pop, blur-to-sharp = `blur`/`zoom-blur`, word by word = `words`, typewriter, wipe, draw)? how long (dur), which easing (out/spring/expo), stagger between words, hold time, how it leaves (anim_out), loops on objects (float/pulse), speaker moves (zoom / punch / pan / shake: size and timing). Map each to the names in `vocabulary`. Never invent names.
4. RHYTHM: `cuts.per_min`, `avg_shot_s`: how often does something visual change? Where are the punch-ins? Is there a cold open?
5. ELEMENTS: icons, counters, memes, object cutouts, screenshots in rounded cards, label chips, step trackers, circles/underlines, textures (paper, grain, halftone): which ones and how often per minute.
6. SOUND (cannot be seen): note cues you can infer (pop on text, whoosh on cut) in rules.
Write the result as: save_style(style_id, name, description, params) with params like the built-in styles (see list_styles): transition (a plain dissolve), enter / exit (the main entrance/exit animation names), zoom, theme {bg, ink, muted, accent, line, radius, headline_weight}, colors, caption {mode, ...}, hooks, icons, motion {enter_dur, ease, stagger, hold_s, punch_every_s, loops}, rhythm {cuts_per_min, change_every_s}, and `rules`: 8-15 short, imperative English sentences an editor must follow literally (type, colour, animation names with durations, density, what never to do). Max 8 KB. Do not copy logos, text or footage of the reference: capture the LOOK and MOTION only.
Then: if params.apply is true call set_project_style(confirmed_by_user=true) for the project (the user pressed 'use'), otherwise just tell the user the style is saved. resolve_request with one line."""


def check_url(url: str) -> str:
    p = urlparse((url or "").strip())
    if p.scheme != "https" or p.username or p.port not in (None, 443) or (p.hostname or "").lower() not in HOSTS:
        raise ValueError("paste a link to a YouTube, Instagram or TikTok video")
    return url.strip()


def _d(ref: str) -> Path:
    if not ID_RE.match(ref or ""):
        raise ValueError("bad reference id")
    return ROOT / ref


def _set(ref: str, **kw) -> None:
    f = _d(ref) / "status.json"
    cur = json.loads(f.read_text()) if f.exists() else {}
    cur.update(kw)
    store._write(f, cur)


def status(ref: str) -> dict:
    d = _d(ref)
    st = json.loads((d / "status.json").read_text()) if (d / "status.json").exists() else {"state": "unknown"}
    an = d / "analysis.json"
    if st.get("state") == "done" and an.exists():
        st["analysis"] = json.loads(an.read_text())
    return st


def _run(cmd: list[str], timeout: int = 300) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


def _probe(video: Path) -> dict:
    r = _run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate:format=duration", "-of", "json", str(video)], 60)
    j = json.loads(r.stdout or "{}")
    s = (j.get("streams") or [{}])[0]
    n, dn = (s.get("r_frame_rate") or "30/1").split("/")
    return {"width": int(s.get("width") or 0), "height": int(s.get("height") or 0), "fps": round(float(n) / max(float(dn), 1), 1), "duration": round(float((j.get("format") or {}).get("duration") or 0), 1)}


def _cuts(video: Path) -> list[float]:
    r = _run(["ffmpeg", "-v", "info", "-nostats", "-i", str(video), "-vf", "select='gt(scene,0.3)',showinfo", "-an", "-f", "null", "-"], 600)
    return [round(float(m), 2) for m in re.findall(r"pts_time:([0-9.]+)", r.stderr)]


def _palette(video: Path) -> dict:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf", "fps=1/2,scale=32:18", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=600)
    raw = r.stdout
    buckets: dict[tuple, list] = {}
    luma = n = 0
    for i in range(0, len(raw) - 2, 3):
        rr, gg, bb = raw[i], raw[i + 1], raw[i + 2]
        mx, mn = max(rr, gg, bb), min(rr, gg, bb)
        luma += (0.2126 * rr + 0.7152 * gg + 0.0722 * bb) / 255
        n += 1
        if mx and (mx - mn) / mx > 0.28 and 40 < mx < 245:   # chromatic pixels only: skin tones and dark rooms must not drown the accent colours
            b = buckets.setdefault((rr >> 5, gg >> 5, bb >> 5), [0, 0, 0, 0])
            b[0] += 1; b[1] += rr; b[2] += gg; b[3] += bb
    top = sorted(buckets.values(), key=lambda b: -b[0])[:5]
    avg = luma / n if n else 0.5
    return {"dominant": ["#%02x%02x%02x" % (b[1] // b[0], b[2] // b[0], b[3] // b[0]) for b in top], "avg_luma": round(avg, 2), "mode": "light" if avg > 0.55 else "dark"}


def _sheets(video: Path, d: Path, info: dict) -> list[str]:
    iv = max(2.0, info["duration"] / 36)
    portrait = info["height"] > info["width"]
    vf = f"fps=1/{iv:.2f},scale=-2:360,tile=6x2" if portrait else f"fps=1/{iv:.2f},scale=480:-2,tile=4x3"
    _run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vf", vf, "-frames:v", "3", "-q:v", "4", str(d / "sheet%02d.jpg")], 300)
    return [f"{REL}/{d.name}/{p.name}" for p in sorted(d.glob("sheet*.jpg"))]


def strip(ref: str, at: float) -> str:
    """14 frames, 0.1 s apart, starting 0.2 s before `at`: shows how text/objects enter"""
    d = _d(ref)
    video = next(d.glob("ref.*"), None)
    if not video or video.suffix == ".part":
        raise RuntimeError("the reference video was already deleted (kept for one day): add the link again")
    at = max(0.0, float(at))
    out = d / f"strip_{int(at * 10):05d}.jpg"
    info = _probe(video)
    sc = "scale=-2:300" if info["height"] >= info["width"] else "scale=360:-2"
    _run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, at - 0.2):.2f}", "-t", "1.5", "-i", str(video), "-vf", f"fps=10,{sc},tile=7x2", "-frames:v", "1", "-q:v", "4", str(out)], 120)
    if not out.exists():
        raise RuntimeError("no frames at that time")
    return f"{REL}/{ref}/{out.name}"


def _analyze(ref: str, video: Path, url: str) -> dict:
    d = _d(ref)
    info = _probe(video)
    cuts = _cuts(video)
    shots = [b - a for a, b in zip([0.0] + cuts, cuts + [info["duration"]]) if b - a > 0.05]
    shots.sort()
    spots = [cuts[int(len(cuts) * q)] for q in (0.15, 0.4, 0.65, 0.9)] if len(cuts) >= 4 else [info["duration"] * q for q in (0.2, 0.4, 0.6, 0.8)]
    strips = []
    for t in spots:
        try:
            strips.append({"at": round(t, 1), "file": strip(ref, t)})
        except Exception:
            pass
    return {"id": ref, "url": url, **info, "orientation": "vertical" if info["height"] > info["width"] else "horizontal",
            "cuts": {"count": len(cuts), "per_min": round(len(cuts) / max(info["duration"] / 60, 0.1), 1), "avg_shot_s": round(sum(shots) / len(shots), 2) if shots else None,
                     "median_shot_s": round(shots[len(shots) // 2], 2) if shots else None},
            "palette": _palette(video), "sheets": _sheets(video, d, info), "strips": strips,
            "vocabulary": {"in": graphics.IN_ANIMS, "out": graphics.OUT_ANIMS, "ease": graphics.EASES, "loops": graphics.LOOPS, "speaker_fx": graphics.FX},
            "how_to": GUIDE}


def _purge() -> None:
    """the reference videos are only kept for a day (the sheets and numbers stay)"""
    for v in ROOT.glob("x*/ref.*") if ROOT.exists() else []:
        try:
            if time.time() - v.stat().st_mtime > KEEP_VIDEO_SEC:
                v.unlink()
        except OSError:
            pass


def _job(ref: str, url: str, pid: str, apply: bool) -> None:
    d = _d(ref)
    try:
        _set(ref, state="running", msg="downloading the video")
        r = _run([sys.executable, "-m", "yt_dlp", "-f", "bv*[height<=720]+ba/b[height<=720]", "--merge-output-format", "mp4", "--no-playlist", "--no-cache-dir", "--max-filesize", "250M",
                  "--match-filter", f"duration<={MAX_SEC}", "--socket-timeout", "30", "-o", str(d / "ref.%(ext)s"), url], 600)
        video = next((p for p in d.glob("ref.*") if p.suffix != ".part"), None)
        if not video:
            raise RuntimeError("could not download that video (private, too long (max 20 min), or the site refused): " + (r.stderr or r.stdout or "")[-200:].strip())
        _set(ref, msg="measuring cuts, colours and motion")
        an = _analyze(ref, video, url)
        store._write(d / "analysis.json", an)
        _set(ref, state="done", msg="done")

        def f(q):
            q.setdefault("requests", []).append({"id": store.nid("r"), "kind": "style_reference", "target": "video", "params": {"ref_id": ref, "url": url, "apply": apply},
                                                 "text": "Learn the style of a reference video", "state": "open", "at": time.time(), "summary": "", "progress": {"done": 0, "total": 0, "msg": ""}})
        store.mutate(pid, f)
    except Exception as e:   # shown in the editor
        _set(ref, state="error", msg=str(e)[:300])


def start(url: str, pid: str, apply: bool) -> str:
    url = check_url(url)
    store.load(pid)
    ROOT.mkdir(parents=True, exist_ok=True)
    _purge()
    ref = "x" + os.urandom(4).hex()
    _d(ref).mkdir()
    _set(ref, state="running", msg="starting", pid=pid, url=url)
    threading.Thread(target=_job, args=(ref, url, pid, apply), daemon=True).start()
    return ref
