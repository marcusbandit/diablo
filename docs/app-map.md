# App map

Every screen in Diablo's app (phone and browser, one Expo codebase in `app/`) and what it is for.
A new feature gets a place here in the same PR that builds it. Adding a room is one line. The
map describes the app; it never blocks an idea, and when it gets crowded we sort it on purpose.

The same screens run on an iPhone, without the ones about what only Android lets an app do: Voice,
Assistant setup, Over any app, Health, Google Health, Trips, Bedtime, Hooks and Update. docs/iphone.md has
the list, the build and the way onto a real iPhone.

The native Android app in `native/` has its own, shorter list of pages: docs/native.md.

The approved pictures live in `docs/app/design/`. Plan and history: #91.

## The three jobs

The app exists to do three things, in this order.

1. **Needs you**: questions, approvals and decisions Diablo is waiting on.
2. **Talk**: one conversation with him.
3. **Work**: what he is doing now and what he finished.

Everything else is a room.

## Screens

| Screen | For | Reached from |
|---|---|---|
| Home | On a phone, the conversation itself, the way chat apps open (#257): a slim top bar with the menu, his name with the live line, the listening pill (one tap turns the phone's ears for his names on or off; filled while they hear, hollow when off, ringed in attention when on but stopped, read back from the ears every 1.5 s) and his face; above the field, an update, Claude's sign-in, a pairing to confirm and a pill with how many asks need you. Split, the left half is the overview, the camera and the listening pill in its header, an update or what the last one changed on top: the first asks answered in place, then a panel per room at a glance: Reminders (the soonest large with a live countdown, two more under it), Groceries (how many to buy, the first three), Work (what waits on you first, then what runs, and how many finished) and Next trip (the nearest flight as a small boarding pass, only when there is one) and Usage (today's cost and the limit closest to its end), then the rest of the sections and Settings. | App start, back from anywhere |
| Drawer | On a phone, the menu or a swipe to the right: who he is and what he is doing, then one row a section, each with its icon and what it holds right now: Needs you with its count, Reminders, Work, Next trip and Usage with today's cost; under a hairline Groceries, Meals, Workout, Japanese with how many of his words are red and yellow, each count in its own colour (`/v1/coach/words`), and Calendar; and What I know and Settings fixed at the bottom. Taste opens from Meals, the room camera from the bar on Home and Voice cues is in Settings, Voice. Back, a swipe back or a tap on the page closes it. | The menu on Home |
| Voice | Full screen, four dots: still while he rests, stretching with your voice in blue while he listens, hopping in orange while he thinks, stretching with his voice in green while he speaks. What he heard under them, then his reply from its first words on, growing as it comes and followed to its end unless he scrolls up. He listens again by himself after each reply; the mic button sends at once or listens again, the speaker button beside it moves his voice between the loudspeaker (green, how it starts) and the earpiece, also while he speaks, and is kept on the phone (headphones, wired or Bluetooth, win over both, and the listening chime follows it), the text only button between them shows replies without saying them, the cross or back ends it. With text only on, the reply stays there to read and he listens again after a reading's time. The same talk loop as the assistant, in his own voice from the hub. | The voice button in any composer while it is empty |
| Welcome | First launch: what he does, voice, the drawer, then pairing with a typed code or a pasted pairing link. Every step can wait; Settings, App, Show introduction opens it again with a close button. | First launch, Settings |
| Work | Every task card in four groups, counted in the line over the title. Needs you: an orange outlined card each with the question large and its answers as full rows; a short one is answered with a tap, the rest open One ask. Running: a turning mark, the current step and how long, queued ones under it, and a card he just answered until it carries on. An answer the hub refused puts its card back under Needs you with Send again. Failed and Done, newest first, with how it went, when, and Put away. A tap on a row opens a shortened title or text. From 800 dp the ended groups stand beside the open ones. With the hub away a line says so and the running times stand still. | The drawer, the overview's Work panel |
| Talk | The conversation: his words on the canvas with Markdown, steps and blocks, the Japanese words that are in his practice list underlined in their learned colour (a faint wash of it on Android, which cannot colour an underline), and a tap on any Japanese word opens a small card with its reading, its pitch, Show meaning, which uncovers the English of its examples too, and a button that says it: the word's own recording with Slower beside it where practice has one, else the current persona's voice. Under them stand its example sentences, each with Play and Slower; they are asked of the hub at every opening and whenever practice moves, and never kept, so none answers the open question. A word of his shows its colour and, for yellow and red, its day bars, and a word that is not has Add to practice (`POST /v1/coach/words/add`), yours in a soft grey bubble, an ask in an orange outline. While he works a bubble at the end says what he is doing right now, and his words take its place as he writes them (see Replies while they are written). The steps of a reply are one line under his name, and a tap opens them with what he said on the way. Messages group the way Discord does: a header with the name and the time of the group's first message, a new one when the sender changes, at a reply, and seven minutes after the group began. A thin line with the date opens each day. A red line marked New sits above the first message that came while he was not looking, on one row with the date when a day starts there; it goes when he sends something, leaves the chat with everything read, or reads it on another device. "Got it, after this step." under a line sent meanwhile. He can send at any time, with no connection too: a line of his is faded until the hub has it, says Waiting for connection or Queued when that takes more than a moment, and has Remove beside it. One that cannot go is outlined and says Not sent, with Try again and Remove. One rounded composer, a single row while the text fits one line: the plus, the field, a dot for who answers, the mic, and voice while empty or Send once there is something to send. Before the text would wrap, or with a line break in it, the text moves above that row at full width and the dot widens to show the name, Diablo, Milim or Automatic; it scrolls past six lines. Enter on a phone makes a new line. The plus also turns Read replies aloud on and off; while on, a speaker stands beside the mic, and it stops the reply being read. The plus opens the camera, or attaches photos and files, up to 8 of 20 MB, in a row above the field until sent and in your bubble after. Words and files not sent yet wait in their conversation, on the phone also after the app was closed. A drag to the right on a line, or Reply in the menu a long press opens (with Copy), quotes it above the field, the cross or back takes it away; the sent bubble shows the quote, and a tap on it scrolls to the original and marks it. | Home on a phone, the right half when split |
| On the phone | A conversation Diablo has with somebody else while it goes on, a call or a meeting (`GET /v1/dialogues/live`): who it is with and how long it has lasted, theirs on the left, Diablo's on the right, the lines you typed outlined and marked Your words, notes between them, and what is being said right now, paler, at the end. It stays at the newest line until you scroll up; an arrow goes back down. While it rings only who he is calling and the button to hang up are there. The field takes a line for Diablo to say word for word, and one button hangs up, or leaves a meeting. Over, it says so and Back leaves; what came of it arrives in Talk as his message. | The strip while a talk is live: on Home, in the drawer, on Work and, split, over Talk beside any page |
| Needs you | Every open ask, answered in place; a Done tab for history. | The drawer, the pill above the field, the overview |
| One ask | A question with its options lettered A, B, C and his pick marked, several picks with Send, his own words where they count. An approval shows what its yes does first (the hub's fields and the first lines of what will be sent), and Always under the options where the hub offers it. A waiting task's question answers through Talk. | Needs you, an ask's question, a chip of an ask that needs more than a tap |
| Said always | Every standing approval the hub keeps (what he said Always to), since when and how often it was used, each with Revoke. | Needs you's Done tab |
| Memory | What he knows, searched on the hub, by how sure he is: mentioned once, learned, confirmed, and what he let go folded at the end. Share sends it all as Markdown. | Tapping his face on any top bar, the drawer |
| One memory | His words for it, how he came to hold it, the lines it came from (each opens that line in Talk), and change, forget with a reason, that's right, or bring it back. | Memory |
| Settings | A short list of categories in two cards, everyday first: Voice (what his ears are doing), Phone, and Health and location (connected and when it last reported, or how many of the asks are allowed, opening Health directly), Meals (Scan products, on or off, when the hub has it); then Hub (Claude signed out, how long the hub has been away, or how busy it is) and App (the installed version). An update, when there is one, sits above them. Each category opens its own page, and back steps to the page before. Voice: Wake by name with what his ears are doing and a switch, Hold power for Diablo, Text only, Read replies aloud, and Voice cues. Phone: Google Maps trips, on or off, or the arrival time while a trip runs; Calls by name; Bedtime nudge, on or off. Hub: Claude's sign-in, then Hub status: how busy the hub's box was at the last check (`GET /v1/load`), with a line on why it can't be reached when it can't, when it last answered, what runs there and what Diablo started, and the last ten outages under Recent outages; the den's line uses the same snapshot when the hub is away. App: the installed version, Check for updates and Show introduction, then Debug: Audit hooks for all installed apps. | The drawer, the overview |
| Update | A newer build of the app, offered quietly above the rooms: its version, What changed since the installed one in a few one-liners, and Update and Later. Update downloads it from the hub with a progress bar and hands it to Android's installer; the first time, Android's "install unknown apps" yes comes first, opened in its own page and picked up on return. Later puts it away until the next launch. Only a build newer by version, and by the version code Android reads from the APK, signed with the same key, is ever installed. The first time a new version opens, a card titled What changed says the same lines once, with a cross to close it; the lines come from app/changes.json. | Above the field on Home, the overview, Settings |
| Health | Health Connect and location: what he can ask once Diablo may read them (sleep, heart, body, activity, food, the phone), then a card for each ask with its own button. Health Connect asks for every record type the phone offers in one go, plus reading while closed and the past; a partial yes is a yes, and the card says how many are allowed and offers the rest. Location asks while the app is open first, then all the time, so Diablo knows where the phone is without a poke. Missing Health Connect opens the Play Store; a no opens Health Connect's or the app's own settings page. Later leaves it. Once allowed, the app sends today's totals and every changed record to the hub on open and every quarter hour, for `health_status` and `health_query`, and the phone's battery, network, storage, location and the rest for `phone_status`. | Once by itself, on a launch after the assistant's; Settings, Health and location |
| Google Health | Meals both ways: his three latest meals as they will stand in Google Health, a card that asks for nutrition and water (with reading while closed and the past) and then counts what was sent and received, and a card with the taps Google Health itself needs and a button that opens it. The backfill starts with the yes. Later leaves it. | Once by itself, on a launch where no other introduction waits; Meals, Google Health |
| Trips | Notification access for Google Maps' navigation notification: his question (When do I arrive?), the answer and a trip card as he will see them, live once a trip runs, then Android's own page for the app with its labels (Allow notification access, then Allow), checked on return. Later leaves it. Once allowed, a running trip goes to the hub for `phone_trip` and `phone_status`, and the same listener keeps the phone's line open for `phone_command`. | Once by itself, on a launch after the assistant's and Health Connect's; Settings, Phone, Google Maps trips |
| Bedtime | Usage access for the bedtime nudge: Milim's notification as it lands after lights out, then Android's own page for the app with its labels (Diablo next, then Permit usage access), checked on return, then notification access the same way as Trips when it is missing, since that listener keeps the phone's line open at night. Later leaves it. Once allowed, the hub may ask which app is in front at night (`front`) and Milim's nudge arrives as a notification (`notify`). | Once by itself, on a launch after every other introduction; Settings, Phone, Bedtime nudge |
| Hooks | Settings, App, Debug: every installed app once, with its icon, its name and how many hooks it has (exported activities, services, receivers and providers with their intent filters, shortcuts and App Actions), searchable by app or hook. Share and Save export the JSON; each audit goes to the hub for `phone_hooks`. An app's page shows its hooks in full, each under a plain name the hub made once and keeps (`/v1/phone/hooks/names`), the raw name smaller under it, and Add to Diablo, which sends him that app's hooks as a file with a request to add it. | Settings, App, Audit hooks for all installed apps |
| Assistant setup | His ears, his names with the screen off, the assistant role, drawing over apps: each shown, opened in Android's own page, checked on return. | Once, the first time the hub knows the phone; the "Hold power for Diablo" chip above the field |
| Over any app | Holding power: his face floats over the app in front as a bubble at the side of the screen, the way Android's chat bubbles do, and listens first; that screen goes to the hub with the first line. Tap his face to talk (tap again while he listens to send what he heard), the T beside him to type. His reply shows in a card beside him and aloud in his own voice from the hub; the halo moves with your voice and with his. The card folds away once read and he stays. A reply that asks something keeps its card, and he listens for the answer once he has said it. Drag him anywhere and he settles at the nearer side; dragged, an X rises at the bottom centre, and let go over it he goes, quiet. Pulled back out first, he stays. A tap on the app reaches the app. Without drawing over apps he sits at the bottom of the screen instead and goes a beat after a command is answered. Pictures: `docs/app/design/assist.html`. | Holding power, the corner swipe |

## Rooms

A room exists once it is used. Each one is a page with the top bar (back, his face) and the
room's name in large type, and the one number that matters as the biggest thing on it.

| Room | For | Hub module |
|---|---|---|
| Workout | Up next from the plan with Start, a field that finds an exercise by name or by his own vague words (Diablo's pick with other readings, one tap to correct), the logger (last time, reps, sets, weight, how it felt), today's sessions, and under them the history by day, week or month with a step back: sets a day by muscle group, days trained, reps and training time, sets a week over twelve weeks, and the best set of any exercise picked from a row of tiles. A tap on a day opens it, back returns. Last, Diablo's answers in this page above its field. A line from here carries the page, the exercise and the field he is in. | `workout` |
| Groceries | Items to buy as the big number, adding with the field at the bottom, ticking in the shop and clearing the ticked rows, often bought chips from his own history, and what is at home marked used up or thrown away. | `groceries` |
| Meals | A Day, Week and Month switch with a step back. Every span opens with one line on the target that matters most. Day: every target beside what he ate, with what is to go, left or over and a shape for hit, over, short or still open; eaten against burned; that day's meals; and the fat loss card with the estimated pace, his waist and his sets. Week (the seven days up to today) and month: hit or missed per target, the average of the full days, and eaten against burned a day. A tap on a target opens why it is what it is, its source, the foods that gave the most and the numbers to change. A tap on Waist opens waist, weight and kilos to lose. A day without food is an empty slot, never a zero; today reads so far, and incomplete days say why, are hollow and are in no average. A tap on a day opens it, back returns. A meal from before nutrients has Estimate nutrients. The field at the bottom logs what he typed; words that are no food go to Milim instead, and the talk opens over the field on a phone and beside the page unfolded; the picture button picks a photo, the hub names each food on it with its weight and numbers, and a sheet lists them to correct (name, grams, remove, Add food) with the total before Log meal; the barcode button, there while product scanning is on, opens Scan. A tap on a logged meal opens the same sheet with Save and Remove. A meal from another app carries that app's name; one that may be the same as an entry logged here says Possible duplicate, and its sheet adds Keep both. The Google Health row opens its page. Every number is the hub's estimate but for scanned products (docs/meals.md). | `meals` |
| Scan | The camera, reading barcodes and QR codes, with a field for the number and buttons for a photo of the label; before the first scan it asks for the camera. A product shows its nutrients, takes an amount in servings, grams, ml or packs with what that comes to, and Log puts it in Meals and goes back there. One nobody knows, or with numbers missing, offers the label photo: the form shows what was read, the doubtful numbers named in the attention colour, and asks whose label it is when that is unclear. Back takes one step off at a time (docs/products.md). | Meals, the barcode button |
| Taste | How many likes and dislikes are noted as the big number, then his own and each person's, by category: the item, its context (on pizza), the stance in green or red, and the note, goal and second hand marks. A row opens the editor (item, stance, context, category or a free one, person, goal, note) with Save and Remove; the field at the bottom starts a new entry. | `taste` |
| Japanese | Titled with the language being practised (`language` from `/v1/coach`; labels such as Say in and Ask about name it, Japanese when the hub does not say). The open practice question as a card whose top band is the word's colour (green, yellow or red, a dim grey for a new word), with a row of pips along its top, one per question of the session, green right, yellow with help, red missed, the open one ringed and those still to come in grey (`session.results`, `session.size`). The word is the biggest thing, readings above kanji unless its pitch steps already spell the reading, then the colour of the word and its pitch as steps of kana. The card has Ask about this (a question mark, which turns the bar into a question about the language, asked and answered on the page in a room of its own: above the field on a phone, on the right unfolded) and a button that says the question again. Every Japanese word on the page, kanji, kana and furigana alike, is in the ink of its learned colour where the hub paints it (`paint`, `app/src/paint.ts`); the app works no colour out itself, and what the hub leaves out is not shown. Under the question, a word he just met (`session.was.card.new`) is taught on a card of its own: large under its reading, with its meaning, its pitch, what to remember it by and two examples with the others behind a tap, the word and each example with Play and Slower. For any other word it is the line he answered last with a rule in green or red, when its colour moved a chip of the old colour fading into the new one with an arrow (`session.was.before`), and one example with the others behind a tap. A recording (`/v1/coach/say`) plays like the pitch clips: it stops what plays, holds the microphone meanwhile, and a second tap stops it. What was said, newest on top, each exchange with a 3 px rule beside it: green right, yellow with help or a hint, red wrong or Don't know; the score in green and red. Over it one row holds Listening (blue when on), Speaking (green when on), Hands free (orange when on, on by default and kept on the device), Practice settings and Start or Stop; a paused practice has Resume in the question. The bar at the bottom is one row: the field, Hint with a yellow dot, Don't know with a red one, and the microphone. With Speaking on the microphone opens by itself once the question is said, the whole field turns blue while it records, with Cancel, and after 45 seconds of silence it closes until he taps it. Hands free runs a session with no touch: his words are written out in an orange bar for 1.5 seconds with Cancel (which puts them in the field to edit) and Send now, then sent and judged on their own, the next question is said and the microphone opens again. Saying "confirming" or "that's my answer" at the end of a line, or a closing sentence of its own that is "confirm", "I confirm", "submit it", "send it", "final answer", "done" or "yes", sends it at once and is never judged or kept as part of the answer (`app/src/confirm.ts`, `hub/parts/practice/confirmwords.py`); a bare "yes", "confirm" or "done", and a line like "I will send it", stay answers. With Hands free off a spoken answer is written into the field and waits for a tap on send. The screen stays on while Hands free and Speaking are both on and a question is open, since the phone's timers and the microphone stop with the screen off (docs/stt.md, An answer said to a phone). Practice by voice at the desk shows here live. When he is asked to say a line again, his voice drawn over the steps it should take; its legend plays his try and the model (`/v1/coach/take/{key}`, `/v1/coach/model/{key}`), and a tap on a kana plays that mora (`?mora=i`); after it how the second try went. With none open, a recap of the last session (when it ended, how long it ran, right and missed in green and red, and every word that changed colour as a chip from old to new, from `last`), then his words: one bar across the width with a segment per colour sized by its count, which is also the filter, and the list of that colour, each word with a rule in its colour, its reading, its meaning and, for yellow and red, how many of the separate days to green it has; and the words he last said wrong with what was off. Wide (a browser or unfolded) while a session runs, the question and the bar stay on the left and what was said takes the right half in the place of the chat. In a browser every button, pip, segment, row and kana answers the pointer, and the keys are Enter to answer, H for a hint and Space held down for the microphone. | `/v1/coach`, `/v1/coach/words`, `/v1/coach/take`, `/v1/coach/model`, `/v1/coach/say` |
| Practice settings | The language from the profiles, the level as steps with the sample reply for the picked level under them, the session length (5, 10, 15, 20 or open ended), which kinds of question come, and switches for the coach at the desk and the language mixed into everyday replies. Each change is saved at once. | The practice room's settings button; `GET`/`PUT /v1/coach/settings` |
| Calendar | The ECTS passed as the big number with a bar of passed, enrolled and planned against the degree, a button per plan when there are what-ifs beside the real one, what is coming up with its dates, then the terms down a rail, the one running now filled: each with its ECTS, its courses with a dot in the colour of how they stand, a line in orange for one in a season it does not run in, and the exams dated in it. After them what still needs a term, and the electives. Changes are said to Diablo. docs/calendar.md. | `calendar` |
| Usage | What each service cost, how many tokens it used and what is left of its limits, for today, 7, 30 or 90 days: the total as the big number with a flat plan named beside it, a chart of each hour or day on a logarithmic axis (a tap or a drag reads one out), a row per service that shows only itself when tapped, then the same by model, hour or day. An unknown cost says so and makes the total an at least. With the hub away the last numbers stay, with their time. The hub decides what every number means (docs/api.md, Usage); the page only draws it. | `usage` |
| Lights | The lamps and their colours. | `lights` |
| Mail | Mail he sorted and what he wants to send. | `mail` |
| Reminders | How many are set as the big number, each reminder with a live countdown, how it repeats, and Cancel. | `reminders` |
| Camera | The room camera live, as large as the page allows; a tap shows it full screen, the cross or back closes that. The figure button draws what the detector sees over the picture: each person's skeleton, a gesture chip, objects. The power button on the top left turns the room camera off on its box; off, the page shows one large button that turns it back on. When no picture comes it says why: waiting, the camera's computer away, unplugged, stopped, or the hub away. docs/camera.md. | `/v1/camera`, `/v1/camera/stream`, `/v1/camera/power` |

Waiting for a place once built: hand work to Diablo (#82), the fleet room (#84), widget, share
target and quick tile (#86).

## The top bar

Every page has a slim bar on top: back on the left, his face on the right, the page's name under
it in large type with its small line above. Colour means something or is not there: his face gets
a dot in the attention orange while something needs you, the menu on Home too, and while he works
a thin line sweeps along the bar's bottom edge in the orb's state colours: blue listening, orange
thinking, green speaking, pink trouble. The voice dots use the same colours.

## Voice cues

A switch in Settings, Voice, off until he turns it on and kept on the device. On, every reply that has expression cues shows them as they were written, with the voice
that said it below, and "Cues not spoken" when a backup voice left them out.

## Text only

One switch for the whole phone: replies are shown and never made into sound. It is on the voice page
and in Settings, Voice, and turning it on ends what he is saying at once, a spoken reply and one being
read aloud alike. The assistant's side keeps it (`setTalkAloud` in `modules/diablo-assist`), so it holds
over any app and with the app closed. While it is on, Read replies aloud shows as off; turning that on
turns text only off. A clip he taps, such as a word's pitch, still plays. Module: `app/src/useAloud.ts`.

## Read replies aloud

A switch in Settings, Voice and in the composer's plus menu, off until he turns it on and kept on the
device. On, the reply to every line sent from this phone's composer is shown and then read out in the
voice of whoever answered, typed or dictated alike; so is the reply to an answered question. Lines from
anywhere else stay silent, and the voice page and the assistant already speak their own. The line carries
`aloud` so he writes for the ear (docs/api.md). Modules: `Aloud.kt`, `AloudService.kt`, `Player.kt` and
`Spoken.kt` in `app/modules/diablo-assist`, `app/src/useAloud.ts`.

- **Sound** goes where the phone's media goes, so to headphones when they are connected. Other sound is
  turned down meanwhile and comes back after. Nothing is said into a phone call.
- **Stopping**: the speaker in the composer, Stop reading on the notification, pause on the headphones,
  or taking the headphones off. Starting voice or the assistant cuts it too.
- **Long replies**, over 1700 characters, are summed up by the hub; if that fails the first part, up to 1200, is read.
- **No voice**: the low note plays and the text is there as always.
- **Screen off**: from the moment a line is sent until its reply is read, a foreground service with a
  notification keeps the app awake, for at most 20 minutes a turn. Android lets that service start only
  while the app can be seen, so a line still unsent when the app is closed or restarted has no such
  promise: its reply is read once the app is open again, if the line is under half an hour old.

## What the bar follows

- **The live line**: under his name on Home and in the drawer, what he is doing right now and for
  how long ("Checking mail · 40 s"), from the hub's `busy` words and the `turn` steps.
- **His face and the line**: trouble when the hub stopped knowing this device; thinking while the
  hub runs any turn, from any client (the `busy` and `turn` events) or a line of his is on its way;
  speaking for a moment after a reply lands; listening while he types; resting otherwise.
- **The dot**: orange while a question waits (one he can answer here, so not the old web chat's)
  or a task is `waiting` on him.
- **The link**: unpaired, refused or offline shows in orange where the live line goes.

## How it reaches the hub

`app/src/engine/` is the app's link to Diablo and knows nothing about the screen. Screens draw
from its store at once, offline too; the network only adds.

- The first hub that answers health, in order: the hubs the hub named when the phone paired (the
  Pi, then the standby), then the hub that paired it. No build carries an address. The pair reply
  names them (`hubs`, docs/api.md), and `GET /v1/whoami`, asked once a run of each hub that
  answers, adds any hub the phone did not know, so a phone paired before the list existed learns
  it from the hub it paired with. Only pairing again replaces the list. A standby that answers 503 while it mirrors still names the hub it mirrors
  (`GET /v1/standby/status`), which is tried next. Unpairing keeps the list. A development build
  adds Metro's `EXPO_PUBLIC_DIABLO_HUBS` (left out of release builds); the browser uses the page's
  own origin and keeps nothing a hub names.
- A round runs on start, on every return to the front, after a dropped event stream and every
  eight minutes while the stream is alive, once a minute without it; the event stream does the rest. Away from the front there is no stream and no round.
- Every line goes into the outbox on disk first, then leaves in the order he wrote it, with a
  client id the hub never runs twice. The next one goes once the hub has stored the one before,
  not once it is answered. No answer, 409, 429 and 503 wait; 401 and 403 mean
  unpaired; anything else marks that line failed and the next one goes.
- A file he picks is copied into the app's private storage (`vault.ts`, the `out` shelf) and goes up
  from there, before the line that names it: a line never goes without its files. The copy goes once
  the hub has the line for good. The standby takes no files, so such a line waits for the Pi while
  plain ones go on.
- With the app away or closed, Android runs the same sending once there is a connection
  (`modules/diablo-outbox`, WorkManager starting `src/background.ts` with no screen). It starts some
  seconds after the app is left, and tries again on Android's own schedule.
- The newest 500 messages of each conversation and up to 200 MB of pictures stay on the phone, the 24
  newest pictures before he looks. Unpairing deletes them. When the hub revokes the device they go too,
  and only what he had not sent stays for a new pairing.
- The phone keeps the store in SQLite and the token in the keystore; the browser keeps both in
  its own storage (`platform.ts`, `platform.web.ts`).
- `diablo-next://pair?host=..&code=..` pairs. A link opened from elsewhere that names a hub the
  app does not know waits for a yes; a link pasted into the pairing field pairs at once. A phone
  that knows no hub shows pairing, and a bare code there asks for the whole link.

## Replies while they are written

- The event stream asks for his words (`GET /v1/events?text=1`) only while the app is in front, and
  `engine/turns.ts` keeps them per running turn. A gap is mended from `GET /v1/turns`; a dropped stream
  loses nothing, since the finished message always lands whole.
- The words are drawn in the reply's own bubble. The finished message takes over the same row, so nothing
  jumps or is drawn again.
- `markdown.ts` parses only what is new (`grow`), and settled blocks are the same objects, so only the
  open paragraph renders. Half written marks, links and tables are held back or closed (`steady`).
- New words fade in on Android's own drawing thread (`modules/diablo-ink`), a few at a time and never
  more than 0.16 s behind what has arrived. With reduced motion they are there at once.
- The page follows the newest words while he is at the end, and stays where it is when he has scrolled up.

## Pages open with what they last showed

- The app's two display fonts are in the APK, the store is read before the first screen is drawn, and the
  splash goes when the conversation is there. A long conversation is read as a short tail first.
- Every room keeps the hub's last answer (`engine/kept.ts`, up to 48 of them) and draws it at once, also
  after a restart and with the hub away, then reads again quietly (`useRoom.ts`, `useHeld`).

## Postures

- **Phone**: one screen at a time; Home is the conversation with the input at the bottom; the drawer holds the rest.
- **Unfolded** (close to square): look left, talk right. The left shows whatever is open (the overview,
  a room, Needs you, memory), the right is always Talk, and he can point at what is on the left.
  The split sits on the hinge.
- **Book fold**: the same as unfolded, nothing on the seam.
- **Tabletop fold**: the conversation above the hinge, the asks and the input below it. Waits for
  the fold sensor (#91 step 6); until then a tabletop fold shows the unfolded split.
- **Browser**: the unfolded layout, wider.

Back always steps back: something open closes first, a page returns to the one it came from, and
only Home with nothing open leaves the app.
