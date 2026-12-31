# Components

The hub is a core and a set of components. The core is the conversation, memory, questions, task
cards, the web app and pairing; it runs on any box with a brain. Everything else is a component: it
says what it needs, and only once it has that and is not switched off does it bring its parts:

- its panels in the app (its modules, hub/modules/__init__.py)
- its tools (hub/tools.py), for the claude sessions and the api brain
- its packs, its rooms and its text in the charter
- its background loops, started with the hub

So a hub with only the core set up starts without errors and offers no tool that reaches a machine,
a bridge or a service it does not have. Each one is a folder
in `hub/parts`.

## Where to see them

- `GET /v1/components` (hub token): every component with `enabled`, `configured`, `on`, and each
  need with `met`. `on` lists the ones that are on.
- `diablo setup components` asks the hub for that list and prints what is on, what is switched
  off, and what each other one still needs.
  On a desk it also lists the desk's own modules (docs/platform.md, Desk modules).
- `python -m hub.components` on the hub's box prints the same from the box itself.
- `GET /v1/modules` marks each feature module `on` or not.

## On and off

A component is on when it is enabled and every need is met. Enabled is the hub setting
`components.<id>`, on unless set to off (`PUT /v1/settings/components.<id>`). The older switches
`DIABLO_MAIL=0`, `DIABLO_SELFTEST=0`, `DIABLO_SPENDWATCH=0` and `DIABLO_AUTOSHIP=0` still turn
theirs off. Tools, panels, packs, charter text, skills and background loops follow by themselves: at once
when a setting changed, and within 30 seconds when something outside the hub did.

A tool of a component that is off is not offered. A call that names it anyway gets one line back
saying which component it belongs to and what it lacks. Its routes all give the same answer: a 404 whose
`detail` says that line and whose `X-Diablo-Off` header names the component. It takes no part in a turn
either: its hooks, its plain orders and its replies to a line stay out, all but the hooks that keep what
is stored right or watch what still runs (`KEPT` in hub/parts). A card he was shown before stays open and says why its part
cannot carry it out. A standby answers for a part it lacks itself, since the main hub may have it.

A tool of a part that is on can still be off by itself, when his desktop cannot do what it needs. The ears
say what the desk's platform has got with every report (`can`, docs/platform.md), and the hub keeps the last
word (hub/deskcan.py), so nothing changes while the desk sleeps. Only a plain "no" takes a tool away: a desk
that never said, as an older one, and a capability it did not mention both count as there. The answer to a call
says what is missing: "focus_window is off: His desk is set up, but this needs mouse and keyboard input on the
desktop, which it has not got." A pack goes when the desk can run none of the tools it names. `GET /v1/components`
gives these per component as `lacks`, `{tool: [what it lacks]}`, and `python -m hub.components` prints them.

