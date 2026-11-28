# Clipcut: edit video by editing text, with an AI agent doing the boring parts

Clipcut is a free, self-hosted video editor built around the transcript. You drop in your raw clips and your script, and it figures out what you said and which take of each line is the best one. To cut something out, you select the words and delete them. The video follows.

It also has an MCP server built in. That means Claude Code (or any MCP client) can do the tedious work for you: remove retakes, plan graphics, pick Shorts, write the YouTube title and tags, and start the render.

<p align="center">
  <a href="https://github.com/Aero25x/clipcut/stargazers"><b>⭐ Star Clipcut on GitHub</b></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/Aero25x/clipcut/issues">Report a bug or ask for a feature</a>
</p>

<p align="center">
  <a href="https://x.com/aero25x"><img alt="X (Twitter)" src="https://img.shields.io/badge/X-@aero25x-000000?style=for-the-badge&logo=x&logoColor=white"></a>
  <a href="https://t.me/just_aero_official"><img alt="Telegram" src="https://img.shields.io/badge/Telegram-just__aero__official-26A5E4?style=for-the-badge&logo=telegram&logoColor=white"></a>
  <a href="https://www.youtube.com/@aero25x"><img alt="YouTube" src="https://img.shields.io/badge/YouTube-@aero25x-FF0000?style=for-the-badge&logo=youtube&logoColor=white"></a>
  <a href="https://github.com/aero25x"><img alt="GitHub" src="https://img.shields.io/badge/GitHub-aero25x-181717?style=for-the-badge&logo=github&logoColor=white"></a>
</p>

<p align="center"><img src="docs/demo-v3.gif" alt="Clipcut demo: edit video by editing text, upload from your phone, AI graphics" width="800"></p>

