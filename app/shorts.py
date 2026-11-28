"""Shorts: cut a vertical 1080x1920 video from a run of timeline scenes, with burned-in word captions.

Pure helpers (no web code): the API in main.py picks the scenes and runs `render()` in the one background worker.
"""
import json
import os
import re
import shutil
from pathlib import Path

import httpx

from . import media

W, H = 1080, 1920
MIN_SEC, TARGET_SEC, MAX_SEC = 12.0, 55.0, 179.0     # Shorts up to 3 min are allowed, but under 60 s is what the feed rewards
SOFT_SEC = 59.0
MODES = {"fill", "blur"}
SID_RE = re.compile(r"^s[0-9a-f]{8}$")


def plan(scenes: list[dict]) -> list[dict]:
    """Suggest non-overlapping runs of consecutive scenes of about 20-55 s: [{first, last, dur, title}] (first/last = timeline entry ids).
    `scenes` = playable scenes in order: {id, dur, text}."""
    out, i = [], 0
    while i < len(scenes):
        j, tot = i, 0.0
        while j < len(scenes) and (tot + scenes[j]["dur"] <= TARGET_SEC or j == i):
            tot += scenes[j]["dur"]; j += 1
        if j > i and tot >= MIN_SEC:
            out.append({"first": scenes[i]["id"], "last": scenes[j - 1]["id"], "dur": round(tot, 1), "title": scenes[i]["text"][:90], "scenes": j - i})
        i = j
    return out


PICK_RULES = ("SHORTS PICKING RULES (read what is SAID, never cut by length): choose at most 3 runs of consecutive scenes that are each ONE complete idea a stranger understands without the "
              "rest of the video: a hook in the first sentence (a claim, a number, a mistake, a surprise) and a payoff at the end. Prefer real numbers, results, mistakes and concrete "
              "how-to tricks; this is an indie hacker channel about building products and your own business. Skip intros, small talk, self-corrections, lists of tiny points and "
              "anything that needs the earlier context. 20-59 s each (never over 179), no overlap, fewer than 3 when fewer are good. Give each a title under 60 characters that "
              "uses only facts that are said, and one short reason (why a viewer stays). BEST CLIP SHAPE (from premium podcast-clip edits): it STARTS ON A QUESTION or a bold claim, makes ONE point and ENDS ON THE CONCLUSION, so it feels finished.")


def valid_items(items: list[dict], sc: list[dict]) -> list[dict]:
    """keep only picks whose scenes exist, are in order, do not overlap and have a sensible length; add dur / scenes"""
    ids = [x["id"] for x in sc]
    out, used = [], -1
    for it in items:
        a, b = it.get("first"), it.get("last")
        if a not in ids or b not in ids:
            continue
        i, j = ids.index(a), ids.index(b)
        dur = sum(x["dur"] for x in sc[i:j + 1])
        if i > j or i <= used or dur < MIN_SEC or dur > MAX_SEC:
            continue
        used = j
        out.append({"first": a, "last": b, "dur": round(dur, 1), "scenes": j - i + 1, "title": str(it.get("title") or "")[:90], "why": str(it.get("why") or "")[:240]})
    return out


def pick_ai(sc: list[dict], name: str) -> list[dict]:
    """ask the OpenRouter model (same key as the YouTube suggestion) for the best self-contained topics of the video"""
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("no OPENROUTER_API_KEY")
    model = os.environ.get("OPENROUTER_LLM_MODEL", "anthropic/claude-sonnet-4.5")
    t, lines = 0.0, []
    for n, x in enumerate(sc, 1):
        lines.append(f"{n} [{int(t // 60)}:{int(t % 60):02d}, {x['dur']:.0f}s] {x['text']}")
        t += x["dur"]
    system = (PICK_RULES + " Answer with ONE JSON object: {\"shorts\": [{\"first\": scene number, \"last\": scene number, \"title\": \"...\", \"why\": \"...\"}]}. "
              "Write titles in the same language as the transcript.")
    r = httpx.post("https://openrouter.ai/api/v1/chat/completions", headers={"Authorization": f"Bearer {key}"}, timeout=120,
                   json={"model": model, "temperature": 0.3, "response_format": {"type": "json_object"},
                         "messages": [{"role": "system", "content": system}, {"role": "user", "content": f"Video: {name}\n\nScenes (number, start, length, words):\n" + "\n".join(lines)[:24000]}]})
    if r.status_code != 200:
        raise RuntimeError(f"OpenRouter {r.status_code}: {r.text[:200]}")
    m = re.search(r"\{.*\}", r.json()["choices"][0]["message"]["content"], re.S)
    if not m:
        raise RuntimeError("the model did not return JSON")
    picks = []
    for p in json.loads(m.group(0)).get("shorts", [])[:3]:
        try:
            picks.append({"first": sc[int(p["first"]) - 1]["id"], "last": sc[int(p["last"]) - 1]["id"], "title": p.get("title", ""), "why": p.get("why", "")})
        except (KeyError, ValueError, IndexError):
            continue
    return valid_items(picks, sc)