| Component | What it is | Needs | Brings |
|---|---|---|---|
| brain | Brain and memory, the core | Claude Code logged in on this box, or `brain.backend` api with `llm_api_key` | panels today, usage |
| telegram | Telegram | a bot token: the `telegram_bot_token` setting or config.toml | tool send_voice; the bot |
| chats | Chat apps | nothing | the Chat apps page, the pairing codes and what every chat app does alike; the trigger `chats.message` (docs/chats.md) |
| slack | Slack | chats | his line to Slack, set up from the Chat apps page (docs/chats.md) |
| discord | Discord | chats | his line to Discord as a bot, set up from the Chat apps page (docs/chats.md) |
| whatsapp | WhatsApp | chats | his line to WhatsApp as a linked device, through a program that is fetched when he sets it up (docs/chats.md) |
| signal | Signal | chats | his line to Signal as a linked device, through a program that is fetched when he sets it up (docs/chats.md) |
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
| camera | Room camera | `DIABLO_CAMERA_URL`, or `DIABLO_STANDBY_URL` when it hangs on the standby's box | tools room_camera, room_guard |
| phone | His phone | a phone whose Diablo app has checked in | panel phone and its tools; tool phone_status; pack phone; bedtime and wake-up |
| health | Health from the phone and watch | phone | panel health and its tools; meals from Health Connect |
| food | Food delivery | `DIABLO_DELIVERY_AT`, or phone | panel food and its tools |
| purchases | Buying for him | food, or his own browser | panel purchase and its tools; order tracking; the buying rules in the charter |
| practice | Language practice | the `practice.language` setting, `ja` by default | tools japanese_level, japanese_coach; pack japanese; the practice loop |
| accent | Pronunciation check | practice; `DIABLO_ACCENT_URL`, or `DIABLO_STANDBY_URL` | the check on practice answers |
| people | People in his photos | the `people.host` setting or a desktop in `DIABLO_FLEET`; ssh | panel people and its tools; pack people |
| reminders | Reminders | the `remind` program (`DIABLO_REMIND_BIN`) | panel reminders and its tools; due reminders, schedules |
| voices | Fish Audio voices | a Fish Audio key | tools choose_voice, catalogue_voice; pack voice |
| vault | Notes vault | the folder `DIABLO_BRAIN`, `~/Obsidian/Agent` by default | tools brain_search, brain_read, brain_log |
| network | Network panel | tailscale | panel network |
| selftest | Self-test | another machine in `DIABLO_FLEET` | panel selftest and its tool; the self-test loop |
| spendwatch | Spend watch | nothing | the spend watch |
| autoship | Updates after a merge | `DIABLO_REPO`; the hub running as a systemd unit | autoship (docs/api.md) |
| workout | Workouts | nothing | panel workout and its tools; pack health |
| meals | Meals | nothing | panel meals and its tools; pack food; the meal sorter |
| products | Product scanning | meals | the barcode button and scan page in Meals, products by their number, nutrition labels from photos (docs/products.md) |
| groceries | Shopping list | nothing | panel groceries and its tools |
| taste | His taste | nothing | panel taste and its tools |
| artifacts | Artifacts | nothing | tools artifact_*, pack artifacts (docs/artifacts.md) |
| skills | Skills | nothing | the Skills page: see, switch, write and edit what he knows how to do (docs/learning.md) |
| connections | Connections | nothing | MCP servers he adds himself, each tool behind a gate, and the tool connection_propose (docs/connections.md) |
| orders | Standing orders | the reminders part | work he starts by himself when something happens: the tools order_add and order_change (docs/orders.md) |
| browser | His own browser | connections; set up once on the Browser page: a machine in `DIABLO_FLEET` with Chrome or Chromium and bubblewrap | tools browser_*, pack browser, the Browser page (docs/browser.md) |
| pictures | Pictures and videos | artifacts; switched on on the Pictures page, with an OpenRouter or Gemini key | tools picture_make and video_make, pack pictures, the Pictures page, three rows in Settings, the loop that brings videos home (docs/pictures.md) |
| calls | Phone calls | dialogue, connections; a phone account given on the Calls page | calls somebody for him and does the talking: tools call_make and call_follow, pack calls, the Calls page (docs/calls.md) |
| meetings | Online meetings | dialogue, connections, browser; its seat set up once on the Meetings page, beside his browser | sits in a Google Meet, Zoom or Teams meeting for him, answers when its name is said and brings the notes as an artifact: tools meeting_join and meeting_follow, pack meetings, the Meetings page (docs/meetings.md) |
| dialogue | Talking to others | nothing | the conversation calls and meetings are held with: ears, mind, voice, what may be said, and the words that are kept (docs/dialogue.md) |
| publish | Online | artifacts, connections; a Cloudflare token given on the Online page | puts an artifact online at an address of its own: tools publish_put, publish_down and publish_list, pack publish, the Online page (docs/publish.md) |
| calendar | Calendars | connections; a calendar account he connected, or `DIABLO_CALENDAR_ICS` | a copy of his own calendars for what comes up, and the `calendar_agenda`, `calendar_find`, `calendar_create`, `calendar_move`, `calendar_cancel` and `calendar_answer` tools (docs/calendar.md) |
| study | Study plan and calendar | nothing | panel calendar and its tools; pack study |
| attachments | Files in the web app | nothing | the paperclip, pasting and dropping files in the web app's composer |
| group | Group room | nothing | the Group room page, where he writes with several assistants at once, and the tool group_read (docs/group.md) |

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

