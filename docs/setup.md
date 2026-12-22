# Setup

`diablo setup` is the one command that stands Diablo up on a machine, and the first-run
onboarding. Run it on each machine, from a clone of this repo:

    deploy/diablo setup            every step in order; on a rerun, finished steps default to no
    diablo setup <step>            one step, any time (the first run links `diablo` into ~/.local/bin)
    diablo setup status            where each step stands
    diablo setup steps             the steps in order
    diablo setup components        what the hub runs, and what each part still needs (docs/components.md)

`scripts/setup-local.sh` and `deploy/hub-install.sh` are kept as thin wrappers: the first runs the
whole setup, the second the hub step on the machine it runs on.

The code is `deploy/setup/`, Python standard library only, so it runs before any venv exists.
Everything it shows is in `deploy/setup/strings.py`.

## Roles

The first question is what the machine does. A machine can play several roles.

| Role | What it is |
|---|---|
| hub | Always on. Runs the hub (memory, the web app, Telegram, the phone's server) as the system unit `diablo-hub` |
| standby | A second always-on machine that mirrors the hub and serves the phone when the hub is down (`diablo-standby`, a user unit, docs/standby.md) |
| desktop | The machine you sit at: the ears, speech to text on its GPU, the orb |

A step for another role is left out quietly; it is not counted as open.

## The steps

Each step first says what it gives, then asks whether to set it up now. A no leaves it for later,
and the summary at the end has one line naming the open steps. Each step checks its result at once
and says what worked.

| Step | Roles | What it does | Checked by |
|---|---|---|---|
| welcome | all | Your name, time zone and language (both read from the system and confirmed), the roles, and the `diablo` command with its zsh and bash completion | links in place |
| network | all | Tailscale address and tailnet, the home subnet, this machine's ssh name, the hub, standby and desktop by ssh name, on the hub its HTTPS URL (found when `deploy/door-up.sh` has run), the desktop's MAC for wake on LAN; writes `DIABLO_FLEET`. Without Tailscale the hub listens on this machine's home network address, a private one only; give the box a fixed address in the router so it stays the same | ssh to each machine; an offline one is only noted |
| hub | hub, standby | Copies hub/, the web build (built with bun when web/dist is missing) and deploy/ into ~/diablo-hub, makes its venv with uv from requirements.txt (or `python3 -m venv` without uv), writes config.toml with a fresh `hub_token` (a standby fetches the hub's over ssh and adds `[standby] primary`), asks whether the hub installs updates from a GitHub repo (`DIABLO_REPO`, empty for no) and which repo is his own code (`DIABLO_OWN_REPO`, or `none`), then installs and starts the unit. A clone of this repo defaults to no and none, a fork to the fork for both, and a standby follows updates when its hub does. When the packages do not install it stops before the unit and names the fix | `GET /v1/health` (`/v1/standby/status` on a standby) |
| brain | all | Claude Code on the hub (`claude auth status`, or `claude auth login`), or an OpenAI compatible base URL, model and key for the api brain | a first real reply through `POST /v1/chat` |
| talk | all | The web app's address and a pairing code with its link and QR, a cloud speech to text key for voice notes (Groq's endpoint by default), optionally a Telegram bot token with the BotFather steps | `/app/` answers, the key against `/models`, Telegram `getMe` |
| voice | desktop | Microphone check with a level bar, `.venv-voice` from voice/requirements.txt, the ears (`deploy/ears-install.sh`, needs uv), the worker pool, fast panel and stagehand units, the piper voice in ~/.local/share/diablo/piper, wake words (`diablo-ears train --word`), local speech to text on an NVIDIA GPU (`deploy/stt-install.sh`), a Fish Audio or Cartesia voice, or the built in one | units active, piper files, STT health, voice id |
| phone | all | Where to get the app, then a pairing QR for it | `GET /v1/pair/status` |
| orb | desktop | `diablo-presence` with Quickshell | unit active |
| hue | all | Finds and pairs a Hue bridge with room's own pairing (room/room/hue.py), saves it for room and the hub, and on a desktop can install room | bridge key |
| mail | hub | himalaya and the `DIABLO_MAIL_*` keys | `himalaya account list` |
| reminders | all | `reminders/deploy/install.sh` onto the hub | install exit |
| camera | all | `DIABLO_CAMERA_*`, `deploy/camera-install.sh`, optionally vision | install exit |
| t3 | all | Which machines run T3 Code, the `t3` flag in `DIABLO_FLEET` | |
| standby | all | Points at the standby or names one | `GET /v1/standby/status` |
| values | all | Every other key in deploy/local.env.example, a section at a time | |

Settings that live on the hub (`brain.backend`, `llm_*`, `telegram_bot_token`, `tts_*`, `fish.*`,
`transcription.local.*`, `hue_bridge_ip`, `hue_app_key`) are written through
`PUT /v1/settings/<key>` with the hub token. When the hub does not answer yet, the step stays open
and says so; running it again later finishes it.

## What it writes

- `~/.config/diablo/local.env`, mode 600. A changed value is rewritten on its own line, a new key
  is added at the end, and every other line stays, keys the setup does not know included. Nothing
  is ever deleted.
- `~/.config/diablo/config.toml`, mode 600: `hub_url`, `hub_token` and `mic_device` for the voice
  side and the CLIs. Other keys stay.
- `~/diablo-hub/config.toml`, mode 600, on a hub or standby: `hub_token`, `telegram_bot_token`,
  `[standby] primary`. Other keys and tables stay.
- `~/.config/diablo/setup-state.json`: the roles, this machine's ssh name and each step's state
  (done, partial, failed, skipped, or elsewhere for another role's step).

Existing values are the defaults on a rerun. A secret is never printed: its prompt shows
`(hidden)` when one is kept, and the summary names keys, not values. The hub token goes from the
hub to another machine over ssh, read and written without being shown.

## Questions from local.env.example

Every value the setup asks for local.env comes from `deploy/local.env.example`, so a key added
there shows up in the setup with no code change:

- A section starts at a comment that stands on its own line, like `# hub` or
  `# desktop and devices` (also `## Hub`, `# == hub ==`, `# [hub]`). A plain one-line comment
  counts as a section when it starts in lower case or has a blank line after it, and never when a
  key follows it directly. Keys before the first section are the general ones.
- The comment lines right above a key describe it; its first sentence is the prompt. A key right
  under another key shares its comment.
- `KEY=value` and `#KEY=value` both count; the value is shown as the example.
- A key whose name has TOKEN, KEY, SECRET, PASSWORD or COOKIE in it is asked as a secret.
- Sections named for the hub are offered on a hub or standby, sections named for the desktop or
  devices on a desktop, the rest everywhere. The keys the steps ask themselves (owner, network,
  fleet, mail, camera, vision) are not asked twice.

## Scripted and dry runs

Every question has an id (`welcome.name`, `talk.bot_token`, `env.DIABLO_HUB_URL`, `<step>.go` for
the set-up-now question). `--answers FILE` reads a JSON object of id to answer; `--yes` takes every
default; stdin that is not a terminal is read a line per question.

`--dry-run` runs nothing and sends nothing: commands and requests are only printed, and the files
go to a fresh directory instead of your home (or to `--home DIR`).

    deploy/diablo setup --dry-run --answers answers.json

## Not covered yet

- Desktops other than Hyprland with Quickshell and PipeWire, and boxes without systemd user units.
- A hub reached only through another machine's root (the old hub-install.sh did that over ssh).
  The hub step runs on the hub itself and asks sudo there.
