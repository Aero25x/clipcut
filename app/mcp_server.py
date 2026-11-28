"""MCP server (stdio). Thin client over the Clipcut REST API, so the UI and the AI agent share one
state. By design there are NO delete tools: the agent only edits selections; everything is undoable."""
import os

import httpx

from . import production, shorts, styleref, youtube
from mcp.server.mcpserver import MCPServer

BASE = os.environ.get("CLIPCUT_URL", "http://127.0.0.1:8765")
INSTRUCTIONS = """Clipcut: edit takes into a video. GRAPHICS RULES (animations, transitions, captions):
0. Every style carries `params.rules`: written editing rules that you MUST follow literally on every scene (the built-in Persocia style holds all of the user's preferences). Read them from list_styles before designing anything.
1. Never choose a graphics style on your own. First call list_styles and show the user the options
   (name + one-line description of each reference style) and ask which they prefer.
2. The user may also want their own style: then ask what they want (transitions, caption look, motion,
   colors), start from the closest reference (copy its params, change them), and call save_style so it
   is reusable in every project. Show the result and ask for confirmation.
3. Only after the user answered, call set_project_style (whole video) and, if they asked, set_scene_fx
   for single scenes. Pass confirmed_by_user=true only when they really chose it.
4. Editing the cut (scenes, ranges, order) never needs this question.
NOTES: when the user writes a note on a scene it arrives in get_inbox as kind "note" with entry_id. Change that scene's
graphics as the note asks (set_scene_graphics, you may switch to layout "custom" or change speaker/position),
then resolve_request with a one-line summary. Do it without asking back unless the note is unclear.
INBOX: at the start of every session call get_inbox. The user asks for work with buttons in the editor (no chat
needed); open requests appear there. Answer a graphics request by calling propose_graphics for each fitting scene:
graphics that need nothing from the user are applied at once (the user can edit or remove them on the scene);
only a scene that needs a screenshot or an answer waits for the user, who adds the file in a form on the scene.
Never make the user wait or approve when no file or answer is needed: just do the work. Call report_progress once with how many scenes you plan, then resolve_request with a short summary at the end. Do not ask the user to copy anything.
QUALITY: the user wants genuinely strong motion design, not a few repeated presets. Use layout="custom" for most scenes
(read list_motion: its recipes are starting points, not templates to copy), design each scene for what is said in it,
TRANSITIONS BETWEEN SCENES: only a plain short crossfade {"in": "dissolve", "dur": 0.2-0.4} or none. NEVER slide, push, wipe,
zoom, spin, flash, glitch or any PowerPoint-style transition (the server turns them into a crossfade anyway). Put the motion inside
the scene instead. Never repeat the same arrangement or entrance on consecutive scenes; layer several moves per scene (kinetic words, counters, bars, speaker punch/zoom/pan). The presets
(title, stat, agenda...) are only for quick fallbacks.
SCENE GRAPHICS (professional animated layouts instead of a bare talking head): call list_layouts, then
get_project to read what each scene says. For scenes that talk about a product, number, list, tool or result,
propose a layout (showcase / stat / agenda / title / captions) with real text taken from the speech, using
set_scene_graphics. If a layout needs a picture (screenshot or video of a site, app, dashboard, product), do
NOT invent one: pass needs=[{slot, label, hint}] with a plain label such as "Screenshot of the Intripp
dashboard", the editor then shows an 'Add file' form on that scene for the user. Use the chosen style
(project style) and do not overload: most scenes stay plain or use captions. Call get_graphics to read the user's
notes ("note") and uploaded files, and change scenes accordingly: the user can edit text, swap pictures or
write a note directly on the scene, so always re-read before changing.""" 
INSTRUCTIONS += "\nYOUTUBE SUGGESTION (title, description, keywords for the upload): call get_youtube_suggestion, then write the final text yourself from the spoken words and store it with set_youtube_suggestion. " + youtube.RULES + " set_youtube_suggestion answers with `problems`: fix every one of them and save again until the list is empty."
INSTRUCTIONS += "\nNEW OUTPUT FORMATS (vertical Shorts 9:16, any other aspect ratio or cut): carry over EVERYTHING already made for the video automatically: icons, texts, counters, screenshots, animations, speaker effects. Never ship a format without them and never ask the user to redo them. The code does it (portraitSpec in app.js, render_short in render/worker.py); if a scene does not fit, fix the adapter instead of dropping its graphics. See CLAUDE.md."
INSTRUCTIONS += "\nSHORTS (vertical 9:16 clips from the finished cut): call get_shorts_candidates, READ what is said in every scene, then store at most 3 picks with set_shorts_plan. " + shorts.PICK_RULES
INSTRUCTIONS += "\n"+'PUBLISHING (inbox kinds "schedule" and "short_suggestion", all through MCP, never from the app): the user presses a button in the result window. "short_suggestion" (the description is long, its FIRST 200 CHARACTERS must already carry the main search keywords; keywords go to the `keywords` field, no # and not in the description): read the Short\'s transcript (get_shorts_candidates) and write the recommendations with set_short_suggestion, then resolve_request. "schedule": params = {networks, when ("" = draft only, else an RFC 3339 UTC time the user chose), file_name}. Use the persocia-scheduler tools: scheduler_get_style, scheduler_formats, scheduler_network_settings, scheduler_recent_posts (never repeat), scheduler_list_files to find the file BY NAME (you cannot upload: if it is missing resolve_request and ask the user to add the downloaded file to the Scheduler library, then press Schedule again), scheduler_create_post per network (text in English, in the user\'s voice; for a Short use the stored suggestion, or write it first), status=scheduled only when `when` is set, otherwise a draft. While you work call report_progress with a short message at each step (\"Reading Scheduler files\", \"Writing the posts\", ...) so the window shows what you are doing. Then record_posts and resolve_request with a one-line summary. Scheduler never publishes; do not post anywhere yourself."'
INSTRUCTIONS += "\nTWO ROLES: PRODUCER plans (get_production_plan / set_production_plan: which clips to keep, drop or de-duplicate, the role of each clip, the structure, graphics ideas, Shorts, publishing angle, a step checklist), EDITOR executes the plan with all the editing tools and marks each step with update_production_step. Their full rules are the MCP prompts `producer` and `editor` (and the Claude Code agents clipcut-producer / clipcut-editor). Without a plan the editor asks for one unless the user wanted a small direct edit."
INSTRUCTIONS += "\nCREATIVE DIRECTION (the video must be one people rewatch, not a flat explainer like the news): besides icons and counters, plan CREATIVE MOMENTS where what is said allows them: a meme or reaction picture, a deadpan joke line, a fake notification, a plot-twist card, a callback to an earlier joke, a pattern interrupt, a hidden detail for rewatchers. Recipes: list_motion -> `creative`. Roughly one moment per 15-25 seconds, never in every scene, never at the expense of the point, always earned by the words. Memes and reaction pictures: persocia-scheduler scheduler_meme_ideas / scheduler_make_meme / scheduler_make_image, then import_asset + set_scene_graphics(assets=...). The user's voice: scheduler_get_style when connected."
INSTRUCTIONS += "\nAUTOPILOT (inbox kind \"autopilot\", the user pressed one button): the user must not have to do anything. Run the PRODUCER role (plan, creative moments), then the EDITOR role on that plan: filter, de-duplicate, order, trim, graphics with creative moments, Shorts plan, YouTube text. Never ask what you can decide; collect everything that only the user can give (a screenshot of THEIR product, a choice of graphics style if none is set) into ONE final message. No renders. resolve_request with a short summary when done."
INSTRUCTIONS += "\nSTYLE FROM A REFERENCE (inbox kind \"style_reference\", params {ref_id, url, apply}): the user pasted a link to a video whose look they like. get_style_reference(ref_id) (wait if state is running), READ every sheet and motion strip image, sample_reference_motion for more, then save_style with colours, fonts, caption look, ANIMATIONS (entrance/exit names, durations, easing, stagger, loops, speaker punch/zoom), rhythm and 8-15 literal rules; apply it with set_project_style(confirmed_by_user=true) when params.apply is true; resolve_request. Copy the look and motion only, never logos, texts or footage."
INSTRUCTIONS += """
WORKER MODE (the user works ONLY on the website and never types in a terminal): when the user says "work" / "listen" / "run the worker" (or the prompt they copied from the Clipcut guide), loop forever: call wait_for_request (it blocks up to 55 s and returns as soon as the user presses a button on the site), do EVERY returned request completely with the tools below, call resolve_request with a one-line summary, then call wait_for_request again immediately. Do not chat between requests, do not ask what to do next, do not stop until the user tells you to. If a request is unclear, make the sensible choice and say what you chose in the summary. The site shows 'AI · listening' while you wait and 'AI · working' while you do a request."""
mcp = MCPServer("clipcut", instructions=INSTRUCTIONS)
http = httpx.Client(base_url=BASE, timeout=120, headers={"Origin": BASE})


