"""JSON file storage. One folder per project; edits are non-destructive
(timeline only references clips + word ranges; history allows undo)."""
import copy
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

DATA = Path(os.environ.get("CLIPCUT_DATA", "/data")) / "projects"
ID_RE = re.compile(r"^[pcelar][0-9a-f]{8}$")
LOCK = threading.RLock()
HISTORY_MAX = 40


def nid(prefix: str) -> str:
    return prefix + uuid.uuid4().hex[:8]


def check(i: str) -> str:
    if not isinstance(i, str) or not ID_RE.match(i):
        raise ValueError("bad id")
    return i


def pdir(pid: str) -> Path:
    return DATA / check(pid)


def cdir(pid: str, cid: str) -> Path:
    return pdir(pid) / "clips" / check(cid)


def _write(path: Path, obj) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False))
    os.replace(tmp, path)


def create_project(name: str, width: int, height: int, fps: int) -> dict:
    pid = nid("p")
    (pdir(pid) / "clips").mkdir(parents=True)
    p = {
        "id": pid, "name": name.strip()[:120] or "Untitled",
        "format": {"width": width, "height": height, "fps": fps},
        "script": "", "lines": [], "clips": {}, "timeline": [], "history": [],
        "created": time.time(), "updated": time.time(),
    }
    _write(pdir(pid) / "project.json", p)
    return p


def load(pid: str) -> dict:
    f = pdir(pid) / "project.json"
    if not f.exists():
        raise KeyError(pid)
    return json.loads(f.read_text())


def list_projects(trashed: bool = False) -> list[dict]:
    out = []
    if DATA.exists():
        for d in DATA.iterdir():
            try:
                p = load(d.name)
            except Exception:
                continue
            if bool(p.get("trashed")) != trashed:
                continue
            order = [e["clip_id"] for e in p["timeline"]] + sorted(p["clips"])   # first scene's clip, else any
            cover = next((c for c in order if p["clips"].get(c, {}).get("thumb")), None)
            out.append({"id": p["id"], "name": p["name"], "format": p["format"], "cover": cover,
                        "clips": len(p["clips"]), "updated": p["updated"], "trashed": p.get("trashed")})
    return sorted(out, key=lambda x: -x["updated"])


def mutate(pid: str, fn, history: bool = False):
    with LOCK:
        p = load(pid)
        if history:
            snap = copy.deepcopy({"lines": p["lines"], "timeline": p["timeline"], "script": p["script"]})
            p["history"] = (p["history"] + [snap])[-HISTORY_MAX:]
            p["future"] = []
        r = fn(p)
        p["updated"] = time.time()
        _write(pdir(pid) / "project.json", p)
        return r


def _snap(p: dict) -> dict:
    return copy.deepcopy({"lines": p["lines"], "timeline": p["timeline"], "script": p["script"]})


def undo(pid: str) -> bool:
    def f(p):
        if not p["history"]:
            return False
        p["future"] = (p.get("future", []) + [_snap(p)])[-HISTORY_MAX:]   # so Redo can bring it back
        p.update(p["history"].pop())
        return True
    return mutate(pid, f)


def redo(pid: str) -> bool:
    def f(p):
        if not p.get("future"):
            return False
        p["history"] = (p["history"] + [_snap(p)])[-HISTORY_MAX:]
        p.update(p["future"].pop())
        return True
    return mutate(pid, f)


def rename(pid: str, name: str) -> dict:
    name = name.strip()[:120]
    if not name:
        raise ValueError("empty name")
    mutate(pid, lambda p: p.__setitem__("name", name))
    return load(pid)


def trash(pid: str, on: bool = True) -> dict:
    """soft delete: the project folder stays on disk and is only hidden from the list (nothing is ever lost, Restore brings it back)"""
    def f(p):
        if on:
            p["trashed"] = time.time()
        else:
            p.pop("trashed", None)
    mutate(pid, f)
    return load(pid)


def _link_or_copy(src, dst):
    """big media files are hard-linked (instant, no extra disk; originals are never modified), small files are copied"""
    try:
        if os.path.getsize(src) > 1_000_000:
            os.link(src, dst)
            return dst
    except OSError:
        pass
    import shutil
    return shutil.copy2(src, dst)


def duplicate(pid: str) -> dict:
    import shutil
    src = pdir(pid)
    with LOCK:
        p = load(pid)
        new = nid("p")
        shutil.copytree(src, pdir(new), copy_function=_link_or_copy,
                        ignore=shutil.ignore_patterns("export", "shorts", "*.tmp", "project.json"))
        p.update({"id": new, "name": (p["name"] + " (copy)")[:120], "created": time.time(), "updated": time.time(),
                  "history": [], "future": [], "requests": []})
        p.pop("trashed", None)
        _write(pdir(new) / "project.json", p)
        return p


def read_words(pid: str, cid: str) -> list[dict]:
    f = cdir(pid, cid) / "words.json"
    return json.loads(f.read_text()) if f.exists() else []


def write_words(pid: str, cid: str, words: list[dict]) -> None:
    _write(cdir(pid, cid) / "words.json", words)
