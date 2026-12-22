# dexi-brain

The laptop side of Dexi. Every few minutes, or immediately when Dexi is petted, it does three things:
1. Gathers context: the time, the weather outside, whether you're at the Mac, and which app is in front.
2. Asks an LLM what Dexi feels and says.
3. Drives the board over HTTP (`firmware/dexi`).

Any OpenAI-compatible provider works, including OpenAI, Anthropic, xAI Grok and local Ollama. You switch provider by changing `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY` in `.env`.

```sh
cp .env.example .env      # then paste your API key into .env
uv run dexi-brain
```

**Console:** http://localhost:8765 is a terminal-style dashboard that fits one screen (the page never scrolls; long lists scroll inside their panel):
- **Pet:** switch pets (the active one is highlighted, with sizes and free flash; "blob" is the built-in face), set a mood, make Dexi say something, "think now", and what Dexi sees right now.
- **Phrases:** recent lines, newest first, with a filter and a "spoken only" toggle. ▶ replays a line on Dexi (its mood plus the line, for 10 s) and turns into ✓, or ✗ with the error on hover.
- **Memory:** known facts (add or forget), the lines the LLM is told not to repeat, and this week's days with the raw pet counts next to what the LLM actually sees.

Below 820 px wide (a phone) a tab bar shows one panel at a time. Set `CONSOLE_HOST=0.0.0.0` to open it from your phone. If Dexi is unplugged, the pet panel says "dexi unreachable" and retries every 15 s; the rest keeps working.

API (JSON, used by the page): `GET /api/status`, `/api/log`, `/api/memory` (`notes`, `days`, `lines`, `recent`, `llm_view`), `/api/pets`; `POST /api/replay {"id"}`, `/api/memory/note {"text"}`, `/api/memory/forget {"index"}`, `/api/say`, `/api/mood`, `/api/think`, `/api/pets/use {"name"}`.

Try the console without the board or an API key, and run the tests:

```sh
uv run python -m tests.demo_console             # http://localhost:8766, synthetic data, fake Dexi
uv run python -m tests.demo_console --offline   # same, with Dexi "unplugged"
uv run python -m unittest -v                    # server tests (stdlib unittest)
```

**Touch gestures:**
- The firmware records each gesture in full: every press duration and every gap between presses.
- It reacts instantly by the gesture's shape: a boop, quick taps, drumming (it gets annoyed), or a long hold (purrs).
- The brain describes the gesture to the LLM, which responds in context.
- Two quick taps also show an info card: now playing with album art if Spotify or Music is playing, otherwise the time and weather.

**Memory:** `memory.json` (git-ignored) holds:
- which days you were around, and when;
- how often Dexi was petted;
- recent lines, so it doesn't repeat itself;
- notes the LLM chooses to remember.

The LLM sees the last week of this, so it can make callbacks.

**Pet pack:** Clawd, built from clawd-on-desk's GIFs.
- `uv run dexi-pets upload clawd` downloads the GIFs, converts them and uploads to Dexi, all in one step (about 600 KB).
- Switch pets from the console.
- The art belongs to its owners: it is cached in `.petcache/` (git-ignored) and never committed.

**Laptop compute:** `Dexi.show_image(pil_image, secs)` renders anything on the Mac and pushes it full-screen. That covers weather art, album covers, charts and generated pixel art. The face comes back after `secs` seconds.

**Privacy:** with `SHARE_ACTIVE_APP=1`, the name of the frontmost app (not its contents) is sent to the LLM provider. Set it to 0 to turn this off.