def call(method: str, path: str, **kw):
    r = http.request(method, path, **kw)
    if r.status_code >= 400:
        raise RuntimeError(r.json().get("detail", r.text) if r.headers.get("content-type", "").startswith("application/json") else r.text)
    return r.json()


def compact(p: dict) -> dict:
    lines = {l["id"]: l["text"] for l in p["lines"]}
    clips = p["clips"]
    out = []
    for i, e in enumerate(p["timeline"]):
        c = clips.get(e["clip_id"]) if e["clip_id"] else None
        words = c["words"] if c else []
        out.append({
            "index": i, "entry_id": e["id"], "script_line": lines.get(e["line_id"]),
            "clip_id": e["clip_id"], "clip_name": c["name"] if c else None,
            "range": [e["a"], e["b"]] if c else None,
            "selected_text": " ".join(w["t"] for i, w in enumerate(words) if e["a"] <= i <= e["b"] and not any(x <= i <= y for x, y in e.get("cuts", []))) if c else None,
            "cuts": e.get("cuts", []),
            "match_score": e["score"], "note": e["note"], "off": e.get("off", False),
            "alternatives": [{"clip_id": a["clip_id"], "range": [a["a"], a["b"]], "score": a["score"]} for a in e["alts"]],
        })
    return {"id": p["id"], "name": p["name"], "format": p["format"], "can_undo": p["can_undo"],
            "clips": [{"id": c["id"], "name": c["name"], "included": c["include"], "status": c["status"], "duration": c["duration"],
                       "words": c["nwords"], "error": c["error"]} for c in clips.values()],
            "timeline": out}