A component is a part: one folder, `hub/parts/<id>/`, that holds everything it is made of. The hub
finds the folder by looking, so no other file names it, and deleting the folder takes the part out. A part
that needs another one goes with it. tests/test_parts.py takes out each folder in turn, and all of them.
Its `__init__.py` declares it (hub/part.py) and imports nothing heavy; the rest is named by
reference, `".file:name"` in the same folder:

    from ...part import Loop, Part, setting
    from .tools import TOOLS

    PART = Part(
        id="kettle",
        title="Kettle",
        needs=(setting("kettle.address"),),
        settings={"kettle.address": "", "kettle.cups": "2"},
        tables=".store:TABLES",
        routes=".routes:router",
        tools=TOOLS,
        loops=(Loop("kettle watch", ".watch:run"),),
        doc="docs/kettle.md",
    )

- `settings` are its keys with their defaults, read with `settings.get`. A longer list stands in the
  folder's `settings.py`. A default the box itself answers, such as a machine's name, is a function.
- `tables` is its `CREATE TABLE IF NOT EXISTS` SQL. They are made on every hub, also while the part
  is off, so nothing it stored is lost. The functions that read and write them stand in the same
  `store.py` and open the database with `db.read()`, `db.write()` or, to read and write as one step,
  `db.transaction()`: `with db.write() as conn: conn.execute(...)`. hub/db.py holds only the core's tables.
- `upgrade` names a function that gets the open database before that SQL runs, for a table that has
  changed since it was made: `db.add_columns(conn, "kettle_boils", {"cups": "INTEGER"})`.
- `routes` is a FastAPI `APIRouter` with full paths such as `/v1/kettle`. The hub's token is asked
  for on every one. A route that answers without it goes in a second router, `open_routes`. A
  handler that wants to know who called takes `Depends(require_token)` from hub/web.py.
- `setup` are the paths that answer before the part is set up, such as the first report that sets it up. `kept` are those that
  answer also while it is switched off, because they hand over what is stored.
  They are off with the rest once he switches the part off.
- `writable` are the writes a standby takes over while the main hub is down, as `(method, path)` (`("*", "/v1/kettle/")` for everything below it), and
  `always_open` the paths it answers at any time (hub/duty.py). A read needs neither.
- `loops` are coroutine functions without arguments, started with the hub while the part is on. They
  run on the main hub; `where="standby"` or `where="both"` says otherwise. What one needs from the
  hub it imports from the core, such as hub/deliver.py to reach the owner. It starts when the part comes on. Between two
  looks it waits with `if not await loops.rest(seconds): return`, where he may have switched the part off: a loop
  finishes what it is at, closes what it opened and returns, and is never cut in the middle (hub/loops.py). A need
  that goes away by itself stops nothing. `unfinished` names a function that says something he paid for is still under
  way, and until that is done the loop runs with the part off too. `always=True` starts one with the part switched off
  too, as the standby's mirror does.
