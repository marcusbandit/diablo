# Diablo spec

Voice agent and Telegram assistant. Two runtimes, one shared memory. Providers are runtime settings, not code.

## Language roadmap

Four artifacts, three languages, one shared session format (plain json, one file per session in ~/.local/state/diablo/sessions):

- core (rust, core/): the brain, the agent loop, the tool implementations and the session store. Reads the same hub settings as the python services, resolves brain strings with the same rank rules, and exposes a local api on 127.0.0.1:8766 so any front end can drive it (its token and rules: docs/local-brain.md). Binaries: `diablo-core serve`, `diablo-core run "task"`, `diablo-core sessions list`.
- tui (rust, tui/diablo-tui): the full screen terminal front end, built: ratatui and crossterm over the core's local api (it spawns diablo-core serve itself when 8766 is quiet). Fresh by default, -c resumes the newest session of the cwd, -r opens the in-terminal picker. It streams tool and result events live, renders the same markdown rules as the python one, queues lines while he works, cancels turns through the cancel endpoint, and /relaunch execs itself (waiting out a running turn first). Installed as diablo-tui in ~/.local/bin; bare `diablo` runs it and falls back to pool/repl.py when the binary is missing.
- web and desktop (typescript): the hub served app and the desktop shell. Typescript stays typescript; the rust enters through the shell and the compiler: tauri (rust core, system webview) replaces electron, and the compiler is tsc-rs (npm, theo browne's rust port of the typescript 7 native compiler, repo pingdotgg/ts-rust), with tsgo as the fallback while tsc-rs is young.
- android (kotlin): the fleet app, already kotlin.
- Python shrinks to the live services (the ears, hub, pool) until each is ported; nothing new gets written in python.

- hub: runs on the always-on hub box (a Pi, Ubuntu 24.04, aarch64, Python 3.12). Telegram bot plus memory and settings HTTP API. Works standalone, never depends on the desktop box.
- voice: runs on the desktop box (Arch, RTX 3090, PipeWire, Python 3.12 venv). The ears (voice/ears.py): wake word, speech to text through the existing gvoice daemon instead of a second whisper stack, and speech.
- setup: `diablo setup` runs on each machine and sets up what that machine does (hub, standby, desktop); docs/setup.md.

No comments in code. No em dashes anywhere. Sentence case in UI strings.

## Providers

The brain is any OpenAI-compatible chat completions endpoint. Nothing in the repo names a provider as fixed; the setup's brain step takes any base url, model and key, and the model is swappable on the fly. STT for telegram voice notes is an ordered list of OpenAI-compatible audio transcriptions endpoints: diablo-stt on the desktop box's GPU first, Groq when that box is off or unhealthy (docs/stt.md). TTS goes through the voices in tts.order (docs/voice.md): Fish Audio S3 Pro once a key is set, then Cartesia or OpenAI, then Kokoro-82M on the desktop box's GPU in diablo-kokoro.service, with local piper as the always-present last resort.

## Where settings and keys live

All provider settings and keys live in the hub's sqlite settings table, written through the API during setup, never committed to the repo. The hub reads them fresh on every call, so a model or voice change applies on the next turn with no restart. Telegram can swap the model at runtime with /model.

Settings keys: llm_base_url, llm_api_key, llm_model, transcription_base_url, transcription_api_key, transcription_model (the cloud backend), transcription.backends (ordered names, default local,cloud), transcription.<name>.base_url, .model, .api_key, .health, .timeout, tts_provider (cartesia|openai|none), tts_api_key, tts_model, tts_voice_id, tts.order, fish.api_key, fish.voice_id, milim.fish_voice_id, fish.model, fish.latency, telegram_bot_token. Brains are named by rank, the demonic ladder: imp, fiend, baron, viscount, marquis, duke, lord. Each rank.<name> setting holds a brain string, "provider|model-id" or a plain model id on the default provider; an unset rank falls back to llm_*. The workers run at rank baron, Diablo's own default brain is rank marquis, Raphael at rank duke, and rank lord is reserved for the day a frontier brain arrives: the brainiest brain rides the top rank, and Raphael outranks Diablo always. Providers are registered as provider.<name>.base_url and provider.<name>.api_key, any OpenAI shaped endpoint.

Local machine config ~/.config/diablo/config.toml holds only topology and tuning: hub_url, hub_token, gvoice_base, gvoice_token_path, mic_device, sample_rate, silero_path, piper_dir, min_speech_s, silence_tail_s, max_utterance_s, rms_floor.

## Hub HTTP API

FastAPI, uvicorn, binds the Pi's Tailscale address (`DIABLO_HUB_BIND` in local.env) on port 8755. Auth: X-Diablo-Token header carrying hub_token (the machines) or a paired device's own token (phones, browsers), 403 otherwise. SQLite at ~/diablo-hub/diablo.db, WAL mode.

- GET /v1/health -> {"ok": true}, no auth
- POST /v1/pair/code -> {"code": "ABCD-EFGH", "expires_at", "ttl", "url": pair page, "link": diablo://pair?host=..&code=..}, a one-time code for ten minutes. Telegram /pair and the brain's pair_device tool make the same codes.
- POST /v1/pair {"code", "name"} -> {"token", "device": {"id", "name"}, "hub"}, no auth. Trades a live code for a new device token; codes and tokens are stored as sha256. 20 wrong codes in ten minutes burn every open code and answer 429.
- GET /v1/pair/status?code= -> {"state": "waiting"|"paired"|"expired"|"unknown", "device"?}
- GET /v1/whoami -> {"master": bool, "device": {"id", "name"}|null, "hub"}
- GET /v1/devices -> {"devices": [{"id", "name", "created", "last_seen", "current"}]}; DELETE /v1/devices/{id} revokes one (also Telegram /devices revoke <n>, the brain's revoke_device)
- POST /v1/messages {"source": "telegram"|"voice", "role": "user"|"assistant", "text": str, "meta"?: object} -> {"id": int}
- GET /v1/messages?limit=50&source= -> {"messages": [...]} newest last
- POST /v1/facts {"text": str, "tags": [str]} -> {"id": int}
- GET /v1/facts?q=&limit=20 -> {"facts": [...]}
- GET /v1/settings -> {"settings": {...all settings merged with defaults...}, "secrets": {key: is it set}}.
  Keys and tokens are left out of `settings` for a paired device; only the machine token reads them.
- GET /v1/settings/{key} -> {"key": str, "value": str|null}; a key or token answers
  {"key", "value": null, "secret": true, "set": bool} to a paired device
- PUT /v1/settings/{key} {"value": str} -> {"ok": true}. A paired device that moves a base_url drops the key that
  went to the old address (`dropped` names it), so set the address first and the key after it
- PUT /v1/profile {"name": str, "embedding": [float], "threshold": float} -> {"ok": true}
- GET /v1/profile -> {"name": str, "embedding": [float], "threshold": float} or 404
- POST /v1/chat/completions -> OpenAI chat.completion shape, and it is always Diablo: the hub agent runs on the last user message, both sides stored with source "api". Auth: X-Diablo-Token or Authorization Bearer with hub_token. The rank field picks his brain, a rank name (imp, baron, marquis, duke, lord) or a "provider|model-id" brain string; the model field is honored the same way when rank is absent, empty or missing means the llm_* default. The response echoes rank and the brain model id. Stream true is a 400 for now. Unknown provider or agent failure is 502 or 400 as fits.
- POST /v1/proxy/completions -> the dumb pipe, nothing Diablo: body proxied verbatim to the default provider (missing or empty model becomes llm_model), stream true forwarded as SSE, nothing stored. Provider failure is 502.

Learning settings (docs/learning.md): learn.skills (on: a skill is learned after a turn of five or more tools that all worked), learn.facts (on: facts are kept after a conversation goes quiet), learn.skills.quiet_s (180), learn.facts.quiet_s (900), learn.facts.batch (30), and learn.facts.upto, the last message id the fact pass read. The brain's MCP tools save_skill(name, description, steps), forget_skill(name) and list_skills(name?) manage the skills he writes himself in the brain home's .claude/skills.

Tables: messages(id, ts, source, role, text, meta), facts(id, ts, text, tags), settings(key, value), profile(id=1, name, embedding, threshold), devices(id, name, token_hash, created, last_seen, revoked), pair_codes(code_hash, created, expires, used, device_id).

## Hub agent behavior

Telegram text: store as user message, context from last 20 messages plus up to 10 facts, chat completions with tools, up to 6 rounds, store reply, send as text. Tools: save_fact(text, tags), recall_facts(query), run_shell(command) on the hub box with 30s timeout and 4000 char truncation, now().

Commands: /start, /help, /status shows brain, gate, voice and transcription settings, /model shows or sets llm_model on the fly.

Telegram voice note: download ogg, transcribe through hub/stt.py, the first healthy backend in transcription.backends, POST {base_url}/audio/transcriptions, store as user message with meta {"voice": true}, run the agent, reply. Voice replies: {tts_provider} renders wav; for telegram the wav is transcoded to ogg opus with ffmpeg, any failure falls back to a text reply, never an error to the user.

Polling mode, no webhook, handlers do not block each other.

## Voice

The ears (voice/ears.py, diablo-ears.service) are the only voice turn on the desktop box: wake word, speech to text, the hub's brain, speech and barge-in. docs/ears.md covers them, docs/stt.md maps every speech to text path, docs/voice.md covers the voices, and docs/hands.md covers diablo-hands. The first voice loop (`python -m voice`, with its LLM gate, fast tongue and own agent) retired in #97, and its code was removed in #442.

TTS on the desktop box: the cloud voices of tts.order in turn, fish first once fish.api_key is set (POST api.fish.audio/v1/tts/stream/with-timestamp, pcm 24000 with word times; a 402 on s3-pro moves the line to s3-pro-free, then s2.1-pro-free, and the paid model is asked again after ten minutes; only when every Fish model refuses is Fish skipped for ten minutes), then tts_provider cartesia (POST api.cartesia.ai/tts/bytes, X-API-Key, wav pcm_s16le 24000) or openai (/audio/speech, wav), played with pw-play; cloud failure or no provider falls back to Kokoro-82M, loaded once in its own process with its own memory cap (diablo-kokoro.service, voice/kokoro_server.py on 127.0.0.1:8769, reached through voice/kokoro.py; a server that does not answer sends lines to piper for 30 s; voices per persona in the hub settings kokoro.voice, milim.kokoro_voice and their ja_voice pair, bm_george and af_heart by default; a 402 from Cartesia skips it for six hours; a 429 or a short fault from Fish is tried again in the same voice, and a reply that had to leave a voice ends in the next one; the setting kokoro off skips it), then to local piper at ~/.local/share/diablo/piper, en_GB-alan-medium; no voice available: log and skip speaking, the reply still reaches the hub.

## Setup

`diablo setup` (deploy/setup/, docs/setup.md) is the one setup command and the first-run onboarding: Python standard library only, so it runs before any venv exists. It asks which roles the machine plays (hub, standby, desktop) and walks the steps in turn: welcome, network, hub, brain, talk, voice, phone, then the add-ons (orb, hue, mail, reminders, camera, t3, standby) and every other key of deploy/local.env.example. Each step shows what it gives before it asks, checks its result at once, and can be skipped and picked up later with `diablo setup <step>`; ~/.config/diablo/setup-state.json remembers what ran. Settings that live on the hub (brain, voice, telegram, hue) are written through the settings API with the hub token. On a rerun, existing values are the defaults and secrets are kept unless replaced.

Phase 2, deferred until the owner bothers: speaker enrollment recording plus an ECAPA onnx embedding via PUT /v1/profile, the voice_match gate. Not urgent: the echo cancellation already keeps speaker audio (video, media) from opening the gate.

Desktop control (built): voice/desktop.py wraps ydotool against the pre-existing user daemon, socket from YDOTOOL_SOCKET or XDG_RUNTIME_DIR/.ydotool_socket: mouse_move (absolute), mouse_click, mouse_scroll, type_text, press_key (combo parser with a common-keycode map), and list_windows via hyprctl. diablo-hands (docs/hands.md) drives real input on the owner's desktop through it.

Fleet ssh (built): hub/fleet.py wraps ssh and scp with ConnectTimeout 8, BatchMode, and hard subprocess timeouts. Fleet hosts: the boxes DIABLO_FLEET lists, plus any this box lists in DIABLO_FLEET_EXTRA (with notes in DIABLO_FLEET_NOTES); the host running the agent is refused with a hint to use run_shell. The hub agent has fleet_run, fleet_fetch, fleet_put.

Hue lights (built): hub/parts/hue/hue.py reads the bridge from hub settings (hue_bridge_ip, hue_app_key, hue_lamps). Tool hue_light(action on|off|toggle, target a lamp DIABLO_HUE_NAMES names, or all) on the hub agent, Hue v1 API over the home LAN.

## Pool and panel

The pool daemon (diablo-pool.service, python -m pool) runs Raphael and the worker demons on direct provider calls; opencode is fully out of the loop. pool/brains.py resolves brain strings exactly like the hub's rank system (rank names, provider|model, plain ids on the default provider) and keeps sessions in memory as plain message lists with a local tool loop: run_shell, read_file, write_file, edit_file, with the same destructive-command refusals as the hub's run_shell. A failed call rolls the session back to its entry state; an abort or spent budget unwinds as a timeout and the session survives. Workers run one task each, up to DIABLO_MAX_WORKERS in parallel; .out files are json lines of the assistant replies; inbox notes fold in as a continuation round on the same session; Raphael trims his history to the last 30 messages. The fast panel (diablo-fast.service, python -m pool.panel) is the typed tongue in the tmux stage: fast.in lines answered by one locked native session with the same tools, TASK and THINK lines forwarded to raphael.in, worker results folded in silently, answers written to fast.out. The terminal door is deploy/tui.py (diablo talk): lines typed there go to fast.in, his replies stream from fast.out, worker starts and reports scroll by from the task files, /tasks shows the board. The tmux stage keeps a talk window running it. The hands-on agent is pool/repl.py, launched bare as `diablo` from any directory: a full screen curses takeover with a header bar (repo, brain, session title), a live transcript, a status bar (spinner, tool count, scroll position) and an input line with history and editing keys. One session is bound to the folder, with the same four tools, each turn up to TURN_TIMEOUT of tool rounds, work shown as it happens through a step hook, /new and /brain to retool the session, history trimmed to the last 80 messages. His replies render as markdown in the screen: headings, bold, italics, inline code, fenced code boxes, bullet and numbered lists, tables, blockquotes, links and rules. Your lines are echoed with a label; scrolling stays put while you read, end returns to live; typing while he works queues the line. Sessions persist as json under ~/.local/state/diablo/sessions, saved after every turn, title settled from the first user line: `diablo -c` instantly resumes the newest session of the current folder, `diablo -r` opens a full screen picker of all sessions newest first and resumes the chosen one in its own folder. On a pipe the same code degrades to a plain inline loop.

User tools: every pool agent (repl, panel, workers) also loads ~/.config/diablo/tools.py when it exists. The file defines a TOOLS list of OpenAI function specs plus run(name, args); run returns None for names it does not own so unknown tools still fail cleanly in brains.run_tool. A broken file costs its tools, not the built-ins.

## Deploy files

- deploy/hub-install.sh: a thin wrapper for `diablo setup hub`, run on the hub itself (deploy/setup/, docs/setup.md). Copies the code into ~/diablo-hub, uv-based venv (the Pi has no ensurepip), unit installed with sudo install (allowlisted), enabled via systemctl (allowlisted once the sudoers file below is in place), process started, health check. Idempotent.
- deploy/diablo-hub.service: system unit, a template rendered by deploy/hub-install.sh: User and home filled in for the box, EnvironmentFile ~/.config/diablo/local.env, ExecStart ~/diablo-hub/venv/bin/uvicorn hub.server:app --host ${DIABLO_HUB_BIND} --port 8755, Restart=always.
- deploy/diablo-ears.service: user unit on the desktop box, the ears (voice/ears.py), installed by deploy/ears-install.sh. The old diablo-voice loop is retired (#97) and its code removed (#442).
- hub/backup.py: every night the main hub copies its own database (VACUUM INTO, integrity check, gzip) and its archive of session transcripts to the standby's box, or to DIABLO_BACKUP_TO, keeping 30 days of dailies and each month's first copy for good; docs/backup.md. It replaced the desktop box's pull timer (deploy/backup-hub.sh), which had waited on a box that was gone since October.

## Sudo model

Three tiers, passwordless for the routine, second factor for the rest, everything journaled.

1. Tier 1 and 2 in a NOPASSWD allowlist per box, as a separate /etc/sudoers.d/11-diablo-agent file, never editing the existing allowlist file: the desktop box adds pacman, install, ln, tee, chown, chmod, dmesg, dmidecode to its existing systemctl, journalctl, wg set; a home server gets systemctl and journalctl added to its existing apt, curl, ln, install, tee, chmod set.
2. Tier 3, anything not allowlisted: face auth on the desktop box (Channel 0 of the sudo protocol), password elsewhere. Genuinely destructive work stays staged through sudo_pending scripts regardless.
3. Audit: sudo logs every command to the journal; staged scripts archive to ~/.local/log/sudo_claude/.
4. The agents' own tool runners refuse destructive patterns before elevation even matters, so a prompt injection through email or telegram content hits the same wall.

Rationale: on a single-user machine the password is not what protects the system, the tier boundary is. Routine work never interrupts the user; anything unusual requires a human present; every elevation is logged. Full NOPASSWD ALL was rejected because Diablo's job includes reading untrusted content, and the allowlist tier is the one brake that does not depend on the agent's own judgment.