@mcp.tool()
def list_projects() -> list:
    """List all Clipcut projects (id, name, format, clip count)."""
    return call("GET", "/api/projects")


@mcp.tool()
def create_project(name: str, width: int = 1080, height: int = 1920, fps: int = 30) -> dict:
    """Create a project. Ask the user for the video size first (1080x1920 vertical, 1920x1080 landscape, ...)."""
    return compact(call("POST", "/api/projects", json={"name": name, "width": width, "height": height, "fps": fps}))


@mcp.tool()
def get_project(project_id: str) -> dict:
    """Project overview (clips with included=false were unticked by the user: do not use them): format, clips + transcription status, and the timeline (one entry per scene:
    script line, chosen clip, word range, selected text, alternative takes)."""
    return compact(call("GET", f"/api/projects/{project_id}"))


@mcp.tool()
def get_clip_transcript(project_id: str, clip_id: str) -> str:
    """Full transcript of one clip as 'index:word' tokens with the time of the first word, so you can pick
    exact start/end word indexes for set_take."""
    c = call("GET", f"/api/projects/{project_id}")["clips"][clip_id]
    return " ".join(f"{i}:{w['t']}" + (f"@{w['s']:.1f}s" if i % 10 == 0 else "") for i, w in enumerate(c["words"]))


@mcp.tool()
def set_clips_included(project_id: str, included: bool, clip_ids: list[str] | None = None) -> dict:
    """Tick/untick clips (the user's selection in the UI). Unticked clips must be ignored when building the timeline. Nothing is deleted. clip_ids=None applies to all."""
    return compact(call("POST", f"/api/projects/{project_id}/clips/include", json={"include": included, "ids": clip_ids}))


@mcp.tool()
def suggest_retake_cleanup(project_id: str) -> dict:
    """Heuristic list of ticked clips that look like failed/short/foreign retakes (with reasons). Review it with the transcripts yourself, then call set_clips_included(false, ids) for the ones you agree with. Complete takes are kept even if repeated."""
    return call("POST", f"/api/projects/{project_id}/cleanup")


@mcp.tool()
def set_script(project_id: str, text: str) -> dict:
    """Save the creator's script/notes (any free text, bullets, outline). It is only a LOOSE GUIDE: the creator may improvise, so never require exact matches."""
    return compact(call("PUT", f"/api/projects/{project_id}/script", json={"text": text}))


@mcp.tool()
def auto_arrange(project_id: str) -> dict:
    """Build the timeline automatically from what was actually said (script optional, matched leniently). This is only a rough word-matching draft: prefer reading transcripts yourself and calling set_timeline. Non-destructive: previous timeline stays in history (see undo). Review the result with get_project and refine it."""
    return compact(call("POST", f"/api/projects/{project_id}/arrange"))


