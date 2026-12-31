# Diablo project

This repository IS the Diablo voice assistant, a product. You are not Diablo. You are a coding agent working on his code. The butler persona lives in PERSONA.md for the sessions that speak as him; do not act it out here.

## This repo is public

Nothing about the people or machines that run Diablo goes in here: no tokens, email addresses,
phone numbers, Tailscale IPs, the tailnet name, LAN addresses, MAC addresses, home paths,
places, or real mail, chats and health data, in code, tests, docs, screenshots, issues or PRs.
Per-box values live in `~/.config/diablo/local.env` (read by `hub/localenv.py`, the deploy
scripts, the systemd units and the phone build) and `~/.config/diablo/config.toml` (voice);
`diablo setup` (deploy/setup/, docs/setup.md) writes them and `deploy/local.env.example` lists every key. Tests use
`example.com`, `100.64.0.x` and made-up names. Run `gitleaks git --staged` before each commit.

## Every feature is a module

Where this is going: Diablo becomes an open source body for any agent. Voice, the desktop overlay,
the apps, task cards and personas are the body; the brain behind them (Claude, Hermes Agent, the
Pi coding agent or any other, for example over the Agent Client Protocol) is a setting, and T3 Code
is one optional backend among many, never a hard dependency. The plan for getting there, with every
tie mapped, is docs/plans/agent-body.md. Build toward that:

- Past the core, a new feature or a change to one is a self-contained module that can be switched
  on or off, with its own config and a clear boundary to the core. On the hub that is a component
  (docs/components.md); elsewhere follow the same shape.
- New desktop code reaches the operating system through the platform seams, and desk modules
  follow the desk module contract: docs/platform.md.
- Nothing about the owner's life, machines, accounts, devices or habits is hard-coded. It is user
  config or data the module reads, with a default that works on a fresh install.
- Touching code that is tangled with personal specifics or one backend? Move that piece behind a
  module boundary in small steps, keeping today's behavior working.
- No new feature deepens the dependency on one agent or backend. Talk to the brain through the
  same seam the rest uses, not through one provider's quirks.
- A feature that needs setup ships with what a stranger needs for it: its key in
  `deploy/local.env.example`, config.toml or the hub settings, and its step in `diablo setup`.
  What is still missing goes in the PR body.

## What the product is

Diablo is a voice assistant and Telegram bot. He listens on a microphone, wakes on his name, answers in a demon butler's voice, and runs real work through a worker pool. The full architecture lives in SPEC.md; read it before changing behavior.

