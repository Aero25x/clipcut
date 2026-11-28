"""Stage 2 data: reusable graphics styles for the AI agent. There is one built-in universal style (Persocia: it carries every
editing preference as data and as written rules); users can save their own in data/styles.json, shared by all projects."""
import json
import os
import re
from pathlib import Path

from . import store

FILE = Path(os.environ.get("CLIPCUT_DATA", "/data")) / "styles.json"

# params: every value is plain data, so a renderer (or the agent) can read it without guessing.
#  enter/exit: how a scene starts / ends; transition: cut between scenes; caption: on-screen words;
#  zoom: slow push-in on the speaker; colors: hex; durations in seconds.
BUILTIN = [
    {"id": "persocia", "name": "Persocia", "builtin": True,
     "description": "One universal explainer style for YouTube. The speaker stays full screen; every chapter opens with a bold title hook; animated icons, real brand logos and number cards appear on the spoken words; screenshots get a clean split screen; smooth, different transitions everywhere; no burned-in captions. Reusable on any video.",
     "params": {"transition": {"type": "dissolve", "duration": 0.35}, "enter": "rise", "exit": "none", "zoom": 0.05,
                "auto": {"camera": {"zoom": 0.05}, "numbers": True},
                "caption": {"mode": "none"},
                "hooks": {"y": 76, "size": 6, "weight": 900, "color": "white", "marker": "lime text, no box", "scrim": "scrim-bottom from y=48",
                          "logo": "brand logo above the title when a platform/product is named", "reveal": "words, 0.12 s apart", "hold_long_scene_s": 4.8},
                "icons": {"library": "lucide + real brand logos", "color": "accent with glow", "frame": False, "caption": "only when the icon alone is ambiguous",
                          "side": "left/right edges, never top-right (number cards live there)", "size_pct": "8-9 of width", "tilt_deg": "+-10", "motion": "float"},
                "screenshots": {"speaker": "left", "speaker_width_pct": 45, "asset": "right half, rounded, soft shadow, centered", "label": "small chip under the asset",
                                "transition": "plain crossfade; the speaker glides to the new place"},
                "theme": {"bg": "#f4f4ef", "ink": "#111114", "muted": "#6b6b75", "accent": "#d9f24a", "line": "#e4e4dc",
                          "radius": 0.025, "headline_weight": 900, "marker": True, "chip": "mono", "button": "pill-shadow"},
                "colors": {"accent": "#d9f24a"},
                "rules": [
                    "FORMAT: this is for YouTube. Never add burned-in captions or subtitles. The speaker stays full screen; only a screenshot or screen recording may take half of the frame.",
                    "LOOK: restrained and modern, never a slide deck (no agendas, beige splits, boxes). Text is small and bold (headlines 900, body 700), white with a soft shadow, only in the lower third so the face stays free; a soft bottom gradient (scrim-bottom) instead of dark boxes; never darken the speaker by more than 0.15; no heavy frames.",
                    "HIGHLIGHT: key words are lime text, not a marker box.",
                    "HOOKS: every chapter (video topic, each platform or section: TikTok, warm-up, YouTube, Instagram, routine) starts with a title hook: brand logo above, bold title bottom-left, words appear one by one, one lime word; on long scenes it fades after about 4.8 s. Do this for ALL chapters without being asked.",
                    "ICONS: animated Lucide line icons floating on the left/right edges with a lime glow, slightly tilted, different sizes, one per idea, appearing exactly on the spoken word. Short caption under an icon only when it is ambiguous (SEO, LLM, VPN, eSIM, IndexNow, vidIQ); no caption for obvious ones (bell, coin, heart). No card frames around them.",
                    "LOGOS: whenever a platform, product or tool is named, show its REAL logo (TikTok, Instagram, YouTube, Product Hunt, vidIQ, Persocia, Intripp...): get the official file, inspect it, never draw or invent one.",
                    "NUMBERS: figures get a number card top-right that counts up (ranges 15-20 minutes, years 2020, multipliers x10, units). When the figure is the point, draw it yourself: huge number with a tiny label under it, no frame, and set no_numbers on that scene. Never show hundred or thousand alone as a number.",
                    "SCREENSHOTS AND RECORDINGS: never invent an image. Ask the user for the file with a form on the scene (paste or drop works). With a file: speaker glides left to 45 %, the asset fills the right half rounded with a soft shadow and a small label chip; plain crossfade.",
                    "TRANSITIONS: ONLY a short plain crossfade (dissolve, 0.2-0.4 s) or none. NEVER use slide, push, wipe, zoom, spin, flash, glitch or any PowerPoint-style transition: they look cheap and glitch when the speaker layout changes. Motion belongs INSIDE the scene (text, counters, speaker glide), not between scenes. SPEAKER SIDE: speaker 'left' = graphics on the right half (x 50-95), speaker 'right' = graphics on the LEFT half (x 5-50). Changing the speaker between full, left and right makes the camera glide (crop at the sides, 0.7 s) and the graphics appear only AFTER the glide, from the free side; the same glide runs back at the next scene. Never place graphics over the speaker. When the layout changes, the speaker glides to the new place.",
                    "TIMING: anchor every appearance to a spoken word (anim_in.word, lead -0.1), never to guessed seconds, so it follows trims and cuts. Sequences like wake, eat, warm up, repeat: small framed icons with bold capital words in a column on the left.",
                    "RESTRAINT: leave a scene clean on purpose when it is a statement or a story that needs no visual. Think about what each scene needs, or does not need.",
                    "PROCESS: work autonomously. Apply graphics without asking for approval unless a file or an answer is needed. Plan the whole video first, apply the same pattern to every similar scene, work in visible stages with progress, and check the result before reporting.",
                    "NO RENDERING: everything plays live in the editor; nothing is rendered to a file for preview."
                ]}},
]
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,39}$")