@mcp.tool()
def set_take(project_id: str, entry_id: str, start_word: int, end_word: int, clip_id: str = "", note: str = "") -> dict:
    """Trim a scene to words start_word..end_word (inclusive indexes from get_clip_transcript), optionally
    switching to another clip. The replaced take is kept as an alternative."""
    body = {"a": start_word, "b": end_word}
    if clip_id:
        body["clip_id"] = clip_id
    if note:
        body["note"] = note
    return compact(call("PUT", f"/api/projects/{project_id}/entries/{entry_id}", json=body))


@mcp.tool()
def set_timeline(project_id: str, scenes: list[dict]) -> dict:
    """Replace the whole timeline in one undoable step. Use after reading get_clip_transcript for the clips:
    understand the transcripts and the (loose) script yourself, pick the best take for each beat, and pass
    scenes=[{"clip_id":..., "start":<word index>, "end":<word index>, "line":<script line number or null>}] in story order."""
    return compact(call("PUT", f"/api/projects/{project_id}/timeline", json={"scenes": scenes}))


@mcp.tool()
def set_scene_enabled(project_id: str, entry_id: str, enabled: bool) -> dict:
    """Turn a scene off (not used in the video, kept in the project) or back on. Scenes with off=true must be ignored."""
    return compact(call("PUT", f"/api/projects/{project_id}/entries/{entry_id}", json={"off": not enabled}))


@mcp.tool()
def cut_fillers(project_id: str) -> dict:
    """Mark every um/uh/er/hmm inside the chosen ranges as cut (red) in one step. Fillers the user restored by hand are kept."""
    r = call("POST", f"/api/projects/{project_id}/timeline/cut-fillers")
    return {"fillers_cut": r["fillers_cut"], **compact(r)}


@mcp.tool()
def set_cuts(project_id: str, entry_id: str, cuts: list[list[int]]) -> dict:
    """Remove words from inside a scene without changing the clip: cuts=[[start_word,end_word],...] (inclusive word indexes). Use it for fillers ("um", "uh"), stutters and false starts. Replaces the scene's cut list; pass [] to restore everything."""
    return compact(call("PUT", f"/api/projects/{project_id}/entries/{entry_id}", json={"cuts": cuts}))


@mcp.tool()
def add_scene(project_id: str, clip_id: str, start_word: int, end_word: int, index: int = -1) -> dict:
    """Add an extra scene (not tied to a script line) from a word range. index -1 appends."""
    body = {"clip_id": clip_id, "a": start_word, "b": end_word}
    if index >= 0:
        body["index"] = index
    return compact(call("POST", f"/api/projects/{project_id}/entries", json=body))


@mcp.tool()
def move_scene(project_id: str, entry_id: str, new_index: int) -> dict:
    """Move a scene to another position in the timeline."""
    return compact(call("POST", f"/api/projects/{project_id}/entries/{entry_id}/move", json={"index": new_index}))


@mcp.tool()
def order_by_script(project_id: str) -> dict:
    """Reorder the existing scenes to follow the script, merge duplicate takes into Other takes and ADD scenes for script sentences that have none yet (heuristic word matching; nothing removed). For a smarter result read the script and transcripts yourself and use set_timeline/move_scene."""
    r = call("POST", f"/api/projects/{project_id}/timeline/order-by-script")
    return {"moved": r["moved"], "merged": r["merged"], "added": r["added"], "unmatched": r["unmatched"], **compact(r)}


@mcp.tool()
def undo(project_id: str) -> dict:
    """Undo the last timeline/script change."""
    return compact(call("POST", f"/api/projects/{project_id}/undo"))



@mcp.tool()
def list_styles() -> list[dict]:
    """Reference graphics styles (built-in, read-only) plus the user's saved styles. ALWAYS show these to the
    user and ask which one they prefer (or whether they want to design their own) before applying anything."""
    return call("GET", "/api/styles")


@mcp.tool()
def save_style(style_id: str, name: str, description: str, params: dict, based_on: str | None = None) -> dict:
    """Save a user-designed style so it can be reused in all projects. Start from a reference style's params
    (see list_styles) and change what the user asked for. style_id: a-z 0-9 '-'. Built-in ids cannot be overwritten."""
    return call("POST", "/api/styles", json={"id": style_id, "name": name, "description": description,
                                              "params": params, "based_on": based_on})