- `hooks` name the functions that answer a moment in the core or in another part. A part that wants
  to be asked says so here, and whoever has the moment calls `parts.hooks("<moment>")`, or
  `parts.ask("<moment>")` when one answer is enough:
  - `notice`, `async (Notice)`: before a message for the owner goes out (hub/notices.py). It may change
    the notice, add to it, or answer itself, and then nothing is sent.
  - `calendar`, `(first, last)`: the calendar entries between two ISO dates, for what comes up (hub/upcoming.py). An entry
    with `source` names the calendar it is from, and `starts` is its moment when it has one.
  - `calendars read`, `()`: how far his own calendars were read: `google`, `whole` and the names in `late`. The part
    answers it when it is off too, so a calendar nobody reads any more is not a free day.
  - `calendar card`, `(variant)`: the calendar as a card for his desktop. It raises a ValueError with the reason when there is none.
  - `health records`, `(kinds, since, until)`: what a watch or phone recorded, for when he got up.
  - `last heard`, `()`: when he last spoke in the part's own conversation, or None.
  - `turn note`, `(asked)`: a line for the brain on how things stand, as a `Note` with its place among the others
    (hub/turnnotes.py). `news`, `()`: what he has not heard yet, as the line, a function that is told whether that
    turn answered him, and where the line's words are from when somebody else wrote them, as `brings` says it.
  - `awaits his line`, `(line)`: whether something of the part may take this line before the brain does, a hisline.Line. It is asked before
    he is known to be done, so it only looks (hub/headstart.py).
  - `short quiet`, `()`: the seconds of quiet that end a short command, for a phone (`POST /v1/stt/warm`).
  - `tour`, `(conv, text)`: a note that turns the line into a tour of what the hub can do.
  - `written beside`, `(given, withdrawn)`: what a line written beside something he has open is about: the `link` its
    message keeps, the `note` for the brain, `closed` in its place on a desk that is shut, the `persona` whose it is, and the
    `packs` it needs. A ValueError with a `status` says why it cannot be.
  - `shown in turn`, `(conv, since, turn)`: the cards the tools of a turn showed him, each handed out once.
  - `stored file`, `(file_id)`: a file the part keeps itself, as hub/files.py has its own, or None. A part that is off
    answers too, so an old reply still shows its picture.
  - `session servers`, `(session)`: MCP servers a claude session gets beside the hub's own. It is asked while he waits for an
    answer, so it goes by what is known. `servers looked at`, `()`, finds out which of them answer, and `keep warm`, `()`, what
    else to look up again; both run while nothing else does.
  - `api tools`, `()`, and `api tool`, `(name, arguments, ctx)`: tools the api brain gets beside the hub's own, and what one
    of them answers, or None when it is not the part's.
  - `session watcher`, `(conv)`: makes an object whose `note(event)` gets every event of one session.
  - `reminders open`, `()`: the reminders that came due and wait on him, for the brain.
  - `packs needed`, `(text, machine, state)`: the names of the packs a line needs for sure.
  - `rows replaced`, `()`: a standby got rows from the main hub, so what a part keeps in memory of them is old.
  - `phone command`, `async (spec)`: gives his phone a command and says how it went (hub/deliver.py).
  - `reminder`, `async (Notice)`: before a reminder that comes due goes out (hub/parts/reminders/duereminders.py).
  - `already done`, `(text, now)`: why a reminder can stay quiet, when the part knows he has done what it asks, else "".
  - `day records`, `(start, until)`: what the part logged of his day between two moments, as a list of `{"at", "what"}`, `at` in epoch
    seconds and `what` in words (hub/parts/reminders/day.py).
  - `asleep`, `(now)`: whether he sleeps, for what may go out (hub/gatekeeper.py).
  - `not now`, `(item)`: why a message kept while he slept still has to wait although he is up, or "".
  - `under way`, `(now)`: whether he is on a trip right now.
  - `no longer needed`, `(item)`: why a message kept while he slept need not reach him any more, or "".
  - `words by now`, `(item, now)`: such a message in the words that are true now, or "" for as it is.
  - `told together`, `async (items)`: messages that were kept have just gone out as one.
  - `start thread`, `(project, title, message, model, envs, key)`: starts work on the owner's code by itself.
  - `watches`, `(*states)`, and `watch`, `(thread_id)`: work outside the hub it keeps an eye on (hub/watchlist.py).
  - `meal asks`, `()`, and `creatine answers`, `(days)`: when he was asked about food, and what he said.
  - `card question`, `(show)`: the open question a card on his desktop belongs to.
  - `words said`, `()`: how he says each word he practised.
  - `pack questions`, `(on, live)`, and `pack picks`, `(on, answer, sure, names)`: what the part has Jev ask about a line, and the packs that follow from it.
  - `question`, `(question)`: a question was asked, answered or taken back (hub/questions.py).
  - `action <kind>`, `(question)`: carries out his answer to a question of that kind (hub/deliver.py). It raises
    `questions.Refused` when it cannot.
  - `persona asking`, `(question)`: who asked, when the question itself does not say.
  - `mail fields`, `(fields, address, name)`: the fields and the account of a card that asks his yes to a mail.
  - `copy out`, `async (text, markup, buttons, objects, origin)`: sends a copy of a message for him somewhere else, when it is one
    for there. `origin` is where the turn behind it came from. It answers True when Telegram got it, and any other chat app with
    its name.
  - `chat app`, `()`: the chat app the part is, as the Chat apps page shows it and how it is set up (`App` in hub/chatapps.py, docs/chats.md).
  - `card out`, `async (question, origin)`: sends one question that waits in a conversation of its own there, when it was asked
    for there.
  - `card answered`, `async (question, choices, text, source, always, origin)`: takes his tap on a card of a conversation of the
    part's own and runs what follows there. It answers None for any other card (hub/parts/group).
  - `card goes`, `(question)`: how a card of the part's goes when it is not like any other question: `quiet`, the places of the
    options that settle it with no line in the chat, and `anywhere`, whether any conversation may withdraw it.
  - `own card`, `(question)`: whether the part carries out this card's answer itself, so a short yes or no in the
    chat counts as a tap on it (hub/answering.py). It comes with an `action <kind>`.
  - `happened`, `async (event)`, and `waited for`, `(kind)`: something a part tells of happened, and whether work he asked for
    waits on that kind (hub/happened.py, `triggers` below).
  - `run <kind>`, `()`: an object that does the runs of a kind the part brings to the history of scheduled work, with `turn(row,
    resumed)` and `ping(row, text)`, both async (hub/parts/reminders/schedules.py, line_up).
  - `screen event`, `(event)`: reads each event before it goes out and gives it back, with what is on his desktop now.
  - `charter end`, `()`: a line at the end of the charter that is read anew for each one.
  - `api prompt`, `()`: a tuple of `Passage`s for the prompt of the API brain, by the place hub/agent.py gives them:
    `wake`, `hands` (tool names), `worker`, `git` and `memory`.
  - `last phone report`, `()`, and `phone that reports`, `()`: what his phone sent last, and the id of the device it came from.
  - `at desk`, `(now)`, and `phone report`, `(wait)`: whether he is at his desk, and where his phone is.
  - `room now`, `(read)`: the room in a line, as it is when `read` is true and else only as it was read just before.
  - `step <tool>`, `(arguments)`: what a call of that tool does, for its step on his screen.
  - `touched <tool>`, `(arguments)`, `card <tool>`, `(arguments, result)`, and `drawing <tool>`, `(arguments)`: after a call of
    that tool, what "it" means in his next line, the card the chat shows, and a drawing for a client that shows them.
  - `new thread line`, `(text)`: what a line that asks for a new work thread says, or None.
  - `title in T3`, `(action)`, `machine up`, `(machine)`, and `card held`, `(task, now)`: what the core asks about work in T3.
  - `restart reasons`, `()`: what a restart of the hub would cut off now, and `restart line waits`, `()`: whether the line
    that tells him about the last one still has to wait.
  - `reminders ahead`, `()`: the reminders to come.
  - `notes`, `(words, count)`: his notes that hold these words.
  - `out of credits`, `()`: a paid voice or model said its money is gone.
  - `handoff`, `(handoff)`: a line for the brain about work it hands on.
  - `asked aloud`, `()`, `still to ask`, `(card, now)`, and `only an offer`, `(question)`: what a voice already asked him
    of what waits on him, whether one is still his to answer, and whether a question is only an offer (hub/needs.py).
  - `let go`, `(thread_id, now)`, and `thread let go`, `(thread_id, now)`: he let a piece of work rest, for the part that
    does the work and for the one that asks him about it.
  - `asking him`, `(now)`, and `reply awaited`, `(now)`: whether something is in front of him that he has yet to answer.
  - `speaking up`, `()`: how quiet he must have been, and the hours of the night, before the hub says something of its own (hub/deskbox.py).
  - `mail came`, `async (row, headers, body, verified, spam)`, and `mail looked`, `async ()`: a mail was read, and a look at his mail is over (hub/parts/mail/mailbox.py).
  - `coaching`, `()`, `practice words`, `()`, and `language practised`, `()`: whether a lesson is running, the words he can be asked, and the code of the language he practises.
  - `opening line`, `(line, text, rng)`: the prepared first line of a reply, opened with a word he has learned.
  - `kept from his shell`, `()`: folders with keys of the part, which a session shut in by hub/sandbox.py does not see.
  - `tool guards`, `()`: a PreToolUse entry the part puts in front of a claude session's tools (hub/guards.py).
  - `connectors left out`, `()`: the claude.ai connectors the part does the work of, each with what to use instead, or
    nothing while they are still needed (hub/connectors.py).
  - `instead of Gmail`, `()`: which tools reach his mail, for a call to the Gmail connector, which is always refused.
  - `clip judged`, `(job, contour, found)`: how he said a word (hub/parts/accent/accent.py).
  - `clip expected`, `(named, early)`: the question a recording from a client answers, as an object with `asks(readings)`, what
    speech to text listens for, and `answer(text, readings)`, what the client gets beside the words; and `clip heard`,
    `(text, readings, wav)`: a recording was written down.
  - `words to say`, `(text)`: the words of a reply on their way to a voice, given back as they are to be said, and
    `recording in`, `(text)`: the words before, a recording to play, and the words after.
  - `reply voice`, `(persona, turn, done)`: the voice a reply is said in; `done` when all of it was said.
  - `line kept`, `(out)`, and `unheard line`, `(entry)`: whether a line of his went into the part's own session, and whether one
    that nothing came of was kept there.
  - `after reply`, `async (out, source, section, aloud)`: gets the reply of every chat turn and gives it back, with what it adds.
  - `desk questions`, `(desktop)`, and `desk note`, `(desktop)`: what Jev is asked about a line said at the desk, and how it was heard.
    `desk command`, `(answer, text, desktop)`: the act the ears run for it, or None, and `desk control`, `(text, desktop)`:
    Jev's answer on a line of speech control (hub/parts/desktop/commands.py).
  - `beside the line`, `(text, desktop)`: what the brain should know beside a line said at the desk, such as things to pick from.
  - `about to speak`, `()`: he is about to say something.
  - `setting changed`, `(key)`: a setting was written.
