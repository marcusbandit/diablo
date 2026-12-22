# Diablo

A personal assistant: one Diablo you can always reach, by voice in the room, on Telegram, or in
the phone app, that keeps working when the desktop is off. This repository holds all of him.

| Path | What it is | Runs on |
|---|---|---|
| `hub/` | The brain's home: FastAPI service, Telegram bot, memory, routing (Jev first, word tree as backup), T3 Code orchestration, sections | the always-on Pi; a standby box takes over |
| `app/` | Diablo's app being rebuilt (#91): one Expo codebase for the phone and the browser | Android, browser |
| `phone/` | The current phone app (Expo), replaced by `app/` at the cutover | Android |
| `presence/` | Diablo on the screen: the orb beside the cursor and his answer cards (Quickshell, QML) | desktop box |
| `voice/` | Microphone, wake word, speech to text, speech. `diablo-ears` (docs/ears.md) is the voice turn that boots at login | desktop box |
| `core/`, `tui/`, `pool/` | The desktop agent and its terminal front end | desktop box |
| `mail/` | Mail watchers beside the hub | the Pi |
| `reminders/` | Durable reminders: the `remind` CLI and its scheduler unit, sent on Telegram | the Pi |
| `pushup/` | Push-up breaks and the training log, the source of the workout data | desktop box |
| `room/` | The Hue lamps follow what the desktop is doing | desktop box |
| `deploy/` | systemd units, install and ship scripts | |
| `design/` | Design tokens, the brand and his face sources | |
| `web/` | The hub's web app, served at `/app` | the Pi |

Design notes live in `docs/` and `SPEC.md`. Rules for coding agents are in `AGENTS.md`.

## Local values

Nothing about the people or machines that run Diablo is written in this repo. Each box keeps
its own addresses, accounts and places in `~/.config/diablo/local.env` (hub, deploy scripts,
systemd units, the phone build) and `~/.config/diablo/config.toml` (the voice side).

On a fresh clone run `deploy/diablo setup` (or `scripts/setup-local.sh`, which runs the same):
it asks what the machine does (hub, standby, desktop), finds what the box can tell it (Tailscale
IP, tailnet, home subnet, time zone), sets up the hub, the brain, the web app, voice and the
add-ons one step at a time, and asks for the rest. Every step can wait: `diablo setup <step>`
picks one up later and `diablo setup status` shows what is left. `deploy/local.env.example`
lists every key; a key added there shows up in the setup by itself. docs/setup.md has the
details.

## Working on it

- Hub tests: `uv run --no-project --with-requirements requirements.txt --with pytest --with httpx python -m pytest -q tests`
- Phone core tests: `cargo test -p diablo-phone`
- Phone app: `cd phone && scripts/emulator.sh && scripts/run.sh && scripts/shot.sh`
- Ship the hub to the Pi: `deploy/ship-hub.sh`, then the standby: `deploy/ship-standby.sh`

Work is tracked as GitHub issues and lands through pull requests.
