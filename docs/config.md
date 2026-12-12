# Configuration

Everything that belongs to one owner and one set of boxes lives outside the repo, in
`~/.config/diablo/local.env` on each box. The hub reads it through `hub/localenv.py`; a key set in
the environment wins over the file. `deploy/local.env.example` holds every key with an invented
example, and `scripts/setup-local.sh` writes the file on a fresh box.

The code never names a box, a person or a place. It asks the fleet for a box by its role, and
fills prompts, the charter, PERSONA.md and the skills from the owner profile. The defaults below
are the values the hub used before they became keys, so a box with no local.env behaves as before
apart from the owner's name.

## Owner profile

| Key | Default | What it does |
|---|---|---|
| `DIABLO_OWNER_NAME` | none | His first name in prompts and on cards. Without it, prompts say "your owner" and cards say "You". |
| `DIABLO_OWNER_FULL_NAME` | his first name | The name on mail sent from his own accounts and in the mail prompts. |
| `DIABLO_OWNER_TITLE` | `sir` | How the butler addresses him, sparingly. Not "my lord": the persona rules that one out. |
| `DIABLO_TIMEZONE` | `Europe/Copenhagen` | His day, reminders, quiet hours and check-ins. Once set, the hub runs on this clock whatever the box's own is. An unknown zone falls back to the default. |
| `DIABLO_CURRENCY` | `DKK` | Prices, purchase caps and the money word in prompts. |
| `DIABLO_LOCALE` | `da-DK` | The language shops answer in. |
| `DIABLO_OWNER_LANGUAGES` | `English,Japanese,Danish` | The languages he speaks, first one first. |

Why "your owner" and not "you": in the charter and the prompts, "you" is the model itself, so a
missing name has to stay a third person for the prompts to read right.

## Fleet

`DIABLO_FLEET` lists every box, best T3 box first. Entries split by `;`, fields by whitespace:
the ssh alias, then its roles, `t3` when the box runs T3 Code, and `wake=MAC` for wake on LAN.

    DIABLO_FLEET="box-hub hub t3; box-standby standby t3; box-desktop desktop t3 wake=00:00:5e:00:53:01; box-laptop laptop t3"

| Role | Meaning |
|---|---|
| `hub` | The always-on box the main hub runs on. |
| `standby` | The always-on second hub; new and small T3 work goes here. |
| `desktop` | His desktop: the screen lock, wake on LAN, the voice loop and the local Whisper. |
| `laptop` | A laptop, often offline. |
| `build` | A server that takes work when there is no standby or hub T3 box. |
| `other` | Anything else; also what a box with no role gets. |

One alias may carry several roles (`box-a hub desktop t3`). The T3 environments, the lock host,
the box `wake_desktop` and "boot my PC" wake and its MAC, the laptops on the app's line badges, the
default Whisper and fleet viewer addresses, the device kinds on the network panel and the
charter's machine lines all come from it.

Without `DIABLO_FLEET` the older keys below name the desktop and the laptops, both taken to run
T3, and the T3 environments fall back to the boxes Diablo already holds a T3 token for. Set
`DIABLO_FLEET` on the hub boxes before this ships, so the standby and the hub are known too.

| Key | Default | What it does |
|---|---|---|
| `DIABLO_FLEET` | none | The boxes and their roles, above. |
| `DIABLO_FLEET_EXTRA` | none | More hosts `fleet_run` may reach, split by commas. |
| `DIABLO_FLEET_NOTES` | none | `host=note;host=note`, added to each command's output there and to the charter. |
| `DIABLO_DESKTOP_HOST` | none | Older key, read only without `DIABLO_FLEET`: the desktop box. |
| `DIABLO_WOL_MAC` | none | Older key: the desktop box's MAC. |
| `DIABLO_LAPTOPS` | none | Older key: laptops, split by commas. |

## Addresses and ports

| Key | Default | What it does |
|---|---|---|
| `DIABLO_HUB_URL` | the `hub` box on `DIABLO_HUB_PORT` | Where the main hub answers. |
| `DIABLO_STANDBY_URL` | none | Where the standby hub answers. |
| `DIABLO_HUB_BIND` | none | The address this box's hub binds to. |
| `DIABLO_HUB_PORT` | `8755` | The hubs' port. |
| `DIABLO_STT_PORT` | `8757` | The desktop Whisper's port. |
| `DIABLO_STT_URL` | the `desktop` box on `DIABLO_STT_PORT`, `/v1` | The hub's local Whisper. |
| `DIABLO_CAMERA_PORT` | `8759` | The room camera's port on its box. |
| `DIABLO_CAMERA_URL` | the standby hub's host on `DIABLO_CAMERA_PORT` | Where the hubs reach the camera. |
| `DIABLO_FLEET_URL` | the `standby` box on port 8780 | The fleet viewer. |
| `DIABLO_TAILNET` | from `tailscale status` | The tailnet suffix, for full host names. |
| `DIABLO_HOME_SUBNET` | from `ip route` | The home LAN, for "is the phone at home". |
| `DIABLO_DESKTOP_REPO` | `Projects/diablo` | The checkout on the desktop box, from its home. |