- `replies` are the lines of his the part answers at once, before the brain has the turn, as `Reply(".said:boil", 90)`. The
  function gets a `Line` (hub/hisline.py) and answers with `line.reply(...)`, or with None when the line is not for it. It
  asks itself whether the line is `plain`, `alone` or an answer to something else. A lower order tries first.
- `screens` are the pages the part adds to the app's menu, as `Screen("teas", "Teas", icon="cup", place=70)`, there while the
  part has a place in the app. The web app draws the page of that id from `web/src/views/parts/<id>.tsx`, which it finds by looking.
  With `setup=True` the page is in the menu also while the part still waits to be set up, since that is where it is done.
- `quick` names a `Quick` (hub/quick.py): the plain orders the part carries out at once, with no brain in
  it. It holds what Jev may pick for them, `picks`, which says whether a line is one, and `run`, which does
  it and answers with a `Done`, or with None when the brain should have the line.
- `offers` name the files other parts may use when this one is there: `offers={"kettle": ".kettle"}`.
  Another part gets one with `parts.other("kettle", "kettle")`, which is None on a hub without the
  part, and does with what is left. The core never asks for one; it has the hooks.
- `uses` is its work that runs on a model of its own, one `Uses` each with the two settings that hold
  the model and the level. The settings page offers a pick for every one (hub/brainlist.py).
