"""Clipcut renderer. Watches /data/render/queue for jobs, renders the whole project WITH graphics, writes
/data/projects/<pid>/export.mp4 and progress to /data/render/status/<pid>.json.
Per scene: Chromium draws the overlay frames (transparent PNG) at exact scene time; ffmpeg composites
speaker video (layout, camera move), overlay, silent/assets and the transition from the previous scene."""
import hashlib
import re
import json
import math
import os
import shutil
import subprocess
import sys
import time
import traceback
import urllib.request
from pathlib import Path

DATA = Path(os.environ.get("CLIPCUT_DATA", "/data"))
BASE = os.environ.get("CLIPCUT_URL", "http://clipcut:8765")
QUEUE, STATUS = DATA / "render" / "queue", DATA / "render" / "status"
TMP = Path("/tmp/render")
# Only a plain crossfade: slide/wipe/push/zoom/flash style transitions look like PowerPoint and glitch when the speaker layout changes.
XF = {k: "fade" for k in ("glide", "dissolve", "dip-black", "whip", "zoom", "wipe", "slide-up", "push", "spin", "flash", "glitch", "blur")}


def _supported_xfade():
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-h", "filter=xfade"], capture_output=True, text=True)
        return set(re.findall(r"^\s+([a-z]+)\s+\d+\s+\.\.FV", r.stdout, re.M))
    except Exception:
        return set()


_OK = _supported_xfade()
if _OK:  # never let a transition name this ffmpeg build lacks kill a render
    for _k, _v in list(XF.items()):
        if _v not in _OK:
            print(f"warning: xfade '{_v}' missing in this ffmpeg, '{_k}' falls back to fade", flush=True)
            XF[_k] = "fade"


CACHE_HOURS = 24


def prune_cache():
    """delete cached scenes of any project that were not touched for 24 hours"""
    root = DATA / "render" / "cache"
    if not root.exists():
        return
    for d in root.iterdir():
        files = [f for f in d.rglob("*") if f.is_file()]
        if not files or time.time() - max(f.stat().st_mtime for f in files) > CACHE_HOURS * 3600:
            shutil.rmtree(d, ignore_errors=True)


def api(path):
    req = urllib.request.Request(BASE + path, headers={"Host": "localhost:8765"})
    return json.load(urllib.request.urlopen(req, timeout=60))


def even(x):
    return max(2, int(round(x / 2)) * 2)


class Job:
    def __init__(self, pid, name=None):
        self.pid, self.name = pid, name or pid
        self.sf = STATUS / f"{self.name}.json"
        self.st = {"state": "running", "done": 0, "total": 0, "sec_done": 0.0, "sec_total": 0.0, "msg": "starting", "t0": time.time(), "error": ""}
        self.save()

    def save(self):
        STATUS.mkdir(parents=True, exist_ok=True)
        tmp = self.sf.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.st))
        tmp.replace(self.sf)

    def cancelled(self):
        return (QUEUE / f"{self.name}.cancel").exists()


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed: {(r.stderr or '')[-600:]}")
    return r


def probe(path):
    r = run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "json", str(path)])
    return json.loads(r.stdout)["streams"]


def zexpr(meta, L, camera_dir):
    """scale factor of the speaker video over scene time t"""
    parts = []
    for f in meta.get("effects", []):
        c = f"clip((t-{f['at']})/{max(f['dur'], 0.05)},0,1)"
        if f["type"] == "zoom":
            parts.append(f"({f.get('from', 1) - 1}+({f['amount']}-{f.get('from', 1)})*{c})")
        elif f["type"] == "punch":
            parts.append(f"(({f['amount']}-1)*sin(PI*{c}))")
    if meta.get("camera"):
        parts.append(f"(0.05*t/{max(L, 0.1)})")
    return "1+" + "+".join(parts) if parts else "1"


WORKERS = int(os.environ.get("RENDER_WORKERS", "6"))