def _user() -> list[dict]:
    try:
        return json.loads(FILE.read_text())
    except (OSError, ValueError):
        return []


def all_styles() -> list[dict]:
    return BUILTIN + [{**s, "builtin": False} for s in _user()]


def get(style_id: str) -> dict | None:
    return next((s for s in all_styles() if s["id"] == style_id), None)


def save(style: dict) -> dict:
    sid = str(style.get("id", "")).lower().strip().replace(" ", "-")
    if not _ID.match(sid):
        raise ValueError("style id: 2-40 chars, a-z 0-9 and '-'")
    if any(b["id"] == sid for b in BUILTIN):
        raise ValueError("built-in styles are read-only: save it under a new id")
    params = style.get("params")
    if not isinstance(params, dict) or len(json.dumps(params)) > 8000:
        raise ValueError("params must be an object (max 8 KB)")
    rec = {"id": sid, "name": str(style.get("name") or sid)[:60], "description": str(style.get("description", ""))[:400],
           "params": params, "based_on": style.get("based_on")}
    with store.LOCK:
        cur = [s for s in _user() if s["id"] != sid] + [rec]
        FILE.parent.mkdir(parents=True, exist_ok=True)
        store._write(FILE, cur)
    return rec


# ---------- graphics layouts: ready-made professional scenes the agent fills with text and screenshots ----------
# speaker: full (video fills the frame) | left (left 45%, graphics right) | card (small rounded card, graphics behind) | hidden (voice only)
LAYOUTS = [
    {"id": "showcase", "name": "Showcase", "speaker": "card",
     "description": "Headline on top, a big screenshot or screen recording in the middle, a one-line caption below, the speaker as a small rounded card on the right. Use when talking about a product, a site, a market, numbers on a page.",
     "props": {"title": "headline (short)", "caption": "one line under the image"},
     "slots": [{"id": "image", "label": "Screenshot or video", "hint": "what to show here"}],
     "example": {"title": "Budgeting apps in the market", "caption": "Many were making $100K+ a month"}},
    {"id": "stat", "name": "Big number", "speaker": "left",
     "description": "Speaker on the left. On the right a huge number with a label and, optionally, a phone/app screenshot. Use for results, revenue, users, days.",
     "props": {"value": "the number, e.g. $9,116", "label": "what it means, e.g. revenue in 28 days"},
     "slots": [{"id": "image", "label": "Phone or app screenshot (optional)", "hint": "the product screen", "optional": True}],
     "example": {"value": "$9,116", "label": "revenue in 28 days"}},
    {"id": "agenda", "name": "Agenda", "speaker": "left",
     "description": "Speaker on the left, numbered list on the right with a small caps kicker and a bold title. Use at the start (in this video...) or for steps.",
     "props": {"kicker": "small caps line", "title": "bold headline", "items": "2-6 short lines", "active": "optional index (from 0) to highlight"}, "slots": [],
     "example": {"kicker": "IN THIS VIDEO", "title": "Everything we learned", "items": ["How we came up with the idea", "How we marketed it", "How we built it", "How I found a co-founder"]}},
    {"id": "title", "name": "Title card", "speaker": "hidden",
     "description": "Full-screen title: small mono chip, huge headline with a lime marker on a few words, subtitle and a pill button. The voice keeps playing. Use for the hook, chapter starts, or a tool/product intro.",
     "props": {"kicker": "chip text", "title": "headline", "highlight": "words of the title to mark in lime", "subtitle": "one or two lines", "button": "main pill (optional)", "button2": "second pill (optional)"},
     "slots": [],
     "example": {"kicker": "IDEAS FOR YOUR AI AGENTS", "title": "Ideas don't wait for your laptop.", "highlight": "for your laptop.", "subtitle": "Jot it on your phone in two seconds.", "button": "Start free trial"}},
]
LAYOUTS.append({"id": "custom", "name": "Custom motion", "speaker": "full",
                "description": "Anything else: describe the scene as elements with animations and speaker effects (see list_motion). Use when no preset fits.",
                "props": {}, "slots": [], "example": {}})