## Peer agents

Other people's agents Diablo mails with. Each entry is the agent's address, its name and the name
of the person it works for:

    DIABLO_PEER_AGENTS="agent@example.com=Example Agent=Alex Example"

The first agent names the panel and its section: its name is the title and its slug the id, so
`Example Agent` gives the section `example-agent`. With no agent the panel is called Agents and no
section is seeded. Subject tags follow the names: `[Agent]` between the agents, `[For Alex Example]`
for a message to that person. docs/mail.md has the rest.

| Key | Default | What it does |
|---|---|---|
| `DIABLO_PEER_AGENTS` | none | The agents, above. |
| `DIABLO_PEER_PROTOCOL` | the built-in protocol | A file with the protocol the agents agreed on. `{owner}`, `{agent}` and `{person}` are filled in. |
| `DIABLO_MAIL_AGENT` | none | Older key: one agent address with no names. |
| `DIABLO_MAIL_ACCOUNTS` | none | Mail accounts himalaya knows, `name=address` split by commas. |
| `DIABLO_MAIL_HINTS` | none | Sorting hints appended to the sort prompt. |

## Home, food and purchases

| Key | Default | What it does |
|---|---|---|
| `DIABLO_HUE_NAMES` | `left=corner lamp,corner,the corner; up=ceiling panel,panel,ceiling,surimu,room; right=wood lamp,wood` | Each lamp slot's spoken name, then its nicknames. The slots are the keys of the `hue_lamps` setting; one left out goes by its slot. |
| `DIABLO_MILIM_VOICE_ID` | the built-in Cartesia voice | Milim's voice. |
| `DIABLO_DELIVERY_AT` | the phone's last location | Where Uber Eats delivers, as `lat,lon`. |
| `DIABLO_UBEREATS_COOKIES` | `~/.config/diablo/ubereats-cookies.txt` | The Uber Eats login. |
| `DIABLO_PURCHASE_ORDER_CAP_KR` | `300` | The most one order may cost, in his currency. |
| `DIABLO_PURCHASE_DAY_CAP_KR` | `500` | The most one day may cost, in his currency. |
| `DIABLO_PURCHASE_STATE` | `~/.local/state/diablo/purchases` | Quotes, orders and the audit log. |
| `DIABLO_POSTNORD_KEY` | none | PostNord tracking. |
| `DIABLO_DHL_KEY` | none | DHL tracking. |

## Self-test and speech

| Key | Default | What it does |
|---|---|---|
| `DIABLO_SELFTEST_UNITS` | none | The units checked on every box (docs/selftest.md). |
| `DIABLO_SELFTEST_FIX_ENVS` | none | The T3 boxes fix threads start on, best first. |
| `FISH_API_KEY` | none | The Fish Audio key, when neither the `fish.api_key` setting nor config.toml holds one (docs/voice.md). |
| `DIABLO_SAY_AS` | none | `word=reading` pairs for the voice. |
| `DIABLO_SAY_ENGLISH` | none | Words the voice keeps English. |
| `DIABLO_SAY_JAPANESE` | none | Words the voice reads as romaji. |

## Paths and switches

These rarely change; the hub's units and the tests set them.

| Key | Default |
|---|---|
| `DIABLO_LOCAL_ENV` | `~/.config/diablo/local.env` |
| `DIABLO_HUB_CONFIG` | `~/diablo-hub/config.toml` |
| `DIABLO_HUB_DB` | `~/diablo-hub/diablo.db` |
| `DIABLO_HUB_FILES` | `files/` beside the database |
| `DIABLO_WEB` | `web/` beside the database |
| `DIABLO_PERSONA_MD` | `~/Projects/diablo/PERSONA.md` |
| `DIABLO_HIMALAYA` | `/usr/local/bin/himalaya` |
| `DIABLO_T3_TOKENS` | `~/.local/state/diablo/t3-mcp.json` |
| `DIABLO_VOICES` | `~/.config/diablo/voices.json` |
| `DIABLO_AUTOSHIP`, `DIABLO_SELFTEST`, `DIABLO_SPENDWATCH` | on; `0` turns them off |

The keys the desktop box, the apps and the room camera read are in the other sections of
`deploy/local.env.example`.
