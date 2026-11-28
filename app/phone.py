"""Second tiny app on :8766, reachable from the LAN. It can do exactly one thing: accept uploads into
the project a valid token belongs to. Everything else (editor, API, other projects) stays on 127.0.0.1."""
import html
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse

from . import store, tokens
from .main import save_stream

phone = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
STATIC = Path(__file__).parent / "static"
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'"


@phone.middleware("http")
async def headers(request: Request, call_next):
    r = await call_next(request)
    r.headers["Content-Security-Policy"] = CSP
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Cache-Control"] = "no-store"
    return r


@phone.get("/phone.css")
def css():
    return FileResponse(STATIC / "phone.css")


@phone.get("/phone.js")
def js():
    return FileResponse(STATIC / "phone.js")


@phone.get("/u/{token}", response_class=HTMLResponse)
def page(token: str):
    pid = tokens.lookup(token)
    if not pid:
        return HTMLResponse("<meta name=viewport content='width=device-width'><link rel=stylesheet href=/phone.css>"
                            "<main><h1>Link expired</h1><p>Open “From phone” in Clipcut on your computer for a new QR code.</p></main>", 404)
    tokens.seen(pid)
    name = html.escape(store.load(pid)["name"])
    return (f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>Clipcut upload</title><link rel=stylesheet href=/phone.css><main data-t='{html.escape(token)}'>"
            f"<p class=tag>CLIPCUT</p><h1>Send videos to<br><mark>{name}</mark></h1>"
            f"<div id=banner class=banner hidden></div>"
            f"<label class=pick><input id=f type=file accept='video/*,audio/*' multiple hidden><span id=pl>Choose videos</span></label>"
            f"<ul id=l></ul><p id=hint class=hint>Keep this page open until every video shows a check.</p></main>"
            f"<script src=/phone.js></script>")


@phone.get("/u/{token}/ping")
def ping(token: str):
    pid = tokens.lookup(token)
    if pid:
        tokens.seen(pid)
    return {"ok": bool(pid)}


@phone.put("/u/{token}/file")
async def upload(token: str, request: Request):
    pid = tokens.lookup(token)
    if not pid:
        raise HTTPException(404, "link expired")
    tokens.seen(pid)
    h = request.headers
    return {"id": await save_stream(pid, request, h.get("x-file-name", ""), h.get("x-upload-id", ""), h.get("x-last-modified"))}