SPEAKERS = {"full", "left", "right", "card", "hidden"}


def _s(v, n):
    return str(v)[:n]


def clean_gfx(g: dict, old: dict | None = None) -> dict | None:
    """Validate + merge a graphics request for one scene (None clears it)."""
    if g.get("clear"):
        return None
    cur = dict(old or {})
    lay = g.get("layout") or cur.get("layout")
    custom = lay == "custom"
    spec = next((x for x in LAYOUTS if x["id"] == lay), None)
    if not spec:
        raise ValueError("unknown layout; see list_layouts")
    cspec = None
    if custom:
        cspec = clean_spec(g["spec"]) if g.get("spec") is not None else cur.get("spec")
        if cspec is None:
            raise ValueError("custom layout needs a spec (see list_motion)")
        spec = {**spec, "slots": spec_slots(cspec), "speaker": g.get("speaker") or cur.get("speaker") or "full"}
    props = dict(cur.get("props", {})) if cur.get("layout") == lay else {}
    for k, v in (g.get("props") or {}).items():
        if k == "items":
            props[k] = [_s(x, 120) for x in list(v)[:8]]
        elif k == "active":
            props[k] = int(v)
        else:
            props[_s(k, 30)] = _s(v, 300)
    sp = g.get("speaker") or cur.get("speaker") or spec["speaker"]
    if sp not in SPEAKERS:
        raise ValueError("speaker must be full, left, right, card or hidden")
    slot_ids = {s["id"] for s in spec["slots"]}
    needs = g.get("needs") if g.get("needs") is not None else cur.get("needs")
    if needs is None:   # by default every slot of the layout asks the user for its picture
        needs = [{"slot": s["id"], "label": s["label"], "hint": s["hint"]} for s in spec["slots"] if not s.get("optional")]
    needs = [{"slot": _s(n["slot"], 20), "label": _s(n.get("label", ""), 100), "hint": _s(n.get("hint", ""), 200)}
             for n in needs[:4] if n.get("slot") in slot_ids]
    assets = {k: _s(v, 40) for k, v in {**cur.get("assets", {}), **(g.get("assets") or {})}.items() if k in slot_ids and v}
    tr = g.get("transition") if g.get("transition") is not None else cur.get("transition")
    if isinstance(tr, dict) and (tr.get("in") in TRANSITIONS or tr.get("in") in LEGACY_TRANSITIONS):
        tr = {"in": "none" if tr["in"] in ("none", "cut") else "dissolve", "dur": _num(tr.get("dur"), 0.15, 0.5, 0.35)}
    else:
        tr = None
    out = {"layout": lay, "props": props, "speaker": sp, "needs": needs, "assets": assets,
           "note": _s(g["note"], 500) if g.get("note") is not None else cur.get("note", "")}
    if custom:
        out["spec"] = cspec
    if tr:
        out["transition"] = tr
    return out


# ---------- open-ended motion graphics: the agent describes ANY scene as plain data (no code runs) ----------
IN_ANIMS = ["none", "fade", "rise", "fall", "slide-left", "slide-right", "scale", "pop", "blur", "wipe-right", "wipe-up", "typewriter", "count",
           "words", "chars", "zoom-blur", "flip", "drop", "draw"]
OUT_ANIMS = ["none", "fade", "fall", "rise", "slide-left", "slide-right", "scale", "blur", "zoom", "wipe"]
EASES = ["out", "inout", "linear", "spring", "expo"]
LOOPS = ["none", "float", "pulse", "spin", "swing"]
ELEMENTS = ["text", "image", "shape", "circle", "chip", "pill", "counter", "list", "line", "bar", "checklist", "stat", "icon", "tile"]
FX = ["zoom", "shake", "flash", "dim", "blur", "pan", "punch"]
TRANSITIONS = ["dissolve", "none"]   # the only transitions agents may choose: a plain crossfade or no transition
# old projects/agents may still send these: they all become the plain crossfade (slide/wipe/push/zoom... are never rendered)
LEGACY_TRANSITIONS = {"glide", "dip-black", "whip", "zoom", "wipe", "slide-up", "push", "spin", "flash", "glitch", "blur", "cut", "fade", "crossfade"}
COLOR_TOKENS = {"accent", "ink", "bg", "muted", "line", "white", "black", "transparent", "scrim-bottom", "scrim-top", "glass", "glass-dark"}
_HEX = re.compile(r"^#[0-9a-fA-F]{3,8}$")