- `page` is its rows on the settings page, one `Row` each, and `keys` how the names of its settings
  start, so the page knows whose they are (hub/settingsinfo.py). A setting without a default, or one the part keeps
  something in, is named there too: a part reads its own settings, the core's and those of a part it needs, and asks
  any other with `parts.other`.
- `topics` are what a line of his may be about that the part looks after, `Topic("kettle", "tea or hot water", order=95)`,
  and its `intro_lines.json` holds the first sentences for it, as hub/intro_lines.json does for the core's (hub/intro.py).
- `cards` are its kinds of card that stay off a stream (hub/streamer.py), `Card("kettle", private=True)`; private
  holds back an object of that kind in a reply too.
- `steps` say what a step is called that none of its tools declares, such as one of a connector:
  `Step("*kettle*", "the kettle", "boiling water")`, a pattern for the name, the label and what the hub is doing.
- `grants` are its kinds of approval he may answer Always, `Grant("kettle.boil", "Boil for {name}")` with the words
  the rule shows as (hub/standing.py).
- `triggers` are the kinds of events the part tells of, so he can have work started by one (hub/happened.py):

      triggers=(Trigger("kettle.boiled", "The kettle has boiled", "Tea water is ready.",
                        fields=(Field("cups", "Cups"),)),)

  It then tells of each one as it happens, on the main hub:

      await happened.tell(happened.Event("kettle.boiled", key=f"{boil_id}", title="2 cups are ready", fields={"cups": 2}))

  `key` is what makes it one event: an event told twice with the same key, also after a restart, starts one run. `title`,
  `text` and `fields` may hold what a stranger wrote, and reach the brain as data. `about` ties together events on the same
  thing, such as a chat. A trigger whose words only he and his machines write says `own=True`. Any other names the field that
  holds who wrote it, `who="from"`, and its events say `proven=True` when the part checked that sender. What Diablo did himself is never told, so work cannot start itself again. Before a look that costs
  something, `happened.waited_for("kettle.boiled")` says whether anything waits on it. Both are quick: what an event starts
  runs by itself later. tell() is awaited on the hub's own loop, so a look that runs in a thread hands its events back first. It
  never raises, and answers False for an event that was not taken in and is worth telling again.