[![GitHub stars](https://img.shields.io/github/stars/Aero25x/clipcut?style=social)](https://github.com/Aero25x/clipcut/stargazers)
[![License: PolyForm Noncommercial](https://img.shields.io/badge/license-PolyForm%20Noncommercial%201.0.0-blue)](LICENSE)
![Docker](https://img.shields.io/badge/runs%20in-Docker-2496ED)
![MCP](https://img.shields.io/badge/MCP-server%20built%20in-8A2BE2)
![Local first](https://img.shields.io/badge/local--first-your%20files%20stay%20on%20your%20machine-green)

Your original files are never touched, and every change can be undone. If you break something, press Ctrl+Z.

---

## Contents

- [What it's good for](#what-its-good-for)
- [Quick start](#quick-start)
- [Step by step](#step-by-step)
- [Features](#features)
- [Who it's for](#who-its-for)
- [Using it with Claude Code and other AI agents](#using-it-with-claude-code-and-other-ai-agents)
- [Shorts, Reels and TikTok](#shorts-reels-and-tiktok)
- [Privacy and safety](#privacy-and-safety)
- [FAQ](#faq)
- [Support the project](#support-the-project)
- [Keywords](#keywords)
- [License](#license)
- [Developer reference](#developer-reference)

---

## What it's good for

| You want to... | What happens in Clipcut |
|---|---|
| Cut a talking-head video quickly | You trim takes by selecting text in the transcript |
| Get rid of filler words, retakes and duplicates | Every word has a timestamp, and the AI can clean up for you (Autopilot) |
| Find the best take of every line of your script | The script is matched against all your takes automatically |
| Add titles, logos, icons, counters and screenshots | The AI plans animated graphics for each scene |
| Make vertical Shorts, Reels or TikToks | One click gives you 1080x1920 clips, with your graphics already moved over |
| Add captions | Word-by-word captions, plus `.srt` export |
| Publish on YouTube | The AI writes the title, description, chapters and tags |
| Edit by chatting with an AI | Every button on the site is also a tool your agent can use |

## Quick start

All you need is Docker.

```bash
# 1. get the code
git clone https://github.com/Aero25x/clipcut.git clipcut && cd clipcut

# 2. start it (local speech-to-text is included, no API key needed)
./run

# 3. open the editor in your browser
#    http://127.0.0.1:8765
```

The first time you open it, a short guide walks you through four things: what Clipcut does, how to connect your AI agent (there is a command you can copy), voice detection, and your first video.

Two optional extras. Copy `.env.example` to `.env` and add `ELEVENLABS_API_KEY` if you want ElevenLabs Scribe for speech-to-text. Add `OPENROUTER_API_KEY` if you want AI-written YouTube text and Shorts picks without an agent.

To render videos you also need the render container: `docker compose --profile render up -d render`.

## Step by step

Each step below starts with the problem it solves, because that is usually the better reason to care.

### 1. Create a project

**The problem:** you edit for an hour and then realize the video is the wrong shape for where you want to post it.

**What Clipcut does:** you pick the size first: 16:9 for YouTube, 9:16 for Shorts, Reels and TikTok, or square. Graphics are laid out for that shape from the start. If you want a vertical version later, you can make Shorts from the same project and everything is re-laid for vertical automatically.

### 2. Add your clips and your script

**The problem:** your footage is in two places. Some is on your computer and some is on your phone, and getting it from one to the other usually means cables, a cloud drive, or a chat app that squashes the quality.

**What Clipcut does:** you can upload either way, and you can mix both in the same project.

| | From your computer | From your phone, over Wi-Fi |
|---|---|---|
| **Good when** | The files are already on the computer you edit on | You just filmed on your phone and don't want to move files around |
| **How** | Drag the files onto "Drop clips here or click to choose", or click it and pick them (mp4, mov, mkv, webm, mp3, wav) | Press **Upload from phone**, scan the QR code with your camera, tap **Choose videos**, pick your clips and wait for a check mark next to each one |
| **You need** | Nothing extra | Phone and computer on the same Wi-Fi |
| **Quality** | Original files | Original files, no chat app or cloud compression |

A few things worth knowing about phone upload:

- Keep the phone page open until every video has a check mark. If you close it early, the upload stops.
- The link works for 30 minutes. If you see "Link expired", press **Upload from phone** again to get a new QR code.
- Keep the phone awake and on the same Wi-Fi, not on mobile data. Some guest networks block devices from seeing each other, and that will not work. Big files take longer on weak Wi-Fi.
- `./run` finds your computer's local address by itself and prints `Phone upload: <address>`. If it prints `off`, you are not on a network. Connect to Wi-Fi and run `./run` again.
- The phone only ever sees one upload page for one project. Your editor stays on your computer at `127.0.0.1`, and the upload link only works with its secret token.
- Phones put the date in the file name (like `VID20261124214614.mp4`). Clipcut uses it to put your clips in the order you filmed them.

Paste your script into the project as well. In the next step, Clipcut matches your takes against it.

### 3. Speech-to-text and script matching

**The problem:** you recorded the same line four times, and now you have to scrub through an hour of footage to find the good one.

**What Clipcut does:** it gives every word a timestamp and matches your script to the best take of each line. You read text instead of staring at waveforms. Speech-to-text runs locally, so nothing is uploaded and you don't need an API key.

### 4. Trim by editing text

**The problem:** cutting out an "um", a stumble or a long pause normally means zooming into the timeline and chopping by hand, again and again.

**What Clipcut does:** you select the words in the transcript and delete them, and the cut is made for you. Drag scenes to reorder them. If you make a mistake, Ctrl+Z. Your original files are never changed, so you can't lose footage.

### 5. Add graphics

**The problem:** a plain talking head gets boring fast, and making titles, logos and counters by hand in another tool can take longer than the edit.

**What Clipcut does:** the AI plans icons, logos, titles, counters, screenshots and speaker layouts based on what you actually say, so a graphic shows up right when you mention it. If you like how someone else's video looks, paste the link (YouTube, Instagram or TikTok) and press **Use this look**. Clipcut copies the style and the motion, but never the logos, text or footage.

### 6. Make Shorts, Reels and TikToks

**The problem:** turning a long video into vertical clips by hand means re-framing, redoing every graphic for 9:16, adding captions, and guessing which parts even work on their own.

**What Clipcut does:** the AI reads what is said and picks up to three topics that stand on their own, each with a hook and a payoff. Every one is cut to 1080x1920 with your graphics already moved over and captions added, so you don't redo anything.

### 7. Render and publish

**The problem:** after the edit you still need a title, a description, chapters, tags and subtitles. This is the part many people skip or rush.

**What Clipcut does:** it renders the final video and the Shorts, exports `.srt` subtitles, and writes the YouTube title, description (main keywords in the first 200 characters), chapters from your real scene times, and tags. You copy, paste and publish.

## Features

**Editing by text**
- Edit the video by editing the transcript, a bit like a Google Doc for video
- Word-level timestamps, with filler word and retake removal. Fillers are detected in English first (um, uh, er, hmm, mhm, even stretched "ummmm") and also in German, French, Spanish, Portuguese, Italian, Dutch, Polish, Ukrainian, Russian, Turkish, Swedish, Hindi, Japanese, Chinese, Korean and Arabic
- Script matching that finds the best take of every line
- Non-destructive, with unlimited undo and redo (Ctrl+Z, Ctrl+Shift+Z)
- 540p proxies and a light interface with no frontend build, so it stays fast on a normal laptop

**AI and automation**
- A built-in MCP server, so Claude Code or any MCP client can control the whole editor
- Worker mode: paste one prompt into your agent, then work only on the website, and every AI button reaches the agent
- Autopilot: a producer agent plans the video and an editor agent carries out the plan (filter, remove duplicates, order, trim, graphics, Shorts plan, YouTube text)
- Creative moments such as narrator lines, fake notifications, loading-bar gags, plot twists and me-vs-reality jokes
- Style from a reference video

**Graphics and captions**
- Animated titles, icons, brand logos, counters, screenshots and screen recordings
- Speaker layouts: full, left, card and hidden
- Plain crossfade transitions, so renders look the same everywhere
- Word-by-word animated captions in several styles, and `.srt` export

**Shorts, Reels and TikTok**
- Vertical 1080x1920 clips cut from whole scenes
- Icons, text, counters and screenshots are carried over to 9:16 automatically
- Hook text, caption styles, and fill or blurred-background framing

**Publishing and housekeeping**
- YouTube title, description, chapters and tags that follow SEO rules
- A result window with Download, Make Shorts and Schedule
- Rename, duplicate and trash projects. Trash can be restored, and nothing is ever really deleted

## Who it's for

- YouTubers and creators who record talking-head videos, tutorials, reviews and explainers
- Developers and indie hackers making demos, launch videos and dev vlogs
- Anyone turning long videos into Shorts, Reels and TikToks
- People who use AI agents and want one to do a real editing job, not only write a script
- Teachers and researchers recording lectures and courses
- Anyone who would rather run a local tool than a cloud editor

## Using it with Claude Code and other AI agents

Clipcut ships an MCP (Model Context Protocol) server. To connect Claude Code, run:

```bash
claude mcp add clipcut -- docker compose -f /ABS/PATH/clipcut/compose.yaml exec -T clipcut python -m app.mcp_server
```

Other MCP clients can use the same command in their JSON config. The first-run guide shows text you can copy.

Your agent can create and manage projects, read clips and transcripts, edit the script and timeline, undo and redo, plan graphics and styles, plan Shorts, write YouTube text, export subtitles, and start, check and cancel renders. Nothing is ever really deleted, and the agent doesn't render unless you ask.

## Shorts, Reels and TikTok

You can turn a long video into vertical clips without rebuilding anything.

- The format is 9:16 at 1080x1920. Under 60 seconds is what the feed rewards, and the UI warns you above 59.
- Clips are picked by topic, not by length, so each one has a hook and a payoff.
- You can add an opening card with logos and an animated title.
- Captions stay clear of the Shorts interface at the bottom of the screen.
- When you post, link to the full video in the description.

## Privacy and safety

- **Local first.** Your clips, transcripts and projects stay on your machine in `data/`.
- **Hardened Docker setup.** It runs as a non-root user with a read-only filesystem and dropped capabilities. The editor listens on `127.0.0.1` only.
- **Phone upload is separate and limited.** It is a second small page on your Wi-Fi address (port 8766) that only accepts uploads into one project, behind a secret link that expires after 30 minutes.
- **Cloud is optional.** Speech-to-text works offline with faster-whisper. ElevenLabs and OpenRouter are only used if you add a key.
- **Keys live in `.env`,** which is git-ignored. Don't commit it.

## FAQ

**Is it free?**
Yes, for personal projects, research, education and nonprofits. Commercial use is not allowed. See [License](#license).

**Is it open source?**
It is source-available under PolyForm Noncommercial 1.0.0, which is not the same as OSI open source. You can read it, change it and share it.

**Do I need an API key?**
No. Local speech-to-text is included, and keys are optional extras.

**Do I need Claude Code?**
No, the editor works on its own. An AI agent adds Autopilot, graphics planning, Shorts picks and YouTube text, and any MCP client will do.

**Does it change my original files?**
No. Editing is non-destructive.

**Does it run on Windows and macOS?**
It runs in Docker and was built and tested on Linux. Anything that can run Docker and a bash script should work, but I haven't tested other systems.

**Who owns the videos I make?**
You do. The license covers the software, not your output.

## Support the project

If Clipcut saves you time, a star on [GitHub](https://github.com/Aero25x/clipcut) helps other creators find it. It takes one click and it is the best way to say thanks.

## Keywords

AI video editor, text-based video editing, edit video by editing text, transcript video editor, video editing from transcript, script to video, speech to text video editor, automatic video editor, auto video editing, AI video editing agent, Claude Code video editing, MCP video editor, MCP server for video editing, Model Context Protocol, AI agent video editor, self-hosted video editor, local video editor, offline video editor, open source video editor alternative, source-available video editor, Docker video editor, ffmpeg video editor, Chromium render, faster-whisper, Whisper transcription, ElevenLabs Scribe, OpenRouter, word-level timestamps, remove filler words, remove ums and uhs, remove silences, retake detection, duplicate take removal, best take picker, talking head video editor, YouTuber tools, YouTube video editor, YouTube automation, YouTube title generator, YouTube description generator, YouTube tags generator, YouTube chapters generator, YouTube SEO, video SEO, YouTube Shorts maker, YouTube Shorts generator, TikTok video maker, Instagram Reels maker, vertical video 9:16, long video to Shorts, repurpose video, video repurposing, clip generator, AI clip maker, auto captions, animated captions, subtitles generator, SRT export, word-by-word captions, motion graphics, animated titles, brand logos, icons and counters, screen recording editor, product demo video, tutorial video editor, explainer video maker, course video editing, lecture video editing, dev vlog, launch video, faceless video, B-roll, meme and reaction images, crossfade transitions, video style transfer, reference video style, non-destructive editing, undo redo video editor, phone upload, upload video from phone over Wi-Fi, content creator tools, creator workflow, video automation, video production pipeline, Claude, Anthropic, LLM video editing, agentic video editing, no-code video editing, Descript alternative, CapCut alternative, Opus Clip alternative.

## License

[PolyForm Noncommercial 1.0.0](LICENSE). Anyone can use, study, change and share Clipcut for free, including for personal projects, research, education and nonprofits. Selling it or using it commercially is not allowed. This is "source-available", not OSI "open source". The videos you make are yours: the license covers the software, not your output.

---

## Developer reference

<details>
<summary>Technical notes, render rules, Shorts internals, producer/editor agents (click to open)</summary>

## Run (Docker only, hardened: non-root, read-only fs, caps dropped, bound to 127.0.0.1)
    ./run                  # http://127.0.0.1:8765
    ./run  # local faster-whisper included (WITH_WHISPER=0 ./run to skip)
Copy `.env.example` to `.env` (chmod 600) and set `ELEVENLABS_API_KEY` for ElevenLabs Scribe.

## First run
Open http://127.0.0.1:8765: a 4-step guide appears (reopen it with the `?` button): what Clipcut does, connect your AI agent (ready-to-copy command for
Claude Code or JSON for any MCP client, live "AI connected" status), voice detection, first video. The header shows the GitHub star badge once
`CLIPCUT_REPO=owner/name` is set in `.env`. The UI-only layer lives in `app/static/ui.css` + `ui.js` (NOT `app.css`/`app.js`: those are hashed into the render cache).

## Worker mode: you work only on the site
Paste ONE prompt into your AI agent (the guide shows it, with a copy button): it calls `wait_for_request` in a loop. From then on every AI button on the
site (Autopilot, graphics, Shorts, YouTube text, ...) reaches the agent at once, no terminal needed. The header chip shows `AI · listening` / `working` /
`not listening` / `not connected`, and a banner explains it when you press a button while nobody listens.
Projects: rename, duplicate (instant, big files are hard-linked) and move to trash (restorable, nothing is ever deleted) from the `⋯` menu on the home page.
Ctrl+Z / Ctrl+Shift+Z undo and redo. `Subtitles .srt` in the Timeline header (MCP: `get_subtitles`).

## MCP (Claude Code)
    claude mcp add clipcut -- docker compose -f /ABS/PATH/clipcut/compose.yaml exec -T clipcut python -m app.mcp_server
Tools: the whole site is controllable: wait_for_request (worker mode), projects (list/create/rename/duplicate/trash/restore), clips, script, timeline, undo/redo,
graphics + styles, Shorts, YouTube text, subtitles, transcription and rendering (start_render / render_status / cancel_render). Nothing is ever really deleted (trash is restorable).

## Performance
One background job at a time, `nice`d ffmpeg with 2 threads, 540p proxies for preview, video elements
created only on Play, `content-visibility:auto` on cards, no frontend build or framework.

## Next (stage 2)
Animations/transitions per scene from the trimmed text, reusable style presets, ffmpeg render.

## Render rules (learned the hard way, keep them)
- Render container ffmpeg is 4.4 (Ubuntu jammy): no `xfade` names added in 5.x (`zoomin`...), and `xfade` repeats the old frame after the fade.
  Scene transitions are ONLY a plain crossfade (old frozen frame fades out on top of the new scene) or none. The server and the worker turn
  slide/push/wipe/zoom/flash/glitch into that crossfade. No PowerPoint-style transitions, ever.
- Layer order must match the editor: with speaker `left`/`right` the graphics background is drawn by ffmpeg panels that slide over the full-size
  speaker video (camera cropped at the sides, 0.7 s glide, rounded corners); with `card`/`hidden` the graphics layer sits UNDER the speaker.
  Never draw an opaque graphics layer above the speaker (the speaker disappears).
- Graphics appear only after the glide (0.8 x 0.7 s) and slide in from the free side. The same glide runs back at the next scene.
- ffmpeg input indexes: every `-i` (overlay frames, slot videos, the transition still) must advance `idx`, or the silent-audio map hits the wrong input.
- Scene cache (data/render/cache, 24 h) is keyed by project data + worker.py + app.css/app.js. Always test a change with a render of the first scenes
  (`first`/`last` in the queue job) and look at frames around layout changes before a full render. Run `render/selftest.py` after touching the filter graph.

## YouTube suggestion (title, description, keywords)
The graphics page writes it automatically when it opens (OpenRouter model if `OPENROUTER_API_KEY` is set, otherwise a basic draft); the result is cached in
`data/projects/<id>/youtube.json` until the spoken words change. MCP: `get_youtube_suggestion` (adds `scenes` with start times and `problems`) and
`set_youtube_suggestion` (store your own text; the answer lists what still breaks the rules). The rules live in `app/youtube.py` (`RULES`, `problems()`)
and are part of the MCP instructions: first 200 characters of the description contain the main phrase and 3-4 exact keyword phrases, chapters from real scene
start times (0:00 first, at least 3), keywords 450 to 490 characters (28-34 tags), title under 70 characters.

## Shorts (graphics page, "Shorts" panel)

**Opening card (`intro: "card"`, fields `intro_icons` = comma separated icon / brand logo names, title = `name`):** the Short starts with a 1.8 s animated card WITHOUT the face (dark background, logo(s) pop, title appears word by word, accent bar draws), drawn by the same graphics system (`__R.scene({dur, spec})` in `app.js`, `render_short` in `render/worker.py`). The chapter hook of the first scene (element ids `scr`, `logo`, `t`) is left out then, so the title is not shown twice. In the 9:16 layout nothing is written over the face: wide text goes to the free band above the head, icons stay at the sides, captions sit at 300 px from the bottom (`shorts.STYLES`). Scenes of a Short that have no graphics get graphics (text in the top band, side icons, counters) BEFORE rendering: a bare talking head is not acceptable.
Cuts 1080x1920 clips from runs of whole timeline scenes (`app/shorts.py`, API `/api/projects/<id>/shorts`). The panel suggests at most 3 Shorts chosen BY TOPIC from what is said (OpenRouter model, or Claude through MCP `get_shorts_candidates` / `set_shorts_plan`; rules in `shorts.PICK_RULES`), never a mechanical split by length;
change the first/last scene, the hook text (shown at the top for 2.8 s), the caption look (`pop` uppercase with outline, `clean`, `box`; Inter font from the apt package `fonts-inter`, highlight in the app lime), the framing (`fill` = crop the sides around x, `blur` = whole picture over a blurred copy,
for screen recordings) and the word captions (3 words at a time, the spoken word highlighted, DejaVu Sans Bold via libass).
Graphics: the icons, texts, counters and screenshots of every scene are carried over and re-laid for 9:16 automatically (`portraitSpec` in app.js, `render_short` in
render/worker.py, needs the render container: `docker compose --profile render up -d render`). Without it a plain cut is made and the panel says so.
Rule: a new format ALWAYS carries the existing graphics over by itself (see CLAUDE.md). Under 60 s is what the feed rewards (the UI warns above 59 s, hard limit 179 s);
files go to `data/projects/<id>/shorts/`; one job at a time. Post with a link to the full video in the description.

## Result window, scheduling and recommendations (all through MCP)
A finished render (project or Short) opens a window with the preview and Download / Make Shorts / Schedule. "Schedule" and "Get recommendations" never call anything from the app:
they create an inbox request (`kind` = `schedule` or `short_suggestion`, `target` = `video` or the Short id, `params` = networks, time, file name). Claude handles it through MCP:
`get_inbox` -> persocia-scheduler tools (the Scheduler cannot take uploads: the user adds the downloaded file to its media library, Claude finds it by name) ->
`set_short_suggestion` (YouTube description is long; its first 200 characters must contain the main search keywords; the `keywords` field is the YouTube Tags list, max 500 characters) / `record_posts` -> `resolve_request`. The Short file name is stable: `<slug>-<short id>.mp4`.

## Producer and editor (two agents)
- **Producer** plans WHAT and WHERE: reads every clip, writes the production plan with `set_production_plan` (brief, keep/drop/duplicate verdict and role of each clip, structure beats, graphics ideas, Shorts, publishing angle, editor checklist). Plan data lives in `project.json["production"]` (API `/api/projects/<id>/production`, `app/production.py`).
- **Editor** executes it: filter clips, remove duplicates and retakes, order, trim fillers, graphics, Shorts, YouTube text; marks each step with `update_production_step` (todo/doing/done/blocked).
- Both exist as MCP prompts (`producer`, `editor`, rules in `app/production.py`) and as Claude Code agents (`.claude/agents/clipcut-producer.md`, `clipcut-editor.md`). Run the producer first, then the editor. No renders, nothing is deleted, the user picks the graphics style.

## Creative moments and Autopilot
- Videos should not be flat reviews: besides icons and counters the producer plans CREATIVE MOMENTS (narrator line, fake notification, loading-bar gag, plot twist, me-vs-reality, callback, easter egg for rewatchers, meme/reaction picture), about one per 15-25 s and only where the words earn it. Recipes: `list_motion` -> `creative` (`graphics.MOTION["creative"]`). The plan keeps them in `production.creative`.
- Meme and reaction pictures come from the Scheduler (`scheduler_meme_ideas` / `scheduler_make_meme`), are pulled in with the MCP tool `import_asset` (only `https://api.persocia.com/media/scheduler/...` links are accepted by the server) and fill an image slot via `set_scene_graphics(assets={slot: id})`: no upload by the user.
- **Autopilot** button in the render bar creates an inbox request `autopilot`: Claude runs the producer, then the editor (filter, duplicates, order, trim, graphics with creative moments, Shorts plan, YouTube text), asks the user for only what nobody else can give (screenshots of their product, a style choice) in ONE message, never renders.

See `docs/skylight-study.md` for the teardown of a premium AI edit that inspired the `Thin` caption style, the `style_dna` rules and several creative recipes.

## Style from a reference video
- In the graphics dialog the user pastes ONE link (YouTube / Instagram / TikTok) to a video whose look they like and presses "Use this look". Nothing else to do.
- Under the hood (`app/styleref.py`, API `/api/style-refs`): yt-dlp downloads it (max 720p, 20 min, 250 MB, only those hosts), ffmpeg measures cuts per minute and shot length, extracts the dominant palette, contact sheets and MOTION STRIPS (14 frames, 0.1 s apart, around cuts) so the AI can see HOW text and objects animate. Files live in `data/style-refs/<id>/`; the video is deleted after a day, sheets and numbers stay.
- Then an inbox request `style_reference` asks Claude: `get_style_reference` (+ `sample_reference_motion` for more strips), look at every image, write the style with `save_style` (colours, fonts, caption look, ANIMATION names/durations/easing, rhythm, 8-15 literal rules) and `set_project_style`. The look and motion are copied, never logos, texts or footage.

</details>

---

<p align="center"><b>Follow for updates, tips and new videos</b></p>

<p align="center">
  <a href="https://x.com/aero25x"><img alt="X (Twitter)" src="https://img.shields.io/badge/X-@aero25x-000000?style=for-the-badge&logo=x&logoColor=white"></a>
  <a href="https://t.me/just_aero_official"><img alt="Telegram" src="https://img.shields.io/badge/Telegram-just__aero__official-26A5E4?style=for-the-badge&logo=telegram&logoColor=white"></a>
  <a href="https://www.youtube.com/@aero25x"><img alt="YouTube" src="https://img.shields.io/badge/YouTube-@aero25x-FF0000?style=for-the-badge&logo=youtube&logoColor=white"></a>
  <a href="https://github.com/aero25x"><img alt="GitHub" src="https://img.shields.io/badge/GitHub-aero25x-181717?style=for-the-badge&logo=github&logoColor=white"></a>
</p>
