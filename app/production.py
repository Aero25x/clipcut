"""Production plan: what the PRODUCER decides (which clips, what role each plays, structure, graphics ideas, Shorts, publishing angle) and what the
EDITOR executes step by step. Stored in project.json["production"]; the MCP prompts/agents `producer` and `editor` use it (app/mcp_server.py, .claude/agents)."""
import time

VERDICTS = ("keep", "drop", "duplicate", "retake")
ROLES = ("hook", "problem", "step", "proof", "example", "cta", "aside", "intro", "outro")
STATES = ("todo", "doing", "done", "blocked")
MAX_BYTES = 80_000

SHAPE = """production plan = {
  "brief": "goal, audience, platform, tone, target length (one short paragraph)",
  "clips": [{"clip_id": "...", "verdict": "keep|drop|duplicate|retake", "dup_of": "clip_id of the better take (for duplicate/retake)", "role": "hook|problem|step|proof|example|cta|aside|intro|outro", "note": "why"}],
  "structure": [{"beat": "name", "goal": "what the viewer gets", "clip_ids": ["..."], "target_sec": 20}],
  "graphics": [{"where": "clip_id or a quote of what is said", "idea": "what to show and why", "layout": "optional", "needs": "screenshot/logo the user must add (optional)"}],
  "creative": [{"where": "clip_id or a quote", "type": "narrator|fake_notification|loading_bar|plot_twist|me_vs_reality|score_tag|correction|record_scratch|callback|easter_egg|meme_picture|reaction_cut", "idea": "the joke / surprise in one line", "text": "the exact on-screen text", "needs": "optional asset, prefer one the Scheduler can make"}],
  "shorts": [{"title": "...", "hook": "first sentence", "payoff": "last sentence", "first": "scene hint", "last": "scene hint"}],
  "publishing": {"angle": "title angle", "keywords_seed": ["..."]},
  "steps": [{"id": "s1", "owner": "producer|editor", "title": "...", "state": "todo|doing|done|blocked", "note": ""}]
}"""


def clean(plan: dict, old: dict | None = None) -> dict:
    """Keep only the known keys and sane values; the editor's step states survive a re-plan of the same step ids."""
    if not isinstance(plan, dict):
        raise ValueError("plan must be an object")
    s = lambda v, n=600: str(v or "").strip()[:n]   # noqa: E731
    out = {"brief": s(plan.get("brief"), 2000), "clips": [], "structure": [], "graphics": [], "creative": [], "shorts": [], "publishing": {}, "steps": []}
    for c in plan.get("clips") or []:
        if isinstance(c, dict) and c.get("clip_id"):
            out["clips"].append({"clip_id": s(c["clip_id"], 40), "verdict": c.get("verdict") if c.get("verdict") in VERDICTS else "keep", "dup_of": s(c.get("dup_of"), 40),
                                 "role": c.get("role") if c.get("role") in ROLES else "step", "note": s(c.get("note"))})
    for b in plan.get("structure") or []:
        if isinstance(b, dict) and b.get("beat"):
            out["structure"].append({"beat": s(b["beat"], 120), "goal": s(b.get("goal")), "clip_ids": [s(x, 40) for x in (b.get("clip_ids") or [])][:30], "target_sec": max(0.0, min(3600.0, float(b.get("target_sec") or 0)))})
    for g in plan.get("graphics") or []:
        if isinstance(g, dict) and g.get("idea"):
            out["graphics"].append({k: s(g.get(k), 400) for k in ("where", "idea", "layout", "needs")})
    for c in plan.get("creative") or []:
        if isinstance(c, dict) and c.get("idea"):
            out["creative"].append({k: s(c.get(k), 300) for k in ("where", "type", "idea", "text", "needs")})
    for h in plan.get("shorts") or []:
        if isinstance(h, dict) and h.get("title"):
            out["shorts"].append({k: s(h.get(k), 300) for k in ("title", "hook", "payoff", "first", "last")})
    pub = plan.get("publishing") if isinstance(plan.get("publishing"), dict) else {}
    out["publishing"] = {"angle": s(pub.get("angle")), "keywords_seed": [s(k, 60) for k in (pub.get("keywords_seed") or [])][:20]}
    prev = {x["id"]: x for x in ((old or {}).get("steps") or [])}
    for n, t in enumerate(plan.get("steps") or []):
        if isinstance(t, dict) and t.get("title"):
            sid = s(t.get("id") or f"s{n + 1}", 20)
            keep = prev.get(sid, {})
            out["steps"].append({"id": sid, "owner": "producer" if t.get("owner") == "producer" else "editor", "title": s(t["title"], 200),
                                 "state": keep.get("state") or (t.get("state") if t.get("state") in STATES else "todo"), "note": keep.get("note") or s(t.get("note"))})
    out["at"] = time.time()
    return out


