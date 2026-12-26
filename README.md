# Diablo

Diablo is a personal assistant you host yourself. A small server, the hub, runs on a Linux machine
you own and keeps his memory and history. You talk to him from a browser, and later from the phone
app, Telegram or a microphone at your desk. The model that answers is your choice: Claude Code
signed in on the hub, or any OpenAI compatible API.

## What you need

- A Linux machine with systemd and sudo that can stay on. It becomes the hub.
- `python3` 3.11 or newer, `git`, `curl` and `unzip`.
- [uv](https://docs.astral.sh/uv/), which installs Python 3.12 and the hub's packages:
  `curl -LsSf https://astral.sh/uv/install.sh | sh`
- `bubblewrap`, so the shell of the brain runs without the hub's keys (docs/shell.md): `sudo apt install bubblewrap`.
- [bun](https://bun.sh), which builds the web app: `curl -fsSL https://bun.sh/install | bash`
- A brain: [Claude Code](https://claude.com/claude-code) signed in on that machine, or the base
  URL, model name and key of an OpenAI compatible API.

Open a new terminal after installing uv and bun so they are found.

Tailscale, Telegram, T3 Code, the phone app, voice and the screen orb are optional. Without
Tailscale the hub is reached on your home network.

## From clone to a first answer

```bash
git clone https://github.com/marcusbandit/diablo
cd diablo
deploy/diablo setup
```

The setup asks one step at a time. For a first answer:

1. Role: type `hub`. Then give your name; Enter takes the time zone and language it shows.
2. Your machines: Enter keeps the defaults. Without Tailscale the hub listens on this machine's
   home network address; with Tailscale connected, on its Tailscale address.
3. The hub: it copies the hub to `~/diablo-hub` and installs its packages, which takes a few
   minutes. It asks whether the hub installs updates from a GitHub repo on its own: Enter means no,
   and you update by hand; yes installs each change merged to that repo's main branch. Which repo is
   his own code is for a fork you change yourself; otherwise Enter keeps `none`. Then it asks for
   sudo once to install the `diablo-hub` service, and checks that it answers.
4. The brain: pick Claude Code or an API key. It sends a first message and prints his reply.
5. Web and Telegram: it prints a pairing link. Open it in a browser on the same network and press
   Pair this browser instead. With Tailscale, the browser has to be on your tailnet. Answer no to the speech to text key and Telegram for now.
6. Answer no to the rest. Each one can be set up later with `diablo setup <step>`.

`diablo setup status` shows where each step stands. If the hub does not answer,
`sudo journalctl -u diablo-hub -n 50` shows why, and `diablo setup hub` tries again. docs/setup.md
describes every step.

## What is in this repo

| Path | What it is | Runs on |
|---|---|---|
| `hub/` | The brain's home: FastAPI service, Telegram bot, memory, routing (Jev first, word tree as backup), T3 Code orchestration, sections | the hub box; a standby box can take over |
| `app/` | Diablo's app being rebuilt (#91): one Expo codebase for the phone and the browser (docs/iphone.md for the iPhone) | Android, iPhone, browser |
| `native/` | The phone app written again in Kotlin and Compose, beside `app/` (docs/native.md) | Android |
| `phone/` | The current phone app (Expo), replaced by `app/` at the cutover | Android |
| `presence/` | Diablo on the screen: the orb beside the cursor and his answer cards (Quickshell, QML) | desktop box |
| `voice/` | Microphone, wake word, speech to text, speech. `diablo-ears` (docs/ears.md) is the voice turn that boots at login | desktop box |
| `core/`, `tui/`, `pool/` | The desktop agent and its terminal front end | desktop box |
| `mail/` | Mail watchers beside the hub | the hub box |
| `reminders/` | Durable reminders: the `remind` CLI and its scheduler unit, sent on Telegram | the hub box |
| `pushup/` | Push-up breaks and the training log, the source of the workout data | desktop box |
| `room/` | The Hue lamps follow what the desktop is doing | desktop box |
| `deploy/` | systemd units, install and ship scripts | |
| `design/` | Design tokens, the brand and his face sources | |
| `web/` | The hub's web app, served at `/app` | the hub box |
| `desktop/` | A window around the web app with a tray, a shortcut and notifications (docs/desktop-app.md) | Mac, Windows, Linux |

Design notes live in `docs/` and `SPEC.md`. Rules for coding agents are in `AGENTS.md`.

## Local values

Nothing about the people or machines that run Diablo is written in this repo. Each box keeps
its own addresses, accounts and places in `~/.config/diablo/local.env` (hub, deploy scripts,
systemd units, the phone build) and `~/.config/diablo/config.toml` (the voice side).
`diablo setup` writes both, and `deploy/local.env.example` lists every key; a key added there
shows up in the setup by itself.

## Working on it

- Hub tests: `uv run --no-project --with-requirements requirements.txt --with pytest --with httpx python -m pytest -q tests`
- Phone core tests: `cargo test -p diablo-phone`
- Phone app: `cd phone && scripts/emulator.sh && scripts/run.sh && scripts/shot.sh`
- Ship the hub to its box: `deploy/ship-hub.sh`, then the standby: `deploy/ship-standby.sh`

Work is tracked as GitHub issues and lands through pull requests.

## Licence

[Apache License 2.0](LICENSE). The fonts, the 3D body model and the other parts that come from
elsewhere keep their own licences, listed in [NOTICE](NOTICE).