- `hub/`: FastAPI service on the always-on Pi. Telegram bot, shared memory (messages, facts, settings) over HTTP. Everything past the core is a component, a folder in hub/parts, that says what it needs and brings its tools, panels, packs, loops and charter text only while it is on; docs/components.md.
- `voice/`: the ears on the desktop box (voice/ears.py, diablo-ears): capture, VAD, wake word, STT, TTS; docs/ears.md. voice/stt_server.py is diablo-stt, the hub's local Whisper on the tailnet; every speech to text path is mapped in docs/stt.md. voice/hands.py is diablo-hands, his hands in other apps (controls through AT-SPI, text by OCR, clicks and typing in one plan), which the hub's desktop_front, read_window, find_on_screen and act_on_desktop tools run over ssh; docs/hands.md. voice/reflex.py is diablo-reflex, a prototype that works a short click plan by itself with Jev picking each target; off by default and connected to nothing, docs/reflex.md. voice/modules/live/live.py (`diablo-live`) is the live session on top of it: the desktop does what he says while he is saying it, started by "Diablo, live" and run by the ears through voice/modules/live/livedesk.py; docs/live-session.md. Its replay is `python -m evals.live`.
- `pool/`: Raphael the coordinator and the worker demons (pool/pool.py), the fast tongue panel (pool/panel.py), the direct provider client with the native tool loop (pool/brains.py), the hands-on full screen agent in the terminal (pool/repl.py, bare `diablo`, -c continues, -r picks a session). Direct API calls, no opencode anywhere.
- `core/`: the rust rewrite of the brain: provider client, brain ranks, tool loop, session store, local api on 127.0.0.1:8766 with streaming turns (ndjson) and cancel. The session json format is shared with the python side, so either brain can pick up the other's sessions. Build with cargo from core/, test with `cargo test` from the repo root (workspace: core + tui). With a `[local]` table in config.toml it runs on a model on the same box with no hub and no network (deploy/diablo-llm.service, llama.cpp with Vulkan): docs/local-brain.md.
- `nvim/`: the Neovim plugin, `:Diablo` and `<leader>dd` hand the core a task about the file or selection, `<leader>do` opens the agent in a split; docs/local-brain.md.
- `tui/`: the rust terminal front end (ratatui) on the core api. Bare `diablo` prefers it and falls back to the python curses one (pool/repl.py) when the binary is missing.
- `deploy/`: systemd units (templates that `deploy/install-units.sh` renders for the box, docs/install.md), the tmux stage, desktop control.
- `deploy/setup/`: `diablo setup`, the setup wizard and first-run onboarding for every machine, standard library only. Its questions for local.env come from the sections and comments of `deploy/local.env.example`; every line it shows lives in deploy/setup/strings.py. docs/setup.md.
- `app/`: Diablo's app being rebuilt (#91), one Expo codebase for the phone and the browser, installed side by side as `com.marcusrosado.diablo.next`. What every screen is for: docs/app-map.md; approved pictures: docs/app/design/; colours, type and motion: app/src/tokens.ts. Build and verify on the emulator through app/scripts/.
- `native/`: the phone app written again in Kotlin and Compose (#1122), installed beside `app/` as `com.marcusrosado.diablo.droid`: conversation, overview, meals, workout and Japanese on the same hub API. It compiles the Kotlin in app/modules/diablo-assist and app/modules/diablo-wire from there, so a change to those runs the `native` workflow too. docs/native.md. Build through native/scripts/.
- `phone/`: the current phone app (Expo), replaced by `app/` at the cutover in #91.
- `watch/`: Diablo on a Wear OS watch, a native Kotlin and Compose for Wear OS app under the phone app's id: talk, recent messages, questions and reminders, a tile and a complication. Same hub API and pairing; it reaches the tailnet through the phone's Bluetooth proxy. docs/watch.md. Build and verify on the round emulator through watch/scripts/.
- `presence/`: Diablo on the screen, the orb beside the cursor and his answer cards, or those in one fixed text panel at the top (TextPanel.qml, off by default), its own Quickshell instance (`diablo-presence.service`). It reads the state files the voice side writes; docs/presence.md. While he works the computer by voice an input field stands in for the orb (voice/deskmode.py), and screenshots taken for an assistant come without anything drawn here (voice/clean.py). The old Qt desktop app is not in this repo any more: it lives in the private archive and is being rebuilt around the orb.
- `mail/`: the older mail watchers that run beside the hub on the always-on Pi; mail_code_monitor.py keeps only booking and train ticket messages. The hub's own mail handler (both inboxes sorted, the peer agent answered under approvals) is hub/parts/mail/mailbox.py, described in docs/mail.md; login codes from mail are found by hub/mailcode.py, the one detector, and told once within seconds by hub/parts/mailcodes/mailcodes.py (docs/mail.md, Codes); parcels found in that mail are followed by hub/parts/parcels/parcels.py, docs/parcels.md.
- His own searching, reading and sending of mail is hub/parts/mail/mailtools.py, both accounts through Himalaya, never the claude.ai Gmail connector; docs/mail.md, Search, read and send.
- `reminders/`: durable reminders on the always-on Pi, the `remind` CLI and `diablo-reminders.service`. Its README covers times, DST and the exactly-once rules.
- `pushup/`: the push-up breaks on the desktop box, `pushup.service`, and the training log that the workout data comes from. docs/sync.md in there holds the log, overview and inbox formats.
- `camera/`: the room camera on the standby hub's box, `diablo-camera.service`: one process owns the webcam, opens it only while something reads it (the detector always does), and streams frames on the tailnet to the hub (`/v1/camera/stream`), a browser and the detector. `vision/` beside it, `diablo-vision.service`: YOLO11n pose and objects on the CPU, simple gestures, posted back to the camera so every stream carries them and the hub serves them (`/v1/camera/vision`). docs/camera.md. `guard/` beside them, `diablo-room-guard.service`: a person in the room while his phone is away locks the desktop over ssh and then tells his phone; docs/room-guard.md.
- `accent/`: measures how a Japanese line was said (morae, pitch, where the voice falls, lengths) against its Tokyo accent, `diablo-accent.service` on the standby hub's box, installed by deploy/accent-install.sh. It says nothing when unsure. docs/pronunciation.md.
- `people/`: the faces in his own photos and who they are, on the desktop box (`diablo-people`, `diablo-people-scan.timer`): SCRFD and ArcFace on the CPU, names only from him, nothing leaves his machines. The hub's people_* tools (hub/parts/people/people.py) reach it over ssh and show the photos in the chat and by the orb. docs/people.md.
- `room/`: the Hue lamps follow the desktop on the desktop box, `room.service`. room/CLAUDE.md has its rules, including when to run the real-lamp e2e.

The old checkouts `~/Projects/pushup-break` and `~/Projects/room` link into this repo, and the units run from them. A merge to main followed by `git pull` in `~/Projects/diablo` and a restart of the unit is how a change in either reaches the desktop.

## The hub brain (switchboard, 2026-10-14)

The hub on the always-on box no longer runs its own model loop by default. hub/brains.py drives a logged-in coding CLI the way T3 Code does, picked by the brain.backend setting:

- claude (default): one warm `claude -p --input-format stream-json` process per conversation, resumed by session id after the 15 minute idle reaper closes it. Subscription login on the Pi, no API key. Model and effort in brain.claude.model and brain.claude.effort. Each line goes in with a uuid that the CLI echoes back (`--replay-user-messages`), and a turn reads only what comes after its own echo: a background task or agent that finishes between lines makes the CLI run a turn of its own, and that reply goes to the app as a report instead of being read as the answer to his next line (#308).
- api: the tool loop in hub/agent.py on any OpenAI-compatible provider (`brain.api.provider`, `provider.<name>.*`), also the fallback when a CLI turn fails.

The final message is written by another model than the one that worked: hub/finalwords.py, `reply.model`, Opus 5.5. A turn's own session ends on a draft, and every path that brings him a claude reply goes through `ClaudeSession.turn` or `finalwords.whole`; a reply meant for somebody else passes `writes=False`. docs/api.md, Interfaces and models.

What can answer him, and his pick of it, is hub/brainlist.py: interfaces, their models and levels, the parts with a model of their own, and the fallbacks. A picked model turns the router's model choice off (`route.enabled`), so it answers every line; docs/api.md, Interfaces and models.
A setting worth showing gets a row in its part's `page` (hub/part.py), or in hub/settingsinfo.py when it is the core's, and a service with a key gets one in hub/keys.py, which tries a key before it stores it; docs/api.md, Settings and keys.

What a session starts with is hub/footprint.py, at most 30,000 tokens since every message pays for it again: the box's rule files, CLAUDE.md files, coding prompt and coding tools never load, the box's own hooks are carried over, and no T3 tool is ever denied. `python -m hub.footprint` on the Pi prints the real count for both personas; tests/test_footprint.py holds each part to a ceiling. A rule about one tool goes in that tool's description, not the charter, so it loads with the tool; only rules that hold on any turn (the lock, buying, guests, asking before sending or deleting, privacy, languages, manner) stay in the charter. The system prompt is hub/charter.py, kept byte-stable so the prompt cache holds; per-turn context (origin with client and device, time, the host the brain runs on) rides in a bracket at the top of each message. hub/skills/* and the skills of each part (hub/parts/*/skills) are copied into the brain home's .claude/skills on every start; `diablo-self` tells him where he runs and how to change himself. Skills he writes himself (save_skill, or learned after a turn that worked) live beside them with a `.learned.json` marker that the copy never touches, and a quiet memory pass keeps facts from the conversation: docs/learning.md. Tools reach the CLI over MCP: hub/mcp_server.py (stdio, the house tools from agent.TOOLS plus notify and watch_t3_thread) and one t3-<host> server per T3 Code environment. hub/parts/t3/t3link.py authorizes those itself: it mints a pairing code with `t3 pair` over ssh, runs T3's MCP OAuth (register, pairing-code decision, token), and keeps 30 day full-access tokens in ~/.local/state/diablo/t3-mcp.json, renewed every 6 hours when close to expiry. hub/parts/t3/watch.py polls watched T3 threads and gives the brain a [t3 event] turn when one needs him (the wake rule below), which lands in the app through hub/deliver.py (Telegram only answers messages written on Telegram; `delivery.telegram` all brings back the old pushes). Watches live in the database, so a restart keeps them.
What belongs to one kind of work is not in the charter he starts with but in a pack (hub/packs.py, #600): its rules, in the `charter.py` of the part it belongs to (docs/components.md), plus the exact tools it needs, so one tool search gets them. A pack goes in the turn's message once per session, again after a compaction, and never in the system prompt or the tool list. Jev picks packs in the call he already gets for the line; slow or down, the turn goes on without. Coach mode or a Japanese note, an open workout, a T3 or wake event and a line that reports a meal, a drink or a set bring their pack whatever he picks (`packs.forced`, which asks each part). The index of packs is always in the charter and Diablo loads one himself with `load_pack`. Never put the lock, buying, guests, asking before sending or deleting, privacy, languages, manner or the ban on merging for a thread in a pack. T3's groups are built from its servers' live tool lists, so a tool T3 adds shows up under `t3-other` by itself; file it in `GROUPS` in hub/parts/t3/packs.py when you see one. After changing a pack's `when`, score it on the Pi with `python -m evals.packs`. `packs.enabled` off sends no pack, he then loads them himself.

Task cards (hub/tasks.py, `GET /v1/tasks`, the `task` event): every watched T3 thread is a task card the hub keeps itself, with no model turn: watch_t3_thread creates it with a kind (`self_improvement` for the diablo repo or work he started for himself, `partner` for anything else, taken from the thread's project when the argument is left out), and hub/parts/t3/watch.py and hub/parts/t3/t3threads.py update its state, current step and PR from the thread. Other work gets a card through the update_task tool. Only an open watch updates its card; after every poll `tasks.sweep` finishes a queued, working or waiting T3 card whose watch is closed (a held one stays until he answers), a queued or working update_task card untouched for six hours, a waiting card with no question on it after `tasks.waiting_bare_s` (an hour), and an update_task card whose question went unanswered for 12 hours (36 while the hub still has to ask him), so none stays working or waiting forever. Every thread the hub watches is carried to its end (hub/parts/t3/t3settle.py): work finished, pull requests merged, thread settled in T3 so it leaves his sidebar. A finished run settles once nothing runs, waits or is queued and no pull request is open, and for partner work once an hour has passed so he can read it. T3's own copy of a pull request can be missing its state or be out of date, so hub/parts/t3/pulls.py only believes T3 when it says merged or closed and asks GitHub about the rest; when GitHub does not answer, the hub waits and reads again, it never guesses. A pull request that really is open and needs the thread (failed checks, a conflict, or green and not merged; pulls.problem) gets the thread a message to finish the job under its repo's own rules, at most three times. So does a thread that only waits on T3's pull request watch ten minutes after GitHub was done, or on a command of its own an hour after (t3settle.stalled): a blind watch never wakes it, and T3 calls that waiting, which otherwise counts as working. The hub never merges one and never claims his approval. When only he can decide, the watch is `held` and its card waits with one question: the thread wrote a `NEEDS <NAME>:` line (his name in capitals), its pull requests are still drafts or still not through after the follow-ups, its run failed or was stopped before its work was merged (`t3settle.work_landed`), it stayed undone for 7 days, or its box stopped answering. A tap on that card is carried to the thread by the hub with no brain turn (hub/parts/t3/said.py `settled`); his own words go through Diablo. A thread that is not at its end is read again every 10 minutes for as long as it takes, a held one every 2, and a settled one that a scheduled task wakes is taken up again. Pinned, snoozed and child threads, threads he started and threads he wrote in again are left to him. What the hub did for each thread is in `~/.local/state/diablo/t3-finish.json`, dropped when the thread is settled or left to him. `t3.auto_settle` off stops it. Waiting means a T3 request for the owner (`pendingRequestCount`), never T3's own waiting status, which also covers a thread waiting on a background job it awaits or a child thread; a waiting card carries the question and its options in `ask`, read with `t3_pending_request`, with the recommended pick marked. Everything that waits on him, open `ask_user` questions, waiting cards and held threads, is one list in hub/parts/desktop/waiting.py: the hub asks it aloud at his desk one at a time, again only when he is back, and the count on the orb is that list (`GET /v1/needs`; docs/proactive.md, What waits on him). Never add a second asker or a second count. A card never makes Diablo himself busy on any screen. The wake rule is `watch.wakes(kind, state)`: a finished self-improvement thread only updates its card, no [t3 event] turn and no message in the app; waiting on the owner, failed, a held thread's question, and finished partner work give him a turn, and a run the hub asked for itself gives none when it ends well. The charter's Task cards section tells him the card is the report, so replies about T3 work stay one short line.

He may restart himself (hub/selfrestart.py, the `restart_self` tool, `POST /v1/restart`). The hub checks first and refuses, with the reasons, while any turn runs, the owner is speaking or being listened to (the ears report their state to `POST /v1/ears/report` every 15 s and on each change; silence or an unknown state counts as unsafe), an approval or a watched T3 thread's question is open (one he left for 36 hours no longer counts), or the last restart was under `restart.min_interval_s` (300) ago. `restart.allowed` switches it off. A safe request waits for the reply to finish, then ends the process for systemd to bring back, the claude session resumes from its stored id, and he tells the owner in one line afterwards. Each request and refusal is logged and appended to ~/.local/state/diablo/restarts.jsonl.

Self-test (hub/parts/selftest/selftest.py, docs/selftest.md): every `selftest.every_min` minutes and once after a start, the hub probes every box that is up over ssh (units, repeated errors in their journals, Claude logins on the T3 boxes, disk, memory), T3, CI on main and the phone app. A new fault is told once in one line, spoken at the desk when he is there; a fault with a code cause gets one self_improvement fix thread in the diablo project, never two at once, backing off after a thread that did not fix it. Red CI on main is always fixed, not only kept quiet: every red workflow gets a fix thread, and he hears about it only when that thread fails or needs him, or, with `checkins.github_builds` on, when every attempt is spent. The Machines panel lists the last run and the open faults.

Voices (hub/voices.py, docs/voice.md): every spoken line tries the voices of `tts.order` in turn, Fish Audio S3 Pro first once `fish.api_key` is set (hub/fishaudio.py), then Cartesia, then the desk's local voices. Which Fish voice says a reply is chosen per reply from a catalogue sorted by gender and mood (hub/parts/voices/voicebook.py, `~/.config/diablo/voices.json` on the hub's box, deploy/voices.example.json): choose_voice picks one, catalogue_voice adds one, and the hub sends the voice with the turn's lines so the desk speaks it at once. One reply is said in one voice: every spoken line reaches Fish through `fishaudio.speak`, which keeps the process under the account's limit with the spoken line first and tries a 429 again, and a reply that had to leave a voice stays out of it (docs/voice.md, One voice for one reply).

Follow-ups (hub/followup.py, docs/ears.md "He never hears the same thing twice"): a spoken line said while the one before it is worked on goes into that running claude turn and one answer covers both; one said before an answer was played takes that answer over; and every spoken turn is told what he heard of the last answer, so it only adds to it. Whatever was said aloud must reach the next turn's bracket, and nothing may be noted as said that the ears did not say.

Head start (hub/headstart.py, docs/api.md "Head start"): a client may send his words before it knows he is done, and the model begins on them in the persona's own session. Nothing with an effect may happen before the settle: a tool waits in the lock guard unless its `Tool` says `looks`, a part that takes lines before the brain answers the hook `awaits his line`, and what a turn stores, sends or logs belongs in the kept turn and never in the start. A dropped start is taken out of the session again.

One floor (voice/floor.py, docs/ears.md "One conversation floor"): Diablo and Milim take turns at the desk. Voice, name, card and question belong to the turn being answered (its Timeline), never to a shared value an arriving answer can change. Only the main loop gives the voice to somebody; an answer's own thread goes through `goes_to`. A new path that speaks goes through `say_answer`, and a new way to send one of them away or stop them takes the persona it is meant for.

Spend watch (hub/parts/spendwatch/spendwatch.py, docs/api.md "Usage"): every `usage.watch_min` minutes the hub reads usage.report() and tells the owner, once per period of each limit, when a paid service crosses 75% and 90%, is used up, or is on pace to run out before it renews, with the run-out day: one app message, one spoken line at the desk. Cartesia's period starts on `usage.cartesia.renews_day` against `usage.cartesia.monthly_credits`, from its usage API when `usage.cartesia.admin_key` is set; a credits refusal (402) marks it out, the hub and desk skip it for six hours at a time, and he is told once.

Locked mode (hub/lockguard.py): turns from the desktop box, voice at his desk or the desktop app there, read the screen lock (`hyprctl -i 0 locked` plus banditshell's logind LockedHint) from the ears' own reports while they are fresh, else over ssh, and carry `[<desktop> screen: ...]`. While locked, or unknown on a spoken turn, only an allowlist of harmless tools runs: the MCP server, the api agent and a Claude PreToolUse hook all refuse the rest and log to ~/.local/state/diablo/locked.log. A line said to a phone or watch that says it was locked (`locked` on POST /v1/chat) is held to the same list. lock.enabled turns it off.

Streamer mode (hub/streamer.py, docs/streamer.md): while he streams or records, which the ears read from OBS (voice/onair.py) or he says, nothing personal is said or shown at the desk: every spoken line, reply, card and history the desk reads is scrubbed of his private details, mail, parcel and reminder cards never show, private tools are refused on desk turns, and the hub says nothing unasked there. A new way to speak or draw at the desk goes through `streamer.scrub` or `events.publish`, and a new tool that reads his private life goes in `streamer.PRIVATE_TOOLS`. A voice can turn it on, never off.

Rules as hooks (hub/rules.py, docs/rules.md): what a session of the hub must not be able to forget is code, behind the lock guard in `guards.hook_settings`, the one place to add a PreToolUse hook, and in front of the api agent's tools. Root on any machine, merging a pull request and deleting a T3 project, thread or worktree are refused without his yes to exactly that, read from his own message, an ask_user card or, for root, his yes in plain words to the command ask_user kept (hub/plainyes.py reads it, with no card), in the database and used up once (hub/approval.py; a standing merge_pr yes holds). His private details are refused in commits, pushes, issues and pull requests, with the details gathered from the box at run time (hub/private.py). Those refuse when they cannot decide. Threads the model launches or messages are watched from the stream (hub/parts/t3/autowatch.py), long commands go to the background, and a reply loses its dashes and any language he did not ask for (hub/replycheck.py); those let the work through and log. Every firing is in ~/.local/state/diablo/rules.jsonl. They bind the hub's own sessions, never T3 threads.

Conversations: Telegram, the fleet app and the web app's scratch chat share the main conversation; other web chats get web-<chat id>. One rolling conversation (hub/rolling.py, 2026-12-01): every brain turn carries the recent turns in full and in order, across every subject, client and section (the last 30 within 45 minutes, at least the last 2, settings memory.window_*), with older turns folded by a background Opus pass into a short summary (memory.summary). The main conversation keeps one claude session whatever the subject. A message is told only what that session does not hold yet (#597): turns it ran or was given, the summary, pointers, talks, retrieved thread turns and watched T3 threads come once each, kept in `session.seen`; a reply he cut off comes once as a short "held" line. It starts over with the window in full past memory.session_tokens (100000), or past memory.roll_tokens (65000) once it has been idle memory.roll_idle_s (300), which keep_warm does so he never waits for it. Threads stay as the search index behind it (hub/threads.py): each message carries thread ids in meta.threads, Jev and a few rules pick the threads of each new line, in the call he already gets for it, and those threads' turns older than the window are retrieved under it; thread_history reads them on demand. memory.rolling off brings back the old split, one claude session lane per thread seeded with only that thread's context; threads.enabled off leaves only the window. Telegram answers only the owner chat (telegram_owner, else telegram_chat_id).

Nothing said is ever lost (hub/history.py, #864). The history is append-only and SQLite triggers in diablo.db keep it so: a row deleted from messages is copied whole into messages_gone first, a reworded one keeps its old text in message_versions, and messages_gone, message_versions, talks (every exchange between the personas, in full) and steps (every tool call and result of the brain's claude sessions, read from their transcripts by hub/transcripts.py) refuse DELETE. Never add a path that drops, truncates or prunes turns, tool results or talks; a summary is added beside the raw turns, never instead of them. thread_history is FTS5 over all of it, both personas, every client and section, with æ/ø/å folded to ae/oe/aa. Claude Code's own transcript cleanup is off (cleanupPeriodDays in every hub session and in the box's ~/.claude/settings.json) and every transcript is hard-linked into ~/diablo-hub/archive/transcripts. The main hub copies its database and that archive off the box every night (hub/backup.py, docs/backup.md).

## Two brains: Diablo and Milim (2026-12-09)

Milim, his second persona, has a brain of her own. Routing (hub/personas.py, 2026-12-09): a spoken turn (the desk ears, or the phone after its wake word) goes to the persona whose wake word woke it, whatever the subject, unless a name opens the line, and a spoken follow-up stays with whoever answered in the last three minutes; a typed turn goes by a name that opens the line, then a client's `persona: milim`, then the kind of request, then whoever answered in the last three minutes. The app's agent picker sends `agent` with a typed line (`personas.picked`): that one answers whatever the subject, only a name that opens the line beats it, and the line answers no question of the other one's; without `agent` the picker is on automatic. An answer to a question goes to the persona who asked it, whatever the subject, unless he names the other (`questions.answer_persona`).

Per persona:
- Session: one claude session each in the main conversation, stored under `brain.session.claude.main` for Diablo and `brain.session.claude.main.milim` for her (`personas.brain_key`). Both stay warm; `milim.keep_warm` off lets hers go after the idle reaper's 15 minutes. Turns for one persona run one at a time. A line of his to the persona who is not busy never waits for the other's turn: it runs beside it in a fork of her own session, with a turn file and a lock guard of its own (`brains.in_turn`, `lockguard.guard_key`), and so does a spoken line Jev finds unrelated to the busy one.
- Charter: `charter.charter(persona)`. Diablo's opening, character and a Milim section; her own opening, character and a Diablo section; the rest, from "# What you are" on, is the same for both. Each is byte-stable on its own, so each prompt cache holds. The old `[speaking as Milim]` note is gone.
- History: a message is the persona's in its `meta.persona`, else Diablo's. The hub stamps the line he said as soon as it routes it, and the reply carries the same name. The rolling window, its earlier turns, the retrieved thread turns and the summary (`memory.summary`, `memory.summary.milim`) hold only her own turns.
- Own facts: a fact tagged `persona/<name>` is that persona's alone.

Shared by both:
- The shared layer of facts: every fact without a persona tag. That is every fact from before the split, everything the background memory pass learns from both conversations, everything the owner writes on his Memory page, and every save_fact that does not say `shared: false`. Facts about the owner (his home town, preferences, manner orders, people, goals, mail to ignore) belong here, so a forgotten flag never hides one from the other. A persona saves with `shared: false` only what is about her alone: her own promises, her running jokes, how he wants her voice in particular. A fact saved again by the other persona, or saved again shared, becomes shared (`personas.merged_tags`).
- Every tool and its data: meals, health, reminders, groceries, lights, workouts, mail, T3, task cards, questions and approvals, and the conversation's sections. Both write to the same `main` conversation; the split is in who reads what.

Talking to each other (hub/talk.py, 2026-12-11): Diablo has a `talk_to_milim` tool and Milim a `talk_to_diablo` one. The tool asks the hub (`POST /v1/personas/talk`), which runs one turn in a fork of the other one's own session, so the answer is hers, and hands it back as the tool result. Nothing in it is spoken or pushed to the phone unless she calls a tool like notify. One exchange at a time, no asking back while answering, at most 3 messages a turn and 8 exchanges in 10 minutes. Exchanges are kept in `personas.talks`; each one's bracket carries her newest few and thread_history finds the rest. The charters' Milim and Diablo sections say when to use it.

Pointers instead of merged histories: under each one's own turns, the other's newest turns (up to `memory.pointer_turns`, 3, within `memory.pointer_s`, 20 minutes) come as short lines headed as the other's, so Milim knows Diablo just launched a thread without holding his turn as hers. thread_history searches both and names the other's lines.

Clients: History lines and section messages carry `persona`; `GET /v1/history?persona=` filters and `personas` counts each (docs/api.md). The central card's History tab and the app's chat label who answered and filter per persona.

Migration (once, `personas.stamped`): at startup the hub stamps `persona: milim` into the meta of lines he said whose reply was already hers, adding a key and removing nothing, then lets the old shared session and the summary folded from both go (`brain.personas_split`) so Diablo's next turn starts fresh with only his own window. The standby never runs it; it mirrors the Pi.

## Sessions that speak as Diablo

The services that speak as him carry the persona in their system prompts, following PERSONA.md:

- pool/panel.py (diablo-fast.service): the fast tongue, one locked session, spoken replies.
- pool/pool.py (diablo-pool.service): the coordinator Raphael and the worker demons.

The hub agent carries its persona inline. When a prompt tells you that you are the hub agent, follow PERSONA.md as your standing instructions. When you are an ordinary coding agent, ignore it and work on the code.

## Shipping the hub

hub/ in git is what runs on the always-on hub. Ship it with `deploy/ship-hub.sh` (keeps a dated backup of the live hub/, restarts diablo-hub, waits for /v1/health); `--dry-run` shows what would change. Never edit ~/diablo-hub on the hub by hand: change it here, commit, ship. A merge to main that changes hub/ or web/ ships itself: the main hub fetches the commit from GitHub, checks it imports, keeps a backup and restarts through the `restart_self` checks, and the standby follows the main hub (hub/parts/autoship/autoship.py, docs/api.md "Updating himself after a merge"). `ship-hub.sh` stays for a branch or when `autoship.enabled` is off. A requirements change is refused on a hub whose venv has no pip or uv: install the packages into ~/diablo-hub/venv by hand, then ship. Diablo may run it himself once `restart_self` with `dry_run` says it is safe.

Autoship only runs on a hub that follows a repo: `DIABLO_REPO=owner/name` in ~/.config/diablo/local.env, never a setting a device can write. Without it, autoship is off, says so once in the log and never asks GitHub, and the phone app's release feed reads the same `DIABLO_REPO`. `DIABLO_OWN_REPO` names the repo of Diablo's own code: T3 threads in it are work on himself and the self-test fixes its red CI. Left out it is `DIABLO_REPO`; `none` means he has no code of his own. `diablo setup hub` asks for both: updates default to no and his own repo to none on a clone of this repo, and to the fork on a fork.

hub_token in ~/diablo-hub/config.toml is for the machines only (voice, pool, core, task-notify on the desktop box). Phones and browsers pair for a device token of their own (docs/phone.md, Pairing). `deploy/rotate-hub-token.sh` replaces hub_token on the main hub, the standby and the desktop box and restarts what reads it; it never prints the token.

The standby hub on a second box runs the same hub/ with a `[standby]` table in its config.toml: it mirrors the main hub's database every minute, serves the phone only after the main hub has missed about a minute of health checks, and hands its writes back when the main hub returns. It never runs the Telegram bot or the T3 watchers. Ship it with `deploy/ship-standby.sh` after shipping the main hub. Design in docs/standby.md.

## Shipping the app

The app updates itself (#218): on launch and on return to the front, at most every three hours,
it asks the hub for the newest `app-vX.Y.Z` release of this repo and offers it on the den when it
is newer than the installed build. The hub reads GitHub and serves the APK
(`GET /v1/app/release`, `GET /v1/app/apk/<tag>`, docs/api.md), so a release only reaches the phone
when it is a GitHub release with the APK attached. Make every release the same way:

1. In the PR, bump `version` and `versionCode` in app/app.config.ts (and `version` in
   app/package.json). Both only ever go up: the updater offers only a higher version and Android
   installs only a higher versionCode. In the same PR add the version to app/changes.json with its
   What changed lines: one short line per change, five at most, in plain words the owner understands,
   with no PR numbers, commit hashes or technical terms. Small things share one line, "Minor UI
   fixes". The app shows them in the update offer and once when the new version first opens, with
   those of any version he skipped. No version ships without them: the app's tests, the release
   workflow and `release.sh` all refuse a version that has none (`app/scripts/what-changed.mjs`).
2. The merge publishes it. `.github/workflows/app-release.yml` runs on every push to main that
   touches app/: when the version is new it builds the release APK on GitHub, signed with the
   phone's key from the repo secrets (`ANDROID_KEYSTORE_B64`, `ANDROID_KEYSTORE_PASSWORD`,
   `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`), checks it against the last release's signature and
   publishes `app-vX.Y.Z`, so no box needs to be on. The APK carries no hub address: the app learns
   its hubs when it pairs (docs/app-map.md), so a public release shows nothing of the network. It
   builds main's tip and tags it before the build, since
   GitHub refuses the workflow a tag on a commit whose workflow files main has changed since; a
   failed build takes the tag back. A versionCode not raised past the last release fails the
   run. Run by hand (Actions, app release, Run workflow) on main it publishes a new version the same
   way, and for a released version only builds and keeps the APK as an artifact. The fallback, from an up to date main checkout on the desktop box, is
   `app/scripts/release.sh`. It refuses a commit not on origin/main, a version or versionCode not higher than the last
   `app-v*` tag's, and an APK signed with another key than the phone's install (the desktop box's debug
   key, `DIABLO_RELEASE_CERT` in local.env), then builds the release APK and publishes it as
   `app-vX.Y.Z` with `diablo-next-X.Y.Z.apk` attached. `--dry-run` checks without publishing.
3. The phone picks it up on its next check; Settings, Check for updates, asks at once. Hand an
   APK to the phone yourself only to install the updater for the first time or when the app
   cannot start: `adb install -r` over the tailnet, Taildrop only if adb fails. Never send an APK
   older than the phone's build.

The iPhone build of app/ is made and used in the simulator by `.github/workflows/iphone.yml` and reaches a
real iPhone through TestFlight (docs/iphone.md). It takes its version from app/app.config.ts.

The app for Mac, Windows and Linux (`desktop/`) ships the same way on its own numbers: raise `version` in
desktop/package.json and the merge publishes `desktop-app-vX.Y.Z` with the installers
(`.github/workflows/desktop.yml`, docs/desktop-app.md). The page in it comes from the hub, so a change to
web/ needs no new version of it.

## Working on the code

- Python 3.12. The voice venv is .venv-voice. Tests: `.venv-voice/bin/python -m pytest tests/ -q` from the repo root, or `python3 -m pytest tests/ -q`.
- No comments in code. No em dashes or en dashes anywhere. Sentence case in UI strings.
- Layers: app/ never imports web/, phone/ or desktop/, packages/hub never imports app/, web/, phone/ or desktop/, web/ never imports app/ or desktop/, desktop/ never imports app/ or phone/ (`node scripts/check-architecture.mjs`, run in the web and app workflows), and hub/ never imports presence/, voice/ or any other top-level directory of the repo (tests/test_architecture.py).
- How his spoken lines sound is scored by `.venv-voice/bin/python -m evals.voice`: scenarios in evals/voice/scenarios.py run through the hub's real spoken path with fake house tools. It costs a claude session per scenario, so run it on demand after changing the charter, the router's spoken models or the per-turn bracket; `--dry` checks the scenarios and the checker and runs in CI.
- How well a reminder is moved, reworded or dropped when his day slips (hub/parts/reminders/planner.py, docs/proactive.md) is scored by `python -m evals.replan` on invented days, with real calls of the claude CLI. Run it after changing a prompt there; `--dry` checks the days and runs in CI.
- Language practice (coach mode) goes through a profile per language in hub/lang: `hub.lang.active()` is the one practised now (setting `practice.language`, default `ja`), and its script regex, speech code, reading aid and romanizer are the only copies. New code that is particular to one language goes in that language's profile, never in a hard-coded `"ja"` branch, and practice rows are kept under their `lang`. Japanese is hub/lang/ja.py; a second language is one more file there.
- How the tutor of Japanese practice replies (hub/parts/practice/tutor.py, docs/voice.md) is scored on the Pi by `python -m evals.tutor`, on invented lines. Run it after changing its prompt or the `japanese.tutor` model.
- How often the pronunciation check is right, wrong and silent is scored by `python -m evals.accent` on native recordings it was not trained on (docs/pronunciation.md, How good it is). Run it after changing anything in accent/ that measures or judges.
- Whether talking over him without his name can be trusted (voice/modules/talkover, docs/ears.md) is scored on the desktop box by `.venv-voice/bin/python -m evals.talkover`, computer voices through the real playback, canceller, noise filter and watch; `--kept` and `--sounds FOLDER` replay kept dictations and recordings, and print numbers only. Run it after changing anything in that module, the echo canceller or the playback. One false stop is a bug.
- Settings and keys come from the hub's settings API and ~/.config/diablo/config.toml, never hardcoded.
- A hub feature that needs a key, a setting, a program or a machine is a part, a folder in hub/parts (docs/components.md, Adding a component). Code asks hub/fleet.py for a machine by its role (`fleet.by_role("desktop")`), never by its name.
- The ears (voice/ears.py) are the only voice turn and restart into new code with `diablo-ears restart` (or `deploy/ears-install.sh`), never a bare `systemctl --user restart diablo-ears`: it waits through the control panel until the ears have been idle for 5 s (not woken, listening, thinking or speaking, no answer on its way, no setup running), so a restart never cuts the owner off mid call. Agents never pass `--now`. The old loop, diablo-voice, is retired (#97) and its code removed (#442).

## Pull requests: merge them yourself

The owner asked for this on 2026-11-11: Diablo should change himself without him having to say
"open a PR" or "merge it". In this repo a coding thread finishes its own work, all the way.

**After you open a pull request you own it until it is merged.** This holds for every thread:

- Wait for its checks with `gh` in a background command (`gh pr checks <n> --watch`). T3's pull
  request watch may run beside it but is never the only thing you wait on: it goes blind when the
  T3 server cannot get a GitHub credential, and nothing wakes you.
- A failed check: read its log (`gh run view <id> --log-failed`), fix the cause, push, wait again.
- A conflict: update from main and resolve it.
- Never end a turn for good on "CI failed" or "waiting for CI", and never weaken or skip a test to
  get green. A flaky test is a bug to fix.
- Stop only for a decision that is truly the owner's (the cases below), and say which.

The steps:

1. Work on a branch named `<type>/<issue>-<slug>`, never on main.
2. Run the tests that cover what you changed, then open the PR with `gh pr create`: what changed,
   why, how you checked it (test output, a screenshot for UI), and `Closes #N` when there is an issue.
3. Review it: run the `code-review` skill against the PR. Fix what it finds in new commits on the
   branch, or say in the PR why a finding stays.
4. Merge it yourself, without asking: `gh pr merge --squash --delete-branch`. Checks that ran must
   pass. Checks that never started (Actions blocked by billing, the annotation says so) do not block
   the merge; the test output in the PR body stands in for them, and the PR says so.
5. Say it is merged at the end of the thread. Diablo then ships it (`hub/skills/diablo-self`).

Leave the PR open and ask the owner first only when the change deletes data, migrates stored data
(a database schema, a state file format), or breaks something another app relies on (the hub API
the phone and desktop apps call, the settings keys). Everything else merges.