@mcp.tool()
def set_project_style(project_id: str, style_id: str, confirmed_by_user: bool) -> dict:
    """Use a style for the whole video. Only after the user chose it (confirmed_by_user must be true)."""
    if not confirmed_by_user:
        raise RuntimeError("Ask the user which style they prefer first (list_styles), then call again with confirmed_by_user=true")
    return call("PUT", f"/api/projects/{project_id}/graphics", json={"style_id": style_id})


@mcp.tool()
def set_scene_fx(project_id: str, entry_id: str, confirmed_by_user: bool, style_id: str | None = None,
                 overrides: dict | None = None) -> dict:
    """Give one scene its own style and/or small param overrides (for example a bigger caption or a different
    transition). Pass style_id=None and no overrides to go back to the project style."""
    if not confirmed_by_user:
        raise RuntimeError("The user has not approved this change yet: ask first")
    return call("PUT", f"/api/projects/{project_id}/timeline/{entry_id}/fx", json={"style_id": style_id, "overrides": overrides or {}})


@mcp.tool()
def get_youtube_suggestion(project_id: str, regenerate: bool = False) -> dict:
    """The YouTube suggestion of the project (titles, description with chapters, keywords) plus `scenes` (what is said in every
    scene and its start time in the finished video: use them for the chapters) and `problems` (what breaks the rules). It is
    written automatically when the user opens the graphics page; regenerate=true asks the model again."""
    return call("POST" if regenerate else "GET", f"/api/projects/{project_id}/youtube-suggest")


@mcp.tool()
def set_youtube_suggestion(project_id: str, titles: list[str], description: str, keywords: list[str]) -> dict:
    """Store your own finished YouTube title options, description and keywords. Follow the YOUTUBE METADATA RULES from the server
    instructions: the answer lists `problems`; fix them all and save again."""
    return call("PUT", f"/api/projects/{project_id}/youtube-suggest", json={"titles": titles, "description": description, "keywords": keywords})


@mcp.tool()
def get_shorts_candidates(project_id: str) -> dict:
    """Everything you need to choose Shorts: `scenes` (id, length in seconds, WHAT IS SAID) in timeline order, the current `suggestions` (picks) and who made them (`plan.by`).
    Read the words, do not cut by length. Then store your picks with set_shorts_plan."""
    return call("GET", f"/api/projects/{project_id}/shorts")


@mcp.tool()
def set_shorts_plan(project_id: str, items: list[dict]) -> dict:
    """Store your Shorts picks (max 3): items = [{first: scene id, last: scene id, title: under 60 characters from facts that are said, why: one short reason}].
    Runs of consecutive scenes, one complete idea each (hook first, payoff last), 12-179 s (aim 20-59), no overlap. The answer says how many were kept or dropped."""
    return call("PUT", f"/api/projects/{project_id}/shorts/plan", json={"items": items})


@mcp.tool()
def set_short_suggestion(project_id: str, short_id: str, title: str, description: str, hashtags: list[str], keywords: list[str], first_comment: str = "") -> dict:
    """Store the recommendations of one rendered Short (inbox request kind "short_suggestion"): title under 60 characters with the main search keyword first, description for YouTube Shorts is
    LONG and keyword-rich (about 600-1200 characters). THE FIRST 200 CHARACTERS (all that shows before "more") MUST contain the main search keywords (topic phrase + 2-3 of the strongest tools/platforms named) written as a natural hook sentence, never a generic intro: hook in the first 2 lines, 2-3 short paragraphs on what the Short covers using the search phrases people type
    (topic, tools, platforms named in it, naturally, no keyword stuffing), a short list of the key points, one line about the full video; no invented facts; `keywords` = the YouTube Tags/keywords field (no #, 8-15 search phrases, most important first, max 500 characters in total; do NOT put a keywords line into the description), 3 hashtags at most for YouTube, optional first comment. Write from what is said in the Short (`transcript` of get_shorts_candidates items)."""
    return call("PUT", f"/api/projects/{project_id}/shorts/{short_id}/suggestion", json={"title": title, "description": description, "hashtags": hashtags, "keywords": keywords, "first_comment": first_comment})