def _clean(t: str) -> str:
    return re.sub(r"[{}\\\n\r]", " ", t).strip()


def _ts(x: float) -> str:
    x = max(0.0, x)
    return f"{int(x // 3600)}:{int(x % 3600 // 60):02d}:{x % 60:05.2f}"


LIME = "&H004AF2D9"        # the app's lime #D9F24A (ASS colours are BGR)
INK = "&H00111111"
# caption looks: fonts are Inter (apt package fonts-inter in the Dockerfile); sizes are for 1080x1920
#   cap/hook = (font size, outline, shadow, border style 1 outline / 3 box, text colour, outline-or-box colour, margin v)
STYLES = {
    "pop": {"name": "Pop", "upper": True, "anim": True, "cap": (86, 9, 0, 1, "&H00FFFFFF", "&H00000000", 300), "hook": (78, 9, 0, 1, "&H00FFFFFF", "&H00000000", 230), "hl": LIME},
    "clean": {"name": "Clean", "upper": False, "anim": False, "cap": (66, 0, 5, 1, "&H00FFFFFF", "&H00000000", 300), "hook": (70, 0, 6, 1, "&H00FFFFFF", "&H00000000", 240), "hl": LIME},
    # premium look (studied from a "skylight" edit): thin light lines, ONE bold accent word per line (the most meaningful word, not the spoken one)
    "thin": {"name": "Thin", "upper": False, "anim": False, "keyword": True, "font": "Inter Light", "cap": (72, 0, 4, 1, "&H00FFFFFF", "&H00000000", 320), "hook": (70, 0, 5, 1, "&H00FFFFFF", "&H00000000", 240), "hl": LIME},
    "box": {"name": "Box", "upper": False, "anim": True, "cap": (62, 16, 0, 3, "&H00FFFFFF", "&H00141414", 300), "hook": (64, 24, 0, 3, INK, LIME, 240), "hl": LIME},
}
FONT = "Inter"
STOP = set("a an the and or but so to of in on at for with from is are was were be been it its this that these those i you he she we they my your me do does did not no yes if then than as by about just really very also too can could would should will have has had".split())


def _style(name: str, kind: str, st: dict) -> str:
    size, outline, shadow, bs, col, oc, mv = st[kind]
    al = 2 if kind == "cap" else 8
    return f"Style: {name},{st.get('font', FONT)},{size},{col},{col},{oc},&H99000000,-1,0,0,0,100,100,0,0,{bs},{outline},{shadow},{al},70,70,{mv},1"


def ass(words: list[dict], segs: list, title: str = "", hook: bool = False, style: str = "pop") -> str:
    """ASS subtitles for a run of played parts `segs` = [(start, end)] of the source clip (times in the file are relative to the start of the first part):
    3 words at a time, the spoken word highlighted; optional title at the top for the first 2.8 s."""
    st = STYLES.get(style) or STYLES["pop"]
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: %d\nPlayResY: %d\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
            "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
            "%s\n%s\n\n[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n") % (W, H, _style("Cap", "cap", st), _style("Hook", "hook", st))
    fx = lambda x: x.upper() if st["upper"] else x   # noqa: E731
    pop = "{\\fscx88\\fscy88\\t(0,140,\\fscx100\\fscy100)}" if st["anim"] else ""
    total = sum(t - s for s, t in segs)
    ev = []
    if hook and title:
        ev.append(f"Dialogue: 1,{_ts(0.0)},{_ts(min(2.8, total))},Hook,,0,0,0,,{{\\fad(220,320)}}{pop}{fx(_clean(title)[:70])}")
    ws, off = [], 0.0                                      # (word, start, end) in file time
    for s, t in segs:
        ws += [(w, off + w["s"] - s, off + min(w["e"], t) - s) for w in words if w["s"] >= s - 0.02 and w["e"] <= t + 0.25]
        off += t - s
    for k in range(0, len(ws), 3):
        chunk = ws[k:k + 3]
        nxt_chunk = ws[k + 3] if k + 3 < len(ws) else None
        if st.get("keyword") and chunk:   # one line per chunk, light type, the key word bold + accent
            a, b = chunk[0][1], min(chunk[-1][2] + 0.25, total)
            if nxt_chunk is not None:
                b = min(b, nxt_chunk[1])
            words_ = [fx(_clean(x["t"])) for x, _a, _e in chunk]
            score = [0 if re.sub(r"\W", "", w_).lower() in STOP else len(re.sub(r"\W", "", w_)) for w_ in words_]
            kw = max(range(len(words_)), key=lambda i_: score[i_])
            txt = " ".join((f"{{\\b1\\fnInter\\c{st['hl']}&}}{w_}{{\\b0\\fn{st.get('font', FONT)}\\c&HFFFFFF&}}") if i_ == kw and score[kw] else w_ for i_, w_ in enumerate(words_))
            if b > a:
                ev.append(f"Dialogue: 0,{_ts(a)},{_ts(b)},Cap,,0,0,0,,{{\\fad(90,60)}}{txt}")
            continue
        for n, (w, a, e) in enumerate(chunk):
            if n + 1 < len(chunk):
                b = chunk[n + 1][1]
            else:                                           # last word: hold a moment, but never run into the next caption
                b = min(e + 0.25, total)
                if nxt_chunk is not None:
                    b = min(b, nxt_chunk[1])
            txt = " ".join((f"{{\\c{st['hl']}&}}" + fx(_clean(x["t"])) + "{\\c&HFFFFFF&}") if m == n else fx(_clean(x["t"])) for m, (x, _a, _e) in enumerate(chunk))
            if b > a:
                ev.append(f"Dialogue: 0,{_ts(a)},{_ts(b)},Cap,,0,0,0,,{pop if n == 0 else ''}{txt}")
    return head + "\n".join(ev) + "\n"