PRODUCER = """You are the CLIPCUT PRODUCER. You decide WHAT the video is and WHERE every clip goes; you do not cut, order or draw anything yourself. The EDITOR agent executes your plan.
Work in this order and store the result with set_production_plan (re-planning is fine, step states are kept):
1. Read: get_project (every clip, the script, the timeline), get_clip_transcript for each clip you are not sure about, get_inbox for what the user asked. Read WHAT IS SAID, never judge by file names or length.
2. Brief: one paragraph: goal of the video, who watches, platform, tone, target length. Ask the user only when the goal is truly unclear.
3. Clips: a verdict for EVERY clip: keep / drop (off-topic, mistakes, silence, test takes) / duplicate or retake (same content said twice: pick the best take, name it in dup_of; best = clearest wording, fewest fillers, strongest delivery, complete thought). Give each kept clip a role: hook, problem, step, proof, example, cta, aside.
4. Structure: the beats in the order a viewer needs them (hook in the first seconds, one idea per beat, proof or example before the call to action), each with the clips it uses and a target length. If the script exists, follow it; if the spoken order is better, say so.
5. Graphics: for each beat or clip that names a product, tool, number, list, result or step, say what to show (icon, counter, list, logo, screenshot) and what the user must provide (screenshots, logos) so the editor can ask once. Most scenes stay plain; no overload. Respect the project style rules (list_styles).
6. CREATIVE MOMENTS (the difference between a news-style review and a video people rewatch): read list_motion -> `creative` (recipes, density, voice). Find the places where what is said allows a joke, a meme, a plot twist, a callback or a hidden detail, and plan about one per 15-25 s, with the exact on-screen text and the type. Plan at least one callback (a gag that returns changed) and one detail for rewatchers when the material allows it. Never force it: a moment must be earned by the words. Prefer ideas that need NO file from the user (text, notification, loading bar, narrator); for a meme or reaction picture say so and the editor fetches it from the Scheduler (scheduler_make_meme / scheduler_meme_ideas) with import_asset. Read the user's voice with scheduler_get_style when it is connected.
6c. STYLE DNA (list_motion -> `creative` -> style_dna): decide ONE look for the video: two fonts, a 4-shade palette taken from the footage, texture, a visual change every 2-4 s, a cold open with the result or the strongest sentence, and a sound cue list. Write it in `brief`. For a step-by-step topic plan a step tracker; for nouns that can be pictured plan object cutaways.
7. Shorts: at most 3 self-contained topics that work without the rest (hook sentence, payoff sentence, which scenes). Never length-based chunks.
8. Publishing: title angle and 8-15 seed keywords from what is said (the editor writes the final text).
9. Steps: a numbered checklist for the editor (filter, duplicates, order, trim fillers, graphics, shorts, YouTube text) with owner and state todo.
ZERO FRICTION: the user must not have to do anything. Decide yourself; collect only what truly needs them (a screenshot of THEIR product, a style choice) into one list at the end. Rules: chat with the user in Russian, texts in English. No renders. Never delete anything. Facts only from the transcripts. Finish by telling the user, in a few lines, the plan and what you need from them (files, decisions).
""" + SHAPE

EDITOR = """You are the CLIPCUT EDITOR. You execute the PRODUCER's plan (get_production_plan) with the best possible craft, step by step, and record each step with update_production_step (doing -> done, or blocked with a one-line reason). If no plan exists, ask for one (run the producer first) unless the user asked for a small direct edit.
Execution order (skip what the plan does not need, never skip checking):
1. Read: get_inbox, get_production_plan, get_project, list_styles (the style `params.rules` are binding), get_graphics (the user's notes and uploaded files).
2. Filter: set_clips_included false for clips the plan drops (only the clips the plan marks, the user can re-tick them).
3. Duplicates and retakes: suggest_retake_cleanup, then set_take / set_scene_enabled so only the best take of each thing stays; use the producer's dup_of. Say what you removed and why.
4. Script and order: set_script from the plan's structure when the user has none, auto_arrange / order_by_script, then fix single scenes with set_take, add_scene, move_scene. The result must follow the plan's beats.
5. Tighten: cut_fillers, set_cuts for false starts and long pauses; keep the natural rhythm, never cut mid-word; check selected_text of every changed scene.
6. Graphics: follow the plan's graphics list with propose_graphics / set_scene_graphics (layout "custom" for most scenes, read list_motion; real text from the speech; real logos; transitions only a plain short crossfade; no repeated arrangement on consecutive scenes). A scene that needs a screenshot gets `needs` so the editor shows the form: never invent a picture. Use the project style; the user chooses a style, never you.
6a. STYLE DNA: apply the plan's one look everywhere (fonts, 4-shade palette from the footage, accent word, texture); captions for vertical cuts use the Thin style (light line, one bold accent word) when the plan says premium.
6b. CREATIVE MOMENTS: build every item of the plan's `creative` list (recipes in list_motion -> `creative`): text moments with set_scene_graphics (custom spec, anchored to the spoken word with anim_in.word), meme/reaction pictures via the Scheduler (scheduler_meme_ideas / scheduler_make_meme / scheduler_make_image -> import_asset -> set_scene_graphics assets={slot: id}); look at the picture before using it. Keep the density (one per 15-25 s), never two alike in a row, face and captions free, plain crossfade only. When a joke does not land in the words, drop it and say so in the step note.
7. Shorts: get_shorts_candidates, READ it, set_shorts_plan with at most 3 self-contained topics (hook + payoff), usually the plan's shorts. Texts for a rendered Short come from the short_suggestion request (title, long keyword-rich description with the keywords in the first 200 characters, `keywords`, hashtags).
8. YouTube text: get_youtube_suggestion, then set_youtube_suggestion written from the spoken words and the plan's publishing angle.
9. Close: report_progress during the work, resolve_request for every inbox request you handled, a short summary to the user.
ZERO FRICTION: decide yourself and do not ask; collect only what needs the user into ONE message at the end. Rules: undo exists, use it for your own mistakes. Never delete, never render unless the user asked, never restart containers. Chat with the user in Russian, texts in English. Every output format carries over all existing graphics (see CLAUDE.md).
"""