ICON_NAMES = ["check", "sparkles", "smile", "coin", "bell", "plane", "globe", "search", "bolt", "rocket", "phone", "lock", "mail", "clock", "heart",
              "user", "fire", "chart", "trend", "target", "calendar", "bulb", "play", "video", "camera", "chat", "alert", "signal", "layers", "file", "star",
              "tiktok", "instagram", "youtube", "producthunt", "persocia",
              "wake", "eat", "repeat", "arrow", "bot", "network", "megaphone", "eye", "like", "link", "shield", "checklist", "pin", "brain"]
MOTION = {
    "stage": "x, w are percent of the frame width, y, h percent of its height (0-100). Time is seconds from the start of the scene.",
    "icons": "ANIMATED ICONS (use name in icon / tile.icon / checklist.icons[]): check, sparkles (nice, magic, quality), smile (easy, friendly, pleasant), coin (money, price, savings, revenue), bell (alerts, notifications, reminders), plane (travel, flights, sending), globe (world, language, regions, sitemap), search (search, SEO, research, find), bolt (fast, instant, automatic), rocket (launch, growth, start), phone (device, mobile app), lock (security, VPN, private), mail (email), clock (time, schedule, minutes), heart (like, love, stories), user (audience, person, account), fire (hot, warm up, trending), chart (analytics, metrics), trend (growth, result, increase), target (goal, audience, focus), calendar (consistency, plan, daily), bulb (idea), play (video, watch, Reels), video (film, shorts), camera (photo, Instagram), chat (comments, messages), alert (warning, mistake, do not), signal (network, eSIM, connection), layers (carousel, formats, stack), file (documents, files), star (best, rating, brand), wake (alarm, morning), eat (food, meal), repeat (loop, daily routine), arrow (next step, sequence), bot (AI, LLM, agents), network (sitemap, structure, links), megaphone (ads, announce), eye (views, watch), like (thumbs up, approval), link (link in bio, URLs), shield (safe, verified), checklist (steps, to-do), pin (place, location), brain (smart, AI thinking). Icons are Lucide (clean, consistent). Each draws itself in and then loops its own motion. REAL BRAND LOGOS (colored): tiktok, instagram, youtube, producthunt, persocia: use them whenever that platform or product is named, instead of generic icons. For other brands (vidIQ, Intripp...) get the official logo file, inspect it, and let the user add it as an image.",
    "elements": {
        "text": "any text. style.size is in % of frame width/10 (4 = headline, 2.5 = body). text may contain a phrase in style.marker to get the lime marker.",
        "image": "screenshot or video: slot id + label + hint; the user adds the file in the editor. fit: contain|cover. style.radius rounds it.",
        "shape": "a box / circle / bar (style.bg, radius, border): cards, panels, highlight bars, progress bars.",
        "chip": "small mono caps tag (like 'IDEAS FOR YOUR AI AGENTS').",
        "pill": "black pill button with offset shadow (style.bg to change).",
        "counter": "a number that counts up from 0 (text like '$9,116', '94%', '1.4K'); use anim_in.name='count'.",
        "list": "items[] shown as numbered rows with dividers, staggered (anim_in.stagger seconds between rows).",
        "line": "thin divider line.",
        "checklist": "PREFERRED for steps / promises / points: a polished frosted card. text = card title, items[] = rows with an animated check icon, times[] = seconds when each row appears (match them to when it is said; default 0.9 s apart). w = card width in percent (30-42), height is automatic.",
        "stat": "PREFERRED for one key figure: a frosted card with a big value (text, counts up if numeric) and a label line (label).",
        "circle": "a circle / dot / badge (style.bg, border); put text in it for numbered badges.",
        "icon": "one animated line icon (name from `icons`), w = size in percent of width, style.color, style.frame = true puts the icon in a rounded square frame (like an app/emoji tile); text = an optional short caption UNDER the icon (use it when the icon alone is ambiguous: SEO, LLM, VPN, eSIM, IndexNow, vidIQ; skip it when the icon says it all: bell, coin, heart). It draws itself in, then loops its own motion (bell rings, coin flips, plane flies...).",
        "tile": "PREFERRED for one idea: a frosted card with an animated icon, a bold title (text) and a short line (label). Use per scene instead of plain text.",
        "bar": "progress / stat bar: value 0-100 fills over anim_in.dur; text is its label.",
    },
    "style": "size, weight (100-900), color, bg (also scrim-bottom / scrim-top: a soft dark gradient for text over video, use it instead of dark boxes), radius, border, shadow (true = offset black shadow), align (left|center|right), mono (true), marker (substring to highlight), spacing (em), opacity, rotate (deg). Colors: #hex or accent|ink|bg|muted|line|white|black|transparent.",
    "timing": "ALWAYS anchor appearances to the spoken words, never to guessed seconds: anim_in.word = \"emails\" (+ nth, + lead seconds, default -0.1) shows the element when that word is said, anim_out.word hides it after a word; checklist time_words[] does it per row. The editor resolves the time from the transcript live, so it stays right when the scene is trimmed or recut. Plain `at` seconds is only the fallback.",
    "anim_in_notes": "words / chars split the text and reveal it piece by piece (anim_in.stagger = delay between pieces): kinetic typography. zoom-blur / drop / flip / draw (grows from the left) are the stronger entrances.",
    "anim_in": {"name": IN_ANIMS, "at": "seconds", "dur": "seconds", "ease": EASES, "stagger": "seconds (lists)"},
    "anim_out": {"name": OUT_ANIMS, "at": "seconds, -1 = at the end of the scene", "dur": "seconds"},
    "loop": LOOPS,
    "scene_transition": {"in": TRANSITIONS, "dur": "seconds 0.15-0.5, a plain crossfade from the previous scene. Always dissolve (or none): no slide, wipe, push, zoom, flash or glitch."},
    "speaker_effects": {"type": FX, "at": "seconds", "dur": "seconds", "amount": "zoom: 1.1 means +10% (from = starting scale, origin = center|top|bottom: use from>1 to crop black borders of a recording, origin top when the black is at the bottom); punch: quick pop to that scale and back; pan: percent of width; shake/blur: px; dim: 0-1"},
    "scene": "no_numbers: true switches off the automatic number card on this scene (use it when you draw the figure yourself). speaker: full|left|card|hidden; bg: color for the background behind the speaker/graphics (default theme bg).",
    "quality_rules": "AUTOMATIC LAYER: when the style has `auto` (Persocia does) every scene already gets a camera drift and number pop-ups, so do NOT add number cards yourself; this is a YouTube video: never add burned-in captions. ALWAYS give the first scene a title hook (the video topic). Add only meaningful extras: frosted glass cards (style.bg glass), floating screenshots, checklists, name tags. No slide-like layouts (beige split screens, agendas) unless a screenshot needs the space. LOOK: restrained and professional like a good YouTube explainer. Over the speaker use white text (color white) with a scrim-bottom gradient behind it, not dark boxes; never dim or darken the speaker by more than 0.15; BOLD type: headlines weight 900, body 700, headline size 3-4.5 (the player scales sizes down a bit more over the speaker), body 1.8-2.4, text only in the lower third so the face stays free, no decorative chips over the face; on beige split screens use the ink color and generous whitespace. Make sure text color contrasts with its background (counters default to dark ink: set color white over video). VARIETY IS REQUIRED: never use the same arrangement or entrance on two scenes in a row. Scene transitions are always the plain crossfade (no slide, wipe, push, zoom, flash or glitch). Mix big kinetic text, counters, bars, circles, split screens, lower thirds, full-frame statements. Stagger everything (0.08-0.2 s). Layer 2-3 moves per scene (e.g. words reveal + bar fills + speaker punch). Keep margins of 5% and text short.",
    "tips": "Build from elements: split screens, big numbers, agenda lists, product screenshots in a rounded card with a heading, arrows/pills pointing at things, lower-thirds, stat bars, before/after pairs. Animate in with rise/pop/wipe, stagger lists, push in on the speaker with zoom. Keep text short, 1-2 ideas per scene, 3-8 elements.",
}