@mcp.tool()
def record_posts(project_id: str, target: str, posts: list[dict]) -> dict:
    """After you created posts in the Scheduler (inbox request kind "schedule") record them so the editor shows them. target = "video" or the Short id;
    posts = [{network, format, status: draft|scheduled, scheduled_at (RFC 3339), post_id (from the Scheduler), note}]."""
    return call("PUT", f"/api/projects/{project_id}/published", json={"target": target, "posts": posts})


@mcp.tool()
def list_layouts() -> list[dict]:
    """Ready-made animated scene layouts (word captions, showcase with screenshot, big number, agenda, title card),
    with their text props, picture slots and an example. Pick from these; do not invent layout names."""
    return call("GET", "/api/layouts")


@mcp.tool()
def set_scene_graphics(project_id: str, entry_id: str, layout: str, confirmed_by_user: bool = True, props: dict | None = None,
                       needs: list[dict] | None = None, speaker: str | None = None, note: str | None = None,
                       spec: dict | None = None, transition: dict | None = None, assets: dict | None = None) -> dict:
    """Put an animated layout on one scene. props: the texts of the layout (see list_layouts). needs: pictures the USER
    must add, each {slot, label, hint}; the editor shows an 'Add file' form with that label (default: every slot of the
    layout asks). speaker: full | left | right | card | hidden (left = graphics on the right half, right = graphics on the left half; the default comes from the layout). Re-calling merges into the
    existing graphics, so you can change one text. assets: {slot: asset_id} fills a picture slot with an asset from import_asset (no user upload needed). No confirmation is needed for scene graphics."""
    body = {"layout": layout, "props": props or {}, "needs": needs, "speaker": speaker, "note": note, "spec": spec, "transition": transition, "assets": assets}
    call("PUT", f"/api/projects/{project_id}/timeline/{entry_id}/gfx", json={k: v for k, v in body.items() if v is not None})
    return {"ok": True}


@mcp.tool()
def clear_scene_graphics(project_id: str, entry_id: str, confirmed_by_user: bool = True) -> dict:
    """Remove the graphics layout from one scene (the scene itself and its video stay)."""
    call("PUT", f"/api/projects/{project_id}/timeline/{entry_id}/gfx", json={"clear": True})
    return {"ok": True}


@mcp.tool()
def get_graphics(project_id: str) -> dict:
    """Current graphics of every scene: layout, texts, pictures still missing (needs), uploaded files and the
    user's own notes. Read this before changing graphics: the user may have edited texts or added files on the scene."""
    p = call("GET", f"/api/projects/{project_id}")
    out = []
    for i, e in enumerate(p["timeline"]):
        g = e.get("gfx")
        if g:
            out.append({"index": i, "entry_id": e["id"], "layout": g["layout"], "props": g["props"], "speaker": g["speaker"],
                        "missing_files": [n for n in g["needs"] if n["slot"] not in g["assets"]],
                        "files": {s: p["assets"].get(a, {}).get("name") for s, a in g["assets"].items()},
                        "user_note": g.get("note", "")})
    return {"style_id": p["graphics"].get("style_id"), "scenes": out}


@mcp.tool()
def get_inbox() -> list[dict]:
    """Open requests from the user across all projects (they press buttons in the editor instead of writing prompts).
    Call this first in every session. Each item has project_id, request id and text."""
    out = []
    for pr in call("GET", "/api/projects"):
        p = call("GET", f"/api/projects/{pr['id']}")
        for r in p.get("requests", []):
            if r["state"] == "open":
                out.append({"project_id": p["id"], "project": p["name"], "request_id": r["id"], "text": r["text"], "kind": r.get("kind", "graphics"), "entry_id": r.get("entry_id"), "target": r.get("target"), "params": r.get("params"),
                            "style_id": p["graphics"].get("style_id"), "scenes": len(p["timeline"])})
    return out


@mcp.tool()
def propose_graphics(project_id: str, entry_id: str, layout: str, why: str, props: dict | None = None,
                     needs: list[dict] | None = None, speaker: str | None = None, spec: dict | None = None,
                     transition: dict | None = None) -> dict:
    """Give one scene an animated layout. If needs is empty (no screenshot or answer required from the user) it is applied
    immediately; otherwise it waits on the scene until the user adds the files listed in needs. why: one short sentence.
    props / needs / speaker as in set_scene_graphics. Use texts taken from what is said in the scene.
    For anything the presets cannot do use layout="custom" with spec={elements:[...], effects:[...], bg}: read list_motion
    first. You can build any animation or effect from its parts; there is no render step, it plays live in the editor."""
    body = {"layout": layout, "why": why, "props": props or {}, "needs": needs, "speaker": speaker, "spec": spec, "transition": transition}
    call("PUT", f"/api/projects/{project_id}/timeline/{entry_id}/proposal", json={k: v for k, v in body.items() if v is not None})
    return {"ok": True, "note": "applied if no files were needed, else waiting for the user's file"}


