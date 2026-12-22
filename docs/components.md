# Components

The hub is a core and a set of components. The core is the conversation, memory, questions, task
cards, the web app and pairing; it runs on any box with a brain. Everything else is a component: it
says what it needs, and only once it has that and is not switched off does it bring its parts:

- its panels in the app (feature modules in `hub/modules/`)
- its tools, for the claude sessions (hub/mcp_server.py) and the api brain (hub/agent.py)
- its packs and its text in the charter (hub/charter.py, hub/packs.py)
- its background loops, started in `on_startup` (hub/server.py)

So a hub with only the core set up starts without errors and offers no tool that reaches a machine,
a bridge or a service it does not have. The list is `COMPONENTS` in hub/components.py.

## Where to see them

- `GET /v1/components` (hub token): every component with `enabled`, `configured`, `on`, and each
  need with `met`. `on` lists the ones that are on.
- `diablo setup components` asks the hub for that list and prints what is on, what is switched
  off, and what each other one still needs.
- `python -m hub.components` on the hub's box prints the same from the box itself.
- `GET /v1/modules` marks each feature module `on` or not.

## On and off

A component is on when it is enabled and every need is met. Enabled is the hub setting
`components.<id>`, on unless set to off (`PUT /v1/settings/components.<id>`). The older switches
`DIABLO_MAIL=0`, `DIABLO_SELFTEST=0`, `DIABLO_SPENDWATCH=0` and `DIABLO_AUTOSHIP=0` still turn
theirs off. The state is read again at most every 30 seconds: tools, panels and packs follow by
themselves, while charter text and background loops follow on the next start of the hub.

A tool of a component that is off is not offered. A call that names it anyway gets one line back
saying which component it belongs to and what it lacks.

| Component | What it is | Needs | Brings |
|---|---|---|---|
| brain | Brain and memory, the core | Claude Code logged in on this box, or `brain.backend` api with `llm_api_key` | panels today, usage |
| telegram | Telegram | a bot token: the `telegram_bot_token` setting or config.toml | tool send_voice; the bot |
| fleet | Machines over ssh | another machine in `DIABLO_FLEET`; ssh | tools fleet_run, fleet_fetch, fleet_put; pack fleet |
| fleetview | Fleet viewer | `DIABLO_FLEET_URL` | panel machines; tools fleet_where, fleet_power; pack fleet |
| desktop | His desk | a desktop in `DIABLO_FLEET` | the screen and desk tools (show_on_screen, point_on_screen, draw_diagram, show_timeline, on_screen, open_settings, calendar_show, keep_sound_up, focus_window, stage_window, desk_call, play_at_desk, review_wake_clips, the hands tools, start_task); packs screen, voice; the lock guard; proactive offers, interviews and spoken check-ins |
| wake | Wake the desktop for T3 work | a desktop in `DIABLO_FLEET` with `t3` and `wake=MAC`; T3 Code | tool wake_desktop |
| t3 | T3 Code | a machine with `t3` in `DIABLO_FLEET`, or the `t3.environments` setting | tools t3_where, watch_t3_thread; the t3 servers; packs t3 and t3-*; the T3 charter sections; T3 links, watches and threads |
| hue | Hue lights | the `hue_bridge_ip` and `hue_app_key` settings | panel lights; tool hue_light |
| mail | Mail | himalaya (`DIABLO_HIMALAYA`); `DIABLO_MAIL_ACCOUNTS` | panel mail and its tools; pack mail; the mailbox and mail news |
| peer | Mail with a peer agent | `DIABLO_MAIL_AGENT`; mail | its panel; tool mail_agent |
| mailcodes | Codes from mail | mail | the fast code loop: login codes told within seconds, once (docs/mail.md, Codes) |
| parcels | Parcels | mail | panel parcels and its tools |
| standby | Standby hub | `DIABLO_STANDBY_URL`, or a `[standby]` table on the standby | the standby mirror (docs/standby.md) |
| camera | Room camera | `DIABLO_CAMERA_URL`, or `DIABLO_STANDBY_URL` when it hangs on the standby's box | tool room_camera |
| phone | His phone | a phone whose Diablo app has checked in | panel phone and its tools; tool phone_status; pack phone; bedtime and wake-up |
| health | Health from the phone and watch | phone | panel health and its tools; meals from Health Connect |
| food | Food delivery | `DIABLO_DELIVERY_AT`, or phone | panel food and its tools |
| purchases | Buying for him | food | panel purchase and its tools; order tracking; the buying rules in the charter |
| practice | Language practice | the `practice.language` setting, `ja` by default | tools japanese_level, japanese_coach; pack japanese; the practice loop |
| accent | Pronunciation check | practice; `DIABLO_ACCENT_URL`, or `DIABLO_STANDBY_URL` | the check on practice answers |
| people | People in his photos | the `people.host` setting or a desktop in `DIABLO_FLEET`; ssh | panel people and its tools; pack people |
| reminders | Reminders | the `remind` program (`DIABLO_REMIND_BIN`) | panel reminders and its tools; due reminders |
| voices | Fish Audio voices | a Fish Audio key | tools choose_voice, catalogue_voice; pack voice |
| vault | Notes vault | the folder `DIABLO_BRAIN`, `~/Obsidian/Agent` by default | tools brain_search, brain_read, brain_log |
| network | Network panel | tailscale | panel network |
| selftest | Self-test | another machine in `DIABLO_FLEET` | panel selftest and its tool; the self-test loop |
| spendwatch | Spend watch | nothing | the spend watch |
| autoship | Updates after a merge | `DIABLO_REPO`; the hub running as a systemd unit | autoship (docs/api.md) |
| workout | Workouts | nothing | panel workout and its tools; pack health |
| meals | Meals | nothing | panel meals and its tools; pack food; the meal sorter |
| groceries | Shopping list | nothing | panel groceries and its tools |
| taste | His taste | nothing | panel taste and its tools |
| artifacts | Artifacts | nothing | tools artifact_*, pack artifacts (docs/artifacts.md) |
| study | Study plan and calendar | nothing | panel calendar and its tools; pack study |

