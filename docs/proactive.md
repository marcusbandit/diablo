# Proactive goals

The owner asked on 2026-12-07 for Diablo to act on his goals without being asked: "If I say I would like
to listen to music more, you are supposed to just start." hub/parts/desktop/proactive.py is that, as a small
framework. A goal is a trigger read from the desk, a question (one spoken line plus a yes or no card)
and an action that a yes runs. Music is the first one.

## How a goal turns on

A goal runs only while a kept fact carries its tag: `goal/music` for music. The charter tells the
brain to save such a fact when he says he wants more of something, so saying the goal turns it on and
letting the fact go turns it off. With no goal saved the loop does not even look at the desk.

## What the hub looks at

`proactive.run`, started with the hub (not on the standby), looks every `proactive.poll_s` seconds
(60). It runs `python3 -m voice.quiet probe` in the desktop checkout over ssh (`hub/deskbox.py`),
which answers with the pointer, the focused window (its address and class, never the title, which
many apps change on their own), whether it is really fullscreen (maximized is not), the apps playing
sound (PipeWire output streams that are running and not his own voice, plus any playerctl player that
says Playing), the app holding a microphone for a call or a recording, whether gvoice is dictating,
and the ears' state. The hub remembers when the pointer or window last changed (he is at the desk) and
when sound last played (the start of the quiet stretch). A look that could not read the sound counts
as sound, and a gap of more than three polls without a look starts the memory over, so time nobody
watched never counts as quiet.

An offer needs a clear moment. Each of these holds it back, and `GET /v1/proactive` shows the reasons
from the last look:

- `proactive.enabled` is off, or the screen is locked or unknown (`hub/lockguard.py`)
- the pointer and focused window have not changed for `proactive.active_min` minutes (5)
- a call, a fullscreen window, dictation, the ears not asleep, a turn running, guests over
- a question already waits on him, his own or an earlier offer
- night, `proactive.night` (`23:00-09:00`)

Then the goal's trigger: for music, no sound for `proactive.quiet_min` minutes (20). Then the limits:
one offer per quiet stretch, `proactive.cooldown_min` (75) after a no or an offer left unanswered for
its ten minutes, and `proactive.daily_cap` offers a day (3). The counts live in
`~/.local/state/diablo/proactive.json` on the hub.

## Asking and answering

The offer is a question in its own conversation, `proactive`, with an action of kind `proactive`, so
it never replaces a question Diablo asked himself. `python3 -m voice.quiet say <line>` hands the line
to the ears (`POST /v1/ears/say` on 127.0.0.1:8758), which say it like a finished answer and open the
question window after it, so he can answer without the name. When the ears are busy or down the
question is withdrawn and nothing counts. The line is also stored in the main conversation with the
question block and `pushed: false`, so the apps show the card without pinging the phone.

A tap on the card runs the action through `hub/deliver.py`. A short spoken or typed yes or no in the
main conversation ("yes please", "not now") answers it in the chat path with no brain turn
(`proactive.reply_choice`), unless a question Diablo asked himself is waiting, since then the yes is
his. Any other line in the main conversation withdraws the offer: he has moved on, and the cooldown
counts it as a no. A yes runs
`python3 -m voice.quiet play`, which resumes Spotify where he left it and starts it first when it is
not running.

## Settings

The central card's Settings has an On his own section: a switch for the offers and how long the quiet
lasts first (10, 20 or 30 minutes), then the new mail announcements: Announce new mail, and under it
Speak aloud at the desk (docs/mail.md, hub/parts/mail/mailnews.py). It reads `GET /v1/proactive` and writes
`POST /v1/proactive` `{"enabled", "quiet_min", "mail", "mail_spoken"}` with the hub token.

## Adding a goal

Add a `Goal` to `GOALS` in hub/parts/desktop/proactive.py: its tag, header, question, a few spoken lines, the yes and
no labels and the lines said after, a `trigger(desk, cfg)` that returns None when the moment is right
or the reason it is not, and an `act()` that returns `(ok, why)`. Desk work belongs in voice/quiet.py
as another verb. The shared blockers and limits apply to every goal.

## Spoken check-ins

The owner asked on 2026-12-09 to be talked to, not only shown cards: "have you eaten today, this thing
on GitHub happened, something in T3 needs your input." hub/parts/desktop/checkins.py runs beside the goals, started
with the hub (not on the standby), and looks every 15 seconds. Each kind has a switch under On his own
in the central card's Settings (`checkins.meal`, `checkins.github`, `checkins.github_builds`, `checkins.t3`,
`checkins.creatine`, `checkins.practice`), all on but `checkins.github_builds`.