- `needs` may name another part with `component("<id>")`. A part imports the core and the parts it
  needs, nothing else, and the core imports no part.

`tools` are its tools, declared in the folder's `tools.py`, which imports nothing heavy either:

    from ...part import ACT, Tool

    TOOLS = (
        Tool(name="kettle_boil", does=ACT, run=".boil:tool", label="the kettle", private=False, locked=True, loaded=0),
    )

- `run` names the handler. Its file has a list `TOOLS` with what the model reads: `name`,
  `description` and `inputSchema`. The handler is given what it names of `name`, `arguments` and
  `ctx`, the turn it is called from (`Call` in hub/toolcall.py), and answers in text.
- `label` is what a step of it is called on the screen, `private` keeps it off a stream, `locked`
  lets a turn from the desk run it while the screen is locked, and `loaded` is 0 unless every
  session needs it from the start. Each has to be said. `private` and `locked` may be a function of
  the arguments.
- `looks` marks a tool that only reads what is there: no picture taken, no card shown, nothing kept, sent or marked as seen.
  Such a call may run before he is known to be done (docs/api.md, Head start), so one in doubt is left without it.
- `does` is what a call of it does, and with that whether he is asked first (hub/gate.py). Each tool says it, or
  tests/test_gate.py fails. It may be a function of the arguments.

  | `does` | the call | he is asked |
  |---|---|---|
  | `READ` | looks something up, or shows or tells him something in his own apps | never |
  | `ACT` | changes something of his: a setting, a list, a light, a file, a window | no, as before |
  | `SPEAK` | says something to somebody else: a mail, a message, a call the hub speaks in | with a card |
  | `MONEY` | spends his money or binds him to | with a card, every time |
  | `PUBLISH` | puts something where others see it | with a card |
  | `SIGN_IN` | signs in as him, or gives somebody access to what is his | with a card |

  A tool that is asked about needs no code for it. The first call answers "Not run yet" and puts up a card with every
  argument on it; after his yes the brain makes the same call again and it runs once. His yes holds for exactly those
  arguments and that card, for an hour. A plain "yes" said or typed is one, and so is a picked yes with words around it that do not limit it,
  such as "yes, and stop asking"; a yes with a change in it is none. The same call again while its card still waits
  puts up no second card. `MONEY`, `PUBLISH` and `SIGN_IN` take his yes only from a device of his or
  Telegram. Such a call runs in the hub's own process, not in the session's.
  The card's question is one sentence that says what is about to happen, to what and where, never a bare "Do this?"
  (gate.asked): a command is asked about in its own `description` and the machines it reaches, such as "Shall I
  uninstall Blender and Steam on laptop?", or the command itself when it is short; a long one with no description that
  says anything is sent back to the brain to describe. Any other call is named by its tool and its first short arguments.
  The description only words the question: his yes holds for the command, as the card shows it.
- `to` says whom or what the call reaches: the name of an argument, or a function of the arguments that gives an
  address, a site or a number, always written the same way. With it the card offers Always, which holds for this tool and
  exactly that one. `MONEY` never has it.
- `card=".boil:card"` names a function of the arguments that says it better than the arguments as they are:
  `{"question": "Order this at Example Shop?", "fields": [{"label": "Total", "value": "120 kr"}], "body": "..."}`. It
  names everything he has to know, what is behind an id too. It is read again when the call comes back: when
  it says something else by then, such as another total, he is asked again.
- A tool that did nothing at all raises `gate.NotDone("why")`, and his yes stays good for another try. One that may
  have done it answers in text.
- `brings` says where the text it answers with was written when that is outside, such as `"a mail you received"` or
  `"a web page"`, as it stands after "This came from" on his card. It may be a function of the arguments. **Every tool that shows
  the brain something a stranger can write has it**: a page, a mail, a chat, an invitation, a shop, a transcript. From then on
  the turn is marked (hub/outside.py): a call that changes something runs only when his own words ask for it, and else puts
  up a card that says where the text came from. A tool with `locked=True`, such as the lights, and everything that is `READ` stay free. The
  mark lasts an hour from the last thing read, over his next lines too: what those ask for is his own words.