## In the app

A room is in the web app's sidebar while one of the components behind its panels is shown. Projects
goes by T3 Code, and the Japanese room and page by Language practice. The main room and rooms the
owner made always show. A component is shown when it is on. The ones that need no setup (workout,
meals, groceries, taste, study) and practice are also hidden until they are used: the first logged
set, meal, item, taste, plan or practice brings the room in, and so does the setting
`components.<id>` on. `GET /v1/sections` carries this as `on`, and `GET /v1/components` lists the
shown ids in `shown`. The main hub keeps that list in the setting `rooms.shown`, so a standby that
lacks a program shows the same rooms. A hidden room still opens by its link. So a hub with only the
core has one room, Diablo, beside Usage.

## The fleet

`DIABLO_FLEET` in `~/.config/diablo/local.env` lists the machines, best T3 box first. Entries are
split by `;`, fields by spaces: the ssh name first, then its roles, `t3` when it runs T3 Code and
`wake=MAC` for wake on LAN. `diablo setup network` and `diablo setup t3` write it.

    DIABLO_FLEET="hubbox hub t3; sparebox standby t3; deskbox desktop t3 wake=00:11:22:33:44:55; lapbox laptop t3"

The roles are `hub`, `standby`, `desktop`, `laptop`, `build` and `other`. Code asks for a box by
its role (hub/fleet.py: `by_role`, `with_role`, `t3_hosts`, `work_host`), never by its name:
the lock host, the desktop the hands and the orb run on, the T3 environments, the box new T3 work
goes to, wake on LAN, the self-test's boxes, the router's machine words and the charter's machine
lines all come from it. Without `DIABLO_FLEET` the fleet is what the older keys name:
`DIABLO_DESKTOP_HOST` with `DIABLO_WOL_MAC`, `DIABLO_LAPTOPS` and `DIABLO_FLEET_EXTRA`.

## Adding a component

1. Add a `Component` to `COMPONENTS` in hub/components.py: an id, a title, what it needs, and the
   modules, tools, packs and loops it brings.
2. Start its background loop in `on_startup` behind `on("<id>")`.
3. Put its charter text between `@if <id>` and `@endif` in hub/charter.py (`@if !<id>` for text
   only while it is off).
4. Add its keys to deploy/local.env.example, so `diablo setup values` offers them, and a row here.