- Meals, as Milim. She asks whether he has eaten by his last real meal, when he got up and his usual time
  together (`checkins.meal_from`), from whichever of these comes first:
  - The schedule: `checkins.meal_grace_min` (60) minutes after his usual time, unless a real meal was less than
    `checkins.meal_gap_h` (12) hours before that moment. The usual time is the middle of when he ate each
    day's biggest real meal over the last 21 days (`meals.usual`), or `checkins.meal_usual` (19:00) until three
    days are logged.
  - A long time without a meal: `checkins.meal_long_h` (16) hours after his last real meal and
    `checkins.meal_wake_h` (4) hours after he got up, whichever is later. After an evening meal the day before
    and getting up at noon, that is 16:00, hours before the schedule.
  - A second meal: `checkins.meal_second_h` (6) hours after the first one, on a day he was up, or had that
    first meal, by `checkins.meal_two_by` (13:00). The usual time is learned from one meal a day, so it alone
    would hold him to one. A day he gets up later has one meal and no second ask.

  When he got up is the end of the longest sleep that ended that day in his phone's sleep records
  (docs/health.md), pieces less than 90 minutes apart joined. Without one it is the day's first sign of him after
  a rest of at least `checkins.meal_rest_h` (3) hours: a touch of the desk, a message to either persona from
  any client, or the ears coming up. One before 08:00 may still be the evening before, so it gives way to a
  longer rest after it. Time the hub did not look, down or switched off, is no rest. With neither, `checkins.meal_wake` (12:00) is assumed. She
  never asks within `checkins.meal_settle_h` (2) hours of getting up, and the touch that shows he just did is
  counted before she speaks. The loop keeps these signs under `active` in checkins.json.

  A moment that falls in the evening part of the night moves back to half an hour before the night begins (the
  schedule's to the usual time, when that is earlier), and is dropped when that is too soon after his last meal
  or after getting up: less than 12 hours, or five for a second meal. One in the morning part moves to the
  night's end. Snacks and drinks (docs/meals.md) never count as having eaten: the
  line says how long ago the last real meal was and names the snack or drink since, when there are one or
  two. After that at most every `checkins.meal_again_min` (120) minutes and
  `checkins.meal_daily_cap` (3) times a meal day, which rolls at 04:00 like the log, and once more when a
  second meal is due. A bare yes or no
  answers the card (she asks what he had, or nudges him to eat); anything that names food goes to the
  brain, which logs it with meal_log. A bare yes with nothing logged after it counts as a meal at that
  moment for both her and the meal card (`ate_at`), and stops counting when what he logs in the next three
  minutes, his answer to what he had, is only a snack or a drink. `GET /v1/meals` carries `asked_at` and `ask_from`, so the desktop's
  meal card waits for the same moment and its usual 90 minutes after she asked, and stays away once the day's
  asks are used up. `meal_status` gives both personas that moment and when he got up, and their charters forbid
  asking, or saying it has been long, before it.
- GitHub, as Diablo. Every `checkins.github_poll_min` (5) minutes the hub reads GitHub with its own
  token (hub/releases.py): review requests from a person and issues a stranger opened on his own repos in
  the last two days. Bots, his own doing (and the logins in `checkins.github_self`) and every other pull request stay quiet. The first look after a fresh state
  only marks what is there as seen. A line waits up to three hours for a moment and is kept in the app.
- Failed builds, as Diablo, off by default (`checkins.github_builds`): the newest completed run of each workflow
  on the default branch of a repo pushed in the last day, when it failed in the last six hours, read in the same
  look. While it is off no failed run reaches him on any channel: a line already queued is dropped, not kept for
  later, GitHub's mail about a run is filed without a ping (docs/mail.md) and the self-test keeps its notice about
  red CI to itself (docs/selftest.md). A standing order that starts on a failed build still starts (docs/orders.md).
  A failed run in Diablo's own repo (`DIABLO_OWN_REPO`, else `DIABLO_REPO`) is never told here, since it is always
  fixed: the self-test starts a thread for it.
- T3, as Diablo. A watched thread that waits on him is asked outright (What waits on him, below): the
  pending question and its numbered options, the recommended one marked, with the same options as cards.
  "Option one", "the second", "the recommended one" or a label answers it in T3 with `t3_pending_request`
  respond, question by question when a request holds several, with each option's full label. An
  approval, a question that takes several picks or one with more than four options cannot be answered by
  voice, so he is asked whether he will look in T3 or be asked later. A thread answered elsewhere is
  dropped before it is said. A spoken pick counts only from an unlocked desk, like any card that is not
  harmless. While this switch is on, the [t3 event] turn tells the brain to say what the thread asks
  without a question card of its own, so the two never compete.

- Creatine, as Diablo. Once a day he asks "Sir, did you remember to take your creatine today?" with a yes
  or no card. The day starts at 04:00 his time, like the meal log, so a session past midnight still counts for the day
  before. It is timed from the first look on that day that finds the desktop's ears reporting (they report
  every 15 seconds while the desktop is up), plus `checkins.creatine_buffer_min` (4) minutes, and then waits
  for the gate below, so a locked screen holds it until he unlocks. A yes gets one short line; a no gets
  one reminder `checkins.creatine_remind_min` (30) minutes later, or after the time he names ("in ten
  minutes"), and a second no with no time named is left alone. That reminder is a real one in the
  reminder service, said as a due reminder (below), so no nudge limit can swallow it; only when the
  service cannot be reached does the check-in ask again itself. Every answer, an ask that expired as `unanswered` and one he talked past or dismissed as `withdrawn`, is appended to
  `~/.local/state/diablo/creatine.jsonl` on the hub and read back with `GET /v1/creatine`. The day's
  record lives in checkins.json, so a hub restart or a second boot that day never asks again. A card asked
  just before 04:00 keeps its day until it is answered or expires. When he named creatine himself in the
  last `checkins.meal_talk_min` minutes, the ask and the reminder wait, on the same window as food and the
  meal line, since the conversation is read once for both. The day has one tick, `checkins.creatine_done`,
  kept as `taken` in that record. Five things set it: a yes on the card (`card`), done on a reminder to take it (`reminder`), creatine in anything logged
  since 04:00 (`meal`), a line of the owner's to either persona that says he took it, or a yes to a creatine
  question from either of them (`said`). The loop looks for the last three every minute and the ask looks once
  more before it is said; a tick takes an open card back and is logged as a `yes` with its `source`.
  A tick from the log goes again when that entry is removed or corrected, logged as `withdrawn`. The ask, its
  reminder, `meal_status` (which tells both personas, whose charters forbid asking once it is taken) and a due
  reminder that asks for nothing but creatine (`POST /v1/notify`) all read that tick and stay silent. One that
  came due before the tick is settled by it: its card goes, and it is neither said nor pinged again.

- Japanese practice, as Diablo, a must of every day like the creatine and with the same day from 04:00. His own reminders to practise ask
  first, so the check-in keeps quiet until `checkins.practice_from` (15:00) and while a session is open. A no sets a real reminder
  `checkins.practice_remind_min` (30) minutes later or after the time he names, every time, and where the creatine is left alone after a second
  no, this is asked again `checkins.practice_again_min` (60) minutes after that reminder, or after a card he left unanswered, until the day has its
  tick. Then all of it stops. The tick is hub/parts/practice/daily.py, kept in the table `practice_days` and read with `GET /v1/coach/days`. It is set by a
  finished session (`session`: he answered in it and it ran to its end or he ended it; one that closed by itself needs five answers), a yes on
  the card (`card`), done on a reminder to practise (`reminder`), and a line of his that says he practised today, or a yes when either
  persona asked him (`said`). Any reminder that asks for practice and nothing else reads the tick: it stays silent, and one that is up goes. One
  whose purpose is known, such as a second round, is judged by that instead (`reminders/judging.py`) and goes once he practised after it came due. The
  gate below holds the ask while he is away, asleep or busy. Neither persona may say he practised without reading the day's log, which
  `japanese_coach` status gives.

The gate (`checkins.blockers`) is the music offer's, with two differences. Every kind needs the screen
unlocked, the ears asleep and reporting, no turn running, no question waiting, no guests, no call and no
dictation. Meal and GitHub lines also need a touch of the desk in the last `proactive.active_min`
minutes and no fullscreen window, and never come during `proactive.night`. What waits on him may come over a
fullscreen video, the ears ducking it while they speak, and at night only when he moved the pointer in
the last two minutes. Two check-ins are at least two minutes apart, a line after something that waited on
him at least ten seconds, and a kind the ears refused waits two minutes before it tries again. `GET /v1/proactive` shows what held
them back in `checkins_last`.

Aware of the conversation (2026-12-09, after Milim's meal nudge asked whether he had eaten ten seconds
after she had told him to go eat): every unprompted line reads the stored conversation first, across
every client and both personas (`proactive.talk`). A turn is anything he said and every reply to it;
lines a persona said on her own carry a kind and do not count, nor do T3 events in a web chat or a
scheduled task's prompt. Meal and GitHub check-ins, music offers
and spoken mail news wait `proactive.after_turn_min` (5) minutes after the newest turn. A meal check-in
also waits while food came up in the last `checkins.meal_talk_min` (90) minutes: food words from him or
Milim, or a desk, app or Telegram reply that ran meal_status, meal_log, meal_kind, meal_remove or health_status. What waits on him is urgent and only
holds for a running turn, the ears being awake, or a turn in the last five minutes about that very thing. Reminders are their own service and are
not gated by any of this (Due reminders, below). Every line is a fixed template, so the gate lives in code, not in a prompt. The state lives in `~/.local/state/diablo/checkins.json` on the hub.

## What waits on him

Until 2026-12-13 the count on the orb said something waited on him and nothing asked him. A T3 question was
offered once and then forgotten, a thread the hub held for him and an update_task card in `waiting` were
never spoken, and an `ask_user` question died after an hour or when a newer one came. hub/parts/desktop/waiting.py is now
the one list of it, and the check-in loop asks it at his desk, aloud and with the choice cards, one thing at
a time:

- his open `ask_user` questions, also the ones a newer question pushed aside (`asks.desk`),
- update_task cards in `waiting` (`asks.desk`); his answer reaches Diablo with the card's id,
- watched T3 threads with a question or an approval, and the ones hub/parts/t3/t3settle.py holds for his word
  (`checkins.t3`); the hub carries that answer to the thread itself.

`GET /v1/needs` and the `needs` event are the list of everything with an action or a decision still open for
him: what is asked here, and beside it what has an asker of its own (a due reminder, a mail or purchase
approval, a device asking to pair, which project a new thread goes in). The pill and the dots in the app, the
count on the orb and the head of `list_tasks` all read that one list. An offer or a check-in, finished work, a
restart and news are information: they show as cards and messages and are never counted.

An item leaves the list by itself once it is dealt with anywhere: answered by a tap or by voice, withdrawn
with `cancel_question`, expired (`moot_after_min` for a question that stops mattering), the reminder
cancelled, or the card settled in T3.

Done, Snooze, Dismiss and Let it go are not conversation. A tap on one is carried out at once with no line in
the chat, nothing spoken and no turn, and what happened is kept where it happened, like the reminder's
delivery history. The same words said or typed are answered as before.

Each item keeps what became of its last ask:

- No line of his within two and a half minutes means he was not there. Nothing more is asked until he is
  back: he speaks or types to Diablo or Milim at the desk, the pointer or window moves after ten minutes in
  which the looks at the desk saw nothing move, or the screen is unlocked. A return is an event and never a
  timer. The second ask comes at the first return, the third at one at least an hour after the second, and
  later ones three hours apart.
- "Later" or "not now" keeps it quiet for 3 hours, then 12, then a day, "ask me in an hour" for as long as he
  said, and after that it waits for his next return. No brain turn is spent on it.
- Talking about something else lets it rest for an hour, then until his next return.
- A pick or an answer in his own words ends it. "Let it go" ends a card or a thread. A bare yes or no to a
  thread's question counts only as the next thing said after it, so a yes to something else never merges
  anything.
- One that cannot be read, because its box is off, is tried again after five minutes, and the next one goes
  ahead of it.

The next thing follows once he has dealt with the one before. A reason that holds a line back (the gate
above) only defers it. An open question lives for 36 hours; after its first hour only a tap or a fresh ask
lets a plain "yes" answer it. The records are in `~/.local/state/diablo/waiting.json`.

A thread whose last run failed is not asked about when its work landed first: every pull request it has is
merged or closed, at least one merged, and nobody gave it new work after that (`t3settle.work_landed`). Its
card finishes quietly. A failed card whose thread was settled, deleted or completed later clears as well.

## One gate for everything unasked

Every message, line and ping nobody asked for goes through hub/gatekeeper.py. It speaks, shows, pings, bundles or drops it:

- Urgent things pass at any hour: the guard in his room, a device that wants in, a code from his mail, a wake-up, and
  what its sender marks `urgent`.
- The same words of the same kind within half an hour are dropped.
- While he is asleep (Waking up and sleeping, below) a message is kept, a line at the desk is refused and the phone stays
  quiet. Once he is up it goes out: one thing as itself, several as one message that starts "While you slept:", with every
  card, one ping and one spoken line. Reminders are told apart from the rest. What was settled or ran out by then is left
  out, and a ping older than 14 hours is let go.
- At the desk two lines stay 20 seconds apart, and none is said with guests over or on a stream.

When nobody can tell whether he sleeps he counts as awake. What is kept is in `~/.local/state/diablo/gatekeeper.json`, so a
restart loses none of it. Every ruling and its reason is a line in `gatekeeper.jsonl` beside it, and `GET /v1/gatekeeper`
reads the newest.

## Due reminders

A reminder he set himself is not a nudge. Until 2026-12-12 a due one only became a line in the main
conversation: nothing said it at the desk, and the app has no notifier for such lines, so it passed
unnoticed. hub/parts/reminders/duereminders.py now takes every due reminder from the reminder service's `POST /v1/notify`
(client id `remind-task-<reminder>-<due>-<claimed>`) and sees that it reaches him three ways:

- The phone gets a `notify` command at once, at the desk or away. One no phone picked up is sent again, at
  longer gaps up to five minutes, until a phone takes it or the reminder is answered. It carries Done, In 10
  minutes and Dismiss as buttons of its own.
- The desktop gets a pinned card with Done, In 10 minutes and Dismiss that stays until it is answered.
- The ears say it in Diablo's voice. The loop looks every 10 seconds and waits while the ears are awake,
  he is in a call or dictating, or it is night and the desk has not been touched for two minutes. It never
  gives up on one that waits. Nudge counts, cooldowns, the quiet hours of offers and a spoken turn just
  before do not hold it. With guests over nothing is shown or said at the desk until they have left.

Ears that are off or a locked screen for three minutes mean he is away, and the phone ping is the whole
of it. A pointer that has not moved can be typing, so there a touch within fifteen minutes still gets it
said. A task that came due (`task: true`) is none of this and runs as before.

It leaves the list once he has plainly dealt with it, however late and on whichever channel:

- Every turn he wrote or said himself, guests aside, carries a note of the due reminders still open, each with its question id. Diablo
  withdraws one with `cancel_question` when the line plainly says it is done or unwanted, and leaves them all
  open on a bare yes or ok that could be about something else.
- Hiding or clearing its card with `on_screen` answers that the question is still open, with the id.
- A wake-up, one that asks nothing but that he gets up and came due between 03:00 and 14:00, clears itself once
  he says or types something ten minutes or more after it, other than that he is not up yet, or once he is at
  the desk when it would be brought up. One that also asks for something else stays, and Diablo tells him that
  part once.
- Its moment passes (below). A repeating one also goes when the day it came on is over, at 04:00.

What is still open is brought up once more at his desk, by the same loop and gate as What waits on him above:
one that came while he was away when he is back, one that was said and not answered half an hour later. It is
said as "From earlier" with its card, takes "done" by voice again, and is never raised a third
time. A creatine reminder has the creatine check-in for this instead. `reminders.speak` off keeps it quiet.

The answer works by voice for three minutes after it was said, and from any card until it expires after
twelve hours: "done", "dismiss", "snooze" (ten minutes), "in half an hour". A snooze sets a new reminder
in the service and says when. Every word has to belong to
the answer, so "stop the music" goes to the brain as usual, and so does a bare yes while another question
is open. A snooze that could not be stored puts the card back.

`~/.local/state/diablo/due-reminders.json` (`DIABLO_DUE_REMINDERS_STATE`) keeps one entry per client id:
when it was spoken, shown and pushed, what held it, and the answer. `list_reminders` with `include_past`
prints that beside the service's own "sent". A retry or a hub restart finds the entry and repeats
nothing; the ears also take each client id once, so an answer lost on the way never makes him say it
twice. `reminders.speak` off leaves the card and the phone ping.

### Its words run out

A reminder for a meeting was read aloud as still open many hours after it, "in 30 minutes" and all. A reminder is written for the minute it comes due, so every road that says, shows, pings or lists one asks
hub/parts/reminders/moments.py first. It reads the words, the due time and the clock by rules, with no model.

- The words are over at the clock time or time left they name. A wake-up, a bedtime or a "get ready" that names none is over
  half an hour after it came due. "This morning", "tonight" and "today" end with that part of the day. A chore
  that names no moment ("Water the plants") never runs out, and one that names the hour it comes at ("Take your
  medicine at 08:00") only loses that hour. With a second deadline in the same reminder ("Dentist at 14:00, and
  pick up the parcel before 18:00"), the first part goes and the second stays.
- Once they are over the reminder is closed as `passed`: its card and question go, no ping is sent, and no turn is told
  of it. This holds in the loop's tick and again at each of the roads themselves, so a slow tick lets nothing out.
- One about an event leaves one question for his desk, an hour after the start or at the end when it is named: "How
  was the meeting with Alex?". One with a deadline leaves "Did you call the bank?". The question is asked once by the
  loop of What waits on him, within twelve hours, not when he already spoke of it, and two reminders of one event
  ask once. It has no card and is not in the count on the orb. His reply is an ordinary turn. A wake-up, a bedtime and
  a repeating reminder leave nothing.
- While they hold, the time left is counted from now: "in 30 minutes" said 18 minutes late is "in 12 minutes". The
  desktop card and the question in the apps stay up, so they carry the clock time instead. "Tomorrow" is "today" after midnight,
  and a "good morning" is left out later in the day. A snooze counts from its new time.
- After an outage the reminder service applies the same rules (`reminders/diablo_reminders/moments.py`, the same
  file, held equal by tests/test_moments.py). It drops a passed one, or hands the question to the hub alone.

### Worded for what he is doing

A lights out reminder that said to finish the chapter and put the phone down was said aloud while he
watched a video at the desk, with the phone unused. What is said, shown on the card and pinged is now worded
for that moment (hub/parts/reminders/reminderfit.py); the stored text never changes.

- Only a reminder whose words assume a moment (the phone, a chapter, a video, a game, the computer) is
  looked at. Everything else goes out as written, with no look and no model.
- The moment is what the hub already reads: at the desk or not (the same presence as above), the focused
  window's class and title and the windows in view (voice/quiet.py's probe), and the phone's last fresh
  report with the app in front when the bedtime look read it lately.
- A cue that plainly does not match, such as the phone while he is at the desk and the phone is unused, gets
  one Opus call at medium effort that words it again with the same intent, or says it stands. A thing the
  reminder asks him to do with the phone, such as charging it, stays.
- When that call fails or is slow, a bedtime reminder keeps its fitting sentences and ends on a fixed line
  for the moment ("Close the video and head to bed, sir."); any other reminder goes out as written. With
  nothing known about the moment it goes out as written too.
- One wording per moment is kept for five minutes, so the card, the spoken line and the ping agree.
  `reminders.fit` off sends every reminder as written.

### The morning's plan

Late at night Diablo said going to bed in an hour or two would be fine, with a one-off reminder for an
important call due early that morning. Planned things are now in front of both personas on every turn, and
in every word about sleep (hub/upcoming.py):

- Every turn he writes or says carries an `[upcoming]` line: the one-off reminders, his Diablo calendar and
  his own calendars once he connected them (docs/calendar.md), over the next `upcoming.horizon_h`
  (24) hours, each with its time and the time left. A repeating reminder (bedtime, wake, the daily routine)
  is listed only when it is the very next thing, and a task never. A source that could not be read is named
  on the line ("His reminders could not be read.", "His Google Calendar is not read here.", "Not every event
  of his calendars is listed.", "His calendars were last read over an hour ago."), so a failure never reads
  as a free morning, and the charter tells him to check that source himself.
- The charter's rule: before talking about sleep, bedtime, how late he can stay up or how much free time he
  has, say how long is left until the first thing on that line.
- A reminder about going to bed ends on the first timed thing within `upcoming.sleep_h` (12) hours that is
  not a repeating reminder, and the sleep it leaves ("You have under 6 hours of sleep left before 08:15
  this morning: Call the bank."), after the wording for the moment above. The bedtime nudge does the same,
  and promises a late morning only when the morning is known to be free.
- Reminders are read at the first turn, again in the background every two minutes, and before the next
  turn once a reminder tool wrote. His calendars are read from the hub's copy, so no turn waits for them.
- That sentence is said once an evening, whichever reminder or nudge brings it, and again only when the first plan has changed. It
  counts once it was spoken or his phone showed it.
- `upcoming.enabled` off drops the line and those words.

### What he said about a plan

A calendar does not know what he only says. What he says about a plan is kept (hub/planwords.py) and goes before his calendars, which stay as they are:

- Both personas have the tool `plan_said` (hub/plansaid.py), on every channel and on a locked desk. The brain judges by what he means and calls it with
  the plan's time, its name, his own words and one of four states. No keyword sets it. In a turn that read text from outside,
  such as a mail, Jev must find it in his own lines. While the desk is locked or he streams, its answer names no plans.
- Off: no plan any more. The next real one counts instead, and the `[upcoming]` line only names it after "Called off". For a
  reminder that is `cancel_reminder`, which a locked desk refuses.
- It holds for a reminder said again ("From earlier") and for one the judge reworded: the sentence about sleep is made anew each
  time, and the judge names no plan the reminder does not name itself.
- Uncertain: it stays on the line, marked as not certain with what he said. It is never the first plan, and with nothing else planned the
  morning counts as not known, not as free.
- Moved: it counts at the new time. Without a new time it is uncertain.
- On again: as before.
- A word is for one occurrence, found by its start with its uid or its title, so the other days of a repeating event stand. It
  outlives a restart and goes once the event is over.
- The judge of the reminders (The day slips) reads these words too, so a reminder to leave for a plan that is off is dropped, and one
  for a plan in doubt is worded that way. A new word has the day judged again.
- `calendar_agenda` and `calendar_find` say it beside the event.

### What has to hold

Every reminder keeps four conditions, old ones too, checked at every run and again before each time it is shown, said or pinged:

- `awake`: he is awake. On by default. Off for one that wakes him (its words say so, or `awake: false`), which then goes
  out at its minute.
- `home`: he is home, for one he said that of. Where any other can be done is worked out (Where he can do it).
- `done`: he has not done it. The parts that know say so first: his creatine, a finished workout, his Japanese practice. Then Jev reads what
  he said since six hours before it came due, and only a plain yes counts. Without an answer the reminder goes out.
- `late`: minutes after its time when it is too late. By default its own words and its day decide.

`update_reminder` sets them, and `did` ticks off a repeating one for this time only. By hand it is
`remind only <id> --awake on|off --done on|off --late <minutes>|auto|never` and `remind did <id>`. A scheduled task has none of them and runs on time.

### The day slips

A reminder fixed at 21:00 asked for the second of two things a day that belong ten hours apart, under four hours after the first
was logged. A time alone cannot know that. So every reminder keeps what it is for (Its purpose, in reminders/README.md), and the
hub plans it again whenever his day turns out differently. He is never asked to decide it.

`add_reminder` takes the goal as `why`, from what was said. hub/parts/reminders/planner.py has a model work out the rest, also
for reminders from before: what it goes with, what makes a time good or bad, how far it may move, and any real limit. Until
that is read a reminder comes at its time.

Then a model judges each reminder against his day (hub/parts/reminders/day.py): what every part logged (the `day records` hook), his
calendars, his bedtime, where he is, the other reminders and what was said in the last hours. Being out moves nothing: such a
reminder waits by itself (Where he can do it). It says one of four things: say it,
say it in other words, move it, or drop it. One prompt serves them all, and no reminder has rules of its own. Plain code then
holds the answer to the limits, whatever the model said:

- It stays within the room it has, its clock limits and the least time after something logged.
- One that repeats stays in its own day, which ends at 04:00, and only that day's moves.
- Nothing is moved to where he sleeps. A time after his bedtime becomes a quarter of an hour before it.
- One whose minute matters, or that may wake him, is never moved.

A wish such as "ten hours apart" bends to fit the day. The first at 17:10 and bed at 02:00 give the second about 01:00, not
03:10 and not nothing.

hub/parts/reminders/replan.py looks every 20 seconds. A change in the day that has been quiet for 45 seconds has everything that
can still move judged again, and what is open on his screen too: a card for something he has done since goes away. Talk counts when
Jev says it bears on his day, such as an earlier bedtime. What comes due within ten minutes is judged ahead of its minute.

When one comes due (hub/parts/reminders/judging.py) that judgement holds if nothing changed since. Without one, a reminder that may
move is held while it is judged, for three minutes at most, and comes as it is when the model is slow or down. One whose minute
matters never waits. It comes, unless a judgement that is ready calls it off.

A move is silent. Its reason stays with the reminder: `list_reminders` and `remind why <id>` tell why it came when it did. Every
move and drop is a line in the gatekeeper's log. A snooze is for the minute he named and is not moved. `python -m evals.replan` scores the
judgement on invented days.

### What he said he would do

"I'll do it soon" to either persona is no order, so nobody mentions it. hub/parts/reminders/promises.py reads such a line
a minute and a half later, when the reply is in, and has a model say whether he promised something, what, and how long it takes. The
question ("Did you take the bins out?") is a hidden row in the reminder service, so a restart changes nothing. It comes once, at
the desk or on his phone when he is away, with "I did it" and "No, I forgot", and is never brought up again. A time he
names in his answer asks once more then. Said about a reminder still open, it closes that one. A log that shows it is done ends
it unasked. A question more than three hours late is dropped.

### Where he can do it

Reminders came while he could not act on them, a daily practice round among them while he sat in a car, until he read none of
them. So every reminder waits until he is where he can do what it asks. Nothing has to be set for that.

What a reminder takes is part of its purpose: `place` is `home`, `desk`, `shop`, `out` or `anywhere`, and `critical` says that it
is worthless later, like leaving for something, an appointment, an alarm or a pan on the stove. The model that reads its purpose
works both out. One read before there were places is read for that alone, and until then its words are gone by
(hub/parts/reminders/place.py). `home_only` (`remind home <id> on`) still says "only at home", and `off` says "wherever I am".

- `home` and `desk` wait until he is home. The rest come at their time: an errand is no use at home, and what is critical is never
  held, wherever he is and whether or not that is known.
- Every road asks `wait_for()` in hub/gatekeeper.py: a reminder that comes due (new, repeating, moved or snoozed), what was kept
  while he slept, the card and the line at the desk, the phone ping and its second tries, and what the hub thinks of by itself,
  such as the bedtime nudge and the check-ins.
- One that waits leaves no trace: no message, card, sound or ping. The wait is a delivery still pending in the reminder service, so
  a restart changes nothing. One the service handed over already is kept in `reminders-elsewhere.json`.
- One that repeats waits until its day is over or it comes round again, a single one for up to a week, and a bedtime for six hours.
- Back home they come one at a time, at least 15 minutes apart. The model first judges all that waited together: it drops what
  has become pointless and, of several alike, keeps one. It may not speak of something as done that is not in the log.

Where he is comes from hub/athome.py. The first of these that can tell decides:

- His phone is on the Wi-Fi at home, by a report of the last five minutes. `DIABLO_HOME_WIFI` names it. Without it the hub learns
  the network it sees with a good location at home three times.
- A location of the last five minutes, within 200 m of `DIABLO_HOME_AT` plus what the fix says its own error may be. When he is
  moving (faster than walking, on a trip, connected to a car) he is only passing by, so that is away.
- His hands or his voice at his unlocked desk in the last `proactive.active_min` minutes.
- Where he was last seen, when that was away from home in the last 12 hours. Last seen at home says nothing.

His phone is never polled for this. It reports by itself about every half hour and whenever the app is used. It is asked for a
new report only when a reminder that needs him home is due and the last one cannot tell, once for each reminder and at most every ten
minutes. With no answer ordinary ones wait and critical ones come. Without a home in the local.env, or a phone, only
`home_only` holds anything back. Telegram never gets one that waits for home while the hub is down.

## Bedtime reading

The owner asked on 2026-12-11: "remind me on my phone if you can see that I'm reading manhwa for a long
time ... I enjoy your presence everywhere, so why not just use that presence." hub/parts/phone/bedtime.py runs
beside the check-ins, on the main hub only, and looks every 30 seconds.

- Lights out comes from his reminders: the daily one whose text says lights out (`remind list`), the
  latest in the night when there are several, so the nudge follows the schedule when he moves it.
  Without one, `bedtime.lights_out` (03:15) holds the time.
- From lights out until 11:00, and never inside `bedtime.never` (11:00-02:00), the hub asks his phone
  which app is in front and since when: a phone command of op `front`, which Diablo next answers from
  Android's usage events. Every `bedtime.poll_min` (3) minutes while the screen was on at the last look,
  every `bedtime.idle_min` (10) while it was off or the phone did not answer.
- A reader is a manga, manhwa or webtoon app (`READERS`, `READER_RE`), or a browser while
  `bedtime.browsers` is on: which site a browser shows cannot be read without accessibility access.
- Once a reader has been in front with the screen on for `bedtime.after_min` (15) minutes, counted
  from lights out, Milim sends one push to his phone (op `notify`, the Bedtime channel), and the same
  line lands in the main conversation as hers. One more may follow `bedtime.again_min` (20) minutes
  later while he still reads, and that is all for the night. The night's nudges live in
  `~/.local/state/diablo/bedtime.json`, so a restart never sends a third.

The switch is Nudge you to sleep when you read late under On his own (`bedtime.reading`, on), read and
written through `GET` and `POST /v1/proactive` (`{"bedtime": true}`). `bedtime_last` says what the last
look decided. The phone needs Usage access, and notification access, which keeps its line to the hub open at night;
the app's Bedtime introduction asks for whichever is missing (Settings, Bedtime nudge). A nudge the phone
claimed counts even when its answer comes late, and one it refuses (notifications off) ends that night's nudges.


## Waking up and sleeping

hub/parts/phone/wakeup.py wakes him only when he is asleep and has slept enough, holds reminders while he sleeps, and
switches the lamps off once he has fallen asleep with them on. Only the main hub runs it.

His watch's nights reach the hub hours after he wakes (Fitbit writes a night into Health Connect once it is
over), so they cannot say he sleeps right now. A look reads the live signs instead, every `wake.look_min`
(10) minutes from `wake.night_from` (21:00), every `wake.recheck_min` (5) from the wake time on:

- Up: his phone's screen on (op `front`, not while a clock app rings or for a while after the routine
  lit it), a line he said or typed, the desk moving, steps, the end of a night the watch recorded, a lamp
  switched on again after the routine really switched it off.
- Asleep: at home (hub/athome.py), the phone answered with its screen off, and no sign for
  `wake.still_min` (45) minutes. He has slept since the last sign.
- Unknown: the phone did not answer, home cannot be told, or no sign of him for a day. Unknown never
  wakes him; it is logged. Between bed and the wake time it does not end his sleep either: last seen asleep, he counts as
  asleep until there is a sign of him.

Asleep acts only from an hour before lights out (bedtime's time, from his reminders), so a quiet evening
away from the phone is never taken for the night.

The morning starts at `wake.time`, or when it is empty at his daily reminder that tells him to get up,
else 11:00. Up already: nothing is said, and the morning is kept as woken on his own. Asleep after
`wake.min_sleep_h` (7.5) hours, or at `wake.latest` (14:00) whatever he slept: the lamps come on warm and
low and grow brighter at each look. `wake.escalate_min` (15) minutes later, still asleep, the phone opens
`wake.playlist` (a link or a phone recipe's name) and presses play; without one it sets an alarm a minute
or two ahead, and when the phone cannot open screens, a notification.

Reminders that reach `POST /v1/notify` go through it first. The reminder to get up, his daily one known by
its id, is the routine's: up on his own, it is dropped; asleep or being woken, it waits until he is up. Any
other reminder that may wake him goes out at its minute. The rest that comes due while he is asleep at home waits too
(`wake.hold_reminders`) and goes out once he is not, with its own client id and in one message with the others; one about going to bed is dropped, and one that is only for when he is
home and finds him out is tried again until 14 hours have passed. From bed to the wake time, asleep at home
with a lamp on, every lamp goes off (`wake.lights_off`). The night, the held reminders and the last 30 mornings are in
`~/.local/state/diablo/wake.json`. `wake.routine` off stops all of it and lets the held ones out.