def _num(v, lo, hi, d=0.0):
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return d


def _color(c):
    c = str(c or "")
    return c if (c in COLOR_TOKENS or _HEX.match(c)) else None


def _anim(a, names, outs=False):
    a = a if isinstance(a, dict) else {}
    nm = a.get("name") if a.get("name") in names else "none"
    r = {"name": nm, "at": _num(a.get("at"), -1 if outs else 0, 600), "dur": _num(a.get("dur"), 0.05, 20, 0.6), "ease": a.get("ease") if a.get("ease") in EASES else "out"}
    if not outs:
        r["stagger"] = _num(a.get("stagger"), 0, 5, 0.12)
    if a.get("word"):   # anchor to a spoken word: the editor resolves the time live, so it follows edits of the scene
        r["word"] = _s(a["word"], 40).lower()
        r["nth"] = int(_num(a.get("nth"), 1, 9, 1))
        r["lead"] = _num(a.get("lead"), -2, 3, 0.8 if outs else -0.1)
    return r


def clean_spec(spec: dict) -> dict:
    if not isinstance(spec, dict):
        raise ValueError("spec must be an object")
    els = []
    for i, e in enumerate((spec.get("elements") or [])[:24]):
        if e.get("type") not in ELEMENTS:
            raise ValueError(f"element {i}: type must be one of {ELEMENTS}")
        st = e.get("style") or {}
        s = {k: _num(st.get(k), lo, hi) for k, lo, hi in (("size", 0.5, 30), ("weight", 100, 900), ("radius", 0, 30), ("spacing", -0.2, 1), ("opacity", 0, 1), ("rotate", -180, 180)) if st.get(k) is not None}
        for k in ("color", "bg", "border"):
            if _color(st.get(k)):
                s[k] = _color(st[k])
        if st.get("align") in ("left", "center", "right"):
            s["align"] = st["align"]
        s["shadow"] = bool(st.get("shadow"))
        s["mono"] = bool(st.get("mono"))
        s["frame"] = bool(st.get("frame"))
        if st.get("marker"):
            s["marker"] = _s(st["marker"], 120)
        el = {"id": re.sub(r"[^\w-]", "", str(e.get("id") or f"e{i}"))[:20] or f"e{i}", "type": e["type"],
              "x": _num(e.get("x"), -50, 150), "y": _num(e.get("y"), -50, 150), "w": _num(e.get("w"), 0, 200, 30),
              "h": _num(e.get("h"), 0, 200, 0), "text": _s(e.get("text", ""), 300), "style": s,
              "anim_in": _anim(e.get("anim_in"), IN_ANIMS), "anim_out": _anim(e.get("anim_out"), OUT_ANIMS, True),
              "loop": e.get("loop") if e.get("loop") in LOOPS else "none"}
        if e["type"] in ("icon", "tile"):
            el["icon"] = e.get("icon") if e.get("icon") in ICON_NAMES else "sparkles"
        if e["type"] in ("checklist", "stat", "tile"):
            el["label"] = _s(e.get("label", ""), 100)
        if e["type"] == "checklist":
            el["items"] = [_s(x, 100) for x in list(e.get("items") or [])[:8]]
            el["times"] = [_num(t, 0, 600) for t in list(e.get("times") or [])[:8]]
            el["time_words"] = [_s(x, 40).lower() for x in list(e.get("time_words") or [])[:8]]
            el["icons"] = [x if x in ICON_NAMES else "check" for x in list(e.get("icons") or [])[:8]]
        if e["type"] == "bar":
            el["value"] = _num(e.get("value"), 0, 100, 50)
        if e["type"] == "list":
            el["items"] = [_s(x, 120) for x in list(e.get("items") or [])[:10]]
        if e["type"] == "image":
            el["slot"] = re.sub(r"[^\w-]", "", str(e.get("slot") or f"image{i}"))[:20]
            el["label"] = _s(e.get("label") or "Screenshot or video", 100)
            el["hint"] = _s(e.get("hint", ""), 200)
            el["fit"] = "cover" if e.get("fit") == "cover" else "contain"
        els.append(el)
    fx = [{"type": f["type"], "at": _num(f.get("at"), 0, 600), "dur": _num(f.get("dur"), 0.05, 20, 1), "amount": _num(f.get("amount"), -50, 50, 1.1),
           "from": _num(f.get("from"), 0.5, 3, 1.0), "origin": f.get("origin") if f.get("origin") in ("center", "top", "bottom") else "center"}
          for f in (spec.get("effects") or [])[:8] if isinstance(f, dict) and f.get("type") in FX]
    return {"elements": els, "effects": fx, "bg": _color(spec.get("bg")), "no_numbers": bool(spec.get("no_numbers"))}


