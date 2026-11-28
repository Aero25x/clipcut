"""YouTube suggestion: title options, description and keywords written from what is said in the finished cut.
With OPENROUTER_API_KEY the text goes to an LLM on OpenRouter (only the spoken words of the scenes that are used, nothing else);
without a key a simple local fallback (marked ai=false) builds a basic draft."""
import json
import os
import re
from collections import Counter

import httpx

MAX_CHARS = 24000          # the transcript sent to the model
STOP = set("""a about above after again all also am an and any are as at be because been before being below between both but by can could did do does doing down
during each few for from further get got had has have having he her here hers him his how i if in into is it its just like me more most my no nor not now of off on once
only or other our out over own really same she should so some such than that the their them then there these they this those through to too under until up us very was we
were what when where which while who why will with would you your yeah okay going gonna thing things know think want one two make made""".split())
STOP |= set("use used using good day days without three twenty ten five four six seven eight nine video videos lets need needs way ways lot many much even still every anything something everything actually maybe".split())



def transcript(d: dict) -> str:
    """spoken words of the scenes that are on the timeline, in order (cut words and turned-off scenes excluded)"""
    parts = []
    for e in d["timeline"]:
        if e.get("off") or not e.get("clip_id") or not e.get("segs"):
            continue
        words = d["clips"][e["clip_id"]]["words"][e["a"]:e["b"] + 1]
        txt = " ".join(w["t"] for w in words if any(w["s"] >= s - 0.02 and w["e"] <= t + 0.02 for s, t in e["segs"]))
        if txt.strip():
            parts.append(txt.strip())
    return "\n".join(parts)


def scenes(d: dict) -> list[dict]:
    """what is said in every scene that is used, with the time it starts in the finished video (for chapters)"""
    out, t = [], 0.0
    for e in d["timeline"]:
        if e.get("off") or not e.get("clip_id") or not e.get("segs"):
            continue
        words = d["clips"][e["clip_id"]]["words"][e["a"]:e["b"] + 1]
        txt = " ".join(w["t"] for w in words if any(w["s"] >= s - 0.02 and w["e"] <= u + 0.02 for s, u in e["segs"])).strip()
        if txt:
            out.append({"t": round(t, 1), "text": txt})
        t += float(e.get("dur") or 0)
    return out


def _ts(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02d}"


def fingerprint(d: dict) -> str:
    import hashlib
    return hashlib.sha256(json.dumps([d["name"], scenes(d), os.environ.get("OPENROUTER_LLM_MODEL", "")], ensure_ascii=False).encode()).hexdigest()[:20]


RULES = ("YOUTUBE METADATA RULES: (1) Titles: under 70 characters, the main search phrase near the start, a clear promise, no clickbait lies. "
         "(2) Description: the FIRST 200 CHARACTERS are the hook: normal sentences that contain the exact main phrase and 3-4 exact phrases from the keywords list "
         "(SEO tools such as vidIQ check them); then 1-2 short paragraphs about what the viewer learns; then a CHAPTERS list built from the real scene start times "
         "(first chapter 0:00, at least 3 chapters, each at least 10 seconds, labels of 3-7 words); then real numbers and the tools named in the video; "
         "end with one plain line asking to subscribe; max 5000 characters. (3) Keywords: 28-34 tags that together, written with ', ' between them, are 450 to 490 "
         "characters (never below 450, never above 490), the main phrase first, then specific long-tail phrases. (4) Use only facts that are said in the video.")


def problems(res: dict) -> list[str]:
    """what still breaks the rules above (empty list = good)"""
    out = []
    titles = res.get("titles") or []
    if not titles:
        out.append("no title")
    elif any(len(t) > 100 for t in titles):
        out.append("a title is longer than 100 characters")
    elif len(titles[0]) > 70:
        out.append("the first title is longer than 70 characters (it is cut in search results)")
    desc, kws = res.get("description") or "", res.get("keywords") or []
    head = desc[:200].lower()
    hits = [k for k in kws if k.lower() in head]
    if len(hits) < 3:
        out.append(f"only {len(hits)} exact keyword phrases in the first 200 characters of the description (need at least 3)")
    stamps = re.findall(r"^\s*((?:\d+:)?\d{1,2}:\d{2})\s+\S", desc, re.M)
    if len(stamps) < 3 or stamps[0] not in ("0:00", "00:00"):
        out.append("chapters missing: the list must start at 0:00 and have at least 3 lines like '0:14 Label'")
    if len(desc) > 5000:
        out.append("the description is longer than 5000 characters")
    n = len(", ".join(kws))
    if n < 450:
        out.append(f"keywords are {n} characters, need 450 to 490")
    elif n > 490:
        out.append(f"keywords are {n} characters, the limit is 500: cut to 490 or less")
    return out