- One order of his is a job (hub/jobs.py): his lines of the last hour that follow each other within twenty minutes, so a
  follow-on line such as "let's continue to the next step" or "why did you stop?" carries it on. In a marked turn its
  ordinary steps run with no card: on act_on_desktop, in any window named by name that runs no commands, clicking,
  choosing, keys, tabs, scrolling, opening an app or a plain address (one that carries nothing away, reading.address),
  closing a tab the job opened, and filling in what holds no secret, foreign address or unnamed site. Writing or Enter in
  a chat or mail window is no ordinary step. A step that pays, sends to somebody, deletes, signs out, agrees to terms,
  grants access, signs up, publishes, says it was confirmed, uses a terminal, or writes a site or address only the outside
  text named still goes to Jev and then a card. Such a step runs on the desk with `--job`, so the hands check the real
  button and window against the wider words and refuse a terminal or a chat (docs/hands.md). A plain address the job opened
  is no site of the job: sites come only from his words and from calls that ran on his words or his yes, and only they get
  presses on a page (browser_act). A login code mailed by a site the job opened is typed only on a page of that same site,
  as far as the steps tell what is in front. Writing or Enter after a step that may have put another app, tab or unnamed
  page in front, pasting, and any step in a window that keeps secrets or settings (password managers, system settings) is
  no ordinary step. A card about an ordinary step is marked `ordinary`, and a short yes he
  says at his desk answers it (answering.costly). A turn the hub starts itself has no job.
- `unasked=True` is for what the brain does by itself, such as keeping a fact: in a marked turn, a call his words do not ask
  for is left undone with no card.
- A turn the hub starts itself says what it stands on: `brains.ask(..., order="what he asked for, in his words",
  untrusted="a mail you received")` when text of somebody else is in its prompt.
- A message of the hub's to him that holds somebody else's words, such as the sender of a mail, has the same in its meta:
  `deliver.deliver(..., meta={"brought": "a mail you received"})`. A turn within the hour reads it too, and is marked.
- `asks=True` is for a tool that puts up a card of its own and checks the yes itself, as mail_send does. Do not add one. A
  call of it that is only `ACT` is weighed in a marked turn like any other.
- `refreshes` names the panel that shows what it changes, `busy` says what the hub is doing
  meanwhile, and `brain` is `session` or `api` for a tool only one of the two has. The rest stands
  in hub/part.py.
- `desk` names what the tool needs his desktop to do, `desk=("windows", "input")`, in the capabilities of
  docs/platform.md. A part that is nothing without one puts `desk("overlay")` among its `needs` instead.
- `shell` says the tool runs its `command` as a shell line, `here` or on the `host` it is given, so the
  guards read it (docs/rules.md). `guests` holds it back from a spoken turn while guests are over.

What the brain reads about it stands in the folder's `charter.py`:

- `charter=".charter:CHARTER"` names its passages, `(Passage("tools", "- The kettle is his."),)`. Each
  goes in the place its slot has in the body in hub/charter.py, `@slot tools`, and is there only while
  the part is on. The text may be a function of the parts that are on. `@if <slot>` around core text
  keeps it only when some part fills that slot. `@{slot}` inside a line of the core takes a few words of a part
  the same way.
- `packs` are its packs (hub/packs.py): `Pack(name="tea", what="making tea", when="he wants tea",
  text=".charter:TEA", tools=("kettle_*",))`. `what` is its line in the index, `when` is what Jev looks
  for. A part joins another part's pack by naming it, `packs=("food",)`, and the pack is there while
  one of them is on. `text` may be a function of the parts that are on, so a rule about another part's tool
  is there only with that part. The hook `packs needed` brings one whatever Jev picks.
- Its skills are folders in its `skills`, each with a `SKILL.md`. They go into the brain home with those of hub/skills while
  the part is on (hub/skillbook.py).
- `rooms` are its sections of the app, `Room(id=..., name=..., icon=..., accent=..., brief=...)`, and
  `panels=(Panel("home", "kettle"),)` puts a panel in a room of the core or of another part.

A panel in the app is a file with `ID`, `TITLE` and `panel(section)` (hub/modules/__init__.py lists what else it may have), declared as
`modules=(Module("kettle", ".panel", order=300),)`. `order` is its place in the list of panels. With `today=60` its `summary()` also gives the
Today row a tile, at that place.
Add the part's keys to deploy/local.env.example, so `diablo setup values`
offers them, and a row to the table above.

tests/test_parts.py counts what still ties the parts to the core and to each other. The counts only
go down: a change that brings one down lowers it there.