def spec_slots(spec: dict) -> list[dict]:
    return [{"id": e["slot"], "label": e["label"], "hint": e.get("hint", "")} for e in (spec or {}).get("elements", []) if e["type"] == "image"]


MOTION["recipes"] = [
    {"name": "kinetic headline", "when": "a bold claim or hook", "spec": {"bg": "bg", "effects": [{"type": "punch", "at": 0, "dur": 0.5, "amount": 1.08}], "elements": [
        {"id": "h", "type": "text", "x": 7, "y": 30, "w": 86, "text": "Stop building. Start talking to people.", "style": {"size": 7, "weight": 900, "color": "white", "marker": "talking"}, "anim_in": {"name": "words", "at": 0.1, "dur": 0.5, "stagger": 0.12}}]}, "transition": {"in": "dissolve", "dur": 0.35}},
    {"name": "stat with bar", "when": "a percentage or ratio", "spec": {"bg": "bg", "elements": [
        {"id": "n", "type": "counter", "x": 54, "y": 24, "w": 40, "text": "94%", "style": {"size": 12, "weight": 900}, "anim_in": {"name": "count", "at": 0.2, "dur": 1.4}},
        {"id": "b", "type": "bar", "x": 54, "y": 56, "w": 38, "h": 3, "value": 94, "text": "satisfied users", "style": {"bg": "accent", "size": 2}, "anim_in": {"name": "draw", "at": 0.6, "dur": 1.2}}]}, "speaker": "left", "transition": {"in": "dissolve", "dur": 0.35}},
    {"name": "lower third", "when": "name, tool or place mentioned while the speaker stays full screen", "spec": {"bg": "bg", "elements": [
        {"id": "p", "type": "shape", "x": 5, "y": 76, "w": 46, "h": 14, "style": {"bg": "#000000b0", "radius": 1.6}, "anim_in": {"name": "wipe-right", "at": 0.2, "dur": 0.5}},
        {"id": "t", "type": "text", "x": 8, "y": 79, "w": 40, "text": "Persocia Scheduler", "style": {"size": 3.4, "weight": 800, "color": "white"}, "anim_in": {"name": "slide-right", "at": 0.5, "dur": 0.5}},
        {"id": "s", "type": "text", "x": 8, "y": 85, "w": 40, "text": "plan every post", "style": {"size": 1.8, "color": "accent"}, "anim_in": {"name": "fade", "at": 0.9, "dur": 0.5}}]}, "transition": {"in": "dissolve", "dur": 0.35}},
    {"name": "numbered steps", "when": "a process of 3 steps", "spec": {"bg": "bg", "elements": [
        {"id": "c1", "type": "circle", "x": 54, "y": 22, "w": 7, "h": 12, "text": "1", "style": {"bg": "accent", "size": 3, "weight": 900, "align": "center"}, "anim_in": {"name": "pop", "at": 0.2, "dur": 0.5}},
        {"id": "t1", "type": "text", "x": 63, "y": 25, "w": 32, "text": "Find your audience", "style": {"size": 2.8, "weight": 700}, "anim_in": {"name": "slide-left", "at": 0.35, "dur": 0.5}},
        {"id": "c2", "type": "circle", "x": 54, "y": 42, "w": 7, "h": 12, "text": "2", "style": {"bg": "accent", "size": 3, "weight": 900, "align": "center"}, "anim_in": {"name": "pop", "at": 1.0, "dur": 0.5}},
        {"id": "t2", "type": "text", "x": 63, "y": 45, "w": 32, "text": "Warm up the account", "style": {"size": 2.8, "weight": 700}, "anim_in": {"name": "slide-left", "at": 1.15, "dur": 0.5}}]}, "speaker": "left", "transition": {"in": "dissolve", "dur": 0.35}},
]