def _clean(out: dict) -> dict:
    titles = [re.sub(r"\s+", " ", str(t)).strip()[:100] for t in (out.get("titles") or []) if str(t).strip()][:5]
    desc = str(out.get("description") or "").strip()[:5000]
    seen, kws, size = set(), [], 0
    for k in out.get("keywords") or []:
        k = re.sub(r"\s+", " ", str(k)).strip().strip("#,")
        if not k or k.lower() in seen:
            continue
        if size + len(k) + 2 > 492:   # YouTube allows 500 characters for tags (counted here with ", " between them)
            break
        seen.add(k.lower()); kws.append(k); size += len(k) + 2
    return {"titles": titles, "description": desc, "keywords": kws}


def _llm(sc: list[dict], name: str) -> dict:
    key = os.environ.get("OPENROUTER_API_KEY")
    model = os.environ.get("OPENROUTER_LLM_MODEL", "anthropic/claude-sonnet-4.5")
    system = ("You write YouTube metadata for a creator so the video ranks and gets clicked. Write in the SAME language as the transcript. Use only facts that are in the "
              "transcript: no invented numbers, names, tools, promises or claims; keep every number exactly as said. Plain concrete words, no hype, no emoji. Answer with ONE JSON object:\n"
              '{"titles": [3 different titles, each under 70 characters, the main search phrase near the start, a clear promise, no clickbait lies],\n'
              ' "description": "The first 200 characters are the hook: they must read as normal sentences, work before the show-more click, and contain the exact main search phrase plus 3-4 of the exact phrases from your keywords list (SEO tools such as vidIQ check these 200 characters). Then 1-2 short '
              'paragraphs on what the viewer learns. Then a line CHAPTERS and the chapter list: use ONLY the scene start times given below, the first chapter must be 0:00, '
              'at least 3 chapters, each at least 10 seconds long (merge short neighbouring scenes), each label 3-7 words that name the topic (format: 0:00 Label). '
              'Then, if the transcript gives real numbers or results, a short list of them; then the tools or sites the speaker names (only those). '
              'End with one plain line asking to subscribe. No keyword stuffing, no hashtag wall, no links that are not in the transcript.",\n'
              ' "keywords": [28-34 tags so that all tags together, written with ", " between them, are 450 to 490 characters long (never below 450, never above 490); the main phrase first, then specific long-tail phrases, each 1-4 words, no duplicates, no generic words like video]}')
    lines = "\n".join(f"[{_ts(x['t'])}] {x['text']}" for x in sc)
    r = httpx.post("https://openrouter.ai/api/v1/chat/completions", headers={"Authorization": f"Bearer {key}"}, timeout=120,
                   json={"model": model, "temperature": 0.7, "response_format": {"type": "json_object"},
                         "messages": [{"role": "system", "content": system},
                                      {"role": "user", "content": f"Project name: {name}\n\nScenes of the video with their start time:\n{lines[:MAX_CHARS]}"}]})
    if r.status_code != 200:
        raise RuntimeError(f"OpenRouter {r.status_code}: {r.text[:200]}")
    content = r.json()["choices"][0]["message"]["content"]
    m = re.search(r"\{.*\}", content, re.S)
    if not m:
        raise RuntimeError("the model did not return JSON")
    return json.loads(m.group(0))


def _basic(text: str, name: str, sc: list[dict] | None = None) -> dict:
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text)) if len(s.strip()) > 20]
    words = [w.lower() for w in re.findall(r"[A-Za-zÀ-ɏЀ-ӿ]{4,}", text)]
    top = [w for w, _ in Counter(w for w in words if w not in STOP).most_common(14)]
    title = (sents[0] if sents else name)[:70].rstrip(" ,;:")
    desc = " ".join(sents[:3]) + ("\n\n" + " ".join(sents[3:6]) if len(sents) > 3 else "")
    chap, last = [], -99
    for x in sc or []:   # a chapter about every 25 seconds, named by the first words of the scene
        if x["t"] - last >= 25 or not chap:
            chap.append(f"{_ts(x['t'])} " + " ".join(x["text"].split()[:6]).rstrip(" ,.;:"))
            last = x["t"]
    if len(chap) >= 3:
        desc += "\n\nCHAPTERS\n" + "\n".join(chap)
    desc += "\n\nSubscribe for more."
    return {"titles": [title, name[:100]] if name and name != title else [title], "description": desc, "keywords": top}


def suggest(d: dict) -> dict:
    sc = scenes(d)
    text = " ".join(x["text"] for x in sc)
    if len(text.split()) < 15:
        raise ValueError("There is not enough speech on the timeline yet. Transcribe the clips and build the timeline first.")
    if os.environ.get("OPENROUTER_API_KEY"):
        return {**_clean(_llm(sc, d["name"])), "ai": True, "words": len(text.split())}
    return {**_clean(_basic(text, d["name"], sc)), "ai": False, "words": len(text.split())}