@mcp.tool()
def resolve_request(project_id: str, request_id: str, summary: str) -> dict:
    """Mark an inbox request as handled, with a one-line summary for the user."""
    return call("POST", f"/api/projects/{project_id}/requests/{request_id}/done", params={"summary": summary})


@mcp.tool()
def list_motion() -> dict:
    """Building blocks for custom animations and effects: element types, style keys, entrance/exit animations, easings,
    loops, speaker effects (zoom, shake, flash, dim, blur) and design tips. Everything is plain data, nothing is rendered
    to a file: it plays live in the editor. Use it with layout="custom"."""
    return call("GET", "/api/motion")


@mcp.tool()
def report_progress(project_id: str, request_id: str, total_scenes: int, message: str = "", stages: list[str] | None = None,
                    stage: int | None = None) -> dict:
    """Tell the user how far you are: total_scenes = how many scenes you plan to give graphics, message = what you are
    doing now (short). The editor shows a progress bar; it also advances by itself with every propose_graphics call.
    Work in visible STAGES so the user watches the result being built: first call with stages=["Reading scenes",
    "Choosing scenes","Designing","Finishing"] and stage=0, move stage forward as you go, and add suggestions ONE BY ONE
    (propose_graphics, a short pause between them) instead of all at once: each one appears on the page as it is made."""
    return call("POST", f"/api/projects/{project_id}/requests/{request_id}/progress", params={"total": total_scenes, "msg": message, "stage": stage, "stages": "|".join(stages or [])})



@mcp.tool()
def get_production_plan(project_id: str) -> dict:
    """The producer's plan for the video (brief, a verdict + role for every clip, structure beats, graphics ideas, Shorts, publishing angle, steps with states) or null."""
    return call("GET", f"/api/projects/{project_id}/production")


@mcp.tool()
def set_production_plan(project_id: str, plan: dict) -> dict:
    """PRODUCER: store the plan (replaces the previous one, step states of the same step ids are kept). Shape:\n""" + production.SHAPE + """
    Every clip_id must exist in the project. Read the transcripts first (get_project, get_clip_transcript)."""
    return call("PUT", f"/api/projects/{project_id}/production", json=plan)


@mcp.tool()
def update_production_step(project_id: str, step_id: str, state: str, note: str = "") -> dict:
    """EDITOR: mark one plan step todo | doing | done | blocked, with a one-line note (what was done, or the question when blocked)."""
    return call("PUT", f"/api/projects/{project_id}/production/steps/{step_id}", json={"state": state, "note": note})


@mcp.tool()
def wait_for_request(timeout_s: int = 55) -> dict:
    """WORKER MODE: block until the user asks for something on the website (a button press creates an inbox request), up to timeout_s (max 55).
    Returns {"requests": [...]}: the same items as get_inbox, oldest first; an empty list means 'nothing yet': call this again right away.
    This is how the user controls everything from the site without typing prompts."""
    r = http.get("/api/inbox", params={"wait": min(55, max(0, timeout_s))}, timeout=timeout_s + 15)
    r.raise_for_status()
    return r.json()


@mcp.tool()
def rename_project(project_id: str, name: str) -> dict:
    """Rename a project (what the user sees on the home page)."""
    return compact(call("POST", f"/api/projects/{project_id}/rename", json={"name": name}))


@mcp.tool()
def duplicate_project(project_id: str) -> dict:
    """Make an independent copy of a project (script, clips, timeline, graphics). Instant: big media files are hard-linked. Returns the new project."""
    return compact(call("POST", f"/api/projects/{project_id}/duplicate"))


@mcp.tool()
def trash_project(project_id: str) -> dict:
    """Move a project to the trash (reversible soft delete: files stay on disk; restore_project brings it back). Do this only when the user asked."""
    return call("POST", f"/api/projects/{project_id}/trash")


@mcp.tool()
def restore_project(project_id: str) -> dict:
    """Bring a project back from the trash. list_trashed_projects shows what is there."""
    return call("POST", f"/api/projects/{project_id}/restore")


