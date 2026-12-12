# Audit: dead code, fluff, privacy and portability

2026-12-11, against `main` at `0b8fe70`. Tracking issue #441. Read only: no code changed.

## Verdict

Nobody but the owner can run Diablo today. The hub is the closest, and could reach "a stranger can run it" after a few days of moving values into config. Voice and the desktop orb are tied to one desktop setup. There is no secret in the repo, its history, its PR refs or its issues. The biggest privacy exposure is two Tailscale addresses baked into every public app APK (#302). The biggest risk to a new user is that their hub would pull and run this repo's `main` by default (#448).

About 34,000 tracked lines (15%) are dead or superseded; 8,300 of them can go now. Comments are a smaller win: about 4,000 lines.

## 1. Dead and deprecated

The #91 cutover has happened in practice: all 32 releases are `app-v*`, `hub/releases.py` serves only those, and the watch builds under `app/`'s id. `phone/` is still built by CI and still in the bun workspaces, but nothing ships it.

| What | Lines | Evidence | When |
|---|---|---|---|
| Old voice loop: `voice/__main__.py` and the 18 modules only it reaches (agent, fast, skills, capture, trainer, tester, healer, gate, cancel, fleet, hue, intents, llm, activity, engage, camera, enroll, media) | 4,400 | No unit runs `python -m voice`; `diablo-ears.service` runs `voice.ears`. SPEC.md says the loop retired in #97. No live entry point imports these. | now |
| Tests of only those modules (9 files) | 1,300 | Test dead code. `tests/test_messages.py` and `tests/test_voice.py` also import dead modules but cover live ones: edit those two, do not delete them | now |
| `remind.py`, `deploy/diablo-remind.service`, `tests/test_remind.py` | 450 | Replaced by `reminders/` and `hub/modules/reminders.py` | now |
| `core/Cargo.lock` | 1,800 | Duplicate of the workspace's root lock | now |
| `design/tiers-and-claude-cli.md`, `deploy/thread-replay.py`, unread `ack_*` settings | 260 | Referenced by nothing | now |
| opencode backend in `hub/brains.py` | 100 | Still selectable through `PUT /v1/brain` and the bot's `/brain` | once a stored `opencode` setting falls back to a live brain and both switches are gone |
| `pool/`, its tests, and the pool-era scripts in `deploy/` (fast, pool, stagehand units, `oc-*.sh`, `diablos.sh`, `tmux-start.sh`, `tui.py`, `desktop.sh`, `task-notify.py`, `lang_ok.py`) | 4,300 | Fed by the dead loop, the api fallback's `start_task`, and `deploy/diablo`, which runs `pool.repl` when `diablo-tui` is missing | after the units are switched off and `diablo-tui` is required |
| `PERSONA.md` | | Live: `hub/persona.py` puts its Tongues and Memory sections in the prompt | only after those sections move into the charter |
| `mail/` | 1,050 | Partly superseded by `hub/mailbox.py`. `mail/mail_code_monitor.py` still delivers verification codes and the self-test checks its unit | after the hub delivers codes itself |
| `onboarding/` | 415 | Installs the pool era, fails on a fresh box | replace (#450) |
| `phone/`, its workflow, `docs/phone.md` | 8,900 | Superseded by `app/` | at cutover |
| `web/`, `packages/hub` | 11,400 | #91 step 7 serves `app/` at `/app` | at cutover |

About 20 hub routes have no caller in this repo (`/v1/threads*`, `/v1/workspaces*`, `/v1/todos*`, `/v1/lights`, `/v1/profile`, `/v1/chat/completions` and others). They may serve the archived desktop app or curl; check before removing. Legacy switches (`memory.rolling` off, `delivery.telegram` all, `legacy_always` in mailbox, `LEGACY` in stt) can go once nobody flips them.

The eight known-red test issues (#235, #244, #275, #282, #307, #360, #380, #389) are on live code, not dead code. #244 and #282 look like duplicates.

Issues: #442 (now), #443 (pool era), #444 (cutover).

## 2. Fluff

Comment density is moderate: 10,700 comment and docstring lines against 173,000 lines of code (5.8%), although AGENTS.md says "No comments in code". Most of the excess is Python module docstrings: 235 of them hold 2,300 lines, and those over ten lines hold 1,600.

| Kind | Examples | Lines |
|---|---|---|
| Essay docstrings that retell the design | `hub/checkins.py:1-41`, `hub/route.py:1-38`, `voice/duck.py:1-31`, `presence/shell.qml:1-25` | 1,300 |
| History and incident notes in code (dates, "used to", "the old") | `voice/ears.py:68`, `voice/ears.py:1726-1740`, `hub/jev.py:9` | 400 |
| Docstrings and headers that repeat what the function does | across hub, voice, app | 2,300 |
| Dividers and comments that restate code | `presence/Panel.qml:275`, `Talk.kt:516` | 150 |

No commented-out code was found.

Duplicate helpers (#446): about 40 atomic JSON writes, `hub/fleet.py` and `voice/fleet.py` (83 of 88 lines shared), two identical `Endpoint.kt`, six "N min ago" formatters, the hub token read pasted seven times in `hub/mcp_server.py`, three `tailscale ip -4` lookups, four fake hubs (2,300 lines, two go with the cutover). Tests repeat the same setup: a temp dir 110 times, `db.init` 58 times, the hub token patch 29 times. A shared fixture saves 600 to 800 lines.

God modules worth splitting later: `hub/server.py` (153 routes), `voice/ears.py` (3,200 lines), `pushup/pushup_ui.py` (4,100 lines), `hub/db.py`, `hub/brains.py`. Vendored three.js and `qrcode.js` (about 10,000 lines) could come from npm.

Docs (#445): AGENTS.md is 3,900 words and 46% of it is two dated architecture sections that repeat docs/api.md; instructions alone fit in about 1,500. SPEC.md describes a chat-completions hub agent, gvoice, a Tauri roadmap and Fireworks presets, none of which is how Diablo works now.

Estimate: about 5% shorter now without losing behaviour (comments, duplicates, the dead loop, test setup), about 10% with `phone/` gone, about 15% with `web/` too.

## 3. Secrets and personal data

Scanned: the working tree, all 829 commits on every ref GitHub holds (branches, tags, all PR refs, the 22 `pr-assets` branches), every issue and PR body, every issue comment and review comment, the 81 PR screenshots and the 68 tracked images (by OCR), and the newest release APK. Tools: gitleaks 8.21.2 over tree and history, plus a sweep for the owner's private block list, this box's discovered identity (hostnames, tailnet peers and addresses, MACs), mail addresses, private and Tailscale IPs, tailnet names, home paths and phone numbers. No value is quoted here.

Clean:

- gitleaks: three hits, all placeholders (`deploy/messengers.example.toml`, two fake keys in `tests/test_learn.py` that test the secret filter). The other 275 local hits were the same placeholders inside T3's local checkpoint refs, which never reach GitHub.
- No token, key, mail address, street address, tailnet name or Tailscale address of the real network in the tree, history, PR refs, issues or comments. LAN addresses: only the copied fixture in the table below.
- The sweep did not look for numeric messaging account ids. The review of this report found one, listed below.
- The PR screenshots use invented data (`you@example.com`, Alex Example).

Findings, worst first:

| Severity | Finding | Where | Issue |
|---|---|---|---|
| Medium | Two Tailscale addresses (hub and standby) are compiled into every public `app-v*` APK. Reachable only on the tailnet, but they map the private network, and 32 releases carry them. | `app/app.config.ts` `extra.hubs`, GitHub releases | #302 |
| Medium | A friend's first name, his agent's name and the mail protocol the agents agreed are written into code, docs and tests. A third party's name is his to publish. | `hub/mailbox.py`, `hub/modules/jorbis.py`, `hub/modules/mail.py`, `docs/mail.md`, 4 test files and more | #447 |
| Low | The owner's box names appear in about 450 lines and about 20 issue bodies. The owner's own leakguard blocks these names, so it refuses any new line that carries one. | hub, tests, docs, deploy, SPEC.md, AGENTS.md, README.md | #447 |
| Low | A personal messaging account id was a hardcoded default in the old mail scripts | `mail/` | #447, fixed in #575 |
| Low | A place name from the owner's life in one test string | a hub test | #447 |
| Low | A test fixture shaped from a real `tailscale status`: a real device name and LAN endpoints | a hub test | #447 |
| Low | Releases are signed with a desktop box's debug key, which is less guarded than a release keystore | `DIABLO_RELEASE_CERT` | none |
| Note | `messengers.example.toml` tells the user to lift their Discord user token, which Discord's terms forbid and which can get an account banned | `deploy/messengers.example.toml:10` | none |

The owner's full name in the package id (`com.marcusrosado.*`) and "Marcus" through the code are a choice, not a leak, but they stand in the way of anyone else (section 4).

## 4. Portability

Rated 0 (only the owner's boxes) to 5 (clone and run).

| Part | Rating | What ties it to the owner |
|---|---|---|
| hub/ | 2 | Owner's name in about 300 lines and the charter; box lists in `fleet.py`, `settings.py`, `t3link.py`, `modules/network.py`, `route.py`; time zone fixed in 6 files; Hue lamp nicknames; a fixed voice id; self-update and release checks point at this repo (`autoship.py:38`, `releases.py`, `tasks.py`); lock check, self-test, T3 and wake on LAN ssh into named boxes |
| web/ | 3 | Follows the hub |
| core/, tui/, nvim/ | 3 to 4 | `~/Projects/diablo` in `core/src/tools.rs` and `nvim/`; otherwise any OpenAI-compatible API or a local llama.cpp |
| reminders/ | 3 | Install defaults to the Pi; unit fixes the hub address |
| camera/, vision/ | 3 | Mostly reads `local.env` already |
| app/, phone/ | 2 | Package id with his name, his signing cert, update check on this repo, hub addresses baked in |
| pool/, mail/, room/, meals/ | 2 | Persona file, himalaya path, banditshell plugins, Hyprland overlay |
| voice/ | 1 | Hyprland (`hyprctl` in 11 files), gvoice in 11 files, PipeWire, NVIDIA GPU for diablo-stt, binds to a Tailscale address, prompts that name his desktop and repos |
| presence/ | 1 | Quickshell with its Hyprland module, made to sit beside banditshell |
| watch/ | 1 | Wear OS, the phone's id and key |
| pushup/ | 1 | His pushup-break project, banditshell, Syncthing between named boxes |
| deploy/ | 1 | `hub-install.sh` targets the Pi by name and gets root through another box; units under `~/Projects` |
| onboarding/ | 1 | Stops unless `nvidia-smi` and ssh to one of his boxes work; writes into a `/tmp` folder it never creates; assumes `.venv-voice`; installs the retired pool |
| scripts/setup-local.sh | 4 | Runs on a fresh box; suggests his box names as defaults and only writes `local.env` |

Minimum a stranger needs today for a working Diablo: one always-on Linux box with Python 3.12 (no Pi needed), Claude Code logged in or one OpenAI-compatible API key with `brain.backend=api`, a `config.toml` with a `hub_token`, a Telegram bot (the first chat claims the owner slot), `autoship.enabled` off and `DIABLO_SELFTEST=0`. That gives Telegram, memory and the web app (reminders need the separate `reminders/` service and its `remind` command as well), with many tools logging errors because the boxes they ssh into do not exist.

Core: hub/, web/ (later `app/` in the browser), a brain, and one way to talk (web, Telegram or voice). Everything else is an add-on: the standby hub, the phone, the watch, the orb, the terminal agent, mail and parcels, reminders, push-ups, meals, Hue, camera and vision, T3 Code, purchases.

## 5. Plan: Diablo for other people

In order. Effort assumes one person with agents.

| Step | What | Effort | Issue |
|---|---|---|---|
| 1 | Stop the self-update footgun: the repo to follow comes from config; autoship off without one | half a day | #448 |
| 2 | Delete the dead code that is safe now | half a day | #442 |
| 3 | Owner profile, fleet list and T3 list in config; charter, persona and skills filled from them at start; tools that need ssh, T3 or Hue load only when configured; package id, release repo, signing key and install path from env | 3 to 4 days | #449 |
| 4 | Scrub the friend's name, box names, the place name and the copied fixture | half a day | #447 |
| 5 | The app learns its hubs at pairing; nothing baked into the APK; rebuild or delete old release assets | 1 day | #302 |
| 6 | One setup command and a first-run onboarding (below) | 3 to 5 days | #450 |
| 7 | Retire the pool era, finish the #91 cutover | 1 to 2 days | #443, #444 |
| 8 | Voice without Hyprland, gvoice, a GPU or a tailnet | 3 to 5 days | #451 |
| 9 | Trim comments, AGENTS.md, SPEC.md; merge duplicate helpers | 2 days, can run beside the rest | #445, #446 |

Onboarding, following the house rule (payoff before each ask, every step skippable, a quiet pointer back for skipped steps, a way to open it again, each step checks its result at once):

1. Meet Diablo: what he does, shown with a sample conversation. Name yourself, pick a time zone and a persona.
2. A brain: log in to Claude Code, or paste an API key. Checked with a first real reply.
3. Talk to him: web chat works now. Optional: a Telegram bot, with the exact BotFather steps.
4. Voice at the desk (optional): mic check with a level meter, wake word, speech to text on GPU, CPU or a cloud key, pick a voice and hear it.
5. Phone (optional): install the APK, pair by QR.
6. Add-ons, each one screen and skippable: lights, mail, reminders, camera, T3 Code, a standby hub.

## Top five next steps

1. #448: make autoship follow a configured repo and default to off.
2. #442: delete the 8,300 dead lines.
3. #449: owner, fleet and persona from config.
4. #302 and #447: hub addresses out of the APK; friend's and box names out of the code.
5. #450: one setup command and the first-run onboarding.
