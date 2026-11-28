"""Build a timeline from what was ACTUALLY SAID. The script is only a loose guide: lines are matched
leniently, improvised speech is kept, repeated takes are grouped and the best one wins.
Pure functions, no network."""
import re
from difflib import SequenceMatcher

LINE_MIN = 0.25  # lenient: improvised wording still lands near the right script line
DUP_MIN = 0.6    # two spoken phrases this similar = two takes of the same thing


def norm(s: str) -> list[str]:
    return re.findall(r"\w+", s.lower().replace("ё", "е"))


def split_script(text: str) -> list[str]:
    """Any text: prose, bullets, numbered notes, headings. Bullets/numbers are stripped."""
    lines = []
    for l in text.splitlines():
        l = re.sub(r"^\s*(?:[-*•–]+|\d+[.)]|#+)\s*", "", l).strip()
        if l:
            lines.append(l)
    if len(lines) == 1:
        lines = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", lines[0]) if s.strip()]
    return lines


def _same(a: str, b: str) -> bool:
    return a == b or (len(a) >= 4 and len(b) >= 4 and SequenceMatcher(None, a, b).ratio() >= 0.8)


def segments(words: list[dict], gap: float = 0.8, maxw: int = 45) -> list[tuple[int, int]]:
    """Split a transcript into spoken phrases by pauses / sentence ends."""
    out, start = [], 0
    for i in range(1, len(words) + 1):
        if (i == len(words) or words[i]["s"] - words[i - 1]["e"] > gap or re.search(r"[.!?…]$", words[i - 1]["t"])
                or i - start >= maxw):
            if i - start >= 3:  # 1-2 word bits are fillers/slips
                out.append((start, i - 1))
            start = i
    return out


def _drop_false_start(toks: list[str], a: int) -> int:
    """'hello today we talk hello today we talk about X' -> start at the second attempt."""
    head = toks[:3]
    if len(head) < 3:
        return a
    last = 0
    for j in range(1, len(toks) - 2):
        if all(_same(toks[j + k], head[k]) for k in range(3)):
            last = j
    return a + last


def _f1(group: list[str], line: list[str]) -> float:
    g = [t for t in group if len(t) > 2]
    l = [t for t in line if len(t) > 2]
    if not g or not l:
        return 0.0
    hit_g = sum(any(_same(t, u) for u in l) for t in g)
    hit_l = sum(any(_same(u, t) for t in g) for u in l)
    p, r = hit_g / len(g), hit_l / len(l)
    return 0 if p + r == 0 else 2 * p * r / (p + r)


def arrange_free(lines: list[dict], clips: list[tuple[str, list[dict]]], new_id) -> list[dict]:
    """No script: phrases in recording order, repeated takes grouped (best = latest complete one)."""
    per = {cid: [(norm(w["t"]) or [""])[0] for w in words] for cid, words in clips}
    segs = []
    for ci, (cid, words) in enumerate(clips):
        for a, b in segments(words):
            a = _drop_false_start(per[cid][a:b + 1], a)
            segs.append({"cid": cid, "a": a, "b": b, "toks": per[cid][a:b + 1], "ord": (ci, a)})
    groups: list[list[dict]] = []
    for sg in segs:
        for g in groups:
            if SequenceMatcher(None, g[-1]["toks"], sg["toks"], autojunk=False).ratio() >= DUP_MIN:
                g.append(sg)
                break
        else:
            groups.append([sg])
    scenes = []
    for g in groups:
        longest = max(len(x["toks"]) for x in g)
        best = next(x for x in reversed(g) if len(x["toks"]) >= 0.7 * longest)
        scenes.append({"main": best, "alts": [x for x in g if x is not best], "ord": g[0]["ord"]})
    scenes.sort(key=lambda sc: sc["ord"])
    return [{"id": new_id("e"), "line_id": None, "clip_id": sc["main"]["cid"], "a": sc["main"]["a"], "b": sc["main"]["b"],
             "score": 0, "alts": [{"clip_id": x["cid"], "a": x["a"], "b": x["b"], "score": 0} for x in sc["alts"]][:6],
             "note": ""} for sc in scenes]


def _key(t: str) -> str:
    return t[:5] if len(t) > 4 else t   # crude stemming: organics/organic, works/working


def _toks(words: list[dict]) -> list[str]:
    return [_key((norm(w["t"]) or [""])[0]) for w in words]


MIN_LINE = 0.3


