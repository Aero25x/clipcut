# Clipcut: rules for the AI working on this project

## A new output format must carry over everything that already exists (hard rule from the user)
When you add or change an output format (vertical Shorts 9:16, square, any new aspect ratio or cut), the result must contain the SAME icons, texts, chips,
counters, screenshots, animations and speaker effects the video already has, moved over AUTOMATICALLY. The user must never have to redo or re-approve graphics
for a new format, and "graphics are not baked in" is not an acceptable state to ship. The AI does the port, not the user.

How it is done today (keep it working, extend it, do not bypass it):
- `app/static/app.js`: `portraitSpec` / `portraitEl` re-lay every element of a scene for 9:16 (modes: over = speaker fills the frame, band = speaker on top and graphics below,
  full = graphics only). The render page is opened as `render.html?render=1&v=1`.
- `render/worker.py` `render_short`: Chromium draws the overlay frames, ffmpeg crops the speaker to 1080x1920, adds the overlay, screen recordings and the ASS captions.
- `app/main.py` `shorts_job` writes the ASS files and queues the job; without the render container it falls back to a plain cut and the UI says so.
- Captions/hook styles: `app/shorts.py` `STYLES` (Inter font, app lime for the spoken word). The scene graphics already carry the title, so the extra ASS hook is only drawn when the user types one.

Checklist before saying a format is done:
1. Render ONE or two short scenes (never a full render unless asked) and look at frames: icons, title text, logos, counters, screenshots present? Face free? Text not under the captions or Shorts UI (bottom ~20%)?
2. Check a scene of every speaker mode in the project (full / left / card / hidden).
3. Update README (Shorts section) and the MCP instructions when the rules change.

## Other standing rules
- Chat with the user in Russian; posts and UI/MCP texts in English.
- No renders unless asked; test with the first scenes first; never delete finished user renders (only your own test files).
- Render rules (ffmpeg 4.4, layer order, plain crossfade only, no PowerPoint transitions) are in README "Render rules".
- Run everything in Docker (`./run -d clipcut`; render container: `docker compose --profile render up -d render`), never on the host.
- Shorts picks: READ what is said (get_shorts_candidates) and choose max 3 self-contained topics with a hook and a payoff. Never cut the whole video into length-based chunks.
- NEVER restart the clipcut or render container while a render is running (look at data/render/status/*.json for "state": "running", and the app's SHORTS/EXPORT jobs): it kills the job or loses its bookkeeping (a Short file without an index entry). Wait for "done" plus a few seconds first.
