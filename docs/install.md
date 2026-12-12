# Installing the desktop side

Diablo runs on three boxes, all on one tailnet:

- the desktop box, where he listens and shows himself: Linux with Hyprland, Quickshell, PipeWire,
  gvoice for dictation and an NVIDIA GPU for the local Whisper
- the hub box, always on (a Raspberry Pi does it): the hub, his memory and the reminders
- the standby box: a second hub that serves the phone while the hub box is down, and the room
  camera with its vision

Nothing in this repo names a box, an address or a path on one. Each box keeps its own values in
`~/.config/diablo/local.env` (mode 600, one `KEY=VALUE` a line). `scripts/setup-local.sh` writes
it, and `deploy/local.env.example` lists every key with an invented example. The keys this page
needs are in its `# desktop and devices` section, the hub's in `# hub`.

## How a unit gets its paths

The units in `deploy/` are templates. Where a unit runs something from the checkout it says
`@REPO@`, and `deploy/install-units.sh` fills that in when it installs the unit:

```bash
deploy/install-units.sh --enable --restart diablo-presence.service
deploy/install-units.sh --print diablo-ears.service
deploy/install-units.sh --list
```

`@REPO@` becomes `DIABLO_REPO_DIR` from local.env, or the checkout the script itself sits in when
that key is left out. `@HOME@` and `@USER@` become the home folder and the login. The rendered
unit goes to `~/.config/systemd/user/`, and systemd is reloaded; `--enable` and `--restart` do
the rest. `--print` writes the rendered unit to the terminal and installs nothing.

Set `DIABLO_REPO_DIR` on a box where agents work in other checkouts, so a script run from a
worktree still points the units at the checkout that stays.

An installed unit is a copy. A pull that changes a unit in `deploy/` reaches the box when its
install script, or `deploy/install-units.sh`, runs again.

`diablo-hub.service` is a system unit and the one exception: `deploy/hub-install.sh` renders it
on the hub box and installs it as root.

## How the deploy scripts find the other boxes

`ship-hub.sh`, `ship-standby.sh`, `rotate-hub-token.sh`, `backup-hub.sh`, `hub-install.sh` and
`reminders/deploy/install.sh` run on the desktop box and reach the others over ssh. They take the
hub box's ssh name from `DIABLO_PI`, else from the entry with the role `hub` in `DIABLO_FLEET`,
and the standby's from `DIABLO_STANDBY`, else the `standby` entry. With neither, they stop and
say which key to set. The hub URLs come from `DIABLO_HUB_URL` and `DIABLO_STANDBY_URL`.

## The desktop box

| Unit | Installed by | What it needs from local.env |
| --- | --- | --- |
| `diablo-ears.service` | `deploy/ears-install.sh` | `DIABLO_HUB_URL` (unless config.toml has `hub_url`), `DIABLO_OWNER_NAME`, `DIABLO_GVOICE_DIR` |
| `diablo-kokoro.service` | `deploy/ears-install.sh` | nothing; it answers the ears on this box only |
| `diablo-stt.service` | `deploy/stt-install.sh` | `DIABLO_STT_BIND` and `DIABLO_STT_PORT`, both optional |
| `diablo-presence.service` | `deploy/install-units.sh --enable --restart diablo-presence.service` | `DIABLO_HUB_URL` (unless config.toml has `hub_url`) |
| `diablo-backup.service`, `diablo-backup.timer` | `deploy/install-units.sh --enable diablo-backup.service diablo-backup.timer` | `DIABLO_PI` or a `hub` entry in `DIABLO_FLEET` |
| `diablo-llm.service` | `deploy/install-units.sh --enable diablo-llm.service` | nothing; its model lives in `~/.config/diablo/llm.env` (docs/local-brain.md) |
| `diablo-stagehand.service`, `diablo-fast.service`, `diablo-pool.service` | `deploy/install-units.sh` | the older worker loop, kept for a box that still runs it |

The ears also need `~/.config/diablo/config.toml` with `hub_token`. diablo-stt listens on this
box's `tailscale ip -4` unless `DIABLO_STT_BIND` names another address, on port 8757 unless
`DIABLO_STT_PORT` says otherwise; its model and the CUDA library path live in
`~/.config/diablo-stt/env` and its token in `~/.config/diablo-stt/token`, both written by
`stt-install.sh`.

`deploy/diablo`, `diablo-ears`, `diablo-act` and `diablo-hands` find the checkout from where they
are linked to, or from `DIABLO_REPO_DIR`. So do the terminal agent's relaunch (`diablo-core`) and
the Neovim plugin.

## The hub box

| Unit | Installed by | What it needs from local.env |
| --- | --- | --- |
| `diablo-hub.service` (system) | `deploy/hub-install.sh`, run on the desktop box | on the hub box: `DIABLO_HUB_BIND`. On the desktop box: `DIABLO_PI` or `DIABLO_FLEET`, and `DIABLO_HUB_ROOT_VIA` when root on the hub comes through another box |
| `diablo-door.service` | `deploy/door-up.sh`, on the hub box | `DIABLO_HUB_URL`, else `DIABLO_HUB_BIND` |
| `diablo-reminders.service` | `reminders/deploy/install.sh`, run on the desktop box | on the hub box: `DIABLO_HUB_URL` and `DIABLO_OWNER_NAME` |

Without `DIABLO_HUB_ROOT_VIA`, `hub-install.sh` installs the unit with `sudo` on the hub box and
asks for the password there.

## The standby box

| Unit | Installed by | What it needs from local.env |
| --- | --- | --- |
| `diablo-standby.service` | `deploy/ship-standby.sh`, run on the desktop box | on the standby: `DIABLO_HUB_BIND` |
| `diablo-camera.service` | `deploy/camera-install.sh`, on the standby | `DIABLO_CAMERA_DEVICE` and the other `DIABLO_CAMERA_*` keys, `DIABLO_CAMERA_BIND` optional |
| `diablo-vision.service` | `deploy/vision-install.sh`, on the standby | `DIABLO_VISION_*`, `DIABLO_VISION_CAMERA` optional |

## The phone and the watch

The app and the watch app are built with the Android id in `DIABLO_APP_ID`, the same for both.
Left out, it is the id the app has always had, so a phone that has it keeps updating it. A new id
installs a second app beside the first. The release key's fingerprint is `DIABLO_RELEASE_CERT`,
the watch's keystore `DIABLO_WATCH_KEYSTORE`.
