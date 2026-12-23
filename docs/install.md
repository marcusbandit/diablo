# Installing the units

Diablo runs on a few boxes on one tailnet: the desktop box where he listens and shows himself, the
hub box that is always on, and a standby box that serves the phone while the hub is down and
carries the room camera. Nothing in this repo names a box, an address or a path on one. Each box
keeps its own values in `~/.config/diablo/local.env` (mode 600, one `KEY=VALUE` a line);
`diablo setup` writes it (docs/setup.md) and `deploy/local.env.example` lists every key with an
invented example.

## How a unit gets its paths

The user units in `deploy/` are templates. Where a unit runs something from the checkout it says
`@REPO@`, and `deploy/install-units.sh` fills that in when it installs the unit:

```bash
deploy/install-units.sh --enable --restart diablo-presence.service
deploy/install-units.sh --print diablo-ears.service
deploy/install-units.sh --list
```

`@REPO@` becomes `DIABLO_REPO_DIR` from local.env, or the checkout the script sits in when that key
is left out. `@HOME@` and `@USER@` become the home folder and the login. The rendered unit goes to
`~/.config/systemd/user/` and systemd is reloaded; `--enable` and `--restart` do the rest, and
`--print` shows the rendered unit without installing anything. Every `*-install.sh` script installs
its units this way.

Set `DIABLO_REPO_DIR` on a box where agents also work in other checkouts, so an install run from a
worktree still points the units at the checkout that stays.

The unit files are written from one table, `deploy/services/table.py`: what each service is, the
command it runs, what it needs, the box it belongs on and the script that installs it. The rows of a folder
that is a module of the desk, such as `camera/`, are in its `desk.py` (docs/platform.md, Desk modules).
`python3 -m deploy.services` prints it. After a change to the table, `python3 -m deploy.services --write`
writes the files in `deploy/` again, and tests/test_service_units.py holds the two together.
`deploy/services/systemd.py` is how Linux keeps a service running; `launchd.py` and `windows.py` have
the same functions and say that nothing is written for them yet.

An installed unit is a copy. A pull that changes a unit in `deploy/` reaches the box when its
install script, or `deploy/install-units.sh`, runs again. `diablo-hub.service` is a system unit and
the one exception: `deploy/hub-install.sh` renders it on the hub box and installs it as root.

## The desktop box

| Unit | Installed by | From local.env |
| --- | --- | --- |
| `diablo-ears.service`, `diablo-kokoro.service` | `deploy/ears-install.sh` | `DIABLO_REPO_DIR`; the ears also read `DIABLO_HUB_URL` (unless config.toml has `hub_url`), `DIABLO_OWNER_NAME` and `DIABLO_GVOICE_DIR` |
| `diablo-stt.service` | `deploy/stt-install.sh` | `DIABLO_REPO_DIR`, `DIABLO_STT_BIND`, `DIABLO_STT_PORT` |
| `diablo-presence.service` | `diablo setup orb`, or `deploy/install-units.sh --enable --restart diablo-presence.service` | `DIABLO_REPO_DIR`; the orb reads `DIABLO_HUB_URL` (unless config.toml has `hub_url`) |
| `diablo-livewords.service` | `deploy/livewords-install.sh` | `DIABLO_REPO_DIR` |
| `diablo-people-scan.service`, `.timer` | `deploy/people-install.sh` | `DIABLO_REPO_DIR` |
| `diablo-stagehand.service`, `diablo-fast.service`, `diablo-pool.service` | `diablo setup voice` | `DIABLO_REPO_DIR`; the pool and the fast panel read `DIABLO_OWNER_NAME` (else the name git commits with) and `DIABLO_LANGUAGES` |
| `diablo-llm.service` | `deploy/install-units.sh --enable diablo-llm.service` | nothing; its model lives in `~/.config/diablo/llm.env` (docs/local-brain.md) |

diablo-stt listens on this box's `tailscale ip -4` unless `DIABLO_STT_BIND` names another address,
on port 8757 unless `DIABLO_STT_PORT` says otherwise; a hub that should reach another port gets
`DIABLO_STT_URL`. Its model and the CUDA library path live in `~/.config/diablo-stt/env` and its
token in `~/.config/diablo-stt/token`, both written by `stt-install.sh`.

The phone and watch apps are built under `DIABLO_APP_ID` (app/app.config.ts, the watch's
build.gradle.kts and both `scripts/run.sh`), the released app's id when it is left out.

## The standby box

| Unit | Installed by | From local.env |
| --- | --- | --- |
| `diablo-camera.service` | `deploy/camera-install.sh` | `DIABLO_CAMERA_*` |
| `diablo-vision.service` | `deploy/vision-install.sh` | `DIABLO_VISION_*` |
| `diablo-room-guard.service` | `deploy/room-guard-install.sh` | `DIABLO_GUARD_*` |
| `diablo-accent.service` | `deploy/accent-install.sh` | `DIABLO_ACCENT_*` |

## How the deploy scripts find the other boxes

`deploy/ship-hub.sh`, `deploy/ship-standby.sh`, `deploy/rotate-hub-token.sh` and
`reminders/deploy/install.sh` reach the hub box and the standby box over ssh. They take the ssh
name from `DIABLO_PI` and `DIABLO_STANDBY` in the environment or local.env, else from the box in
`DIABLO_FLEET` with the `hub` or `standby` role. With neither they stop and name the key to set;
`rotate-hub-token.sh` only skips the standby step. The hub's address is `DIABLO_HUB_URL` (the
standby's `DIABLO_STANDBY_URL`), else that box's name on port 8755. `deploy/door-up.sh` points the
door at `DIABLO_HUB_URL`, else at `DIABLO_HUB_BIND` on port 8755, and prints the door's https address
for `DIABLO_HTTPS_URL`, which the web app then offers to a browser on plain http.

The reminders scheduler posts to `REMIND_HUB_URL`, else `DIABLO_HUB_URL`, else `DIABLO_HUB_BIND` on
port 8755, all from its box's local.env.