class ShotPool:
    """N headless Chromium pages (one per thread, each with its own playwright) that draw the overlay frames of one scene in parallel"""

    def __init__(self, pid, W, H, n=WORKERS, vert=False):
        import queue
        import threading
        self.q = [queue.Queue() for _ in range(n)]
        self.vert = vert
        self.threads = [threading.Thread(target=self._run, args=(x, pid, W, H), daemon=True) for x in self.q]
        self.ready = threading.Barrier(n + 1, timeout=180)
        for t in self.threads:
            t.start()
        self.ready.wait()

    def _run(self, q, pid, W, H):
        from playwright.sync_api import sync_playwright
        try:
            with sync_playwright() as p:
                br = p.chromium.launch(args=["--no-sandbox", "--host-resolver-rules=MAP localhost clipcut"])
                pg = br.new_page(viewport={"width": W, "height": H})
                pg.goto("http://localhost:8765/render.html?render=1" + ("&v=1" if self.vert else ""), wait_until="networkidle")
                pg.evaluate(f"window.__R.init('{pid}')")
                self.ready.wait()
                while True:
                    task = q.get()
                    if task is None:
                        break
                    i, frames, ovdir, job, box = task
                    try:
                        pg.evaluate("window.__R.scene(" + (json.dumps(i) if isinstance(i, dict) else str(i)) + ")")
                        for f, ts in frames:
                            if job.cancelled():
                                raise InterruptedError
                            pg.evaluate(f"window.__R.t({ts:.4f})")
                            pg.screenshot(path=str(ovdir / f"{f:05d}.png"), omit_background=True)
                        box.append(None)
                    except BaseException as ex:  # noqa: BLE001 - handed to the caller
                        box.append(ex)
                br.close()
        except BaseException:  # noqa: BLE001
            traceback.print_exc()
            try:
                self.ready.abort()
            except Exception:
                pass

    def shoot(self, i, times, ovdir, job):
        n, m = len(times), len(self.q)
        per = -(-n // m)
        boxes = []
        for x, q in enumerate(self.q):
            part = [(f, times[f]) for f in range(x * per, min(n, (x + 1) * per))]
            if part:
                box = []
                boxes.append(box)
                q.put((i, part, ovdir, job, box))
        for box in boxes:
            while not box:
                time.sleep(0.02)
        for box in boxes:
            if box[0] is not None:
                raise box[0]

    def close(self):
        for q in self.q:
            q.put(None)


REGION = {"full": (0.0, 1.0), "left": (0.0, 0.45), "right": (0.55, 1.0)}   # visible part of the speaker video (fraction of the width)


def render_scene(pg, d, i, e, k, W, H, fps, bg, prev_still, out_dir, job, style_tr, prev_sp="full", pool=None):
    L = float(e["dur"])
    n = max(1, int(math.ceil(L * fps)))
    meta = pg.evaluate(f"window.__R.scene({i})")
    sp = meta["speaker"]
    # which parts of the scene have overlay content
    windows = [[0.0, L]] if meta["active"] else []
    ovdir = TMP / f"{job.pid}-ov{k}"
    shutil.rmtree(ovdir, ignore_errors=True)
    ovdir.mkdir(parents=True)
    ov_inputs, ov_filters = [], []
    glide = bool(W >= H and sp in REGION and prev_still and prev_sp in REGION and prev_sp != sp)
    T = max(0.2, min(0.7, L * 0.5))
    D = 0.8 * T if glide else 0.0   # the graphics wait until the camera glide is almost done, then fade/slide in
    if windows:
        times = [max(0.0, f / fps - D) * (L / max(L - D, 0.1)) for f in range(n)]   # scene time of the graphics, squeezed a little so the end still lines up
        pool.shoot(i, times, ovdir, job)
    clip = d["clips"][e["clip_id"]]
    src = next((DATA / "projects" / d["id"] / "clips" / e["clip_id"]).glob("original.*"))
    has_a = clip.get("audio", True) is not False
    segs = e.get("segs") or [[e["t0"], e["t1"]]]
    # ----- ffmpeg inputs
    inputs = ["-i", str(src)]
    idx = 1
    fc = []
    # speaker video + audio: trim and join the played parts
    for q, (s, t) in enumerate(segs):
        fc.append(f"[0:v]trim=start={s}:end={t},setpts=PTS-STARTPTS[v{q}]")
        if has_a:
            fc.append(f"[0:a]atrim=start={s}:end={t},asetpts=PTS-STARTPTS[a{q}]")
    N = len(segs)
    if has_a:
        fc.append("".join(f"[v{q}][a{q}]" for q in range(N)) + f"concat=n={N}:v=1:a=1[vc][ac]")
    else:
        fc.append("".join(f"[v{q}]" for q in range(N)) + f"concat=n={N}:v=1:a=0[vc]")
    # speaker geometry
    rw, rh, rx, ry = {"full": (W, H, 0, 0), "left": (even(W * 0.45), H, 0, 0), "card": (even(W * 0.21), even(H * 0.46), int(W * 0.75), int(H * 0.27)),
                      "hidden": (0, 0, 0, 0)}.get(sp, (W, H, 0, 0))
    z = zexpr(meta, L, 1 if i % 2 == 0 else -1)
    origins = [f.get("origin") for f in meta.get("effects", [])]
    orgy = "0" if "top" in origins else ("(ih-oh)" if "bottom" in origins else "(ih-oh)/2")
    fc.append(f"color=c={bg}:s={W}x{H}:r={fps}:d={L:.3f}[bgv]")
    # Landscape, speaker full / left / right: the speaker video is always drawn full size, background panels slide over it from the sides, so the
    # camera is cropped at the sides and glides while the graphics appear on the free side (and the reverse at the next scene), like the editor.
    RAD = even(W * 0.014)   # same as the editor's 1.4cqw corner radius for pictures
    fx = W >= H and sp in REGION
    a1, b1 = REGION.get(sp, (0.0, 1.0))
    a0, b0 = REGION.get(prev_sp, (a1, b1)) if glide else (a1, b1)
    P = f"clip(t/{T:.3f},0,1)"
    EZ = f"{P}*{P}*(3-2*{P})"
    A = f"({a0}+({a1}-{a0})*{EZ})" if glide else f"{a1}"      # left edge of the visible speaker (fraction of the width)
    B = f"({b0}+({b1}-{b0})*{EZ})" if glide else f"{b1}"      # right edge
    needL, needR = (a1 > 0 or (glide and a0 > 0)), (b1 < 1 or (glide and b0 < 1))
    # otherwise, like the editor preview: with the speaker as a card / hidden the graphics layer (opaque background) sits UNDER the speaker video
    under = bool(windows and not fx and sp in ("left", "right", "card", "hidden"))
    src_bg = "bgv"
    if under:
        inputs += ["-framerate", str(fps), "-i", str(ovdir / "%05d.png")]
        fc.append(f"[bgv][{idx}:v]overlay=0:0:format=auto:eof_action=pass[bgo]")
        src_bg = "bgo"
        idx += 1
    if sp != "hidden":
        dirx = 0.012 * (1 if i % 2 == 0 else -1) if meta.get("camera") else 0
        if fx:
            rw, rh = W, H
        fc.append(f"[vc]fps={fps}:start_time=0,tpad=stop_mode=clone:stop_duration=0.5,scale={rw}:{rh}:force_original_aspect_ratio=increase,crop={rw}:{rh},"
                  f"scale=w='iw*({z})':h='ih*({z})':eval=frame,crop={rw}:{rh}:x='(iw-ow)/2+{dirx}*ow*t/{max(L, 0.1)}':y='{orgy}'[sv]")
        if fx:
            fc.append(f"[{src_bg}][sv]overlay=x='(({A})+({B}))/2*{W}-0.5*{W}':y=0:eof_action=pass[b0]")
            cur = "b0"
            if needL:
                fc.append(f"color=c={bg}:s={W}x{H}:r={fps}:d={L:.3f}[pl]")
                fc.append(f"[{cur}][pl]overlay=x='({A})*{W}-{W}':y=0:eof_action=pass[b1p]"); cur = "b1p"
            if needR:
                fc.append(f"color=c={bg}:s={W}x{H}:r={fps}:d={L:.3f}[pr]")
                fc.append(f"[{cur}][pr]overlay=x='({B})*{W}':y=0:eof_action=pass[b2p]"); cur = "b2p"
            if needL or needR:
                # rounded corners on the speaker box: small background-coloured corner pieces that travel with the panel edges
                fc.append(f"color=c={bg}:s={RAD}x{RAD}:r={fps}:d={L:.3f},format=yuva420p,"
                          f"geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':a='if(gt(hypot(X,Y-{RAD}),{RAD}),255,0)',split=4[c1][c2][c3][c4]")
                fc.append("[c2]vflip[cbr];[c3]hflip[ctl];[c4]hflip,vflip[cbl]")
                if needR:
                    fc.append(f"[{cur}][c1]overlay=x='({B})*{W}-{RAD}':y=0:enable='lt({B},0.995)':eof_action=pass[k1]")
                    fc.append(f"[k1][cbr]overlay=x='({B})*{W}-{RAD}':y={H - RAD}:enable='lt({B},0.995)':eof_action=pass[k2]"); cur = "k2"
                else:
                    fc.append("[c1]nullsink;[cbr]nullsink")
                if needL:
                    fc.append(f"[{cur}][ctl]overlay=x='({A})*{W}':y=0:enable='gt({A},0.005)':eof_action=pass[k3]")
                    fc.append(f"[k3][cbl]overlay=x='({A})*{W}':y={H - RAD}:enable='gt({A},0.005)':eof_action=pass[k4]"); cur = "k4"
                else:
                    fc.append("[ctl]nullsink;[cbl]nullsink")
            fc.append(f"[{cur}]null[base0]")
        else:
            fc.append(f"[{src_bg}][sv]overlay={rx}:{ry}:eof_action=pass[base0]")
    else:
        fc.append(f"[{src_bg}]null[base0]")
    last = "base0"
    # overlay frames
    if windows and not under:
        inputs += ["-framerate", str(fps), "-i", str(ovdir / "%05d.png")]
        if glide:
            q = f"clip((t-{D:.3f})/0.5,0,1)"
            fc.append(f"[{idx}:v]format=rgba,fade=t=in:st={D:.3f}:d=0.4:alpha=1[ovf]")
            slide = f"{1 if sp == 'left' else -1}*(1-{q}*{q}*(3-2*{q}))*{int(W * 0.05)}" if sp in ("left", "right") else "0"   # the graphics also slide in from the right
            fc.append(f"[{last}][ovf]overlay=x='{slide}':y=0:format=auto:eof_action=pass[base1]")
        else:
            fc.append(f"[{last}][{idx}:v]overlay=0:0:format=auto:eof_action=pass[base1]")
        last = "base1"
        idx += 1
    # video assets (screen recordings) placed by the spec
    for sl in meta.get("slots", []):
        ap = DATA / "projects" / d["id"] / "assets" / f"{sl['asset']}{sl['ext']}"
        if not ap.exists():
            continue
        x0, y0, w0, h0 = sl["x"] / 100 * W, sl["y"] / 100 * H, sl["w"] / 100 * W, (sl["h"] or 60) / 100 * H
        inputs += ["-stream_loop", "-1", "-i", str(ap)]
        vs = next((q for q in probe(ap) if q.get("codec_type") == "video"), None)
        vw, vh = (vs.get("width") or w0, vs.get("height") or h0) if vs else (w0, h0)
        sc = min(w0 / vw, h0 / vh); ow, oh = even(vw * sc), even(vh * sc)
        # rounded corners: a one-frame rounded-rectangle mask, looped, merged as alpha
        fc.append(f"color=c=white:s={ow}x{oh}:r={fps}:d=0.05,format=gray,"
                  f"geq=lum='if(gt(hypot(max(0,max({RAD}-X,X-({ow}-1-{RAD}))),max(0,max({RAD}-Y,Y-({oh}-1-{RAD})))),{RAD}),0,255)',loop=loop=-1:size=1:start=0,fps={fps}[m{idx}]")
        speed = min(4.0, max(0.25, float(sl.get("speed") or 1)))   # asset.speed: 0.8 = 20 % slower
        cut = max(0.0, float(sl.get("trim") or 0))   # asset.trim_start: seconds cut from the start of the source video
        pre = f"trim=start={cut:.3f}," if cut else ""
        fc.append(f"[{idx}:v]{pre}setpts=(PTS-STARTPTS)/{speed},fps={fps},scale={ow}:{oh},format=yuva420p[asr{idx}]")
        # a screen recording appears like the graphics: after the camera glide, fading in and sliding in from the free side
        st0 = max(float(sl["at"]), D)
        q = f"clip((t-{st0:.3f})/0.5,0,1)"
        slide = f"{1 if sp == 'left' else -1}*(1-{q}*{q}*(3-2*{q}))*{int(W * 0.05)}" if sp in ("left", "right") else "0"
        fc.append(f"[asr{idx}][m{idx}]alphamerge,fade=t=in:st={st0:.3f}:d=0.4:alpha=1[as{idx}]")
        fc.append(f"[{last}][as{idx}]overlay=x='{int(x0)}+({even(w0)}-w)/2+{slide}':y='{int(y0)}+({even(h0)}-h)/2':enable='gte(t,{st0:.3f})':eof_action=pass[ob{idx}]")
        last = f"ob{idx}"
        idx += 1
    # transition from the previous scene (frozen last frame fades into this scene, like the preview)
    tr = (meta.get("transition") or {})
    ttype = tr.get("in") or style_tr.get("type", "dissolve")
    td = float(tr.get("dur") or style_tr.get("duration", 0.45))
    if prev_still and not glide and ttype not in ("cut", "none") and td > 0.05:
        td = min(td, L * 0.6, 0.35)
        inputs += ["-loop", "1", "-framerate", str(fps), "-t", f"{td:.3f}", "-i", str(prev_still)]
        # crossfade = the frozen last frame of the previous scene fades out ON TOP of this scene (ffmpeg 4.4 xfade repeated the frame after the fade)
        fc.append(f"[{idx}:v]scale={W}:{H},fps={fps},setsar=1,format=yuva420p,fade=t=out:st=0:d={td:.3f}:alpha=1,setpts=PTS-STARTPTS[st]")
        idx += 1   # the still is an input too: the silent audio below must get the next index
        fc.append(f"[{last}]format=yuv420p,setsar=1[cm]")
        fc.append("[cm][st]overlay=0:0:format=yuv420:eof_action=pass[ov]")
        last = "ov"
    if not has_a:
        inputs += ["-f", "lavfi", "-t", f"{L:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        amap = f"{idx}:a"
        idx += 1
    else:
        amap = "[ac]"
    out = out_dir / f"scene{k:03d}.mp4"
    cmd = ["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(fc), "-map", f"[{last}]", "-map", amap, "-t", f"{L:.3f}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", "-r", str(fps), "-video_track_timescale", "30000",
           "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "160k", str(out)]
    run(cmd)
    shutil.rmtree(ovdir, ignore_errors=True)
    still = out_dir / f"still{k:03d}.png"
    run(["ffmpeg", "-y", "-v", "error", "-sseof", "-0.12", "-i", str(out), "-frames:v", "1", str(still)])
    return out, still


def render(pid, first=None, last=None, out_path=None):
    from playwright.sync_api import sync_playwright
    job = Job(pid)
    d = api(f"/api/projects/{pid}")
    styles = {s["id"]: s for s in api("/api/styles")}
    st = styles.get((d.get("graphics") or {}).get("style_id") or "persocia", {})
    style_tr = (st.get("params") or {}).get("transition", {"type": "dissolve", "duration": 0.35})
    bg = ((st.get("params") or {}).get("theme") or {}).get("bg", "#f4f4ef").replace("#", "0x")
    fmt = d["format"]
    W, H, fps = even(fmt["width"]), even(fmt["height"]), fmt.get("fps") or 30
    scenes = [(i, e) for i, e in enumerate(d["timeline"]) if e.get("clip_id") and not e.get("off") and e.get("segs")]
    if first is not None:
        scenes = [(i, e) for i, e in scenes if first <= i <= (last if last is not None else first)]
    job.st.update(total=len(scenes), sec_total=round(sum(e["dur"] for _, e in scenes), 1), msg="rendering scenes")
    job.save()
    # finished scenes are cached on the data volume: a failed/cancelled/restarted render resumes from the first scene that changed
    prune_cache()   # before creating our folder: an empty folder counts as stale
    work = DATA / "render" / "cache" / pid
    work.mkdir(parents=True, exist_ok=True)
    # a cached scene is reused only when nothing that shapes it changed: project data, this renderer's code and the page (css/js) that draws the graphics.
    # Scene files are named by timeline index, so a test render of the first scenes and the full render share the same cache.
    code = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    page = hashlib.sha256(b"".join(urllib.request.urlopen(urllib.request.Request(BASE + u, headers={"Host": "localhost:8765"}), timeout=60).read() for u in ("/app.css", "/app.js"))).hexdigest()
    prev_sp, pool = "full", None
    outs, prev_still, chain = [], None, hashlib.sha256(json.dumps([fmt, bg, style_tr, code, page], sort_keys=True).encode()).hexdigest()
    with sync_playwright() as p:
        br = p.chromium.launch(args=["--no-sandbox", "--host-resolver-rules=MAP localhost clipcut"])
        pg = br.new_page(viewport={"width": W, "height": H})
        pg.goto("http://localhost:8765/render.html?render=1", wait_until="networkidle")
        pg.evaluate(f"window.__R.init('{pid}')")
        try:
            for k, (i, e) in enumerate(scenes):
                if job.cancelled():
                    raise InterruptedError
                clip = d["clips"].get(e["clip_id"], {})
                chain = hashlib.sha256(json.dumps([chain, i, e, clip, (d.get("graphics") or {})], sort_keys=True, default=str).encode()).hexdigest()
                out, still, mark = work / f"scene{i:03d}.mp4", work / f"still{i:03d}.png", work / f"scene{i:03d}.sig"
                if out.exists() and still.exists() and mark.exists() and mark.read_text() == chain:
                    reused = True  # same inputs as the previous run
                else:
                    reused = False
                    mark.unlink(missing_ok=True)
                    if pool is None:
                        job.st["msg"] = "starting browsers"; job.save()
                        pool = ShotPool(pid, W, H)
                    out, still = render_scene(pg, d, i, e, i, W, H, fps, bg, prev_still, work, job, style_tr, prev_sp, pool)
                    mark.write_text(chain)
                outs.append(out)
                prev_still, prev_sp = still, (e.get("gfx") or {}).get("speaker") or "full"
                job.st["done"] = k + 1
                job.st["sec_done"] = round(job.st["sec_done"] + e["dur"], 1)
                job.st["msg"] = f"scene {i + 1}" + (" (reused)" if reused else "")
                job.save()
        finally:
            if pool:
                pool.close()
        br.close()
    lst = work / "list.txt"
    lst.write_text("".join(f"file '{o.name}'\n" for o in outs))
    final = Path(out_path) if out_path else DATA / "projects" / pid / "export.mp4"
    tmp = final.with_suffix(".part.mp4")
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(tmp)])
    tmp.replace(final)
    # the cache stays for 24 h so a repeat render only redraws what changed (see prune_cache)
    job.st.update(state="done", msg="done")
    job.save()



# ---------------------------------------------------------------------------------------------------------------------------------------------
# Shorts (vertical 1080x1920): the SAME scene graphics as the landscape video, laid out for 9:16 by the page (render.html?render=1&v=1, see
# portraitSpec in app.js), the speaker cropped/blurred to portrait, captions burned in from ASS files that the app wrote (job["short"]["scenes"][k]["ass"]).
# RULE: a new output format carries over everything already made for the video (icons, texts, animations, counters, screenshots). Never ship one without.
# ---------------------------------------------------------------------------------------------------------------------------------------------
SW, SH = 1080, 1920
BAND = 0.44   # speaker height (fraction) when the graphics take the lower part (scenes with speaker left/right/card)


def short_scene(pg, d, i, e, k, sh, fps, bg, out_dir, job, pool):
    L = float(e["dur"])
    n = max(1, int(math.ceil(L * fps)))
    meta = pg.evaluate(f"window.__R.scene({i})")
    sp = meta["speaker"]
    gfx_on = bool(sh.get("graphics", True) and meta["active"])
    ovdir = TMP / f"{job.pid}-sov{k}"
    shutil.rmtree(ovdir, ignore_errors=True)
    ovdir.mkdir(parents=True)
    if gfx_on:
        hook_hide = k == 0 and (sh.get("intro") or {}).get("mode") == "card"   # the opening card already carries the title: leave out the chapter hook of the first scene
        pool.shoot({"n": i, "hide": ["scr", "logo", "t"]} if hook_hide else i, [f / fps * (L / max(L, 0.1)) for f in range(n)], ovdir, job)
    clip = d["clips"][e["clip_id"]]
    src = next((DATA / "projects" / d["id"] / "clips" / e["clip_id"]).glob("original.*"))
    has_a = clip.get("audio", True) is not False
    segs = e.get("segs") or [[e["t0"], e["t1"]]]
    inputs, fc, idx = ["-i", str(src)], [], 1
    for q, (s0, t0) in enumerate(segs):
        fc.append(f"[0:v]trim=start={s0}:end={t0},setpts=PTS-STARTPTS[v{q}]")
        if has_a:
            fc.append(f"[0:a]atrim=start={s0}:end={t0},asetpts=PTS-STARTPTS[a{q}]")
    N = len(segs)
    fc.append("".join(f"[v{q}][a{q}]" if has_a else f"[v{q}]" for q in range(N)) + f"concat=n={N}:v=1:a={1 if has_a else 0}[vc]" + ("[ac]" if has_a else ""))
    z = zexpr(meta, L, 1 if i % 2 == 0 else -1)
    px = max(0.0, min(1.0, float(sh.get("x", 0.5))))
    band = gfx_on and sp in ("left", "right", "card")
    if sp == "hidden" and gfx_on:
        fc.append(f"color=c={bg}:s={SW}x{SH}:r={fps}:d={L:.3f}[base0]")
    elif band:
        bh = even(SH * BAND)
        fc.append(f"[vc]fps={fps}:start_time=0,tpad=stop_mode=clone:stop_duration=0.5,scale=-2:{bh},crop={SW}:{bh}:min(max((iw-{SW})*{px:.3f}\\,0)\\,iw-{SW}):0,setsar=1[sv]")
        fc.append(f"color=c={bg}:s={SW}x{SH}:r={fps}:d={L:.3f}[bgv]")
        fc.append("[bgv][sv]overlay=0:0:eof_action=pass[base0]")
    elif sh.get("mode") == "blur":
        fc.append(f"[vc]fps={fps}:start_time=0,tpad=stop_mode=clone:stop_duration=0.5,split[ba][bb]")
        fc.append(f"[ba]scale={SW}:{SH}:force_original_aspect_ratio=increase,crop={SW}:{SH},gblur=sigma=40[bgb]")
        fc.append(f"[bb]scale={SW}:-2[fgb]")
        fc.append("[bgb][fgb]overlay=(W-w)/2:(H-h)/2:eof_action=pass,setsar=1[base0]")
    else:   # the speaker fills the frame (camera drift / zoom / punch effects of the scene are kept)
        fc.append(f"[vc]fps={fps}:start_time=0,tpad=stop_mode=clone:stop_duration=0.5,scale=-2:{SH},crop={SW}:{SH}:min(max((iw-{SW})*{px:.3f}\\,0)\\,iw-{SW}):0,"
                  f"scale=w='iw*({z})':h='ih*({z})':eval=frame,crop={SW}:{SH}:x='(iw-ow)/2':y='(ih-oh)/2',setsar=1[base0]")
    last = "base0"
    if gfx_on:
        inputs += ["-framerate", str(fps), "-i", str(ovdir / "%05d.png")]
        fc.append(f"[{last}][{idx}:v]overlay=0:0:format=auto:eof_action=pass[base1]")
        last = "base1"
        idx += 1
    RAD = even(SW * 0.014)
    for sl in (meta.get("slots", []) if gfx_on else []):   # screen recordings placed by the spec (still pictures are already in the overlay frames)
        ap = DATA / "projects" / d["id"] / "assets" / f"{sl['asset']}{sl['ext']}"
        if not ap.exists():
            continue
        x0, y0, w0, h0 = sl["x"] / 100 * SW, sl["y"] / 100 * SH, sl["w"] / 100 * SW, (sl["h"] or 30) / 100 * SH
        inputs += ["-stream_loop", "-1", "-i", str(ap)]
        vs = next((q for q in probe(ap) if q.get("codec_type") == "video"), None)
        vw, vh = (vs.get("width") or w0, vs.get("height") or h0) if vs else (w0, h0)
        sc = min(w0 / vw, h0 / vh); ow, oh = even(vw * sc), even(vh * sc)
        fc.append(f"color=c=white:s={ow}x{oh}:r={fps}:d=0.05,format=gray,"
                  f"geq=lum='if(gt(hypot(max(0,max({RAD}-X,X-({ow}-1-{RAD}))),max(0,max({RAD}-Y,Y-({oh}-1-{RAD})))),{RAD}),0,255)',loop=loop=-1:size=1:start=0,fps={fps}[m{idx}]")
        speed = min(4.0, max(0.25, float(sl.get("speed") or 1)))
        cut = max(0.0, float(sl.get("trim") or 0))
        pre = f"trim=start={cut:.3f}," if cut else ""
        fc.append(f"[{idx}:v]{pre}setpts=(PTS-STARTPTS)/{speed},fps={fps},scale={ow}:{oh},format=yuva420p[asr{idx}]")
        st0 = float(sl["at"])
        fc.append(f"[asr{idx}][m{idx}]alphamerge,fade=t=in:st={st0:.3f}:d=0.4:alpha=1[as{idx}]")
        fc.append(f"[{last}][as{idx}]overlay=x='{int(x0)}+({even(w0)}-w)/2':y='{int(y0)}+({even(h0)}-h)/2':enable='gte(t,{st0:.3f})':eof_action=pass[ob{idx}]")
        last = f"ob{idx}"
        idx += 1
    card = sh.get("_card")
    if k == 0 and card:   # opening card over the first seconds, fades out at the end; captions stay on top so the first words are readable
        inputs += ["-framerate", str(fps), "-i", str(Path(card["dir"]) / "%05d.png")]
        fc.append(f"[{idx}:v]format=rgba,fade=t=out:st={max(0.0, card['sec'] - 0.4):.3f}:d=0.4:alpha=1[cdv]")
        fc.append(f"[{last}][cdv]overlay=0:0:format=auto:eof_action=pass[withcard]")
        last = "withcard"
        idx += 1
    if sh.get("captions", True) and k < len(sh["scenes"]) and sh["scenes"][k].get("ass"):
        fc.append(f"[{last}]ass='{sh['scenes'][k]['ass']}'[subs]")
        last = "subs"
    intro = sh.get("intro") or {}
    if k == 0 and intro.get("mode") == "overlay" and intro.get("ass"):   # title card over the first frames (scrim + big title, fades out)
        fc.append(f"[{last}]ass='{intro['ass']}'[subi]")
        last = "subi"
    if not has_a:
        inputs += ["-f", "lavfi", "-t", f"{L:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        amap = f"{idx}:a"
        idx += 1
    else:
        amap = "[ac]"
    out = out_dir / f"short{k:03d}.mp4"
    run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(fc), "-map", f"[{last}]", "-map", amap, "-t", f"{L:.3f}",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(fps), "-video_track_timescale", "30000",
         "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "160k", str(out)])
    shutil.rmtree(ovdir, ignore_errors=True)
    return out


def render_short(pid, sh):
    from playwright.sync_api import sync_playwright
    sid = sh["sid"]
    job = Job(pid, f"{pid}-{sid}")
    d = api(f"/api/projects/{pid}")
    styles = {s["id"]: s for s in api("/api/styles")}
    st = styles.get((d.get("graphics") or {}).get("style_id") or "persocia", {})
    bg = ((st.get("params") or {}).get("theme") or {}).get("bg", "#f4f4ef").replace("#", "0x")
    fps = d["format"].get("fps") or 30
    scenes = [(sc["i"], d["timeline"][sc["i"]]) for sc in sh["scenes"]]
    job.st.update(total=len(scenes), sec_total=round(sum(e["dur"] for _, e in scenes), 1), msg="starting browsers")
    job.save()
    work = TMP / f"{pid}-{sid}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    outs, pool = [], None
    try:
        with sync_playwright() as p:
            br = p.chromium.launch(args=["--no-sandbox", "--host-resolver-rules=MAP localhost clipcut"])
            pg = br.new_page(viewport={"width": SW, "height": SH})
            pg.goto("http://localhost:8765/render.html?render=1&v=1", wait_until="networkidle")
            pg.evaluate(f"window.__R.init('{pid}')")
            try:
                if sh.get("graphics", True):
                    pool = ShotPool(pid, SW, SH, vert=True)
                intro0 = sh.get("intro") or {}
                if pool and intro0.get("mode") == "card" and intro0.get("spec"):   # animated opening card (no face) laid OVER the first seconds of scene 1: the voice plays from the start, the card dissolves into the speaker
                    sec = float(intro0.get("sec") or 2.0)
                    n = max(1, int(math.ceil(sec * fps)))
                    cdir = work / "card"
                    cdir.mkdir()
                    pool.shoot({"dur": sec, "spec": intro0["spec"]}, [f / fps for f in range(n)], cdir, job)
                    sh["_card"] = {"dir": str(cdir), "sec": sec}
                for k, (i, e) in enumerate(scenes):
                    if job.cancelled():
                        raise InterruptedError
                    outs.append(short_scene(pg, d, i, e, k, sh, fps, bg, work, job, pool))
                    job.st["done"] = k + 1
                    job.st["sec_done"] = round(job.st["sec_done"] + e["dur"], 1)
                    job.st["msg"] = f"scene {k + 1} of {len(scenes)}"
                    job.save()
            finally:
                if pool:
                    pool.close()
            br.close()
        intro = sh.get("intro") or {}
        if intro.get("mode") == "before" and intro.get("ass"):   # a separate title card clip in front of the video (same encoding as the scene clips so the concat can copy)
            sec = float(intro.get("sec") or 1.6)
            card = work / "intro.mp4"
            run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x111111:s={SW}x{SH}:r={fps}:d={sec:.3f}", "-f", "lavfi", "-t", f"{sec:.3f}", "-i", "anullsrc=r=48000:cl=stereo",
                 "-vf", f"ass='{intro['ass']}',setsar=1", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(fps), "-video_track_timescale", "30000",
                 "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "160k", "-t", f"{sec:.3f}", str(card)])
            outs.insert(0, card)
        lst = work / "list.txt"
        lst.write_text("".join(f"file '{o.name}'\n" for o in outs))
        final = Path(sh["out"])
        tmp = final.with_suffix(".part.mp4")
        run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(tmp)])
        tmp.replace(final)
        job.st.update(state="done", msg="done")
        job.save()
    finally:
        shutil.rmtree(work, ignore_errors=True)
        (QUEUE / f"{job.name}.cancel").unlink(missing_ok=True)