MOTION["creative"] = {
    "why": "A video people rewatch has personality: surprise, jokes, callbacks, details you only notice the second time. Icons and counters explain; these moments make people smile and share. Build each from the normal elements below (text, chip, pill, shape, circle, bar, stat, icon, image); anchor them to the spoken words (anim_in.word).",
    "density": "About one creative moment per 15-25 s, never in every scene, never on top of the key point, never two similar ones in a row. If nothing said is funny or surprising, do nothing: a forced joke is worse than none.",
    "voice": "Dry, self-aware, short. Laugh WITH the situation (the mistake, the absurd number, the thing everyone does), never at the viewer or a real person. Read the user's voice first (scheduler_get_style when connected). Texts in the language of the video.",
    "moments": [
        {"id": "narrator", "use": "a calm voice-over line that undercuts what was just said", "build": "small italic text, lower third, scrim-bottom, appears 0.3 s after the claim: 'Narrator: he did not do the thing.'"},
        {"id": "fake_notification", "use": "the viewer's inner reaction or a funny message", "build": "pill/shape sliding in from the top with a bell icon, a title and one line: 'New message: so... did you post today?' then out after 2 s"},
        {"id": "loading_bar", "use": "motivation, patience, algorithm, anything slow", "build": "bar element 0 -> 3% with label 'Motivation loading...' and a chip 'stuck' (or 99% that never ends)"},
        {"id": "plot_twist", "use": "a reversal in the story", "build": "scene speaker hidden, dark bg, one huge line with kinetic words: '...except it did not work.' Plain crossfade in and out"},
        {"id": "me_vs_reality", "use": "expectation versus result", "build": "two stat/tile cards side by side, left 'Me, planning' right 'Me, day 3', one icon each, second card enters 0.4 s later"},
        {"id": "score_tag", "use": "rating a feeling or a mistake", "build": "stat card with a made-up scale: 'Pain level 9/10', counter counts up and shakes once"},
        {"id": "correction", "use": "a self-correction or a lie you admit", "build": "text 'I had a plan.' then 0.8 s later a second line under it '(I did not)' in a smaller muted style"},
        {"id": "record_scratch", "use": "pattern interrupt before a surprising fact", "build": "speaker effect punch (zoom 1.12 in 0.15 s) plus a chip '*record scratch*' that pops and leaves; no other moves in that second"},
        {"id": "callback", "use": "a running gag: bring back an earlier joke, chip or number later, changed", "build": "reuse the same element styling and wording as the first time with one twist ('Pain level 9/10' ... later '10/10'); plan it in the producer's creative list"},
        {"id": "easter_egg", "use": "a detail for people who rewatch", "build": "tiny text in a corner for 1.5 s ('you found the sticker, subscribe to feel better'), low contrast, never covers the face or captions"},
        {"id": "meme_picture", "use": "a famous reaction/meme that matches the moment", "build": "an image element (rounded card, cover, small tilt, pop in) filled via import_asset from the Scheduler (scheduler_meme_ideas / scheduler_make_meme / scheduler_make_image); the speaker stays visible; caption in the meme font style: big white text with dark outline top and bottom"},
        {"id": "object_cutaway", "use": "every concrete noun that can be pictured (money, chair, key, phone, street, first-aid kit): the 'little objects floating in the sky' trick of premium edits", "build": "a clean object picture (cut-out, soft shadow) pops in for 1-1.5 s next to or over the lower frame while the word is said, gently floating (loop float); make it with scheduler_make_image / vidiq_image_generate + import_asset; same art direction for all objects of the video; at most one per 6-8 s"},
        {"id": "blur_reveal", "use": "a section title or a big claim", "build": "text in a thin serif/light face that comes from blur to sharp (zoom-blur), ONE word in the accent color; hold 1.2 s"},
        {"id": "circle_word", "use": "stress the word that carries the point inside a shown text or screenshot", "build": "a hand-drawn looking ellipse (circle element with border, no fill, anim draw) around the word, or a coloured underline/highlighter sweep under it"},
        {"id": "step_tracker", "use": "videos with 3-6 steps", "build": "a thin top bar of small numbered dots (1..n) with labels; the active dot is accent coloured and the finished ones are dark; it advances at every step change, so the viewer always knows where they are"},
        {"id": "speaker_bubble", "use": "graphics-heavy explanation", "build": "speaker shrinks to a small rounded card in a bottom corner (speaker card/left) while the explanation fills the frame; the face never disappears for long"},
        {"id": "proof_split", "use": "show a result: before/after, raw/edited", "build": "two cards side by side with small badges ('Unedited' / 'Edited by AI' style), the second enters 0.4 s later"},
        {"id": "label_chip", "use": "name the thing that happens right now", "build": "small rounded chip with one dot and 2-3 words ('starts on a question', 'one point', 'ends on the conclusion') attached to the part it explains, staggered"},
        {"id": "reaction_cut", "use": "the speaker's own face as the joke", "build": "speaker effect zoom 1.25 on the pause after a bold claim, hold 0.8 s, add a chip with the face's thought ('...yeah.')"},
    ],
    "style_dna": "ONE brand per video, not ransom notes. (1) FONTS: only two: a thin/light face for the sentence and one bold (or serif accent) face for THE ONE word that matters in a line. (2) COLORS: take the colour that stands out in the footage (look at the thumbnails), make 4 shades of it (dark, mid, light, tint) and use only those plus black/white; the accent colour marks the key word. (3) TEXTURE: a subtle paper/cloth/halftone feel behind graphics, never on the face. (4) RHYTHM: something visual changes every 2-4 s (a word, an object, a chip, a punch), but never at the cost of the face. (5) COLD OPEN: start with the finished result or the strongest sentence, then the promise ('in this video: 1... 2... 3...'), then the tour. (6) SOUND: plan short whoosh/pop/riser cues on text pops and cuts, music low under speech (Clipcut renders no sound design yet: put the cue list in the step notes).",
    "checks": "Every moment: (1) earned by the words, (2) readable in 1-2 s, (3) face and captions stay free, (4) different from the previous moment, (5) transitions stay a plain crossfade, (6) real brand logos and people are never mocked.",
}