@mcp.tool()
def list_trashed_projects() -> list[dict]:
    """Projects the user moved to the trash."""
    return call("GET", "/api/projects", params={"trashed": "true"})


@mcp.tool()
def redo(project_id: str) -> dict:
    """Redo what undo just reverted (only possible until the next edit)."""
    return compact(call("POST", f"/api/projects/{project_id}/redo"))


@mcp.tool()
def get_subtitles(project_id: str) -> str:
    """Subtitles of the edited video as SRT text (same cut as the video: cut words and long pauses left out). Use it for YouTube captions or to check the cut."""
    r = http.get(f"/api/projects/{project_id}/subtitles.srt", params={"download": "false"})
    r.raise_for_status()
    return r.text


@mcp.tool()
def start_transcription(project_id: str) -> dict:
    """Start speech-to-text for every clip of the project that has no words yet (the same as the 'Transcribe' step on the site)."""
    return call("POST", f"/api/projects/{project_id}/transcribe")


@mcp.tool()
def start_render(project_id: str, plain: bool = False, scene: int | None = None, to: int | None = None) -> dict:
    """Render the project video (the 'Render project' button). scene..to = 1-based scene numbers to render only a part (a test render of the first scenes
    is the right way to check a change). Heavy: do it only when the user asked for a render. Poll render_status."""
    params = {"plain": plain}
    if scene is not None:
        params["scene"] = scene
    if to is not None:
        params["to"] = to
    return call("POST", f"/api/projects/{project_id}/export", params=params)


@mcp.tool()
def render_status(project_id: str) -> dict:
    """State of the video render (state, progress, file when done)."""
    return call("GET", f"/api/projects/{project_id}/export")


@mcp.tool()
def cancel_render(project_id: str) -> dict:
    """Stop a running render."""
    return call("POST", f"/api/projects/{project_id}/export/cancel")


@mcp.prompt(name="producer", description="Start the Clipcut PRODUCER: reads the project and writes the production plan")
def producer_prompt(project_id: str = "") -> str:
    return production.PRODUCER + (f"\nProject: {project_id}" if project_id else "\nProject: call list_projects / get_inbox and pick the one the user means.")


@mcp.prompt(name="editor", description="Start the Clipcut EDITOR: executes the production plan step by step")
def editor_prompt(project_id: str = "") -> str:
    return production.EDITOR + (f"\nProject: {project_id}" if project_id else "\nProject: call list_projects / get_inbox and pick the one the user means.")


@mcp.tool()
def import_asset(project_id: str, url: str, name: str = "") -> dict:
    """Pull a picture or short video (a meme, a reaction image, a logo) from the user's Scheduler media library into the project: url must be a
    https://api.persocia.com/media/scheduler/... link (from scheduler_list_files, scheduler_make_meme, scheduler_make_image). Returns {id, kind}: pass {slot: id} as `assets` to
    set_scene_graphics so an image slot is filled with NO user upload. Any other host is refused. Check the picture (get_image / look at it) before using it."""
    return call("POST", f"/api/projects/{project_id}/assets/import", json={"url": url, "name": name})


@mcp.tool()
def get_style_reference(ref_id: str) -> dict:
    """Inbox request kind "style_reference" (params.ref_id): the measured reference video: `cuts` (rhythm), `palette`, `sheets` and `strips` (image files, paths relative
    to the Clipcut folder: READ them with your file reader, look at every one), `vocabulary` (the only animation names you may use) and `how_to`. Study it, then save_style(...),
    then set_project_style(confirmed_by_user=true) when params.apply is true, then resolve_request."""
    return call("GET", f"/api/style-refs/{ref_id}")


@mcp.tool()
def sample_reference_motion(ref_id: str, at_seconds: float) -> dict:
    """A motion strip (14 frames, 0.1 s apart) of the reference video around a time: use it to see HOW a text, object or icon enters or leaves. Returns the image path (relative to the Clipcut folder)."""
    return call("POST", f"/api/style-refs/{ref_id}/strip", params={"at": at_seconds})


def _heartbeat():
    """tell the editor an AI agent holds this MCP open (shown as 'AI connected'); stops when the agent closes it"""
    import threading
    import time

    def beat():
        while True:
            try:
                http.post("/api/agent/ping", timeout=5)
            except Exception:
                pass
            time.sleep(15)
    threading.Thread(target=beat, daemon=True).start()


if __name__ == "__main__":
    _heartbeat()
    mcp.run()