def units(lines: list[dict]) -> list[dict]:
    """A script line (paragraph) is split into sentences; each sentence is matched on its own, because a
    paragraph is usually recorded as several short takes. Very short sentences join their neighbour."""
    out = []
    for ln in lines:
        parts = [p.strip() for p in re.split(r"(?<=[.!?…])\s+", ln["text"]) if p.strip()] or [ln["text"]]
        merged: list[str] = []
        for p in parts:
            if merged and (len(norm(p)) < 5 or len(norm(merged[-1])) < 5):
                merged[-1] += " " + p
            else:
                merged.append(p)
        for p in merged:
            out.append({"line_id": ln["id"], "text": p, "toks": [_key(t) for t in norm(p)]})
    return out


def _dense(tok: list[str], ls: set, w: int, top: int = 2) -> list[tuple[int, int]]:
    """Windows of the clip (w words) that contain the most words of the sentence."""
    m = len(tok)
    if m == 0:
        return []
    w = min(w, m)
    pref = [0]
    for t in tok:
        pref.append(pref[-1] + (t in ls))
    best = sorted(((pref[x + w] - pref[x], x) for x in range(m - w + 1)), reverse=True)
    out = []
    for _, st in best:
        if all(abs(st - o) >= w for o, _ in out):
            out.append((st, st + w - 1))
        if len(out) >= top:
            break
    return out


def _matcher(clips: list[tuple[str, list[dict]]]):
    """Returns find(unit, used) -> (score, clip_id, a, b, alts) | None: the best take of one sentence."""
    order = {cid: i for i, (cid, _) in enumerate(clips)}
    toks = {cid: _toks(w) for cid, w in clips}
    base = []   # (cid, a, b): runs of up to 6 consecutive phrases
    for cid, words in clips:
        segs = segments(words)
        for si in range(len(segs)):
            for ei in range(si, min(len(segs), si + 6)):
                base.append((cid, segs[si][0], segs[ei][1]))

    def find(u, used):
        lt = u["toks"]
        ls, n = set(lt), len(lt)
        if n < 2:
            return None
        cands = [c for c in base if 0.35 * n <= c[2] - c[1] + 1 <= 2.2 * n + 10]
        for cid, _ in clips:   # also dense windows inside long continuous speech
            cands += [(cid, a, b) for a, b in _dense(toks[cid], ls, int(1.4 * n) + 3)]
        pre = []
        for cid, a, b in cands:
            q = len(ls & set(toks[cid][a:b + 1])) / len(ls)
            if q >= 0.3:
                pre.append((q, cid, a, b))
        pre.sort(reverse=True)
        scored = []
        for q, cid, a, b in pre[:40]:
            win = toks[cid][a:b + 1]
            sm = SequenceMatcher(None, lt, win, autojunk=False)
            blocks = [x for x in sm.get_matching_blocks() if x.size and (x.size >= 2 or len(win[x.b]) > 3)]
            if not blocks:
                continue
            lo, hi = blocks[0].b, blocks[-1].b + blocks[-1].size - 1
            if lo <= 3:                    # never clip the first/last few words of a take
                lo = 0
            if len(win) - 1 - hi <= 3:
                hi = len(win) - 1
            scored.append((sm.ratio(), cid, a + lo, a + hi))
        free = [c for c in scored if c[0] >= MIN_LINE and
                not any(c[2] <= ub and ua <= c[3] for ua, ub in used.get(c[1], []))]
        if not free:
            return None
        free.sort(key=lambda c: (round(c[0], 2), order[c[1]], c[2]), reverse=True)
        sc, cid, a, b = free[0]
        alts, seen = [], {cid}
        for s2, c2, a2, b2 in free[1:]:
            if c2 not in seen and s2 >= max(MIN_LINE, sc * 0.6):
                seen.add(c2)
                alts.append({"clip_id": c2, "a": a2, "b": b2, "score": round(s2, 3)})
        return sc, cid, a, b, alts[:6]
    return find


