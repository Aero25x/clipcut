"""Short-lived, single-project upload tokens for the phone page (in memory: restart revokes all)."""
import secrets
import threading
import time

TTL = 30 * 60
_t: dict[str, tuple[str, float]] = {}
_lock = threading.Lock()


def create(pid: str) -> tuple[str, int]:
    tok = secrets.token_urlsafe(16)
    with _lock:
        now = time.time()
        for k in [k for k, (_, e) in _t.items() if e < now]:
            del _t[k]
        _t[tok] = (pid, now + TTL)
    return tok, TTL


def lookup(tok: str) -> str | None:
    with _lock:
        v = _t.get(tok)
        return v[0] if v and v[1] > time.time() else None


# ---- live transfer state, shown on the computer while the phone uploads ----
_up: dict[str, dict[str, dict]] = {}
_seen: dict[str, float] = {}


def progress(pid: str, key: str, **kw) -> None:
    with _lock:
        d = _up.setdefault(pid, {}).setdefault(key, {"id": key, "name": "", "total": 0, "done": 0, "state": "up", "ts": time.time()})
        d.update(kw, ts=time.time())
        if len(_up[pid]) > 300:
            for k in sorted(_up[pid], key=lambda k: _up[pid][k]["ts"])[:50]:
                del _up[pid][k]


def seen(pid: str) -> None:
    with _lock:
        _seen[pid] = time.time()


def status(pid: str) -> dict:
    with _lock:
        return {"connected": time.time() - _seen.get(pid, 0) < 8,
                "uploads": sorted(_up.get(pid, {}).values(), key=lambda u: u["ts"])}