def _vf(mode: str, x: float, fps: int, subs: Path | None) -> str:
    """Landscape (or any) picture -> 1080x1920. fill: crop around x (0..1 across the picture); blur: whole picture centred over a blurred copy."""
    if mode == "blur":
        vf = (f"split[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},gblur=sigma=40[bg];"
              f"[b]scale={W}:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2")
    else:
        vf = f"scale=-2:{H},crop={W}:{H}:min(max((iw-{W})*{x:.3f}\\,0)\\,iw-{W}):0"
    vf += f",fps={fps},setsar=1"
    if subs:
        vf += f",ass='{subs.as_posix()}'"
    return vf + ",format=yuv420p"


def render(parts: list[tuple], out: Path, work: Path, title: str, mode: str, x: float, captions: bool, fps: int, progress=None, cancelled=lambda: False, style: str = "pop") -> None:
    """parts = [(src, s, t, has_audio, words)]; writes `out` (mp4, faststart). `work` is a scratch dir that is removed afterwards."""
    if mode not in MODES:
        raise ValueError("bad mode")
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    try:
        lst = work / "list.txt"
        with lst.open("w") as fh:
            for n, (src, s, t, has_a, words) in enumerate(parts):
                if cancelled():
                    raise RuntimeError("cancelled")
                subs = None
                if captions:
                    subs = work / f"s{n:04d}.ass"
                    subs.write_text(ass(words, [(s, t)], title, hook=(n == 0), style=style), encoding="utf-8")
                silent = [] if has_a else ["-f", "lavfi", "-t", f"{t - s:.3f}", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v:0", "-map", "1:a:0", "-shortest"]
                part = work / f"p{n:04d}.mp4"
                media._run(["ffmpeg", "-y", "-v", "error", "-ss", f"{s:.3f}", "-to", f"{t:.3f}", "-i", str(src), *silent,
                            "-vf", _vf(mode, x, fps, subs), "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-c:a", "aac",
                            "-ar", "48000", "-ac", "2", "-b:a", "160k", "-threads", "2", str(part)])
                fh.write(f"file '{part.name}'\n")
                if progress:
                    progress(n + 1, t - s)
        tmp = out.with_suffix(".part.mp4")
        media._run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(tmp)])
        tmp.replace(out)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def intro_ass(text: str, style: str = "pop", sec: float = 1.6, cover: bool = False) -> str:
    """Intro card text (one big centred title). cover=False: a dark scrim plus the title laid OVER the first frames (fades out);
    cover=True: only the title, for a separate card clip (the render worker draws it on a dark background and puts it BEFORE the video)."""
    st = STYLES.get(style) or STYLES["pop"]
    upper = st["upper"]
    t = _clean(text)[:90]
    t = t.upper() if upper else t
    bs, outline = (3, 22) if style == "box" else (1, 10)
    col, oc = ("&H00111111", LIME) if style == "box" else ("&H00FFFFFF", "&H00000000")
    sty = f"Style: Intro,{FONT},104,{col},{col},{oc},&H99000000,-1,0,0,0,100,100,0,0,{bs},{outline},0,5,90,90,0,1"
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: %d\nPlayResY: %d\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
            "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
            "%s\n\n[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n") % (W, H, sty)
    ev = []
    if not cover:
        ev.append(f"Dialogue: 0,{_ts(0)},{_ts(sec)},Intro,,0,0,0,,{{\\an7\\pos(0,0)\\bord0\\shad0\\1c&H000000&\\1a&H55&\\fad(0,350)\\p1}}m 0 0 l {W} 0 {W} {H} 0 {H}{{\\p0}}")
    ev.append(f"Dialogue: 1,{_ts(0)},{_ts(sec)},Intro,,0,0,0,,{{\\fad(150,300)\\fscx90\\fscy90\\t(0,220,\\fscx100\\fscy100)}}{t}")
    return head + "\n".join(ev) + "\n"