def _beat():
    """heartbeat from its own thread: the app must see the renderer as alive while it is busy with a long job too"""
    while True:
        try:
            (DATA / "render" / "heartbeat").write_text(str(time.time()))
        except OSError:
            pass
        time.sleep(5)


def main():
    import threading
    threading.Thread(target=_beat, daemon=True).start()
    QUEUE.mkdir(parents=True, exist_ok=True)
    STATUS.mkdir(parents=True, exist_ok=True)
    print("render worker ready", flush=True)
    while True:
        (DATA / "render" / "heartbeat").write_text(str(time.time()))
        for jf in sorted(QUEUE.glob("*.json")):
            try:
                job = json.loads(jf.read_text())
            except ValueError:
                jf.unlink(missing_ok=True)
                continue
            jf.unlink(missing_ok=True)
            pid = job["pid"]
            if job.get("short"):   # a vertical Short: own status file <pid>-<sid>.json, own cancel file
                name = f"{pid}-{job['short']['sid']}"
                try:
                    render_short(pid, job["short"])
                except InterruptedError:
                    sf = STATUS / f"{name}.json"
                    st = json.loads(sf.read_text()) if sf.exists() else {}
                    st.update(state="cancelled", msg="stopped")
                    sf.write_text(json.dumps(st))
                except Exception as ex:  # noqa: BLE001 - shown in the UI
                    traceback.print_exc()
                    sf = STATUS / f"{name}.json"
                    st = json.loads(sf.read_text()) if sf.exists() else {}
                    st.update(state="error", error=str(ex)[:300], msg="failed")
                    sf.write_text(json.dumps(st))
                continue
            (QUEUE / f"{pid}.cancel").unlink(missing_ok=True)
            try:
                render(pid, job.get("first"), job.get("last"), job.get("out"))
            except InterruptedError:
                Job.__new__(Job)
                sf = STATUS / f"{pid}.json"
                st = json.loads(sf.read_text()) if sf.exists() else {}
                st.update(state="cancelled", msg="stopped (finished scenes are kept)")
                sf.write_text(json.dumps(st))
            except Exception as ex:  # noqa: BLE001 - shown in the UI
                traceback.print_exc()
                sf = STATUS / f"{pid}.json"
                st = json.loads(sf.read_text()) if sf.exists() else {}
                st.update(state="error", error=str(ex)[:300], msg="failed (finished scenes are kept, render again to resume)")
                sf.write_text(json.dumps(st))
        time.sleep(1)


if __name__ == "__main__":
    main()
