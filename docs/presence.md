# Diablo on the screen

An orb beside the cursor shows what he is doing while the owner talks to him or a turn of his runs,
and cards show what he answers. Asleep he is gone and the cursor is not asked at all. Waking
brings him up beside the cursor, and 25 seconds after the owner last talked to him or his last turn
ended (`lingerMs`) he fades out again; until then he follows the cursor with his sleepy face.
With following off he is docked in one spot (see Docked, below) and goes as soon as he is done. It is its own
Quickshell instance (`presence/`, run by `diablo-presence.service`), so a crash here never
touches banditshell, and Quickshell reloads the QML when a file changes, so Diablo can change
his own look by editing those files.

Install once: `cp deploy/diablo-presence.service ~/.config/systemd/user/ && systemctl --user enable --now diablo-presence`.

## He steps aside for what the owner watches

Once the pointer has rested for 2.5 seconds (`restMs`, about when a media player hides it) he
gets out of the way: over a fullscreen window he fades out, and over anything else he drifts to
the bottom right corner. The pointer moving brings him straight back beside it. He never steps
aside while the owner needs him: listening, thinking or speaking to him, a card or the central card
up, or a passing moment, so a wake word or a reply arriving brings him back as well. Fullscreen
is the cursor's monitor's workspace as Quickshell's Hyprland module reports it from Hyprland's
event socket, so it costs no polling; the rest comes from the cursor ticks he already makes,
slowed to ten a second while he is aside (`Place.restSpot`).

## Cards grow out of him

A reply card is headed with the name of whoever says it, Diablo or Milim, and its header and outline
take a slight shade of that persona's colour, the same two colours as the app (`speaker` in
app/src/tokens.ts; `node --test tests/presence/speakers.test.mjs` keeps Style.qml and the watch
equal to it). When the other persona takes over, her words start a card of their own instead of
growing the one on screen.

A due reminder's card is pinned: it has no time limit, newer cards never push it out, and its answers
(Done, In 10 minutes, Dismiss) are buttons on it. Its close button answers Dismiss.

A card is never placed at the cursor. It stands beside the orb's face, on his right or on his left
when the screen runs out there, one small gap from the disc (`presence/place.js`, `cardRect`). While
a card is up the orb is up too, holding it out with his proud face.

### The rolling conversation

The cards and the owner's words are one conversation that rolls (`Roll.qml`, rules in `roll.js`). The
newest bubble hangs from the middle of his face, or stands above it when the pointer is below him
or there is no room under. A new one rises into place from the bottom and fades in while the ones
before it glide up. A card that only ran out of time stays as history, drawn a little back.

History also ages out on its own, in every mode. Once a bubble is no longer the newest it lingers,
then fades over 1.6 s and leaves: 35 s for the one just above the newest, 27 s for the next, 20 s
for everything older (`LINGER_MS` and `FADE_MS` in `roll.js`). A bubble that says something new
starts its wait again. The pointer on the stack, also on an HTML page over a card, stops the clock
and brings a fading one back. A newest bubble that is already history ages too when something live
stands above it, as the old replies under a practice card do. What
is pending never ages while its card is up: a call, a reminder, the practice card, a question with
its answers, what was caught of a line a crash cut off, a command to run or one running, a reply
still being written or said, and what he said while that reply is coming or being thought about.

History takes at most 65% of the screen's height and ten bubbles; the oldest fade out at the top to
make room. The round being talked about (what he said and everything after it) is the last to make
room, so his words stay readable through the reply to them. Near the top edge the whole stack sits
lower, so it is always on screen. Once nobody has listened, thought or spoken for 15 s and the
pointer is not on it, the history closes back towards him. A card closed by hand leaves at once,
and so do replies that were sent away (`away` in `presence.json`). Call and reminder cards never
become history. With the system's animations off (`org.gnome.desktop.interface enable-animations`)
bubbles only fade.

Every bubble has its own corners: the one facing whoever is speaking is sharp and the opposite one
is a little rounder than the rest. With the orb on the left, Diablo's and Milim's are sharp top
left and round bottom right, and the owner's own words are the mirror image. On the other side both
flip.

The bubbles are staggered like a text conversation. The column is a little wider than a bubble
(`Style.cardStagger`): replies stand on the orb's side of it, and the owner's own words on the other.

`presence/preview/shellcheck.py` runs the real `shell.qml` offscreen and checks the order, the
corners, the history and that the pill never moves a bubble; CI runs it, as it runs
`node --test tests/presence/roll.test.mjs`.

### Pictures and objects in the bubbles

A bubble shows what its turn shows beside its words (`Visuals.qml`, rules in `visuals.js`). The hub
sends them with the reply as `visuals` (hub/visuals.py, docs/api.md Talking): every picture the reply
points at on this machine, a Markdown image or a path, then each object the brain drew with emit_object. A
picture's address in the text stays a link. The ears make them ready on this machine (voice/visuals.py) and put them on the
reply card in `presence.json` (`presence.attach`, by the turn's client id, on the newest card of
that turn, whether it is up yet or not). They fetch a picture from the hub's file store into
`~/.cache/diablo/visuals`, leave out a path that is not on this machine, and write an html page and a
table under `pages/`. Pictures he sends with his own line come with the hub's `final` live_words
event, and `busy.py` fetches them the same way before his bubble shows them.

An answer that is only a picture, with nothing to say, gets a card for it alone. The address of a drawn picture is loaded as
the bubble comes up, from the open web only, never from this machine or the home network. A page opened from a bubble
has the cards' colours as the theme's variables and loads nothing from the network, and only his click opens a link.
"Enlarge this" shows the reply in the central card with its pictures and objects (`Panel.qml`).

A picture fills the bubble's width at its own proportions, at most 260 px tall, and a click opens it
full size in the image viewer. A readout shows its first six cells, a table its first five rows and
four columns, a list its first five rows and code or a diff its first twelve rows, the code in
`CodeBlock.qml`. Places are a map card (`Places.qml`, `PlacesMap.qml`, rules and Web Mercator maths in
`places.js`): a small map, 16:10 and at most 300 px tall, with a numbered pin per place and a blue dot
where he is when the object has an origin, and under it the card of one place, its name, kind, note,
walk, price and hours, with arrows to step through them and an Open in Google Maps button. A pin picks
its card and an arrow picks its pin, moving the map just enough to show it; the picked one is orange
and on top. The map drags 1:1 with the pointer, and the wheel zooms one step a notch, glided to one
target about the pointer the way `WheelStep.qml` scrolls; + and − do the same. Tiles are Esri's dark
gray canvas, from that one https host only (level 16 at most, scaled to zoom 17), drawn over a quiet
grid so a tile that never comes looks like a map still loading, with "© Esri © OpenStreetMap" in the
corner. The link is the object's `maps_url` when it is https on Google Maps, else one built from the
name and address, the coordinates or the name, as hub/places.py builds it for older objects; only his
click opens it. Places without coordinates anywhere have no map, only the card. Opened whole, the map
takes the left of the central card and every place's card scrolls beside it (above it when the card
is narrow), with the same picking both ways. Commits, builds, flights, html pages and the rest are a
row with their kind and title. Of more than two in one turn only the first is drawn and the rest are
such rows, places by their title and names, so a bubble never grows past the screen. An artifact he keeps is a row
with its kind, title and version, and opens as the artifact itself (HTML pages in a card, below). A click on any of them opens it whole in the central card, a table or a page through the
web view. A card with any of them stays at least 20 s. None of it is ever said: `hub.visuals.unspoken`
takes every picture out of what a voice gets (voice/ears.py `spoken`, voice/spoken.py `bare`, and hub/tts.py
`speak` for the phone and voice notes).
`node --test tests/presence/visuals.test.mjs tests/presence/places.test.mjs` and `tests/test_bubble_visuals.py` hold it, and
`shellcheck.py` draws both bubbles with a picture and a reply with places in each of its shapes.

## Locked to the cursor, held with Control