def arrange(lines: list[dict], clips: list[tuple[str, list[dict]]], new_id) -> tuple[list[dict], list[str]]:
    """ONE scene per script SENTENCE, in script order. For each sentence the best take is searched in all
    clips (several phrases / pauses allowed, repeated attempts compared, the latest good one wins); other
    takes become 'Other takes' of that scene. Returns (timeline entries, sentences nobody said)."""
    if not lines:
        return arrange_free(lines, clips, new_id), []
    find = _matcher(clips)
    used: dict[str, list[tuple[int, int]]] = {}
    out, missing = [], []
    for u in units(lines):
        r = find(u, used)
        if r is None:
            missing.append(u["text"])
            continue
        sc, cid, a, b, alts = r
        used.setdefault(cid, []).append((a, b))
        out.append({"id": new_id("e"), "line_id": u["line_id"], "unit": u["text"], "clip_id": cid, "a": a, "b": b,
                    "score": round(sc, 3), "alts": alts, "note": ""})
    return out, missing


def order_by_script(lines: list[dict], entries: list[dict], words: dict[str, list[dict]],
                    clip_order: dict[str, int], clips=None, new_id=None) -> tuple[list[dict], int, int, list[str], int]:
    """Re-order EXISTING scenes by script sentence. Scenes covering the same sentence are merged: the best
    stays, the others become its 'Other takes' (nothing is lost). Scenes matching nothing (your own
    additions) stay right after the scene before them.
    With `clips` (+ new_id) sentences that have no scene yet are searched in the clips and ADDED at their
    place, never reusing words that an existing scene (even a turned-off one) already covers.
    Returns (entries, moved, merged, sentences still without a scene, added)."""
    us = units(lines)
    tagged = []
    for n, e in enumerate(entries):
        e = dict(e, alts=list(e.get("alts", [])))
        ui, sc = None, 0.0
        if e.get("clip_id") and e["b"] < len(words.get(e["clip_id"], [])):
            toks = [_key((norm(w["t"]) or [""])[0]) for w in words[e["clip_id"]][e["a"]:e["b"] + 1]]
            for i, u in enumerate(us):
                f = _f1(toks, u["toks"])
                if f > sc:
                    ui, sc = i, f
            if sc < LINE_MIN:
                ui = None
        tagged.append([n, e, ui, sc])
    best: dict[int, list] = {}
    for t in tagged:
        n, e, ui, sc = t
        if ui is None or e.get("off"):
            continue
        k = (round(sc, 2), clip_order.get(e["clip_id"], 0), e["a"])
        if ui not in best or k > best[ui][0]:
            best[ui] = [k, t]
    merged, keep = 0, []
    for t in tagged:
        n, e, ui, sc = t
        if ui is not None and not e.get("off") and best[ui][1] is not t:
            main = best[ui][1][1]
            if (e["clip_id"], e["a"], e["b"]) != (main["clip_id"], main["a"], main["b"]) and \
                    all((x["clip_id"], x["a"], x["b"]) != (e["clip_id"], e["a"], e["b"]) for x in main["alts"]):
                main["alts"].append({"clip_id": e["clip_id"], "a": e["a"], "b": e["b"], "score": round(sc, 3)})
            merged += 1
            continue
        keep.append(t)
    hit = {ui for _, e, ui, _ in keep if ui is not None}
    added = 0
    if clips and new_id:
        find = _matcher(clips)
        used: dict[str, list[tuple[int, int]]] = {}
        for x in entries:
            if x.get("clip_id"):
                used.setdefault(x["clip_id"], []).append((x["a"], x["b"]))
        for i, u in enumerate(us):
            if i in hit:
                continue
            r = find(u, used)
            if r:
                sc, cid, a, b, alts = r
                used.setdefault(cid, []).append((a, b))
                keep.append([len(entries) + added, {"id": new_id("e"), "line_id": u["line_id"], "unit": u["text"], "clip_id": cid,
                                                     "a": a, "b": b, "score": round(sc, 3), "alts": alts, "note": ""}, i, sc])
                hit.add(i); added += 1
    prev, keyed = -1, []
    for n, e, ui, sc in keep:
        if ui is not None:
            prev, e["line_id"], e["unit"], e["score"] = ui, us[ui]["line_id"], us[ui]["text"], round(sc, 3)
        keyed.append(((prev, 0 if ui is not None else 1, clip_order.get(e.get("clip_id"), 0), e.get("a", 0), n), e))
    keyed.sort(key=lambda k: k[0])
    new = [e for _, e in keyed]
    old_ids = [x["id"] for x in entries if x["id"] in {e["id"] for e in new}]
    moved = sum(1 for a, b in zip(old_ids, [e["id"] for e in new]) if a != b)
    return new, moved, merged, [u["text"] for i, u in enumerate(us) if i not in hit], added
