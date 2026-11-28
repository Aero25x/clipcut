"""Suggest which clips to turn off: failed/short retakes, empty or foreign-language takes.
Learned from how the creator cleans by hand: keep complete takes, drop attempts that were cut off
and then re-recorded. Suggestions only; the UI applies them after review (nothing is deleted)."""
import re
from difflib import SequenceMatcher

from .arrange import _same, norm

LOOKAHEAD = 4      # a retake follows within the next few clips
MIN_WORDS = 5
EN_STOP = set("the a an and or but so to of in on for with is are was were be it i you we my me this that "
              "not do have has just how what when if can will would your our at as from by they he she than about per one "
              "every better once also very more there their them then now get use all any some like really don t s re ve ll d m".split())
FILLER = {"uh", "um", "uhm", "ah", "er", "hmm", "mm"}


def _head(toks: list[str]) -> list[str]:
    """Drop fillers and collapse stutters ('i know how i know how' -> 'i know how') before comparing."""
    t = [x for x in toks if x not in FILLER]
    for n in (4, 3, 2, 1):
        i, out = 0, []
        while i < len(t):
            out.append(t[i])
            if i + 2 * n <= len(t) and t[i:i + n] == t[i + n:i + 2 * n]:
                i += n
            i += 1
        t = out
    return t


def _complete(words: list[dict]) -> bool:
    last = words[-1]["t"].strip()
    return bool(re.search(r"[.!?]['\")]?$", last)) and not re.search(r"(\.\.\.|…|--|-)$", last)


def _foreign(words: list[dict]) -> bool:
    toks = norm(" ".join(w["t"] for w in words))
    if len(toks) < 4:
        return False
    if re.search(r"[Ѐ-ӿ一-鿿؀-ۿ]", " ".join(w["t"] for w in words)):
        return True
    return sum(t in EN_STOP for t in toks) / len(toks) < 0.12 and len(toks) >= 5


def _starts_like(a: list[str], b: list[str]) -> float:
    """How well the beginning of take a appears in take b (0..1)."""
    k = min(6, len(a))
    if k < 2:
        return 0.0
    head, best = a[:k], 0.0
    for s in range(len(b)):
        if not _same(b[s], head[0]):
            continue
        for L in (k - 1, k, k + 1, k + 2):
            win = b[s:s + L]
            if win:
                best = max(best, SequenceMatcher(None, head, win, autojunk=False).ratio())
    return best


def suggest(clips: list[dict]) -> list[dict]:
    """clips: chronological [{id,name,words,include}] of TRANSCRIBED clips.
    Returns [{id, reason}] for currently-included clips that should be turned off."""
    toks = [norm(" ".join(w["t"] for w in c["words"])) for c in clips]
    heads = [_head(t) for t in toks]
    junk: dict[int, str] = {}
    for i, c in enumerate(clips):
        n = len(toks[i])
        if n == 0:
            junk[i] = "no speech"
        elif _foreign(c["words"]):
            junk[i] = "other language"
        elif n < MIN_WORDS:
            junk[i] = f"too short ({n} words)"
    out = []
    for i, c in enumerate(clips):
        if not c.get("include", True):
            continue
        if i in junk:
            out.append({"id": c["id"], "reason": junk[i]})
            continue
        for j in range(i + 1, min(len(clips), i + 1 + LOOKAHEAD)):
            if j in junk or not c["words"] or _starts_like(heads[i], heads[j]) < 0.7 or len(toks[i]) > 1.2 * len(toks[j]):
                continue
            if not _complete(c["words"]) or len(toks[i]) < 0.6 * len(toks[j]):
                why = "cut off" if not _complete(c["words"]) else "shorter"
                out.append({"id": c["id"], "reason": f"{why}, retaken in {clips[j]['name'].rsplit('.', 1)[0][-6:]}"})
                break
    return out