The orb and his cards are locked to the cursor: every time Hyprland reports it (as fast as it
answers, one request at a time) they are put beside it at a fixed offset, below and to the right,
with no glide and no pause when the pointer heads for the card. Near a right or bottom edge, where
he and his cards would not fit, he swaps to the cursor's other side and the cards go on his far
side (`cardRect`'s `flip`), so neither covers the pointer. A page in a card moves with it.

Holding Control keeps them where they are while the pointer moves on; letting go puts them straight
back beside it. Only while Control is held do the cards and the Needs you count take the pointer,
so that is how a card is scrolled or its buttons clicked; the rest of the time every click and
hover passes through to what is under them. `presence/keys.py` reads Control from the keyboards'
evdev nodes without grabbing them, so keys still reach the focused window and the presence window
never needs focus (the user is in the `input` group). It prints only `{"ctrl": true|false}`.

`node --test tests/presence/place.test.mjs` checks the placement; CI runs it.
`scripts/presence-shots.sh` draws every scene into `captures/presence/`: by default offscreen
(`presence/preview/render.py` runs the real components with Qt, no compositor, no window, so it
works with the screen locked; CI runs it too and keeps the PNGs as an artifact). `--live` shoots
on the real compositor instead: a throwaway Quickshell instance with its own state dir, a fixed
cursor (`DIABLO_PRESENCE_CURSOR`, "x,y") and no hub feed (`DIABLO_PRESENCE_TEST`), so it never
moves the pointer or reads anything real. `DIABLO_PRESENCE_CTRL` is the path of a file holding 1
or 0 in place of the real Control key. `DIABLO_PRESENCE_CURSOR` may also be the path of a file
holding "x,y", read on every tick while he is up, so a script can move a pretend cursor to record the
orb following it. The components stay free of Quickshell imports so the offscreen
preview can load them; what needs Quickshell lives in `shell.qml` or a file loaded on demand
(`CardActions.qml`).

## Docked: one spot, never the cursor

Following the cursor is for talking back and forth. While the owner works with his hands the orb, his face, his
words and the answer cards sit next to the pointer and cover what he clicks, so there is a second mode: docked.
Turning off Follow the cursor under On screen in Settings docks him, and a Dock position row appears below it:
the screen in miniature with a dot at each of the eight places (the four corners and the middle of each edge),
and a ring where he is when he was dragged to somewhere between them. A click on a dot moves him there.

Docked, the orb, his face, his words, the Needs you count and every card are laid out from one fixed spot
(`Place.dockSpot`) and never from the cursor, which is only read for the pointing tools and for stepping aside.
The spot is a share across the room the orb has: the monitor less what other layers reserve (Hyprland's
`reserved`, so banditshell's bar is left alone) and a 22 px margin, so it means the same on any monitor size.
The cards open toward the middle of the screen (`Place.dockSide`): to the left of an orb on the right half,
upward from an orb on the lower half, and on screen either way. The home spot is the bottom left corner, away
from the clock, limits and system desktop widgets, which sit on the right. A settings file from before docking, with following off, keeps the bottom right corner he sat in.

While he is up, his disc can be dragged to any spot: the cards come along under the hand, and the place is
kept on drop. Nothing else takes the pointer: the layer's input region is the disc, the cards' column and the
Needs you count, as it already was in the corner, so a click anywhere else reaches the window below. The spot
and the mode are kept in `presence-settings.json` (`dock: {screen, x, y}`, `dockAt`), so a restart brings him
back to the same place on the same monitor. He still appears only while there is a reason, and goes at once
afterwards, as with following off before.

Diablo and Milim switch it by voice with the `on_screen` tool's `place` action (mode `follow` or `dock`,
anchor one of the eight), which POSTs `/v1/screen/dock` (docs/api.md). The hub keeps the mode and place as
the `screen.dock` setting with a stamp of its own clock and sends it with every `onscreen` event; busy.py
writes it into onscreen.json, and `Prefs.hubDock` takes it in only when its stamp is newer than the last one
this presence took in or sent. A change in Settings or a drag is sent to the hub the same way, so the
assistants can read where he is, and a hub that is out of reach never undoes what he chose here.

## The text panel: one home for his words

By default his status and cards grow out of the orb. Keep replies at the top, under On screen in Settings, gives
them one fixed home instead: a small panel at the top centre of the monitor in use, a bar with his name and what
he does (`Listening`, `Speaking`, the pill's words or the live line) and the cards beneath it. The orb stays where
it is, with its Needs you count, and a card that comes on its own no longer brings it up. Reply placement, below
the switch, or a drag of the bar puts the panel at the top left, the middle or the top right; let go anywhere it
glides to the nearest of the three. Both apply at once, and a change shows the bar for four seconds, also with
nothing to say. With the switch off nothing here is drawn and every card is laid out as before.

The feature is three files. `textpanel.js` is the arithmetic, run in node by `tests/presence/textpanel.test.mjs`.
`TextPlace.qml` holds the choice, `{mode: beside | panel, corner: top-left | top | top-right, at, unsent}`, in its own
state file and in step with the hub; `unsent` marks one the hub has not taken yet, also across a restart. `TextPanel.qml` is the window. `shell.qml` gives it the conversation by moving
the one `Roll` into `textPanel.home` (`housed`), so captions, questions, calls, pictures and pages in cards work
the same in both places; there it is as wide as the bar, holds three cards and at most half the height.

- **Bars and panels.** The window respects what other layers reserve (`ExclusionMode.Normal`), so the compositor
  itself keeps it off a bar, on any side and at any scale. Hyprland's `reserved` only says how far that moved it,
  for `drawn()` and a card's page. At the top centre it also moves down for banditshell's island, like the field.
- **Several monitors.** It is on Hyprland's focused monitor, or the cursor's without one, and stays put while the
  pointer is on it or it is dragged.
- **Fullscreen.** It goes to another monitor that has no fullscreen window. With none free it is not drawn, and
  comes back with whatever is still up. A maximized window is not a fullscreen one. The Top layer alone does not
  do this: Hyprland draws a layer that maps after the window went fullscreen on top of it.
- **The pointer.** Only the bar and the cards take it.
- **The central card** floating takes the cards beside it as always, and the panel is back when it closes.
- **Voice control.** The field stands in for the bar, in the same corner and below a bar the desktop has, and the
  cards that wait for an answer hang under it instead of at the cursor.

With the panel on, what he points at stays (`Pointing.qml`, `staying`): rings, arrows, labels, notes and captions of
every step remain beside the thing they are about until the round close button by the marks (`marks.js closeSpot`),
the `on_screen` tool's hide or clear, or the next thing he shows. A spotlight dims the whole screen, so it still
fades, and so does a walkthrough step that a click finishes. Diagrams, timelines and choices keep their own times.
The close button also tells the hub, so its list of what is up stays right. After a restart of the presence the
marks are gone and the hub is told that too.

He switches it in words through the `on_screen` tool's `text` action, which POSTs `/v1/screen/text`
(`hub/parts/desktop/textplace.py`, docs/api.md). The hub's stamp decides which change is newer, the same way as for the dock.

## The field, while he works the computer by voice

Told to do things on the computer, Diablo and Milim get out of the way. The orb, the words, the replies
beside it and the working line are all gone, and one input field stands in for them (`Field.qml`): a
pill at the top middle of the screen, where dictation's own comes. It shows a short status and never
his words or theirs: Listening (a dot in purple for Diablo or pink for Milim, bars while he is heard),
Working on it (an orange spinner, with how many steps wait), Done and Rule saved (green), Waiting for a
yes (yellow), Say a number (beside numbered rings), Scrolling, Muted (grey), and a failure in red:
Couldn't do that, Can't undo that, Can't find that, Can't type there. The pill takes the colour of that
status (`Desk.status`). Only the mic button of live mode takes clicks. When banditshell's island shows
something in that place, the field goes below it.

**It comes and goes by itself** (`voice/deskmode.py`). It starts with the first words of a line that
gives the desktop an order ("open", "go to", "click", "scroll", a code rule), or when something was done on the
desktop for him, and it ends 25 s after the last of those. Speech control holds it for as long as it is
on. While he is being answered or a card is up it waits, so the orb never jumps in halfway through.
Talking to them about anything else looks as it always did.

**What he has to read comes to the cursor.** An answer opens as a card beside the cursor, where that is
right then, and stays there while the cursor goes on (`Place.answerSpot`). It goes four seconds after
the last word of it was heard, or when its time is up. Only the newest one shows, and a plain "done" gets no card at all. A
question or an approval stays until he answers it, with its choices to click. An answer's card lets the pointer
through; a question's takes it.

In live mode the hub's cards stay away. An answer to something he asked comes as a card under the field instead,
headed with who says it in their colour, and goes once it has been read (`Desk.answer`, from `message` in
control.json). A reply that only says it was done is not shown (`deskmode.chatter`).

Nothing hidden is lost: his lines and the answers are in History. A line the desktop did at once is kept there too.

State is in `~/.local/state/diablo/control.json`: `{held, until, since, persona, line: {id, text, state}, live_mode,
muted, hearing, message: {text, at}}`. The ears and `diablo-hands` write it, `desk.js` reads it. The words go there
straight from the live transcription on this computer.

### The ring of a live session

While a live session is on (docs/live-session.md) a ring stands on the control his words are taken to mean
(`Ring.qml`, from `~/.local/state/diablo/live.json`, written by `voice/modules/live/live.py`), in always-on live mode and in a
session run for an ordinary "Diablo, <order>" turn alike. It is thin while it is a guess and slides to the next one,
breathes after a second without an answer, and fills with a ripple when the control is pressed. On a control that
may send, delete or buy it turns yellow, thicker, breathes, and carries a "Say yes" chip: the press waits for his
spoken yes. When two or three controls fit equally well each gets a ring and a numbered badge. A control whose app
does not say where it is gets no ring; its name stands in a chip in the field instead. It is in the colour of who he
talks to, lets every click through, and is in no capture.

The first session shows the introduction in a card under the field, one step at a time: what it does, the words to
say in a chip, and how far along it is. Each later version's new steps show the same way. `diablo-live intro`
brings them back.
`presence/preview/ringcheck.py` runs it offscreen.

### Screenshots without him

No screenshot an assistant takes shows anything drawn here: not the field, a card, the orb or a mark.
Hyprland's own rule for that (`no_screen_share`) paints a black box over the spot, so the window under
the card would be lost. `voice/clean.py` mends the capture instead: it asks presence where it draws
(`Boxes.qml`, `$XDG_RUNTIME_DIR/diablo-presence.sock`), lets grim take the picture, and paints those
patches again from the windows beneath, which grim captures one by one. The screen never changes, so
nothing flickers. Bare wallpaper under a card becomes a plain patch. A capture takes about 0.1 s more
while something is drawn, and nothing more when nothing is.

The turn's own screenshot, `take_screenshot`, `read_screen`, OCR and the reflex all go this way. Agents
that run `grim` themselves get `deploy/grim` from `~/.local/bin`, which does the same; for anyone else it
is grim, so his own screenshots are as they were. The central card stays in them: he opened it to look at.

The same socket takes `{"pass": ms}`: before every move of the pointer, `diablo-hands` has the cards let
it through, so a click of ours never lands on a card.

`presence/preview/fieldcheck.py` runs all of it offscreen.

## The central card

Asked to, he opens up: the orb glides to the middle of the monitor and a big card grows out of
him (`Panel.qml`, sized by `Place.panelRect`). It no longer follows the cursor. Escape, the
close button or a click anywhere outside puts him back.

**His words stay up beside it.** The bubble stands on the card's left, level with his face in its
corner, on the right when the left has no room (`Place.bubbleSide`, `bubbleRect`), and never over
the card. With room on neither side the card steps aside while the bubble is up (`makeRoom`), and
`panelRoom` keeps 260 px of the monitor free for it. The card shown big is left out of the stack
(`Prefs.shownBig`), so nothing is drawn twice; a question stays there as well, for its answers.

**Its top bar drags it**, 1:1 with the pointer, to any monitor; the others show a picture of it
where it reaches over them while it moves, since its layer ends at its own monitor. Let go partly
off a screen, it glides back on. Where he leaves it is kept as a share of the free room
(`Place.panelPlace`), so it fits a card of another size and another monitor. A double click on the
bar puts it back in the middle.

**The button beside Close makes it a window**: app id `com.marcusrosado.diablo.card`, title "Diablo
card", tiled, focused, moved and closed like any other, and the same button floats it again. It is
the same `Panel` moved into a `FloatingWindow`, so the tab, scroll position and ticks go along. As
a window its bar does not drag, Escape and a click outside leave it open, its columns fit its width
(`Place.columnsIn`) and the bubble goes back beside the orb. Something new shown while its
workspace is out of sight brings it to the one in use, without taking the focus. An HTML page is
drawn over the window's spot as Hyprland reports it and hides when something covers it
(`Place.covered`). Closing the window closes the card.

The mode and the place are kept in `presence-settings.json` (`prefs.js`; `{follow, dock, dockAt, panel: {window,
place: {screen, x, y}}}`). `node --test tests/presence/prefs.test.mjs tests/presence/place.test.mjs`
checks them, the bubble's side and the drag's limits.

Three pages:

- **Now**: a card shown big ("Shown"). "Enlarge this" moves the newest card here. Beside it,
  **Tasks** lists every task card the hub holds (`Tasks.qml`, rows worked out in `tasks.js`):
  title, state, current step and time taken, the ones waiting on the owner first with what they
  wait for. Hovering a row says where it runs and when it started or finished; a click opens its
  T3 thread or pull request. It reads the same `tasks` lines from `busy.py` that the moons do, so
  the two never disagree: busy.py keeps every active card, and a finished one for 2 minutes (10
  for a failure), and the list drops it on the same clock. The header beside his name counts the
  tasks waiting on the owner ("2 waiting for you", else "Nothing waiting"); a click on it opens
  Tasks, and so does the Now tab when nothing is shown. `node --test tests/presence/tasks.test.mjs`
  checks the order, the expiry and the times.
- **History**: everything the owner said to him on every channel, marked spoken or typed, and every
  reply, newest at the bottom (`History.qml`). It reads `GET /v1/history` with the `hub_url` and
  `hub_token` that `busy.py` reads from `config.toml` and prints to the shell; scrolling up loads
  the page above, new lines come in every 4 s while it is open (`after`, so a quiet poll is empty),
  a page that failed is asked for again, and a search field and one chip per channel narrow it.
  The wheel and the keys scroll through `WheelStep.qml`, 100 px a notch, the touchpad 1:1.
- **Settings** (`Settings.qml`): a rail of four sections on the left, the chosen one beside it in
  boxed groups, two side by side when the card is wide enough. Tab and Shift+Tab move
  between sections; the arrows, Page Up and Down, Home and End scroll the open one through
  `WheelStep.qml`.
  - **Your voice**, first: one tile per name he wakes on, Diablo and Milim, each on his face with
    the horns in that persona's colour, how well it knows you (quiet room, over noise, false wakes,
    recordings, calls kept since) and the buttons that teach it; while a setup runs, its tile takes
    the row with what he says, one dot per take and the reasons any were left out, and one that
    failed or was stopped stays under the tiles with what went wrong. Below them
    whether the ears listen for their names, live meters for the microphone and the wake score, and
    whether other sound goes down while you talk to them. Rows shared by both
    personas say so (their names, a name, the voice) and take neither one's colour; purple and pink
    stay on each persona's own tile. All of it goes through the ears' control
    panel on `127.0.0.1:8758` (`voice/ears_api.py`).
  - **Unprompted**: the proactive offers and how long the desk stays quiet before one, mail and the
    check-ins, read and written on the hub at `/v1/proactive` (docs/proactive.md).
  - **On screen**: whether he follows the cursor or sits docked, and where (`presence-settings.json` too), whether
    his replies stay in the text panel, and in which place (`text-place.json`), whether drawings and cards are labelled, and the mouth's timing with Tune the mouth.
  - **Hub status**: the hub's own line, its last contact, its load and recent outages.

The spoken quick actions (`voice/panel.py`, no model turn): "open up", "expand" open it;
"go to your settings", "open your settings", "take me to your settings" open it on Settings;
"train your voice", "teach you my voice", "retrain your ears" open it on Settings at Your voice;
"show my history", "open the history" open it on History;
"show my tasks", "open the task list" open it on Tasks;
"enlarge this", "make it bigger" enlarge the newest card; "close", "shrink", "make it small
again" close it. "Close it" and "make it bigger" also mean a window, so they only count while the
central card is open or a card is on screen; while the card is a window itself, only a line that
names it or him ("close yourself", "close the card") closes it. The state is `panel.json` (`{open, view, card,
page, page_at, at}`) in the same state dir; the ears, `busy.py` and `shell.qml` all write it.
`page` opens a Settings section: `settings` and `voice` open Your voice, `hub` Hub status, `own`
and `screen` the other two, once for each `page_at` stamp, so asking again opens it again.

Typed, or on any channel the quick actions do not catch, the brain does the same with the
`open_settings` tool (`page` settings, voice, history or tasks). Asked what is running or what
waits on him, the brain reads the same cards with `list_tasks` and answers in a line. It posts to `POST /v1/screen/open`, which goes out
as a `screen` event with `open`, and `busy.py` writes it into `panel.json`, the same road
`show_on_screen` takes.

A `duck` event (the brain's `keep_sound_up`, `POST /v1/ears/duck` on the hub) is not drawn: `busy.py`
hands it to the ears' control panel on 127.0.0.1:8758, which keep other sound up for the rest of the
conversation or turn it down again (docs/ears.md, "Other sound goes quiet while he talks").

## What it reads

| File | Written by | Holds |
|---|---|---|
| `~/.local/state/diablo/ears.json` | the ears (`set_state`) | `state` plus the modes that outlast it: `loop`, `dictation`, `thinking` |
| `~/.local/state/diablo/presence.json` | `voice/presence.py` | `{"cards": [{id, kind, title, big, lines, at, ttl}], "away": {persona: time}}`, the newest three cards and every due reminder, and when each persona's replies were last sent away; a reply adds `persona` (diablo or milim) and is titled with that name, a spoken one `voiced`, `said`, `spoken` and `until` (voice/captions.py), and one whose turn shows something `turn` and `visuals` (Pictures and objects in the bubbles) |
| `~/.local/state/diablo/text-place.json` | `TextPlace.qml` | `{mode, corner, at, unsent}`, where his text goes (The text panel, above) |
| `~/.local/state/diablo/mouth.json` | `voice/mouth.py` | `{start, duration, cues: [[seconds, shape]]}` for the clip playing now, `start` on the wall clock; a rest before a pause has a third value, when the voice is gone |
| `~/.local/state/diablo/onscreen.json` | `presence/busy.py` | `{indicator, items, at}`: what he has up, from the hub's on-screen store, and whether to label it |
| `~/.local/state/diablo/hub-load.json` | `presence/busy.py` | `{snapshot, checked_at, ok_at, down_since, restarting, outages, line, cause, at}`: the hub's last `GET /v1/load`, when it last answered, the restart it announced, the last ten outages and the line that explains the current one. Settings shows it under Hub status, and the ears speak `voice/hubaway.py`'s line from it when the hub can't be reached |
| `~/.local/state/diablo/call.json` | `presence/call.py watch` | `{call, at}`: the phone call through the desk, `{state, name, number, since, muted}` or null, so the ears and the hub can read it without the bus |

## Phone calls

The owner's phone is paired with the desktop as a Bluetooth hands-free device, so PipeWire's native
backend runs the call: the phone's audio plays on the desk output and the desk microphone goes back
to the phone. PipeWire publishes the call on the session bus as `org.pipewire.Telephony`, and
`presence/call.py` reads and drives it: `watch` prints one line per change for `shell.qml`, and
`answer`, `decline`, `hangup`, `mute on|off|toggle`, `dial NUMBER` and `status` do the rest. Mute
mutes the hands-free sink that carries the microphone to the phone, so the microphone stays live for
everything else.

While a call rings or runs, its card (`CallControls.qml` inside `Card.qml`) sits first in the
conversation and never times out or goes away on a click: who is calling, how long the call has run, and
Answer and Decline, or Mute and Hang up. It goes when the call ends. The buttons take the pointer the
way every card does, with Control held. The brain's `desk_call` tool and the fast tongue's skill of the
same name run the same verbs, so "answer", "hang up", "mute" and "call this number" work by voice.
Preview scenes: `call-incoming`, `call-incoming-number`, `call-dialing`, `call-active`, `call-muted`.

## His face

The orb is the drawn head of whoever is on, in a glow around its outline (The two heads, below). Two
things show at once, and each colour means one thing.

The head says who is on: Diablo with his wild black hair and bone horns, or Milim with her pink pigtails. Listening and speaking show on the face and its glow alone. While there is something to
spell out (thinking, a tool step, dictating, speech control, trouble, a moment) a small pill stands
centred under the face, headed with the name in that colour (`Status.qml`, `Busy.pillText`). It goes
above the face when the pointer is below him or the screen ends there, and it is never part of the
bubbles' layout. The ears write `persona` into `ears.json` the moment a name is said or the
hub routes the turn, before the first spoken line (`ears.show_persona`).

The glow says what he is doing.

| Glow | Means |
|---|---|
| grey | waiting for a name, or holding out a card |
| blue, breathing | listening |
| blue, with a second outline | speech control is on |
| brass, with a second outline | dictating |
| orange | thinking |
| green, quicker | speaking |
| moons circling | one moon per thing he works on in the background, up to 8 |
| red | it failed, or the ears are untrained or off |

A moment the ears send (it worked, he went back, it failed) shows on the face for under two seconds, in
the colour of what he is doing.

Only his own running hub turns make him busy (`presence/busy.js`, tested in node by
`tests/presence/busy.test.mjs`). The moons count what he has in flight while one runs: each
turn, and each live task card (`GET /v1/tasks` and the `task` event, which `busy.py` follows
beside the turns), a task waiting on the owner in blue. A finished card in the feed is for the
Tasks list only and never a moon. A task card on its own never raises him,
never gives him the busy face and never puts its title in his pill: a watched T3 thread is
not him, and its step belongs on its card.
They sit evenly around one orbit and turn together; one that ends fades where it was and the
rest glide to even spacing, all in QML (`Orb.moons`).

The voice measures where every sound and word starts in the clip itself (`voice/mouth.py`, a
phoneme aligner on the GPU, about 30 ms a sentence, run while the previous sentence plays).
Every line he speaks is fetched together with its track (`Speaker.fetch_face`), so a reply uses
all eight mouths. Only clips with no text, or no aligner, move the mouth with the loudness
instead, which knows three of them: rest, mid and open. The orb plays the track
against the wall clock, blinking every 2 to 6 seconds.

### Japanese

Japanese is said mora by mora (`voice/morae.py`), also for a Japanese word inside an English line. Every word
moves by the rules of its own script, and romaji the voice says as Japanese counts as Japanese
(`mouth.as_said`). Until 2026-12-14 the English reader got the kana and answered "Japanese letter" for each
one, so the face mouthed those two words once per character.

OpenJTalk (pyopenjtalk, which the local voice already uses) reads the kanji and hears は as wa. The table
then gives each mora the mouth of its vowel:

| Vowel | Drawing | |
|---|---|---|
| あ | `open` | |
| い | `ee` | |
| う | `oo` | |
| え | `mid` | |
| お | `oo` | the nearest there is: a round mouth about twice the size of `oo` is not drawn yet |

and its consonant the mouth it passes through first:

| Consonant | Drawing | |
|---|---|---|
| ま, ば, ぱ, ヴ, and an ん or っ before one | `rest` | closed lips |
| ん, っ | `h` | nearly closed, held |
| な, た, だ, さ, ざ and their rows | `h` | the jaw comes up for the tongue |
| ら, れ | `l` | the tongue shows; り, る and ろ are `h` |
| わ, ふ | `oo` | |
| か, が, は, や | on the way | `mid` between two あ, `h` between any other two that are the same |

- One vowel right after another, as in あお, passes through the mouth between the two.
- So a run of one vowel still moves. なんだか is `h open h open mid open`. The first table, earlier the same
  day, gave only the lips a mouth of their own and left out any mouth under 80 ms, and held that word open
  from start to end.
- Small ゃ ゅ ょ and ァ ィ ゥ ェ ォ belong to the mora before them, whose vowel they replace.
- A long vowel (ー, おう, the えい of せんせい) holds one mouth. The い of ている is a word of its own and shows.
- い and う between two voiceless sounds, as in した, and the す that ends です and ます are not voiced. They
  get no mouth, only their consonant does.
- Every mouth shows for at least 50 ms, three frames at 60 a second. Where the sounds come faster, the mouths
  around a short one start up to 40 ms early or 50 ms late to make room for it (`morae.paced`). Only where that
  is not enough one is left out, the one that matters least: first what is only on the way, then a consonant
  between two different vowels, last ん, っ and the lips.

Spoken Japanese changes mouth 12 to 15 times a second this way, English 11.

Where the rules come from:

- Miyazaki and Nakashima, "The Codification of Distinctive Mouth Shapes and the Expression Method of Data
  Concerning Changes in Mouth Shape when Uttering Japanese", IEEJ Transactions C 129(12), 2009
  (https://www.jstage.jst.go.jp/article/ieejeiss/129/12/129_12_2108/_article/-char/en). Lip readers see six
  shapes, the five vowels and closed lips. Their table of every mora and their rules for ん, っ and repeated
  shapes are the base here. They also give さ, た, な, や and ら a short narrow shape first, which is
  `h` or `l` here.
- TOONIQ's lip sync chart for Japanese animation (https://tooniq.co.jp/tools/lipsync-chart/): the same five
  vowels, a nearly closed mouth for ん, and 2 to 4 frames a character at 24 frames a second.
- VOICEVOX's phonemes (https://github.com/VOICEVOX/voicevox_engine, `tts_pipeline/phoneme.py`), from
  OpenJTalk: a mora ends in a, i, u, e, o, N (ん) or cl (っ), with A I U E O for the silent vowels.
- VRM 1.0's mouth presets (https://github.com/vrm-c/vrm-specification, `expressions.md`): aa, ih, ou, ee, oh.

The phone has no aligner. Its mouth follows the loudness in every language, so it never had this fault.

### The two heads

Each of them is a drawn head, cut into layers of the same names. Milim is the owner's 35 drawings of her
face, his hair and his talking mouths (`assets/faces/milim`, cut by `design/brand/faces/milim.py`). Diablo
has 12 faces, close to each other, where a raised eyebrow does most of the work (`assets/faces/diablo`, cut
by `design/brand/faces/diablo.py`), and the talking mouths the owner drew for him in `assets/faces/mouths`. On
the desktop `Head.qml` paints them, on the phone `HeadArt` in `Face.kt`, in the same order from back to
front. What follows says her, and holds for him:

1. the glow around the outline of her whole head, pigtails or horns included: a deep haze with a bright rim
   inside it, so it reads on a dark desktop and on a white one
2. the hair behind, his horns and the skin (`back.png`)
3. the eyes and the mouth
4. the hair in front with its lines (`front.png`)
5. what floats around her: blush, sparkles, the sweat drop, the question mark (with a white outline,
   since a thin black stroke is lost on her hair) and the Z's
6. the eyes again at half strength, only where hair covers them
7. the eyebrows

The colour of the glow says whether she listens, thinks or talks, so her face shows a feeling the
whole time. The haze breathes with her voice and the rim stays on her outline. Speech control and
dictation put a second outline further out.

`faces.json` says which parts make each face, how far its head leans, whether it can blink and whether
its mouth is closed lips. The
features are drawn leaning already, so only the hair, the glow, the lids of a blink and the talking
mouth are turned. While she talks only the mouth moves: `talk/<sound>-<take>.png` for the sounds, and
the mouth the owner drew for that face just before the first sound, in every pause, and for seven seconds
after the last. A pause starts where her voice dies away, 140 ms into a last vowel and 80 ms into a last
consonant, which the aligner writes beside that rest, and counts when it leaves the drawn mouth at least
280 ms. A drawn mouth that is closed lips also takes the short rests and the sounds that close
them. Each sound has three takes, his drawing and two bent by a hair, and never the same one twice in a
row.

`head` in a head's `moments.json` says how wide it is (`reach`, in the orb's units) and which face's eyes a
blink borrows (`lids`). From the width `Orb.reach` tells `shell.qml` how far out the pill, the cards and
the words of the central card start, and the phone's bubble how far to keep off the edge.

Which face is worn is worked out in `presence/headface.js` from `moments.json`, a table for each:

| Moment | Where the feeling comes from |
|---|---|
| each sentence she says | its expression cue, else Jev in one call beside the speech fetch (`hub/feelings.py`) |
| just before she speaks | the feeling of her first sentence, the moment it is known (`feeling` in `ears.json`) |
| while she listens or thinks | what the owner's line stirred in her for six seconds, then a calm turn through the faces that fit, 3.8 to 6.4 seconds each for her, 5.2 to 9 for him |
| after she is done | her last face stays seven seconds, then heavy lids, a yawn, one eye open, asleep; he goes calm, heavy-lidded, eyes closed |
| a moment the ears send | delighted, sorry and relieved have faces of their own |

From the faces that fit, she wears the one that was up the longest time ago, and every face stays at
least 2.4 seconds; a last sentence shorter than that gets its face as it ends. So every face gets its turn: `tests/presence/headface.test.mjs` fails when
one has no moment that can really come, and `diablo-ears faces` lists how long each has been worn,
the ones never shown included. To give a face more room, add it to a list in `moments.json`.

The phone's orb (`HeadRig.kt`) follows the same rules from the same two files. Its mouth follows the
loudness of the clip, so a pause starts 120 ms after it goes quiet, and the feelings come with the voice in a header of `POST /v1/speech`.

Without its drawings an orb is the brush face it was before: his eyes, mouth and horns from `assets/faces`
on a dark disc with a ring in the state's colour (`Orb.acts`). The desktop shows it only until the files are
read. `diablo-act` still draws that face, with a look per clause from `voice/eyes.py`.

### The clock

The clock is the playback's own. His voice plays in the ears' process on one PipeWire stream
(`voice/playback.py`), whose callback knows when each buffer's first sample reaches the
speakers, device latency included. The track's `start` is the moment the first sample is heard,
the talking face comes on at that moment and goes off when the last sample (or a cut) has been
heard, so it rests in the gap between his first line and the answer that follows the work.
The stream opens when a reply starts fetching, so a sleeping sink wakes during the fetch, and
closes a few seconds after the last clip. If it cannot open, the clip plays through pw-play and
`mouth_latency_ms` (default 60) stands in for the start delay.

The orb steps the track once per drawn frame (`FrameAnimation`), and moves it by the delay saved
in `~/.config/diablo/lipsync.json` (`{"delay_ms": n}`, positive is later, kept per box): what is
left after the playback clock (the screen, the compositor, what reads as in step) is tuned by eye.
`diablo-ears mouth` opens the tuner (`presence/tuner.qml`), as does "Tune the mouth" in Settings:
his face, big, saying one line over and over on the same voice stream, a slider, left and right
for 10 ms, Shift for 50, Enter saves, Esc leaves. `diablo-ears mouth show` and `set MS` read and
write the same file. The reference for "in step" is `diablo-act` on the same audio: a screen
recording of the orb should match its video. On the desktop box the orb lands about 27 ms behind it
with no delay.

`.venv-voice/bin/python tests/live_tts_sync.py` checks it live: it speaks four short replies
(one line, a first line and an answer 2.5 s later, one cut off) while recording the default
sink's monitor, and fails when the face or the mouth is more than 50 ms off the sound.

The moments come from `voice/feedback.py`, the same calls that play the ok, low and back
sounds. Hovering the face says the state in words.

## The live line, the receipt and Needs you

While a turn of his runs, a small quiet line under the pill says what he is doing now and for
how long: "Reading your mail · 40 s" (`LiveLine.qml`). `busy.py` turns the hub's step words into
the line (`live_text`) and keeps, per turn, when its words last changed, which is when the step
began, so the time counts the step and not the whole turn. It follows the newest turn that is
not queued and is gone as soon as no turn runs. The pill itself keeps to his state, such as
thinking or working. Both stay within the width of his face's column, so a long step wraps.

When the owner speaks or types to him while a turn of the same conversation is already running, the
line shows "Got it, after this step" for five seconds, so he knows he was heard (`turns_line`
marks the turn that came in behind another one from him, never a watcher's, a schedule's or a
background run's). The line then goes back to the running step.

What the owner is saying shows word by word while he says it, in the same bubble a reply is shown in
(`Card.qml` and `Captions.qml`), headed "You" in the listening colour. It takes its place in the
conversation in the order things were said (`captions.js`, `mine` and `among`), wraps, stops growing at the
reply's height and then scrolls with the newest words in view. The full transcription takes its
place in the same bubble, with readings over any kanji, and stands for 3.5 s. The words are typed in, and when the
ears fix an earlier word on a later pass only that word is typed over where it stands, one caret left to right, its last
letters flickering before they settle; the words around it are not touched (`typeover.js`, `Captions.qml`). Words alone never raise
him. With History floating open in the central card the words are its newest row instead, which
becomes the stored line once it is in the history; on its other pages the bubble stands beside it.
`busy.py` passes the hub's `live_words` on as its `words` line.

A small blue count on his disc says how much waits on the owner: the hub's own list of what it will ask
him aloud (`GET /v1/needs` and the `needs` event, docs/proactive.md, What waits on him), as `busy.py`'s
`needs` line (`NeedsYou.qml`). It only shows while he is up and never raises him on its own.
Hovering it lists each ask by name with its question; the count and the list take the pointer,
and he holds still once the pointer is on them. Unlike a card, heading towards the count does not
hold him, since it sits beside the cursor and every ordinary move goes that way: a quick flick
lands on it.
`python3 -m pytest tests/test_presence.py` checks the line, the receipt and the count, and
`node --test tests/presence/busy.test.mjs` the times.

## Cards

A card stays its `ttl` (10 s, a spoken reply as long as it takes to read), longer while the
pointer is on it, and a click puts it away. Quick answers (`voice/quick.py`) make one with no
model: the time (local), the weather at home (Open-Meteo, about 80 ms) and the next bus
(Rejseplanen, about 180 ms). Home and the stop come from `~/.config/diablo/config.toml`
(`home_name`, `home_lat`, `home_lon`, `bus_stop_id`, `bus_stop_name`, `bus_line`, `bus_toward`);
the hub settings `bus.stop_id`, `bus.line` and `bus.toward` override the stop. Without them
those questions go to the hub. Every spoken reply is shown too.

A reply he says aloud is read along with his voice. The ears put its card up `voiced`
(`presence.show_reply`), and the card stays away until his first line is heard. Each line then
comes in just before he starts saying it (`lead`, 0.3 s), the line he is saying is in focus at
`Style.read` (23 px) with the lines before it dimmed above, and a green mark under the word he
is saying moves word by word, gliding along a row and jumping to the next. Lines past what the
card can hold scroll, following the newest line until the wheel takes over (`WheelStep.qml`).
Enlarged, the central card reads along the same way at 30 px.
A word wider than the line, a long link or path, is cut into pieces that each fit
(`captions.js`, `pieces`), so it breaks across rows and the card grows taller instead of the
text running past its edge; the mark holds its first piece and the rest is underlined where it
lies. The other body and caption texts in a card and the central card wrap with `Text.Wrap`,
which breaks inside a word only when the word alone is wider than the line; a card's title and
big figure stay on one line and elide, and diagram labels that shrink to fit keep whole words.

Japanese has no spaces, so a line with any in it is cut into the words it is said in, each with the particles
and endings that lean on it: 朝、 窓を 開けると、. Sudachi finds them (`hub/furigana.py`, `phrases`),
`morae.cut` does it for a whole line, where every other word stays cut at its spaces, and the line carries them as
`parts`, one for each entry of `words`. The mark counts those, over kanji with their readings too
(`furigana.js`, `layout`).

The times are the playback's own. `voice/captions.py` takes every clip the moment its first
sample is heard (`playback.Clip.heard_wall`, device latency included, or the pw-play start delay
`mouth_latency_ms`), splits it into sentences and adds them to the card as `said`:
`[{text, at, words: [[start, end], ...]}]`, `at` on the wall clock and the words in seconds from
it. Sentences that are fetched and played one by one as a reply streams each arrive as their clip
starts. The card plays them against the wall clock less the saved lipsync delay, the same clock
as his mouth (`presence/captions.js`, `node --test tests/presence/captions.test.mjs`). The word
times come from the clip itself when the mouth aligner measured it, else from the speech
service's own word timestamps (mapped onto the shown words past the pronunciation table, and letter by letter
where there is Japanese, which the service cuts into other words), else from the clip's length spread over its words. A cut drops the lines he
never started and stops the mark (`until`); a reply nothing could say (deaf, muted, no speech
came back) shows its whole text at once, and so does a voiced card with no line after 6 s.
`scripts/presence-shots.sh card-captions panel-captions` draws both mid-sentence, and
`card-captions-link` and `panel-captions-link` draw them saying a link wider than the line.

### The practice card

Language practice keeps one card up (presence/PracticeCard.qml, kind `practice`) that changes with each question.
Its title is the language practised, from its profile (`language.name` in `GET /v1/coach`), and stays in neutral
grey: the one colour along the card's top is a band in the colour of the word it asks about, green, yellow or red,
or the dim neutral of a word he has not met (`Style.fresh`, #868b92). On top stands the question as it was asked,
the line large, the colour of its word by dot and name (presence/WordColour.qml), and a pip for each question of
the session (`session.results`, `session.size`): green right, yellow with help, red missed, a ring for the one asked
now and faint rings for the ones still to come; hovering a pip names it ("Question 4: With help"). A long session
shows its newest pips and counts the rest (+12). Until the hub sends the results the card shows how many were right
out of how many were asked, as before.

The line keeps its full size (`Style.display`) when it fits on one row and steps down once otherwise, and it breaks
only between its words: voice/presence.py cuts it the way the read-along captions are cut (`cut_words`, voice/morae.py)
and sends them as `parts`. With readings over it the laid out text holds each word together (`furigana.js`,
`layout` with `whole`); without, a word joiner (U+2060) between the characters of a word keeps Qt's own wrapping
from breaking inside it (`joined`). Its pitch accent stands beside it as a staircase of kana, or below when it does
not fit (presence/PitchSteps.qml), and since the staircase spells the reading the line then has no furigana.

Every Japanese word on the card wears the colour he has it in, kanji, furigana and ending alike: grey for one he was
never asked, then red, yellow and green. The hub paints each text (`hub/parts/practice/paint.py`, `paint` and `asked` of
the item, `paint`, `understood_paint` and `card` of `was`) and says nothing where a colour would answer the question. `Ruby.qml`
takes such a drawing as `paint`, and `practice.js` (`painted`) uses it only on the very text it was made of.

The line he answered last is followed by what its word teaches (presence/WordLesson.qml, `was.card`): the word with its
meaning when the line held more than it, what to remember it by when he missed it, and its checked examples, two for a word he
met for the first time and one otherwise, the rest on a click on their count. The word and each example play at two
speeds (presence/Clips.qml, `GET /v1/coach/say`). `card-ruby-practice-taught` and `card-ruby-practice-examples` draw both.

Under it come his words (presence/Said.qml): live while he talks, kept to their last two lines so the card does not
swell, then whole as they were heard, with what they were understood as when that is something else and how it went.
They stay there through the thinking and the reply, until he says the next thing. Under a rule stands the line he
answered last: his words, right or not, a chip with the colour the word had (`was.before`) and the one it has now
(Yellow → Green) when it moved, else its colour, the line with reading and meaning, the word it was for, and the
small words in it he is still learning. Nothing above the rule tells the answer. The card goes when practice ends
or pauses.

When he is asked to say a line again, presence/ToneGraph.qml takes the place of the staircase: his voice over the steps, kana by
kana, the ones that went wrong marked, and a bar under each for how long he held it when that was what was off. What came of the
second try stands under the rule, over the first one in grey. docs/pronunciation.md, The drawing. Its key is two buttons:
his voice plays his try (`GET /v1/coach/take/{tone.take}`) and the target plays the model line (`GET
/v1/coach/model/{tone.model}`), named for the language's pitch standard ("Tokyo target") or plain Target when it has
none. A click on a kana plays that one mora (`?mora=i`, counted across the phrases), the target's and then his.
presence/Coach.qml holds the hub's view of the session for the card and hands what to play to the shell, which
fetches the wavs with `curl` (the token in the environment, never the command line) and plays them with `pw-play`.

Everything the card says is in `presence/practice.js` (`WORDS`), with its logic (`node --test
tests/presence/practice.test.mjs`). The fields from the hub are all optional: without `results`, `size`, `language`,
`was.before` or `tone.take` the card is the one it was. The ears may send them with the question; what they do not
send the card reads from `GET /v1/coach` once the hub's open question is the card's.

`python3 presence/preview/render.py OUT card-ruby-practice-wrap card-ruby-practice-wrap-pitch card-ruby-practice-moved-hover
card-ruby-practice-pip-hover card-ruby-practice-talking-long card-ruby-practice-tone-play card-ruby-practice-kana-hover`
draws the new states against `preview/rubyhub.py`; a scene's `hover: [x, y]` moves the pointer there before the shot.

Outside practice his words have a card of their own beside the orb. It stays for as long as his turn runs and the reply
to it is up, and 8 s more, also when nothing came of them.

### Furigana over kanji

Any kanji in a card, the central card's Now view, the read-along captions or a History row gets
its hiragana reading drawn small above it. The hub reads them on `POST /v1/furigana` (`{texts}`
in, per text `[base, reading]` pairs in the order the bases occur). `Furigana.qml`, one for the
whole presence, asks for every text with a kanji in it that shows up within 50 ms in one request
(at most 40 texts), keeps each answer for as long as the presence runs, and leaves the hub alone
for 10 minutes when it has no reader or is too old to know the path (404), and for 30 s when it
cannot be reached. A text waits 250 ms after it last changed before it is asked about, so one
still growing is asked once. Kana-only and English text is never sent.

Qt's rich text has no ruby, so `Ruby.qml` lays a text with readings out by hand: rows of pieces
that wrap at its width, a word of Latin text or one Japanese character each, with a ruby base
kept whole, the punctuation that may not start a row held to the piece before it and an opening
bracket to the piece after. Every row of such a text keeps room for a reading, so its lines stay
evenly spaced; a text with no readings, and every text until they arrive, is the same plain
`Text` as before. The reading is 55% of the text's size, in its colour at lower emphasis, and a
reading wider than its base may reach over the plain text on both sides of it before the base
is spaced out. History's replies keep their Markdown: headings, lists, quotes, code, bold,
italic and links (clickable) carry over into the laid out text; a search still shows the plain
lit text. The lining up and the wrapping are pure (`presence/furigana.js`,
`node --test tests/presence/furigana.test.mjs`). `scripts/presence-shots.sh card-ruby
card-ruby-captions panel-now-ruby panel-history-ruby` draws them against `preview/rubyhub.py`,
a stand-in hub that reads kanji from a fixed word list.

His practice words in a reply carry a thin line under them in their learned colour, green, yellow or red (a new
word has none), and hovering one shows its meaning: on a reply card, in its read-along captions, in the central
card's Now view and in History's replies. `Furigana.qml` reads them from `GET /v1/coach/words` when a text first
wants them, again at most every two minutes, and at once after an answer moved a colour; `practice.js`, `known`,
keeps the ones with a colour, longest first, and leaves out a lone kana. The match is by how a word is written, so
a verb in another form than his list has it is not marked. `card-ruby-words` draws it.

Cards and the central card read at desk distance on the 5120 by 1440 monitor: body text is
`Style.body` (18 px), captions `Style.caption` (15 px), a card's big figure `Style.display`
(40 px), and a card is `Style.cardWidth` (400 px) wide. The orb's pill, the live line and the
Needs you count keep the smaller `Style.small` and `Style.normal`.

Cost, measured on the desktop box: a second Quickshell instance idles at about 95 MB and 0% CPU.

## A take, acted out

"Diablo, animate me" (or "Diablo act", "act this out") records the owner: "Sir, wait for the beep",
a beep, and every piece he says is kept until a pause and "I'm done", "dictation done" or
"recording finished". A second beep, he says the last word heard, and the end phrase is cut
from the audio where the aligner finds it. The take renders on a thread (`voice/act.py`, the same
as `diablo-act`) into `~/Videos/diablo/`, and a card beside the cursor plays it once with its
sound. Click the video to play it again; **Copy** puts the file on the clipboard as a URI list,
so a chat pastes it as a video; **Save** asks where to put a copy; **Open** opens it.


## Showing things on request

The brain shows things here from any channel with the `show_on_screen` tool
(`hub/parts/desktop/screentools.py`): a title, a big figure, lines, or a whole HTML page, small or large. It
posts to `POST /v1/screen` (hub token only), which goes out as a `screen` event. `busy.py`, the
same process that follows the hub's turns, writes a small one into `presence.json` beside the
ears' own cards and a large one into `panel.json`, which opens the central card on Now. An HTML
page is saved under `pages/` in the state dir, the newest 20 kept, and the card carries its path.
"Enlarge this" then moves a small one into the central card like any other.

### Code, and commands he runs with a click

`code` on `show_on_screen` is a list of blocks, `{language, code, cwd, run}` (`CodeBlock.qml`). They
are coloured in his terminal's own colours and font: `presence/terminal.py palette` reads foot's
config, includes followed, at the start and every 5 s while code is on screen, so a theme change
reaches the cards. `code.js` splits the code into coloured pieces
(`node --test tests/presence/code.test.mjs`). More than 10 lines or 400 characters opens the central
card, where it scrolls.

A shell block with `run` true has its folder, Execute and an icon button above it. Only
`show_on_screen` sets `run`; code in lines or an HTML page never gets a button, and a turn from a
locked screen may not put one up. Both buttons ignore clicks for the first 0.8 s.

- **Execute** runs the block and shows its output under it as it arrives (`terminal.py run`), ANSI
  colours in his palette, with Running, Done, Failed or Stopped above it. While it runs the button is
  Stop, which ends everything the command started. The output follows its newest line until the wheel
  takes over and keeps the last 2000 rows.
- **The icon** runs it in a new foot window and leaves a prompt there (`terminal.py open`).

In the card a command writes to a terminal but has no keyboard and no controlling one, so a password
prompt fails at once. A program that takes the whole screen or the keyboard (an editor, a pager) is
stopped, the state says Needs a terminal, and the icon gets a ring.

The runs live in `Commands.qml`, not in the cards: a card stays up while its command runs and two
minutes after, and one that is closed or replaced in the central card while it runs moves beside the
orb. Commands run in a systemd scope of their own, outside the orb's memory cap.

The code is one argument the whole way to the block's own shell (bash when it names none), with
the environment his login shell sets up, so nothing expands it before. The hub refuses a command with
invisible or control characters, so what he reads is what runs. Nothing starts unless the hub's lock
probe, run locally, says the screen is unlocked. `python3 -m pytest tests/test_terminal.py` checks it.

## Pointing at the real screen

"Where is the export button?", "show me how to export this" and "explain this" get marks drawn
over the real screen while he talks: a ring round the control, an arrow to it from beside the orb,
an underline under the sentence that matters. The brain calls `point_on_screen` (hub/parts/desktop/screentools.py,
hub/parts/desktop/pointing.py) once per answer with beats in order, each a short line he then says and the marks
that go with it.

A mark points at the visible words of a control or a line of text (`target: {text, window, near}`,
`window` front by default) or at a box in global logical pixels, as `hyprctl` reports them. The hub
finds the words on the desktop with `python -m voice.hands find-text`, one ssh per target to
`desktop.host` (else `lock.host`), all of a call's lookups at once, and the same words once. Each
beat goes to `POST /v1/screen/marks` as soon as its own targets are found, so the first marks show
while later ones are still being looked up. A target that is not found drops its mark, and the
tool's answer names it so he can say so. busy.py writes the beats into `marks.json`, one show at a
time: a beat of the same show joins it, a new show replaces it, and `{"clear": true}` takes it down.

The overlay is `Pointing.qml`: one transparent layer per monitor (namespace `diablo-marks`, the
overlay layer) with an empty input region, so it never takes a click, a hover or the keyboard, and
it is only mapped while marks are up. `Marks.qml` draws them: `ring` (an ellipse drawn on like a pen
stroke, a little past where it started), `underline`, `arrow` (from the orb's rim when he is on the
same monitor, else from the cursor, else from a spot towards the middle of the monitor, curving in
and stopping at the ring's edge), `label` (beside the ring, on the side away from an arrow),
`spotlight` (dims the monitor except the box), `highlight` (a marker swipe), `num` (step n on the
top left corner) and `check` and `cross`. The marks of a beat come in one after another, 140 ms
apart, and each beat fades as the next one starts. The geometry and the timing are pure functions in
`presence/marks.js`; `node --test tests/presence/marks.test.mjs` checks them.

A beat lasts as long as its line takes to say: its characters at `marks_cps` a second (15 unless
`~/.config/diablo/config.toml` says otherwise), at least 1.8 s and at most 20 s. A beat that has
not arrived when the last one is done keeps the last marks up for 20 s. After the last beat the
marks stay 12 s, then fade. `caption: true` on a beat also shows its line on screen, under the
ring; nothing else is written there unless the brain asks for a `label`. Marks never show on a
locked screen: the lock surface covers every layer, and `point_on_screen` is not on the locked
mode allowlist, since it reads what is on screen.

### Walkthroughs

A beat with `wait: "click"` is a step he has to do. A Wayland client cannot see clicks in other
windows, so the overlay does the honest thing: it asks Hyprland where the pointer is ten times a
second (the same socket request the orb uses, running only while such a step is up) and takes the
step as done once the pointer has been inside the step's box and left it again, or after 60 s. A
pointer that only passes over the box counts as well. The beats after the first waiting one are
sent with their words unresolved (`lazy`), because the screen changes as he goes: when one is due,
presence looks its words up on the screen as it is then, with `python -m hub.parts.desktop.pointing resolve` from
the voice venv on the desktop, and shows it once found (or without the marks it could not find
after 12 s).

`scripts/presence-shots.sh marks-all marks-spotlight marks-steps` draws every kind over a made-up
document window.

## Drawing diagrams

"Make a diagram of how the Linux kernel runs a program" is drawn on the real screen piece by piece
while he talks, the way a teacher draws on a whiteboard, instead of a page in a card. The brain
calls `draw_diagram` (hub/parts/desktop/screentools.py) once with a title and 3 to 6 beats, each a line he then
says and the nodes (`{id, label, shape}`, box, round or diamond) and edges (`{from, to, label}`)
that line is about. At most 8 beats, 14 nodes, 20 edges, labels of 28 characters.

hub/parts/desktop/diagram.py lays the whole drawing out before the first beat goes, so earlier pieces never
move: each node is ranked by the longest path to it from a source (edges that close a cycle are
left out of the ranking), ordered within its rank by first appearance, and every rank is centered.
Ranks run down the screen, or across with `direction: "right"`; a rank too wide for the region
wraps onto a second row, and everything scales down together when it still does not fit. The
region is 70% of the focused monitor, centered, read from `diablo-hands front` (its `screen`) on
the desktop the way pointing reaches it, else a 1920 by 1080 monitor at the origin. Edges come out
as points on the two nodes' borders with a control point, bent only as far as it takes to miss
the boxes in between.

Each beat goes to `POST /v1/screen/marks` at once, with `keep: true` and `linger: 45`. The overlay
paces them like pointing beats, by how long each line takes to say, and a `keep` beat adds its
pieces to the earlier beats of the same show instead of fading them, so only the new pieces
animate: a `node` (a rounded box, pill or diamond whose ember outline is drawn on like a pen
stroke, then its dark fill and label), an `edge` (an ember line drawn along its curve, the head
last, a small label at its middle) and a `title` (written left to right in a dark pill above the
region). The drawing stays 45 s after the last beat; the next drawing or pointing show replaces
it, and `point_on_screen` with clear or sending him away (voice/ears.py `dismiss`) takes it down.
Without `keep` a beat behaves exactly as before, and point_on_screen never carries diagram pieces.

`scripts/presence-shots.sh diagram-early diagram-last` draws the kernel sample from
`diagram.SAMPLE` over the made-up document window, after two beats and after all five.

## Choices drawn as cards

A question asked with `ask_user` on a turn from his desk (spoken at his desk, or sent from the
desktop app there) still goes to every app, Telegram and the spoken turn as before, and its options also come
up over the real screen in the hand-drawn look of a diagram. hub/parts/desktop/choices.py listens to every
question change in the hub: a pending question whose asking turn came from the desk is laid out on
the focused
monitor, read from `diablo-hands front` like `draw_diagram`, and sent as one marks show with
`keep`. The question comes first as a `title` (its header when the question runs past 60
characters), then one `choice` piece per option, each its own beat whose line is "One, <label>.",
so the cards come in one by one as the options are read out. The title's own line is just the
title, so on a typed turn the first card is not held back by a long question.

A question the hub asks him at his desk by itself (docs/proactive.md, What waits on him) gets the same
cards each time it is asked, wherever the turn behind it came from.

The MCP server sends the origin of its own turn (its turn file) with `ask_user`, and the hub keeps it
on the question. Only the desktop app, or a turn spoken on the lock host, counts as the desk; ears on
another box or an unknown origin draw nothing. Reading the monitor is an ssh round trip, so the
question is marked in flight before it starts: an answer or a newer question in the meantime means
the old cards are never sent, and every beat is checked before any of them goes out.

A `choice` is a card: a dark fill inside an ember outline drawn on like a pen stroke, its number in
a hand-drawn ring, the label in the hand font and the description under it. The recommended option
gets a heavier outline, a second outline around it, and a `Recommended` tag on its top edge. Cards
sit in one row while each keeps 300 px, else in two columns, centered in 70% of the monitor, all as
tall as the longest description needs. They linger 120 s after the last beat, and come down at
once when the question is settled in any way: an option picked in any app, an answer in his own
words, cancel_question, a newer ask_user, or expiry. A line from him that does not answer the
question leaves them up: hub/answering.py judges every line he says or types while a question is
open (rules for a number, a label, "give me a moment" or "what does option two mean?", then
Jev within `questions.judge_timeout`, 2.5 s, for the rest; a pick he is not sure of is never taken, and one that approves, buys, merges or sends needs him surer still). A pick or a real answer
in his own words is recorded on the question; a defer, a question about the options, another
subject, or a line he was not sure of keeps the question open, and the brain's turn says so. Every beat carries the question and its conversation in its screen item's
`source`, so the hub finds the cards by question in the screen store, even after a restart or
after on_screen drew them again; the brain never has to hide them by hand.

`scripts/presence-shots.sh choices-early choices-all choices-four` draws `choices.SAMPLE` over the
made-up document window: the title and first card, all three, and a four card variant.

## Timed visuals

Anything else that builds up on the screen, cards, numbered steps, a bar chart, short labels and
the arrows between them, is one JSON document the brain writes in one `show_timeline` call: the
items in order, each with its start time in milliseconds. The hub checks it, lays it out on the
focused monitor and sends it as one marks beat; every piece carries its own `at`, and `Marks.qml`
starts drawing each one at that moment. Cards and steps are drawn as `choice` cards (a step with
its number), bars as `bar` and labels as `note`. The schema, the defaults, what is refused and a
worked example are in docs/timeline.md. `scripts/presence-shots.sh timeline-early timeline-mid
timeline-all` draws the example at three moments.

## What he has on screen

Everything he draws or shows here gets a number in the hub's on-screen store (hub/parts/desktop/onscreen.py,
docs/api.md "What he has on screen"): a diagram, a timeline, the choice cards, pointing, a card
beside the orb, a card in the central card. The store sees every `screen` event on its way out,
so nothing has to remember to write to it, and it keeps each one after it fades: its kind, title,
when it went up, whether it is up now, the beats or card that draw it again and the arguments it
was made from. It works out when a drawing fades the same way the overlay paces it, so "what is on
my screen" agrees with the screen without the desktop reporting back.

The brain reaches it with the `on_screen` tool: `list` what is up, `history` the last 20, `get`
one in full, `show` one again ("put the diagram back", "the choice from before"), `hide` one
("take that down"), `clear` everything, and `edit` one with a whole new source, which is laid out
again and redrawn at once, a card in place. Every turn's bracket carries `[on his screen from you
now: ...]` while anything is up, and every drawing tool answers with its number. A drawing shown
again comes back whole at once, each piece a moment after the one before, and fades after 120 s
unless the brain asks for longer.

busy.py keeps the store's view in `onscreen.json` in the state dir (`{indicator, items: [...],
at}`, every payload included), from each `onscreen` event and each recheck. Every marks beat and
card carries its `item` (`{id, kind, title}`), and a `drop` event takes one card down.

**Label drawings and cards**, in Settings under On screen (hub setting `screen.indicator`, off by
default, and `on_screen` `indicator`), puts a thin ember outline round each drawing with its kind
and number on the top edge ("Diagram 12", `DrawnOutline.qml`), and the same label on the top
edge of a card and above the central card's Now card (`DrawnTag.qml`). The outline is the box
round every piece the show has drawn so far (`Mk.bounds`), so it grows as the drawing does.
`scripts/presence-shots.sh diagram-labelled` draws a labelled diagram and card.

## Lists in the central card

A list or checklist comes as `sections` (`[{title, items: [{text, done}]}]`, at most 160 items;
the hub cleans it in `screen_sections`) and always opens in the central card, never as an HTML
page. `ListGrid.qml` draws every section as a block and the blocks in columns of 340 px (as wide as
fits, up to 460, in a window), read down each column in order. `Place.listFit` picks the layout: the card's usual size in as many
columns as its usual width holds, then wider, then taller, up to `Place.panelRoom` (86% of the
monitor, at most 2100 by 1240). Whole sections stay together while that fits; past it a section
breaks between items and its heading starts the rest in the next column, unless the list scrolls
either way and breaking saves little. Only a list longer than
that scrolls, through `WheelStep.qml` and the arrow, page, Home and End keys. Clicking an item
ticks it, and `shell.qml` keeps the tick in `panel.json`. The blocks are measured out of sight at
the column's width first, so long items that wrap still balance.

### Colours

Every section takes an accent from `Style.qml` (`accents`: blue, orange, green, purple, yellow,
pink, in turn) for its heading, its boxes, the bar that fills as items are ticked and a tint of its
surface. A card without sections takes one from its title for the title, the figure and its lines,
always the same one for the same title. The speakers' own purple and pink are not in the list.
`color` on `show_on_screen`, on the card and on each section, picks one by name
(`hub/parts/desktop/onscreen.py` `COLORS`); anything else is ignored. `node --test
tests/presence/colour.test.mjs` checks the contrast of every accent on its own surface.

## HTML pages in a card

A card or the central card can hold a whole HTML page (`page` on the card, a file under
`pages/`). Quickshell cannot host Qt WebEngine (it crashes on start), so the page lives in its
own small GTK process, `webcard.py`: a layer-shell window with WebKit in it, started with the
first page and kept. It sits on the top layer, one under the overlay layer that holds the orb, his
cards and every other mark presence draws, so the orb is always above a page. Where a page shows,
the card or the central card cuts that spot out of its own drawing (`covered` on `Card.pageSlot`
and `Panel.pageArea`, set by `WebPage.cover` in `shell.qml`) so the page shows through, and the
orb layer's input mask subtracts the same spot so clicks and scrolls reach the page. As a window
the central card needs no cut-out, since the view is above any window anyway. A fullscreen window
is above the top layer, so a page in a floating card is hidden by one. A page in a small card beside one in the central card gets a second one. `shell.qml` keeps a spot free for the page (`Card.pageSlot`, 190 px under
the title; `Panel.pageArea`, below the text in Now) and, once the card has finished growing,
writes one JSON line to the web view's stdin with the page and that spot in the monitor's
coordinates. It moves with the orb and hides when the card goes.

The page is a file, or `artifact:<id>` for something he keeps (docs/artifacts.md). `artifactpage.py` gets that one from the hub
off the main thread, always at its newest version, and `stamp` in the line goes up when the hub's `artifact` event names
it (`busy.py`) or the hub is back, so an update is drawn over the old version and a pin or a new title leaves the page alone. What cannot be loaded becomes a page with one line saying why. Should the
web view itself not run, the central card says so in the page's place after 1.5 s, and the shell starts it again at most every 10 s.
An artifact and a page drawn into a chat never leave for another address: a link he clicks opens in the browser.

Pages load as a string with no base URL, so they reach no local file; scripts, WebGL and https
resources work, links open in the browser, and new windows are refused. Two things keep the
layer surface from ever mapping on Hyprland, so the view avoids them: a GTK CSS provider and a
fade in from opacity 0. A page that styles nothing itself gets tables, lists and rules in the cards'
accents (`LOOK`); any rule of its own wins. `webcard.py --snapshot PAGE OUT.png` renders a page once, to check it.
