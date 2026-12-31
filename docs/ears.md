# The ears

Say "Diablo", hear a rising chime, talk, stop, hear a falling chime, and he answers out loud.
It runs with the desktop session as `diablo-ears.service`, with no window: it starts after
`graphical-session.target` and stops with it. Started at boot instead, ahead of the compositor, it
got no `WAYLAND_DISPLAY` and every paste, key and window command failed until a restart. When the
session hands over no `WAYLAND_DISPLAY` or `HYPRLAND_INSTANCE_SIGNATURE`, the ears find the newest
of each in `XDG_RUNTIME_DIR` as they start (`window.fill_session`). `deploy/ears-install.sh` moves
an older install, which hung off `default.target`, over to the session.

Restart them into new code with `diablo-ears restart`, which `deploy/ears-install.sh` runs too,
never with a bare `systemctl --user restart`. It reads `busy` from `GET /v1/ears/live` and waits
until that has been empty for 5 s: the state is asleep, untrained or off, no answer is on its way,
speech control and dictation are off, no setup or learning runs and no recording plays back. A
bare restart once landed a second after he said the name and cut him off mid call. When the
panel does not answer, it reads `~/.local/state/diablo/ears.json`, which the ears write on every
change: the state (a setup holding the mic writes `training`), answers thinking or waiting to be
said, speech control and dictation. A busy file older than five minutes counts as not answering,
and only with neither answering for 60 s does it go ahead. A learning is not in the file, so it
also waits while a `voice.ears learn` process runs: the learning reports to the ears through a
pipe and dies with them.

## Two names

"Milim" wakes the ears as well as "Diablo". Each name has its own model, trained the same way from
its own takes: Diablo's under `~/.local/share/diablo/wake`, Milim's under `wake/milim`. Every
trained name runs on the same audio (`wake.Detector`), and the one that fired is who the turn
goes to: the hub gets it as `persona`, and the answer, the beat before it and the goodbye are
spoken in that persona's voice (docs/api.md, Two personas). The hub has the last word: its stream
opens with the persona it picked, so "remind me to call" after the Diablo wake word is said in
Milim's voice. A follow-up without a name sends no persona, so the hub routes it by its kind, else
to whoever answered last. Each name's takes are near misses for the other, so "Milim" is never a weak
"Diablo". The Voice page teaches both: Your voice for Diablo, Milim's name for her, and
`diablo-ears train --word milim` does it from a terminal. The name alone, either one, only opens
the ears: the chime plays again and the next line is the request.

## On the phone

The phone app hears the same two names with the same models (app/modules/diablo-assist,
WakeEar.kt): after each training the ears hand the hub the models (`wake.share`, docs/api.md Wake
models) and the phone downloads them. It listens in a microphone foreground service, the only way
Android lets an app hear with the screen off, so a notification says "Say Diablo or Milim" for as
long as it runs; Settings, Wake by name turns it off. There is no voiceprint check on the phone.
A wake on an open screen opens the assistant session; on a locked or dark screen it goes straight
to listening and answering out loud. The phone plays the same listen, done and never chimes. A
listen that hears nothing, or any failure, plays the low note and says why in the voice of
whoever was called, instead of closing without a sound.

Every line said to the phone carries whether the phone was locked at that moment (`locked`, docs/api.md
Where a line came from): the screen dark, or the lock screen up, also where Android would open it without asking. A line said to a locked phone may do what a line at the locked desk may do, and
nothing more: he is told to unlock his phone first, or to ask from Telegram (hub/lockguard.py). A line held
until a hub answers keeps what was read when he said it. The watch app does the same.

Android only starts that service while the app can be seen: opening the app, his session or his
bubble starts it, and so does Android binding the assistant at boot when it allows it. To check
the phone's models against the desk's on an emulator, put a 16 kHz wav in the app's external files
folder and run `adb shell am broadcast -n com.marcusrosado.diablo.next/com.marcusrosado.diablo.assist.WakeProbe --es wav <name>.wav`;
the score of every 80 ms lands in logcat under DiabloWake.

## A turn

1. The wake word model (`voice/wake.py`) reads the raw microphone, 80 ms at a time. It
   wakes on two blocks over the threshold in a row, before any speech to text runs, so a
   word that only transcribes as "diablo" cannot wake him.
2. A resemblyzer voiceprint of the last 1.6 s is compared with the average of the owner's own
   wake recordings. Another voice is refused without a sound. The request he speaks after
   the chime gets a second check against a print from his dictations (see below).
3. The listening chime (A5 then E6) plays. Recording starts as it fades and stops when he
   has finished (see "Letting him breathe" below), 90 s at the most. Nothing said within
   6 s plays one low note and he goes back to sleep.
4. The done chime (E6 then A5) plays. The audio goes to gvoice for text, then to the hub's
   `POST /v1/chat` with source `voice`: the same brain and conversation as the desktop app,
   so the exchange shows up there too.
5. He speaks the reply without code or links. The written reply is never cut. A reply of at most 1700
   characters, the limit of 1200 (`SPOKEN_CHARS`) plus a margin of 500 (`SPOKEN_MARGIN_CHARS`), is read
   to its end. A longer one is not read out whole: the hub sums it up (`POST /v1/voice/sum-up`,
   hub/sumup.py) and he says that instead, an opening that it ran long, worded fresh each time, the
   gist, and an offer to read the whole thing or open the chat. The margin is there so the offer never
   stands for a line or two. The mic reopens after it. "Read it out" says the whole reply, "open the chat" opens History on the central card, "that's enough"
   sends him away, and anything else is a new turn. The offer holds for 3 minutes (`LONG_KEEP_S`)
   and ends with the next turn. When the hub cannot sum it up, he stops at a sentence end near
   1200 characters with "the rest is in the chat", which by then is more than 500 characters. Then he
   sleeps until the next "Diablo". One wake gives one turn, with
   two exceptions that keep the mic open without the name, both for `ears.question_follow_s`
   (12 s) with the same chimes. A reply with any spoken sentence ending in a question mark,
   wherever it sits ("Shall I remind you? That way you aren't relying on your appetite."),
   reopens the mic once it has been said to the end; while whoever asked has more on its
   way, the question is kept and the window opens after the rest. An answer of the other persona
   waits until the window closes (One conversation floor). A rhetorical question
   costs a window that times out. A question Diablo asked with ask_user always does: the hub
   sends it back as `say`, he reads it with its numbered options, and the mic reopens even
   while other work is still running. "One", "option two" or an option's label then answers
   the open question in the hub (`questions.match_reply`). A line with no name before it that is too
   short for the voice check goes out with `"voice": "unchecked"`. The hub takes its no, and its yes to
   anything but a question that runs a command as root, approves something, spends money, merges or deletes: there Diablo
   asks for a whole sentence or a tap (`answering.unknown_voice`). A bare yes, no or number also answers only
   the newest thing he was asked, and an older question takes the words of its option. A reply that carries a question card
   with no `say` (the hub's own read-out of a waiting T3 request, and each next pick) is read
   the same way: in full, never summed up or cut, and the mic reopens after it whatever
   its words. Saying the name, dictation or the voice loop spends a question, and one said to
   the end more than 30 s before the next reply began opens nothing; the 30 s count from his
   last word, so a long read-out keeps its question. `quiet tell` lines never open it.
   `ears.follow_s` is only the switch now: 0 turns both off. On a Discord call, the mic does not
   reopen when he is already talking as the reply ends: that is to the people on the call, and
   the name is how he answers then. When he is quiet as the reply ends, the mic reopens as always.

### His words while he says them

From his first words after the name, what he says shows up in the chat word by word, as his own
message growing: in the launcher, the app, beside the orb and in History. The full transcription then takes
its place in the same bubble. `record()` hands each block of the turn to a `LiveWords`
(voice/livewords.py), which has it written down by diablo-livewords (docs/stt.md) and posts the words
so far to the hub (`POST /v1/ears/words`, docs/api.md).

- The words are for the eye only. They never reach the brain, and nothing is decided
  on them. The turn's end, its transcription and its request are the same with and without them.
- Nothing is written down before there is speech in a turn the name, a follow-up window, practice or
  speech control opened, and nothing is sent before 0.2 s of it is his. Someone else's talk goes in as silence.
- They correct themselves. Everything he has said so far is read again as a whole while he talks (docs/stt.md), and
  `livewords.settled` takes it on calmly: the last words follow at once, an earlier one changes when two readings in a
  row agree on it. Without diablo-stt words only get added (`livewords.grown`).
- They carry the client id of the chat request, so every screen knows which stored line is the same one.
  `answer_or_background` hands them over. What he said never goes away unread: a turn that ends any other way (misheard,
  cancelled, a goodbye, a command done on the desktop) leaves his words on the screens and in the conversation
  (`server.keep_said`, with `unanswered` in the line's meta). Only noise, somebody else's voice and his bare name are taken down.
- In speech control only a line said to him by name shows, the same test that decides what reaches Claude.
  Dictation and "animate me" show nothing.

While he works the computer by voice the same words go straight into the input field on his desk,
without the trip to the hub (`voice/deskmode.py`, docs/presence.md). In speech control the field shows
every line, also the ones no other screen gets. A line that did something is kept in History.

### A live session

"Diablo, live" (also "Diablo, go live", "start a live session") opens a session in which the desktop does what he says while he
says it (docs/live-session.md). The ears keep the mic and run `live_loop`; `voice/modules/live/livedesk.py` starts `voice/modules/live/live.py` as a program of
its own and writes it every new word. It starts only on his own line and never by itself.

- A line's words wait until the voice check passes what was heard of it, and are judged again with every word, so somebody else in the
  room moves nothing.
- A line is over after the usual silence and is transcribed on this box only: no cloud reads it when diablo-stt is away.
- A question, or work for the whole of him, is an ordinary turn whose answer comes as a card, with his name or without. No picture of the
  screen goes with it, also when it points at the screen.
- What else the session did nothing with goes on as before: a plain
  command from a short list (workspaces, windows, tabs, volume, music) runs; anything else is left alone.
- It ends with "I'm done", "stop live", a "stop" when nothing was moving, Escape twice, the screen lock, or five minutes without a word.

### A line outlives a crash

A crash in the middle of a long line used to take every word of it (#740). Now `voice/caught.py` writes each line, as he says
it, to `$XDG_RUNTIME_DIR/diablo-ears`: the sound, and beside it who it was for and the words so far. That folder is memory,
readable by his user alone and gone when he logs out. Without it nothing is kept; a line never goes to the disk instead.

- The files go the moment the line is handled: the hub has the request, or the turn ended any other way. A dictation keeps
  the text of its closed pieces and lets their sound go.
- What is there when the ears start was cut off. `ears.recover` checks it is his voice, has it written down on this box,
  with no cloud behind it, puts the words on a card and asks whether to go on. The question never repeats his words, since
  others may be in the room. Nothing runs on them by itself.
- "Yes" or "go on" sends the line as the request it was, under the same locked screen and guest rules as any other. Words
  that plainly carry the sentence on ("and put it in my notes") are sent with it. "No", "stop" or "don't send it" lets it
  go, and "wait" or a doubt keeps it waiting. Such a line is kept in the chat with what became of it, never as a line with
  no answer.
- Anything else he says is a message of its own and gets an answer of its own: a question ("what was the last thing you
  heard?"), a new request, or a new wake that ends in "go on with it". The caught words go to the hub beside it
  (`caught` on `/v1/chat`, which no quick path takes) and the brain gets them in a note (`followup.caught_note`), so it can say what it caught,
  carry the line out when he says so, or ask. Nothing is ever glued onto the end of the cut off line (2026-12-19).
- A dictation is typed instead, only on a yes. On a locked screen it is not typed and goes on waiting. Once he asks for
  something else a dictation is let go and only the card stays.
- A dictation and a request that were both cut off are asked about one after the other.
- When nothing could be read of it he is told the line is lost. Speech control talk that was not to him by name is never
  shown, and a practice answer is shown and asked for again.
- The line and its card go when he has answered, and after 10 minutes (`caught.KEEP_S`) whatever happens. The card is in
  `presence.json` like every other card, until then.

### Memory

The ears hold 960 to 1160 MB when warm and may use 2000M (`deploy/diablo-ears.service`). The old cap of 1500M killed them at
1496 MB, in the middle of a long line. What drove it up, measured away from the desk with the same load, speeded up:

| | Before | Now |
|---|---|---|
| Voice check of a 480 s line, at its peak | +479 MB | +163 MB |
| 240 replies with 300 s lines between them, at the peak | 911 MB | 689 MB |
| The same run, at its end | 524 MB | 417 MB |

- The voice check ran a whole line through the model at once, after making a Python object of every sample. It now goes in
  batches (`voiceid._utterance`), with the same voiceprint as a result.
- Every request to the hub and the dictation daemon built its own TLS setup, several a second. They share one (`voice/tls.py`).
- The check for a second voice kept the whole line where it reads only the last stretch (`ownvoice.Judge`).
- The unit caps glibc's arenas, so freed memory goes back instead of staying with each thread.

Measured at the desk on 2026-12-15 with every model loaded, in a copy of the unit's limits: 1060 MB after 160 replies,
1260 MB at the top of a 481 s line said at real speed, and 1140 MB once it was over. The line's own file is 15 MB of
that. In the same decimal MB the cap of 2000M is 2097 MB, so the rest is headroom. 480 s is the longest line by default;
`ears.turn_max_s` goes up to 600 s, which needs more than was measured here.

The ears are not alone in their cgroup: the mouth worker (`voice.mouth --worker`, about 850 MB with its aligner on the
GPU) and a live session (`voice.modules.live.live run` and its claude processes, a few hundred MB more) count against the same cap. On
2026-12-19 a live session that started in the middle of a long line took the ears over it, and the kernel killed the mouth
worker and then the ears. Every ears crash from 2026-12-11 to 2026-12-19 but one was that cap. Now both helpers run in a scope of their own with a cap
of their own (`state.own_scope`: `diablo-mouth-*` 1800M, `diablo-live-*` 1500M, no swap), so they no longer count against
the ears. They also give way (`state.give_way`, oom_score_adj 1000), and the unit has `OOMPolicy=continue`, so a helper
killed for memory never stops the ears. The mouth follows loudness until its worker is back, and a live session that dies
ends on its own. Both end once they read the end of the ears' pipe, which takes a live session a few seconds to wrap up.

`MemoryPeak` is no measure of this. Loading the mouth model reads a 1.2 GB file, and the kernel counts that file's cache
to the ears until something else wants the memory, so the peak after a start is anywhere from 1500 MB to the cap itself. Cache
goes when the ears need the room and never kills them. What they really hold is `anon`, `shmem` and `kernel` in `memory.stat`
of their cgroup, in bytes. Run this only while the ears are up: with the unit stopped it reads the whole machine.
`grep -E '^(anon|shmem|kernel) ' /sys/fs/cgroup$(systemctl --user show diablo-ears -p ControlGroup --value)/memory.stat`.

`~/.local/state/diablo/ears.json` holds the state: asleep, waking, listening, thinking,
speaking, untrained, training or off. The service also posts it to the hub's
`POST /v1/ears/report` every 15 s and on each change, and `off` when it stops. The hub refuses to
restart itself while the ears are anything but asleep, untrained or off, or have gone quiet.

The report carries the screen lock too, read on the report's own thread, so the hub's lock guard need not ask
over ssh (docs/api.md). While he talks to an unlocked desk a second report follows the first at once, since the
hub counts "unlocked" from its last answer. While the screen is locked the ears look every 2 s and tell the hub
as soon as it opens; that it locked goes with the next report, and until then the hub asks for itself.

## A quick answer answers only what it covers

The quick answers (`voice/quick.py`) speak with nothing checked after them, so each one only takes
a question its data covers in full: the weather now, today's range and rain chance, or tomorrow's, at home; the clock
here or in a named place; the next departures of his own bus line. Every word of the question has
to be a word of asking or of that subject (`quick.covered`). A question that names anything more,
another day, a time of day, another place or a detail, goes on to the hub, whose intro line says
it is checking (it names the subject and never a figure) and whose brain looks it up. Until
2026-12-21 "What's the weather like on Christmas Eve?" got today's figures at once.

## An answer is an answer

The line heard in that window is his answer to the question, and nothing else (2026-12-11: after
"Which one do you like better?", "I like Ado better" came out of Whisper as "I like the auto
better", and the intro line said it was switching to the auto setting). The ears keep the
question, the reply it was said in and who asked (`OPEN_QUESTION`) when the window opens, and for
that one line skip every quick path: no early Jev end, workout card command, goodbye, speech
control, typing, dictation, panel, quick answer, volume, key or tab. A one word answer that is also
a command, "next" or "stop" after "which one?", goes to the hub as the answer. Only "read it out"
and "open the chat" after a long reply's offer still act here, since they answer that offer. The
line goes to the hub with `answering` (docs/api.md, Chat), which skips its own quick paths, routes
it to whoever asked and tells the intro line and the brain what it answers, with names matched by
sound. A name that opens the line and goes on ("Diablo, next song") makes it a request like any
other, early Jev read included. A name said alone is the answer when the question asked who or
named that persona ("Which of us should do it?", "Milim."); otherwise it opens the ears as always.

gvoice's file route takes no prompt of its own, so the names offered cannot reach Whisper as an
initial prompt on the desk; the hub matches them by sound instead.

## Japanese practice

Practice (docs/voice.md, Coach mode) has turns of its own, with no name, no chime and no thinking sound
(voice/practice.py). A hub reply that carries `coach` hands the ears a question; they say it, listen,
send his answer with `practice` set to the question's id, and go on until it ends, he says a name over
it, or he goes quiet.

- The audio for a right answer and the next question is made while he thinks, and again when the hub's tutor has
  written them anew (`GET /v1/coach/ahead`).
- A clear answer ends his turn after about a third of a second of quiet, judged by the hub's own
  matcher. An answer it cannot settle waits 1.5 s, 2.6 s when the sentence trails off, 3 s after a
  line that only repeats the question, so the meaning can still follow, 0.9 s after a no, and 9 s after a hum. The phone
  goes by the same rules (docs/stt.md, "An answer said to a phone"). A sentence with another particle or ending than asked for is never settled. That first
  unsettled reading goes to `POST /v1/coach/peek`, so the tutor's reply is under way by then. Both it and the answer carry
  every way the line was heard (`heard`, docs/stt.md).
- Every line of his goes to the hub, which always has something to say to it. Only a window without words
  is silence. When the tutor takes longer than the wait, the `filler` of the question is said
  after 0.8 s, so he hears that he was heard.
- An answer that starts before the question has ended is kept (`Tail`): everything after the ears fell
  silent, and before that an unbroken run of talk louder than what the echo canceller leaves of their own
  voice. Every question window uses it, not only practice.
- The reply to an order comes first, even when it takes a while, then the question again. When that reply asks something, his answer to
  it comes first too.
- It runs inside speech control as well. Sending him away, or turning the ears off, ends it.
- The recording of every line he says in practice goes to the hub after the line itself (`POST /v1/coach/voice`, on a thread of
  its own), which listens to how he said it (docs/pronunciation.md). When the hub asks him to say a line again and has a recording of it said right, the ears fetch that and
  play it in the place of the line. `japanese.accent` off sends nothing.
- `diablo-ears restart` waits for practice to end.

Measured on 2026-12-12 with made up speech played into the real ears code in real time, with the real
speech to text and voice: from the end of his answer to the first sound 0.8 to 1.2 s for an answer
settled here, 3.3 to 4.0 s for one a small model judged. It was about 7.9 s for every answer before. With the tutor (2026-12-14) the
hub's part, on a Raspberry Pi hub with lines of a real session, is 0.05 to 0.15 s for a plain right answer, as before, and 1.0 to 1.9 s for
any other line, where that model took 0.7 to 5.9 s. Without the tutor Jev judges it now, and Opus when he is not sure.

## Plain commands, no model

The ears send the open windows and media players with every line. Jev, which reads every line
anyway, picks a plain desktop command when there is one: "close this", "close Discord", "switch to
Spotify", "workspace 3", "move this to workspace 4", "pause the music", "play Spotify", "next song",
"louder", "mute". The hub answers with an `act` and no model runs; `voice/commands.py` does it
here with hyprctl, playerctl and wpctl. A command that worked says nothing, since the done chime
already played. One that failed says why. A direct light change is quiet too. `ears.speak_direct`
set to 1 makes both speak again.

Every direct change is checked after it runs, and only a check that failed speaks. The ears read
the desktop back (`commands.verify`): a closed window is gone from hyprctl, the workspace is the
one asked for, the player is playing or paused, the sound moved or muted. Focus and stage check
themselves in `voice/window.py`. Keys, clicks, scrolling, next and previous track, new windows and
thread links have no cheap read and stay unchecked. The hub reads the Hue bridge back after a
light change, tries once more on a lamp that did not take (off, wrong brightness, colour outside
the lamp's gamut tolerance, wrong temperature, unreachable) and then says which lamp failed.
"Boot my PC" (English or Danish, or Jev's `boot_pc` on a short line naming the machine) runs on
the hub with no model: nothing is sent when the desktop already answers a tailnet ping, else the
hub sends wake-on-LAN (`hub/parts/wake/boot.py`, `DIABLO_DESKTOP_HOST` and `DIABLO_WOL_MAC` in local.env) and
pings for `boot.timeout_s` (120 s), then says in the app whether it came up. Measured on 24 lines against the live Jev: about 0.25 to 0.3 s a
decision, with no wrong action. Unsure lines ("show me T3 Code", "close it") went to Claude.

A line over 12 words goes to Claude, since it is usually more than one thing, except music and
sound with Jev at 0.8 or more: "play anything on Spotify, just press play" is still play. Jev is told the line came from
Whisper, often over music, and whether each player is playing or paused (a player Diablo's own
hold paused counts as playing). Whisper over a song wrote "play Spotify" as "Chase, Spotify.";
with that note Jev reads it as play at 0.71 instead of a window switch at 0.45.

## Speech control

"Diablo, speech control" (also "accessibility mode", "voice control", "command mode", "voice loop")
keeps him listening without the name until "stop speech control", a bare "stop", "that's all",
"I'm done", or `ears.loop_idle_s` (300 s) with nothing said. Each line has to pass the voice check against his
own talk, so a song or a video does not count; a line runs as long as he talks, up to `ears.turn_max_s` (480 s) counted from his first word, and
a line said while gvoice dictates is ignored. Sound is not held, so music keeps playing.

A line goes, in order, to:

1. The ears themselves: "type <words>" types the words, and "dictate" starts dictation.
2. `POST /v1/voice/control`: Jev alone, on the desktop questions only, so the input stays small,
   and nothing lands in the Diablo chat. Windows (close, switch, left, right, up, down, fullscreen,
   new window, terminal), workspaces, keys (enter, escape, tab, backspace, delete word, copy, paste,
   cut, undo, redo, select all, save, find), tabs (new, close, next, previous, reopen, reload),
   scrolling, page up and down, top and bottom, clicks at the pointer, media and volume. Window
   moves press his own Hyprland binds (Super and an arrow), so they follow the layout that is on.
   Closing a window or a tab and pressing enter need Jev at 0.8; the rest act at 0.6. Measured on
   34 lines: 32 right, about 250 ms each.
3. The whole turn, Claude included, when Jev finds no plain command and the line starts with
   "Diablo" (as Whisper spells it), or when the Jev call itself failed. Any other line plays the
   low note and nothing else: speech control takes commands, and
   a sentence to someone in the room used to get Claude's "I can't find anything for me to do" a
   minute later. `ears.loop_commands_only` set to 0 sends every line to Claude, as before.

"Diablo, type ..." and "Diablo, dictate" also work from a normal turn.

### The name inside speech control

"Diablo" said alone in speech control, or said over an answer to cut it off, is a short break from
it, never a request by itself. The line ends at the first pause without asking Jev, the listening
chime plays, and the next line is the request, taken the way a woken turn takes it: plain commands,
then Claude, with no name needed, under speech control's caps. After the name said alone, words he
goes straight on with are kept; after a cut the request starts at the chime. Talk over an answer without the name is no
break: it opens the next line (Talking over him). Once that request is
handled, speech control goes on where it was. A bare "stop" or a goodbye as the request ends it, and
the name again starts another break.

The mode words end a line after 0.8 s of quiet (`EARLY_LOCAL_S`), not the full quiet plus a
second speech to text, because the ears read them on the words so far: "dictate", "speech
control" from a turn, a bare "stop" inside speech control. Jev is not asked for them. On a box
whose speech to text runs through the hub, "Diablo, dictate" used to wait so long that he said
it four times. Dictation then reads the mic from where that line stopped, so words he goes
straight on with are kept.

### One way out

A bare "stop", "that's all" or "I'm done" leaves whatever mode he is in: speech control ends with
its falling notes, and dictation ends and pastes what it has. Speech control also takes "done",
"enough" and "finished" alone; dictation does not, since those can be a sentence he dictates. The orb keeps a ring around him for
as long as a mode is on, violet for speech control and gold for dictation.

### What he plays

Sound is the feedback; nothing goes to the notification centre (he asked for that, 2026-11-11),
and anything to look at will live in banditshell later. Diablo only speaks when something failed.

| Sound | Means |
|---|---|
| three notes rising / falling | speech control on / off |
| ok: two quick notes rising | an act he asked for was done |
| back: the same two falling | undo, go back, reopen, never mind |
| low single note | it did not work; he then says why |
| soft D5 to A5 | dictation is listening |
| very quiet tap | a dictated piece landed, keep going |
| A5, D5, D6 | the dictation was typed in |
| soft low lift | the answer went to the background, talk again if you like |

The listening and heard chimes stay as before; a turn Jev ended early on a plain command plays
only its ok, not the heard chime as well. `diablo-ears chimes` plays them all.

A `pw-play` started for each sound takes 70 to 330 ms to be heard. The ears open a silent stream of their own when the wake
model first crosses its threshold, one or two blocks before it fires, and keep it for 30 s after the last sound, so
the chimes go straight into it (voice/chime.py). While it is not open, or when it takes nothing for 0.4 s, the player
says them as before. A new chime cuts one still ringing.

"Reopen it" brings back the last app closed by voice: the ears remember the last ten, by desktop
entry or, failing that, by the command line they ran with.

### Going back

The ears keep the last 30 things they did on the desktop, with what undoes each, in
`~/.local/state/diablo/desktop-history.json`. "Go back", "undo that" or "put it back" walks them
back one at a time: a move or a switch puts the focus back where it was, a window moved to a
workspace goes back to its old one, a closed app is started again, a new tab is closed and a
closed tab reopened, tab, track, volume, mute and play flip back, and typed or dictated text
gets the app's own ctrl+z. Enter and clicks cannot be undone, and he says so. With nothing done
in the last five minutes, "undo" is the focused app's ctrl+z.

"Press control 1", "hit ctrl shift t": any key combo, pressed at once without Jev. "Go to the
YouTube tab" brings the browser forward and uses its `%` tab search, so any open tab can be named.

### T3 Code threads

"Go to the working Diablo thread", "go to thread Diablo purpose": when the line names a thread or
a chat, or T3 Code has the focus, the hub hands Jev the unsettled top-level threads on every T3
host (`hub/parts/t3/t3threads.py` `voice_threads`, the newest twelve, running ones first) and the ears
open the one Jev picks with its `t3code://threads/...` link. The list is kept warm: the hub
refetches it in the background when the ears wake, and a stale one is used while the fresh one
loads, so the pick never waits on T3.

### Dictation

"Dictate" plays the listening chime, and from then on each pause of `ears.dictation_pause_s`
(1.2 s) closes a piece, which is checked against his voice and turned to text at once. When a
piece ends in "dictation done" (or "done dictating", "dictation over"), the phrase is cut and the
whole text is pasted into the window that had focus when dictation began, then the clipboard is
put back. Typed key by key with wtype, it lost the last letter and full stop of every sentence in
T3. Terminals get ctrl+shift+v, by gvoice's own `terminal-classes`. He says "Dictating." first. Nothing goes
to the hub. A minute with nothing said, or a bare "stop", pastes what it has.

"Dictate" counts said again while he waits ("Dictate. Dictate. Dictate."), and with the text in
the same breath after a pause: "Dictate. Dear Alex," starts dictation with that as its first
piece, and "dictate hello there, dictation done" pastes at once. A line that only talks about
dictation ("dictation is broken"), or runs straight on ("dictate a mail to Alex saying..."), is
a request like any other.

A dictation or a "type" that cannot be pasted is never lost: its words go to the Diablo chat
(`kind: unpasted`), and when only the paste keys failed they stay on the clipboard too. He says
which in one short line.

## He listens while he thinks

An answer not back within 1.5 s stays thinking in the background, and the ears go straight back to
listening for his name. "Diablo, lights off" while he works on something else happens at once,
since Jev answers it before any lock. The late answer is spoken when it lands, between his turns,
and he can cut it off with the name as usual. "Never mind", "cancel that" or "stop thinking"
stops what the one he said it to is still thinking on (`POST /v1/turns/stop`) and drops their answers.

A second spoken request that needs Claude while Claude is busy on the main conversation either
goes into the turn already running or runs at once beside the first:

- It joins the running turn when it points back at something, with words like it, that, them, there, then, also, the
  one, or a leading "and" (`hub/brains.py` `POINTS_BACK`): "move that program to workspace 3". See "He never hears
  the same thing twice".
- It runs beside when Jev, asked in the call it already makes, is sure (`voice.parallel_threshold`,
  0.7) that it is its own thing: "open Spotify" while "open Blender" still runs. It gets its own
  Claude, forked from the busy session with `--fork-session` so it knows the conversation, and
  closed after the one turn. The busy session stays the conversation's session.
- Unsure means it joins. Measured on 18 invented pairs (2026-12-14): Jev alone took 3 corrections for
  things of their own with the question as it was, and none once it asked about the same matter too.

`voice.parallel` set to 0 makes every second request join the first.

A line to the other persona never waits, spoken or typed: while Diablo works, one to Milim runs at once in a
fork of her own session, and the other way round (`brains.in_turn`). Her lines stay in order among
themselves. Each side turn has a lock guard of its own (`lockguard.guard_key`).

## He never hears the same thing twice

What he says later only adds to what he heard before (`hub/followup.py`). Until 2026-12-14 a line that corrected
the one being worked on waited behind it: the first answer was written without it and said, and then the second
answer said most of it again. Now it depends on how far the first answer got:

- Still being worked on: the new line is written into the running claude turn. The CLI reads it at the next tool
  result, or as a turn of its own right after, and the hub holds every word until it has, so one answer covers both
  lines and the work is done once. That answer is stored as the reply to the first line; the second carries
  `meta.answered_by`, its own request ends with an empty reply, and the ears say the answer the moment it is in. A line
  from another device or under other screen lock limits never joins, and one whose turn fails or runs out of time
  gets a turn of its own.
- Written, but not said yet: the ears name the answers they still hold in `unsaid` with every line. The new turn gets
  them in its bracket, and `{"covers": [client id]}` on the stream tells the ears to hold them. They are dropped when the
  new answer is in, told to the hub as never heard, and said after all when the new turn fails. An answer that
  asks him something is never dropped.
- Said, or being said: the bracket quotes what he heard of it, up to where he cut it off or only its sum-up, and asks for
  only what is new. It reaches back `HEARD_S` (5 minutes).

A line about something else still gets a full answer of its own, beside the first. Where Jev was wrong or
unsure, the note tells the main brain to answer both in full, so nothing is lost.

## Several things in a row

He often says several things in a row. A turn that starts while an earlier one to the same persona is still
thinking, or its answer is still unsaid, joins that turn's burst (`voice/burst.py`). Diablo and Milim each have
a burst of their own. Each turn still goes to
the hub on its own and its reply lands in the chat, but nothing of the burst is spoken while it
grows: no first lines past the first turn's, no answers in order. Once the newest turn is in and he
has been quiet for `ears.burst_quiet_s` (2 s), the ears say the answers one after the other, newest first
(`say_burst`), each in its own words, voice and card, so what he hears is what the chat holds. The newest is
said whole. The earlier ones share `EARLIER_CHARS` (700): one that does not fit stops at a sentence, one with
no room left is only in the chat, and "The rest is in the chat." ends the burst. An answer word for word like
another is said once. The name of the one speaking drops the ones behind it. While practice is on every answer is said
whole, and one reply may run to `spoken.READ_CHARS` instead of being summed up, and only then comes the next
question.

Until 2026-12-12 a model folded a burst into one short reply. It retold the answers instead of saying them: asked
to introduce herself in Japanese behind another request, Milim said that she had done so, and the chat
held neither what was heard nor a sign that the answer was not (#609).

A turn alone is as before: a quick answer is spoken at once, a slow one says its sentences while
it works and the rest when it lands. A reply he cuts off with the name stops and is never said
again, the lines queued behind it included; only what Claude writes after the cut joins the next
burst. A turn of the
burst still thinking once nothing started or landed for 6 s is left behind: the answers that are in are spoken, and it speaks alone when it lands.

## One conversation floor

With both in use at once, Diablo and Milim take turns like two people (`voice/floor.py`, `TestTheFourCases` in
tests/test_floor.py). Until 2026-12-14 both shared one burst, one voice setting and one kept question. An answer that
landed mid reply switched the voice of the lines after it, a finished answer waited for the other's unfinished
one, and a "never mind" to one dropped what the other had to say (#690).

- One voice at a time: everything the ears say goes through one turn lock, the voice setup's own speaker too.
- The voice, the name and the card belong to the turn being answered. The hub's `persona` binds the turn. It
  changes who he is talking to only while that turn is his newest line, and never the voice while someone speaks.
- Whoever he spoke to last has the floor. While that one works on an answer, a finished answer of the other waits
  for at most `ears.floor_wait_s` (20 s) after his line. Measured on 682 spoken turns of one week, half of all answers
  have begun by 9.5 s, 70% by 20 s and 80% by 26 s, so a longer wait mostly holds a finished answer back for
  slow work. With nothing on its way from the one who has the floor there is no wait.
- Between the two there is a pause of 1.2 s (`HANDOVER_S`).
- After a question the mic opens at once, also when the other one has an answer ready. That waits until the window
  closes. What he says in it goes to whoever asked, unless a name opens it, and the hub
  never takes it as the answer to a question of the other one's (`questions.theirs`).
- "Never mind", "that's all" and the like reach the one he said it to, or both when he names both. Only that one's
  turns stop, answers drop and cards go. "Stop talking" and "be quiet" also drop the rest of an answer he had just
  cut off.
- An answer to an order from before he turned to the other one is late. It opens with a line saying what it is
  about (the T3 thread's title when that says enough), then says up to `LATE_CHARS` (240) of its own words and the
  question it ends on, and points at the chat for what is left. It is never streamed while it is being written.
- An answer he cuts off by calling the other one is kept. The chat marks it "Cut off". Once the floor is free the
  rest is said, behind a short line that it goes on. It starts at the clause he stopped in, so nothing he heard
  whole comes twice. A question he was stopped in is asked again whole. The mark goes once he has heard it to its end
  and every question in it whole, since a yes for a command as root leans on it. It is dropped when the floor
  has not come free within 3 minutes (`RESUME_S`) of the cut or of the answer's end, whichever is later, or when he
  talks to that one again, since that turn's bracket already says what he never heard. What a turn still working
  writes after the cut is said all the same. The name of the one speaking still drops the rest for good.
- A Japanese practice question gets its answer first. The other one's answer is said before the next question.

With only one of them in use none of this applies, and nothing waits longer than before.

## He speaks as he writes

Claude's text reaches the hub token by token. Once a message is plainly the answer, from its third sentence on, or at its end when it is shorter,
every sentence comes to the ears as its own `{"say"}` line the moment it ends (docs/api.md, Talking). A first line that arrives while the ears
still wait on a quick answer is said after 0.15 s instead of after the whole 1.5 s wait, and without
the thinking chime, since his voice says enough. The ears speak the lines as one reply: each is
fetched from Cartesia while the one before plays, one line ahead and no more, so a cut wastes at
most one fetch, and a quarter second of breath sits between them. The first line plays while it is still being
made (docs/voice.md, The first sentence). The first line takes the eyes Jev
has ready and never waits on them; the mouth is measured for every line. The reply stays open while
the next line comes within 8 s (`FOLLOW_S`) and no tool has started. A tool starting (the hub's
`{"step"}` line) ends it once the lines in hand are said and no next line came within 1.5 s
(`WORK_GRACE_S`, so a quick tool still leaves one reply), so the ears go back to listening while the
work runs instead of sitting in speaking; the lines written after the work are the next reply. Saying his name stops the line playing and drops
every line behind it. Streamed lines stop quietly before they pass 1200 characters: the ears hold the
ones after that until the whole answer is in. The final answer never says a sentence a line already
said. The lines streamed and the rest of the answer count together. Up to 1700 characters in all, the
held lines and the rest are said. Past that, the hub sums up what was not said, told what was so the
sum-up covers only what came after. When the sum-up fails, the rest gets what the lines left of the
1200, in whole sentences, and "the rest is in the chat" when not even one fits. The intro line is no
part of the reply and does not count towards the 1700. List items are said one by one, without their bullets.

## The head start

The quiet that ends a line lasts 1 to 7 seconds, and none of that is shortened. What used to follow it, one thing
after the other, now happens inside it (voice/headstart.py, #1107).

- Once the words so far leave nothing open (`endturn.mid_thought`) the ears send them to `POST /v1/chat` as
  `"tentative": true`. The hub thinks and writes and changes nothing, and its first sentence is made into sound.
  None of it is shown or played.
- When the quiet has lasted as long as it has to, `POST /v1/chat/settle` with `keep` turns it into the turn, and the
  sentence plays at once.
- He goes on talking: `keep: false` at the first block of speech, and the next pause may try once more, twice a line
  at most (`MOST`).
- Other words in the end or a hub that says `gone`: the line goes out the ordinary way.
- No answer to `keep`: it is asked once more. No answer to that either and the line goes out the ordinary way under the
  same `client_id`, which the hub runs once. "Still answering" (409) means it had kept it: the answer that comes down the
  head start is the one, or, when that broke off, the line is asked for every second (`AGAIN_S`) until the hub has its
  reply. Up to 3 lost connections (`AGAIN_MOST`) are tried again. What was said already is not said twice.

Only a hub whose `GET /v1/health` carries `"tentative": true` is sent one; it is asked at every wake, which opens the
connection as well. There is none in practice, dictation, speech control, a live session, a line he goes on with
or says over a reply, while another answer is on its way, for what the ears do themselves ("never mind", "text only", a
timer), or for an order to the computer (`for_the_hub`). `ears.head_start` 0 turns it off. A turn that had one keeps
`head_start: {"ahead_ms", "said_ms"}` in `turns.jsonl`: how long before the end of the line it was sent, and how long
before it the first sentence was in.

Two more things moved into the pause: the voice check runs beside the first transcription, and the words of a line of
more than 3 s of talk, up to 60 s of it (`AHEAD_MOST_S`), are read 1 s (`READ_AHEAD_S`) before the quiet at which they
are asked for. Neither decides when that is. Anything heard after that read, a word the voice detector is 0.3 sure of or
a sound twice as loud as the pause so far, and the words are read anew at the moment they always were, so a soft "and
uh" keeps his turn open. An earlier read, 0.35 s into the pause (1.2 s after long talk, `AHEAD_LONG_S`), is for the
head start alone. tests/test_turn_end.py holds the times and words of a table of lines to what they were before.

## Text only

With `ears.speak` 0 (Says his answers aloud in Settings) a reply is a card and no sound (voice/textonly.py): the lines
go up as they are written, no voice is asked for anything, and no beat or goodbye plays. Chimes stay, his name still
works while the lines come, and a question opens the mic as ever, with up to 12 s more to read it first. A long
answer is shown whole and never summed up. "Text only" and "speak again" change it by voice, and the hub keeps it.

What he asks to hear is said all the same: a message read aloud, "read it out", the tour, practice, the training of his
voice and clips handed to the ears. The hub is told `shown` for such a reply, so the brain knows he has it and no chat
calls it spoken.

## The intro line, and the beat when it is late

When a spoken line goes to Claude, and not to a plain command, a direct answer or a desktop act, the
first thing he hears is the intro line: one short prepared sentence for the kind of line it is and what it
is about, such as "Certainly, I will see to the reminder." (hub/intro.py, the lines in hub/intro_lines.json and in the folder of the part a subject belongs to). Jev says both in
the call he already gets for the line, so it costs no call of its own; only a line that answers a question asked aloud is asked about alone. It is chosen beside everything else the turn does, the main brain
included, and comes down the stream as `{"say": ..., "intro": true}`, so the ears say it like any first
line. The stream's `{"brain": "claude", "intro_s": ...}` tells the ears it is on its way, and a turn
alone then waits that long for it before it goes to the background, so the thinking chime never cuts in
ahead of it. After the intro he hears nothing until the main brain's final message, which is taken for the final one from its third
sentence on or when it ends (`voice.say_early`): its words before
and between tool calls are never said, so the next thing he hears is the outcome, a question for him or
what went wrong. The main brain gets the intro's exact words in its bracket, goes on from them, never
acknowledges again, and puts it right in a few words when the line misread him.

A line names the subject and never the details, so it cannot promise something he did not ask for. Jev reads
his words and the last thing the assistant said, when that held a question. Orders, questions that take looking
something up and his pick between things offered get a line; when he answers or guesses at a question, chats, says how he feels, thinks
aloud or asks plain general knowledge, nothing is said, no beat plays in its place, and the main brain's reply is the first thing he
hears (`intro_state` `silent`). When Jev is not sure of the subject the line names none; when he is not sure of the kind, slow or
off, there is no line and the beat plays. Lines rotate, so the same one does not come twice in a row, and now and then
the opening word is a Japanese one he has learned (hub/parts/practice/japanese.py `opened`). Until 2026-12-16 a small model wrote the line from his words: 1.7 s in the
middle, and a quarter came too late (#790). `python -m evals.intro` on the hub scores the choice on invented lines.

No intro is written for a line said while another answer is on its way: the ears would not say it in a
burst, and the main brain would be told he heard it. Once the main brain's message goes out without one, an intro
that comes later is never said.

An intro not there within `voice.intro_budget_ms` (2000 ms from the line's arrival) is dropped, and
the hub asks for the beat instead: a short line from the phrase bank, "Very well.", "At once.", "Allow
me.", "Certainly." or "But of course." (`voice/phrases.py` `BEAT`), only for an order. `voice.intro`
off skips the intro and asks for the beat at once. The clips are cached per voice id under
`~/.local/share/diablo/phrases`, and the ears fetch any missing one for the current voice themselves, so
no beat costs a speech call. It plays on its own thread, and only for a turn alone: not in a burst, not
over something he is already saying, and not with `ears.beat` set to 0. When his first sentence then
opens with an acknowledgement of its own ("On it", "Right away, sir"), that part is not said again: "On
it, checking now." comes out as "Checking now.", and a line that was nothing else is skipped.

## Where the time goes

Every turn keeps a timeline from the moment his name ended: the wake word firing, the checks, the
listening chime, his first and last word, the quiet wait, the voice check, speech to text, the hub
(with its own split: Jev and the whole hub turn) and then either the desktop act or the voice fetch
and the speaking. Loop lines count from his first word. Turns go to
`~/.local/state/diablo/turns.jsonl`, newest 2000 kept. `diablo-ears timings` draws the last ten as a
waterfall; `--last N` shows more, `--html FILE` writes a page.

A streamed turn adds its own points: `brain_back` when the hub asked for the beat, `beat_audio`
when the beat was first heard, `first_sentence` when his first sentence came in and `first_audio`
when the first sample of any reply reached the speakers. `diablo-ears timings --medians` prints the
median from his last word (`speech_end`) to each of them and to the end of the spoken answer, over
the last 200 turns or `--last N`, counting only the turns that reached that point. Turns logged
before these points existed show up as not measured. `shown` is when the first line of a text only reply was up.

Each spoken turn the hub answered aloud also goes to the hub once it is saved, its points and the
hub's split but never its words (`POST /v1/voice/timing`, docs/api.md). `diablo-ears timings --hub`
reads back the hub's stages of the last 20 such turns, with the median and p90 of each, over every
turn and over the conversational ones.

## Letting him breathe

A breath or a moment to think is quiet in the middle of a sentence, and the ears used to
close the turn after 1.2 s of it, with a 30 s cap that cut long requests off mid-sentence.
Measured on 889 of his dictation clips (9.3 h, `~/.local/share/gvoice/clips`, Silero at
0.5, 14,467 pauses between speech): the median pause is 0.38 s, 17% last over 1.2 s, 12%
over 1.5 s, 7% over 2 s and 3.4% over 3 s. Six clips in ten hold a pause past 1.2 s.

`voice/endturn.py` decides. After `ears.silence_s` of quiet the ears transcribe what they
have (the same speech to text as the final one, and the words are reused, so a finished
sentence is no slower than before). If the words end a sentence, the turn ends. If they
trail off, the turn stays open until `ears.silence_open_s` of quiet: a comma, a dash, three
dots, no full stop, or a last word like and, but, because, or, to, the, uh, um. A full stop
or question mark after a number, or after "please", ends it. Past 6 s of his talk he is telling
something at length, so nothing under `ears.silence_long_s` of quiet ends the turn, and the words
are read only then. If the check fails, the base quiet decides, or
the long quiet after long talk; with `ears.adaptive` 0, as in dictation, the base quiet alone.

Whisper ends a half line with a full stop too, and "I was thinking" is as short as "next song",
so until 2026-12-15 the first waited 2 s and the second 1 s. `endturn.mid_thought` now reads what a
line leaves open, whatever mark it ends on and however short it is:

| It leaves open | For example |
|---|---|
| a clause with no second half | "When I get home.", "Could you", "I was thinking about." |
| a list he has begun | "First, the lamp flickers.", "I have two questions. What time is it?" |
| that more is coming | "Here is the short version.", "Let me think.", "There are three things I want to change." |
| a filler | "Turn it up, um.", "Okay, so" |

Such a line waits `ears.silence_open_s`, or `ears.silence_think_s` after more than 6 s of talk, and
Jev does not end it early. Seconds of quiet that end a line, before and after:

| Line | Before | After |
|---|---|---|
| a command of 4 words or fewer | 1.0 | 1.0 |
| a whole sentence | 2.0 | 2.0 |
| 4 words or fewer, mid thought | 1.0 | 4.5 |
| a full stop, mid thought | 2.0 | 4.5 |
| over 6 s of talk, whole | 4.5 | 4.5 |
| over 6 s of talk, mid thought | 4.5 | 7.0 |

While the turn is held open the state stays `listening` and `ears.json`, `GET /v1/ears` and
`GET /v1/ears/live` carry `"holding": true`; the Voice page then reads "Still listening.
Take your time." No sound is added.

| Hub setting | Default | What |
|---|---|---|
| `ears.silence_s` | 2.0 | quiet that ends a short turn whose words are finished |
| `ears.silence_open_s` | 4.5 | quiet that ends a turn whose words trail off |
| `ears.silence_long_s` | 4.5 | quiet that ends a turn after more than 6 s of talk |
| `ears.silence_think_s` | 7.0 | the same, when the words leave something open |
| `ears.silence_short_s` | 1.0 | quiet that ends a short command: 4 words or fewer, said in under 1.8 s, not ending on "and", "the" or a comma |
| `ears.go_on_s` | 5 | seconds after a line is sent in which he can go on without the name, 0 for off (next section) |
| `ears.turn_max_s` | 480 | longest turn, in seconds |
| `ears.loop_turn_max_s` | 90 | longest line in speech control, so music cannot hold the mic |
| `ears.adaptive` | 1 | 0 reads no words and always waits the base quiet |
| `ears.own_voice_end` | 1 | 0 lets any voice keep a turn open, as before ("Only his voice keeps a turn open") |

Change one with `PUT /v1/settings/ears.silence_s` and `{"value": "2.4"}`. The ears reread the
hub's settings every minute, so it is live within one. The same keys in
`~/.config/diablo/config.toml` (as an `[ears]` table or quoted flat keys) are the fallback
when the hub is down. The old `silence_tail_s` only counts when no `ears.silence_s` is set,
and the hub always sends one, so change the hub setting. A restart of `diablo-ears` is needed once, to
load this code; the settings need none after that.

## Going on after the line closed

A line still closes on him now and then. The burst joins what he says next, but only when it woke the
ears with the name again: the mic was drained once a line was sent. For `ears.go_on_s` (5 s) after a
line goes to the hub, while its answer is on its way, `voice/goeson.py` listens on:

- The answer is held from the moment he talks. With nobody talking it is said as soon as it is in,
  as before, so this adds no wait.
- After 1.6 s of speech the voice is checked, and it has to be his for certain, since no name opened
  this: `ownvoice.surely_his` wants 0.82 against his windows in the line he just said and 0.75 against
  `talk.npy`. Another voice, talk too short to judge (under 1.2 s) or doubt that lasts 4 s is let go and the
  answer is said. On the LibriSpeech turns below, 78% of a speaker's own talk was taken within 4 s; of
  strangers' talk none at the first check and 2% within 4 s.
- What he says is a line of its own to the same persona, sent with `continues`. The hub never runs it beside
  the first, as a quick path or as the answer to an open question, so it joins the turn still working or takes
  over the answer not said yet, and he hears one answer (see "He never hears the same thing twice").
- The name goes first: "Diablo, lights off" in those seconds is a wake like any other.
- It is off in speech control, practice and an interview, and talk while he dictates, is on a call or has guests over
  is not taken.

## Only his voice keeps a turn open

Any voice used to break the quiet. With people talking in the room a turn stayed open until
`ears.turn_max_s`, and Whisper wrote their sentences into the request. `voice/ownvoice.py`
now judges whose talk it is while he speaks:

- Every 0.64 s of new speech, the last 1.6 s of speech is scored on a thread of its own, so
  the mic loop never waits. A window at 0.75 or more against `talk.npy` is his for certain,
  and those windows make a print of the turn itself: the same mic, room and music. Once there
  is one, a window is someone else's when it is under 0.68 against it and under `talk_min`
  plus 0.06 against `talk.npy`; before that, when it is under `talk_min` less 0.05. On 1.6 s windows strangers in a room scored 0.50 to
  0.70 against `talk.npy`, too close to his 0.66 to 0.90, but against his windows in the same
  turn 95% of theirs sat at 0.66 or under and 99% of his at 0.78 or over.
- Between his and clearly someone else's a window is unsure: 0.60 to 0.68 against the turn's print, or up to
  0.06 under the bar of `talk.npy` before there is one. It has no vote, so talk that runs straight on from his own
  stays his and is neither quiet nor cut (2026-12-15: 2 s of his own talk was called someone else's and closed
  his line). After a pause of 1 s, after 6.4 s of speech with no window of his, or before any window was his, an
  unsure window counts as someone else's, as before. The Timeline has `own_unsure`, the unsure windows, and
  `own_low`, the lowest score against the turn's print.
- With sound from the speakers during the window, or before the name, `talk.npy` alone never
  calls a window someone else's: his talk over a song scored 0.43, and a song alone 0.44 to
  0.56. The turn's own print still can, with the barge-in slack of 0.1.
- Each window votes on the speech in it; most votes wins, and a tie is his. Their talk counts
  as quiet. Talk that runs straight on from theirs, with no pause, is theirs until a window
  says otherwise, or a stranger who never pauses would hold the turn open. Quiet that comes
  from their talk ends a turn 1.6 s later than real quiet: when he picks up again over them,
  his voice needs about that long to win a window back.
- Before speech to text their stretches are cut out, but only where two windows called the
  speech someone else's and none called it his, keeping 0.16 s next to any other speech; a
  stretch under 0.5 s stays. So his reply straight after a stranger, which only the newest
  window has heard, is never cut. The end of turn
  check and the voice check read the cut audio. A turn with nothing of his left counts as
  nothing said.
- Unknown is his: a window the voiceprint could not score within 3 s, one with too little
  speech in it after resemblyzer's own trim, and one that came while the voiceprint thread
  was busy, which is skipped rather than queued in front of the request's own voice check.
- Normal turns, speech control lines and dictation pieces all use it. A dictation piece needs
  1.6 s of speech before it gets a window, so short pieces are as before; a long one ends on
  his own pause, and the room's talk is not typed.

The unsure band was set on 24 LibriSpeech speakers, four turns each, every turn in a simulated room of its
own and the talk print made from the speaker's other three turns. Share of the windows not sure to be the
speaker that were called someone else's once the turn had a print:

| Someone else's under | The speaker's own windows | Strangers' windows |
|---|---|---|
| 0.68, before | 12.8% | 69% |
| 0.60, now | 5.0% | 47% |

So more of a stranger's windows are unsure now. That holds the turn only when they start within 1 s of
him, and for 6.4 s at most. His own recordings have not been measured with the band yet.

Measured with `scripts/ownvoice_eval.py` on 12 of his held out dictations of 5 to 14 s,
each mixed in a room with a LibriSpeech stranger or a song, cleaned with RNNoise and replayed
through `record()` in real time with a probe that reads every line as finished. Seconds from
his last word to the end of the turn, median and worst:

| Case | Before | After | Cut off | His speech kept | Their speech left in |
|---|---|---|---|---|---|
| him alone | 2.2, 2.2 | 2.2, 2.2 | none | all | |
| a stranger talks on for 10 s after him | 12.2, 15.5 | 6.2, 9.2 | none | all | 80% |
| a stranger 9 dB under him, and on for 10 s | 8.4, 15.5 | 4.6, 12.3 | none | all | 96% |
| a song 9 dB under him, and on for 10 s | 2.5, 12.8 | 2.5, 12.8 | 1 of 12, both | 94%, both | 99% |

Before, a stranger who kept talking held the turn until they stopped, 90 s at the most. With
them talking on, a turn now ends about 4 s past the usual quiet: the 1.6 s above, and the
first second of their talk, which still counts as his while the windows over it are mostly
him. That first second and their last 1.3 s, which fewer than two windows have heard, are
what is left of them in the audio; the shorter turn is most of the gain. The one cut off
under the song is a clip with a 6.7 s pause of his own, the same before and after; under a
song the print abstains, so nothing changes there.

`ears.own_voice_end` set to 0 turns it off. Each turn's timeline notes `own_windows`,
`own_others` (the windows that were someone else) and `own_cut_s`.

## He never answers the speakers

The mic hears the room, and the desktop box has no echo canceller, so `voice/speakers.py` listens
to the default sink's monitor, the exact audio going out, through `parec`.

- A second wake detector runs on that audio. A mic wake within 1.5 s of the speakers
  scoring half the threshold or more is refused: a video, a voice note, or his own voice
  from another app saying "Diablo".
- Music in the mic drags his voiceprint down: wakes with Spotify on scored 0.753 and 0.738
  against a 0.754 minimum. When the speaker tap carried sound (`MUSIC_RMS`, 0.01) in the 2 s
  before the name, that turn's request check gets the barge-in slack of 0.1. The window ends
  at the name, so his own chimes never count; the voice loop gets none.
- The name that wakes the ears gets no slack (`name_ok`, 2026-12-10); the name over his reply
  keeps it. With the slack, a YouTube video woke
  Milim at a voice of 0.760 against her 0.815 and "I think." was too short for the request
  check. All 6 wakes in the journal that needed the slack were the video or the music, and every
  real call made with sound on cleared the bare bar, the lowest by 0.034.
- **The detector is not asked while the ears play anything** (`voice/ownsound.py`, 2026-12-09).
  A proactive line, "Launcher Diablo: ... waits on you, sir", woke the ears on their own
  voice: the mic's detector fired at 1.000 while the tap scored the same line 0.04, since a
  score on the digital signal says little about how the mic hears it through the room. So
  whoever plays a sound opens a span: every reply clip (`playback.Output`, from the moment it
  is queued to the moment its last sample leaves the speakers), the spawned fallback player
  and every chime (`chime.play`, its length plus the 0.35 s a player takes to start). Both
  loops that feed the detector (`ears.loop` and `ears.speak_until_named`) leave out each mic
  block stamped inside a span or `ears.own_speech_tail_s` after it (0.35 s, 0 to 2) and reset
  the detector on the first block after, so nothing of his own voice is left in it. A span
  nobody closed lets go after 45 s. `ears.own_speech_gate` 0 in the hub settings brings the
  old behaviour back. A real wake right after a line works once the tail is over; the
  detector fires after the name ends, so a name started at the end of the tail still counts.
- **The owner can cut a reply off with the name while it plays** (`voice/echo.py`, 2026-12-11).
  The mic runs through an echo canceller while the ears play: Speex's (libspeexdsp, through
  ctypes), on the raw mic before the noise filter, against the speaker tap, the sink's monitor.
  The stamps put the tap 780 ms off the mic on the desk box, so the two are lined up by measuring:
  a worker thread finds the tap's sound in the mic (GCC-PHAT over 1.5 s, 200 to 3500 Hz, within
  1.5 s of where the stamps say), takes it once it has found the same place twice, half a second apart, and
  checks it again when a sound starts, every 6 s of playing, and at once when the stamps say mic samples went
  missing, which a crowded box does without a word. It looks only while the speakers are over
  -46 dB: under that 5 of 44 looks at the desk were seconds off, over it none of 39. A chime that rang a second or two ago fits
  just as well as the one ringing now, so a place within 0.5 s of where the stamps or the line up in use put it goes first
  (`NEAR_S`), and any other has to be found twice in sound that shares nothing. Until 2026-12-22 it did not: 10 of 64 replays of two
  chimes moved to the wrong one, and 6 of those stayed there for the whole next reply, since it was only looked for around the wrong
  place. Now it is 4 of 60, right again within a second and a half of the next reply. Both are PipeWire streams
  on one clock, so counting samples keeps them lined up; a mic overflow or a reopened tap starts over. When he is about to go quiet for
  somebody talking over him, the last 0.3 s are first held against the tap (`Echo.own`). What is mostly the speakers is his own
  voice let through, after lost sound or while the canceller learns a room, and he talks on. If the mic is out of step by up to
  0.2 s the line up moves by that much at once, and the canceller keeps what it learned, since the room is the same. The
  canceller is given the tap 20 ms ahead of the echo it measured (`LEAD_S`), since it cannot take out a sound
  that reaches it before its reference. Until 2026-12-22 it was given 50 ms behind, which took out nothing:
  0.2 dB in the room. A mic piece whose reference is not here yet waits for it, about 100 ms at most: the tap comes in
  bursts, and one piece in ten was early. None of this runs in the sound card's callback: that only puts the piece
  away, the card keeps 0.1 s for it when it is late (`Mic.BUFFER_S`), and a thread of the mic's own cleans what came
  (`Mic._clean`). A slow moment is then a delay and not a hole. Done in the callback, a busy box dropped bits of the
  mic all the time without a word: the line up moved 745 times in six days, in some replies every 8 s, and the words
  of a request went through the same mic. Until the first line up,
  about 4 s into the first reply after a start, nothing is cleaned and the gate above stays
  shut, as it does whenever libspeexdsp is missing (`ears_echo` 0 in config.toml turns the
  canceller off). The mic marks each 80 ms block it cleaned whole; `speak_until_named` feeds
  those to the detector inside a span (`ownsound.Mute(cleaned=True)`). A name heard that way
  must pass the tap (the speakers did not say it), a level floor and the voice check: the
  loudest 80 ms of the last second at least `ears.barge_floor_db` (-42 dB), or
  `ears.barge_floor_named_db` (-34 dB) while the line playing says Diablo or Milim itself. On
  the desk box his own "Diablo" from the speakers fired the detector at -47 to -57 dB after
  cancelling, while 95% of the owner's 368 kept wakes peak above -42 dB and half above -27 dB.
  Run over a reply recorded in the room with four of his kept wakes mixed in, the canceller
  lined up 3 s in, all four wakes cut the reply and none of his own three names did.
  `ears.barge` 0 shuts it off again. The gaps between a reply's sentences hear the
  name as before, with the tap and 0.1 of slack on the voice check.
- A cut drops the line playing and every one behind it, gives the held sound back, stops the
  mouth and the reply card, and starts a new turn with the listening chime. The ears tell the
  hub which lines he heard to the end and which one he stopped (`POST /v1/voice/cut`, by the
  client id the line went with), and every later bracket says beside that turn that he cut it
  off and never heard the rest (hub/cutoffs.py, docs/api.md).
- A reply that stopped part way keeps its place: cut off, a read aloud he stopped, or a long one summed up.
  The ears send the words really heard, up to the one he stopped on (`captions.words_heard`,
  `POST /v1/voice/place`), and the hub finds them in the written reply (hub/heard.py) for the chat to mark.
  Read to the end, also after "read it all", the mark goes.
- While he listens, from before the listening chime to the done chime, every MPRIS player
  that was playing (Spotify, Firefox, Anibeam) is paused, then exactly those resume. A
  request to pause the music runs after that, so it sticks.
- While he speaks, other sound is held for the whole reply, by the same mechanism and the
  same crash file (`voice/speakers.py`, `SoundHold`). It is reference counted, so his
  listening turn, which can start while a reply still plays, joins the reply's hold, and the sound goes back once, to what it
  was, and only where he has not touched it since (a player he stopped stays stopped, a
  volume he moved stays moved). After the last reply releases it waits `speech_hold_gap_s`, so
  a second reply, or his next turn after cutting one off, never lets the sound pop back
  up in between. His listening hold gives the sound back at once, so a request to pause
  the music is never undone by a late resume; the thinking time before a reply is not
  bridged. If the ears die inside a hold, the next start gives the sound back from
  `~/.local/state/diablo/media-held.json`; a stop (SIGTERM) gives it back on the way out.
  Only replies played on this computer hold anything; Telegram and the phone never reach
  the speaker.

  The hub settings that steer it, all optional:

  | Setting | Values | Default |
  |---|---|---|
  | `speech_hold` | `gvoice` (his rules in `~/.config/gvoice/settings.json`), `dim`, `pause`, `off` | `gvoice` |
  | `speech_hold_dim_to` | 0 to 100, the level `dim` and `pause` use for sound that cannot pause | gvoice's `dim_to` |
  | `speech_hold_gap_s` | seconds a released hold waits for the next taker while the conversation goes on, 0 to 30 | `1.5` |

  `dim` dims everything to the level, `pause` pauses players and dims the rest. Both keep
  an app he marked "nothing" in gvoice out of it. Set one with
  `PUT /v1/settings/speech_hold`; the ears read it within a minute.
- The setup pauses the players. A take said while the computer still played sound is kept
  and learned all the same, only marked `bled` in the session.

## Talking over him

While he speaks, and for 4 s after, the owner can just start talking (`voice/modules/talkover/`, #521). Asleep he needs
his name as always, and the name still cuts a reply off as before.

An earlier version did this live and was given up: it stopped a reply for good on a quarter of a second of anything
that sounded like speech, so a cough or a video ended it. Hermes Agent goes quiet first and decides after, and that is
what this does:

1. **Hear.** Every mic block the echo canceller cleaned goes through Silero. Six of eight frames of 32 ms over 0.6, and
   louder than -50 dB, count as somebody talking.
2. **Go quiet.** The voice fades out in 60 ms and keeps its place (`Speaker.hush`, `Output.hold`). The mouth rests and the
   card stops on that word.
3. **Make sure.** From half a second of speech on, every 0.4 s and on every pause, a thread asks two things of what was
   said so far: is it the owner's voice, and are there real words in it. A voice that is somebody else's settles it before
   anything is transcribed.
4. **Stop or go on.** His voice and real words stop the reply for good. Somebody else's voice, no words, nothing decided
   after 2.4 s or an answer that never comes: he goes on from the start of the word he stopped on.

What counts as words (`words.py`): "mm", "yeah", "okay", a laugh and the like do not, in English and Danish. "Stop",
"wait", "no" and "hold on" count from the first one on, everything else after half a second of talk. Four words or more
that stand in the line he is saying are his own line heard back and count as nothing.

Whose voice it is: resemblyzer, which the wake check uses, needs over a second. This is CAM++ from 3D-Speaker (30 MB, ONNX, one
thread, about 50 ms a look), against a print made on the box from the owner's dictations. `deploy/talkover-install.sh` fetches the
one, with a second model for a word alone, and makes the other. It is given the speech alone, with the silences cut out: the quiet round a word makes any voice less
its own. At a bar that 0.3% of strangers' short words clear, 66% of the owner's do that way, and 49% with the silences in. The more he
says the higher he comes out, and a voice much like his hardly does, so the bar rises from 0.40 to 0.50 in the first second and a half
(`BARS`). Heard through the whole path, canceller and all, 88% of the owner's clips get over it in the first dip, 76% with music in the
room and 56% said quietly. Of 146 public speakers one scene in 293 did. A voice closer than theirs, a brother's say, may still pass.

Two people can talk in one dip: a "yeah" of his and somebody's answer, or their question and his "yeah". The two together sound enough
like him, so a dip is cut at every pause of 0.2 s, and longer talk into pieces of 0.8 s (`PIECE_S`), and each is judged by itself too. The
last piece has to sound like him, and what counts begins at the first pause after the last piece that does not. So somebody else's words
are not judged together with his, but for a few tenths of a second when there is no pause at all between the two.

One word on its own is the hard case: a stop and nothing else, with a pause after it. A third of a second of voice says more about the
word than about who said it, so `takes.py` takes the word out. The mean print of the "no" and "stop" of a thousand strangers is subtracted
from what was heard and the mean print of strangers' talk from the owner's, and only then are the two compared. Two models do that, CAM++
and ERes2NetV2, and the mean of both has to reach 0.225 (`takes.BAR`), or 0.195 for a "stop" he has taught (`TAUGHT_BAR`). No more strangers get
over that than over the one bar of 0.28 that was here before.
A word that did not is remembered for 6 s: said again, the two are judged together too. Only a bare stop is remembered like that. Somebody
else's "no" within those 6 s can then be the second one, after a "stop" the owner did say.

**How he says it** is learned word by word: "stop", "no" and "nej". From three takes of a word on (`FEWEST`), their mean counts for 0.4
of the score of that word (`TAKEN`), and the newest 20 count. The takes come from two places:

- **What he says anyway.** A recording the ears keep, a line he said to Diablo or a dictation, that opens with one of the words before a pause
  gives a take when the talk after it is surely his. The ears record nothing for this and keep nothing longer. They go through what is there
  at a start, then learn from each line said to Diablo as it is kept, and from his dictations at the next start after a name was trained. All of
  it only while the switch is on; turned on later, the first line brings those before it along.
- **A step of a minute.** Start, beside Teach him under Your voice, asks him to say "stop" and then "no" eight times each. It
  runs as the setup does, but writes down no sound at all. Each word has to sound like him without any take, and when most of them do not,
  none of them count.

A take is 704 numbers in `~/.local/share/diablo/talkover/words.npz`, readable by him alone, never the sound, and never leaves the box. Your voice shows
how many he has of each word, and Forget drops them all; nothing said before that moment is learned again. `GET /v1/ears` carries the counts as `stops`.

- **After a reply** the window stays open past its 4 s, up to 2.6 s more, while he is talking, and a small pause does not close it.
- **On its guard.** Once somebody else goes on talking although he went quiet, or two dips came to nothing, he keeps talking until a
  second of speech, or 0.6 s and a pause, sounds like the owner (`WARY_BAR`), and stops only for a voice that is surely the owner's
  (`SURE`). What ends the moment he goes quiet was likely his own voice in the room, and puts him on no guard the first time. The replies of the next 90 s
  start that way too, so a video in the room costs a dip or two and not one a sentence. After a reply has ended it is the same.
- **The first words are kept.** The talk so far opens the next line, from up to 1.2 s before the first word, or on its guard from the
  last pause on, up to 6 s back: no listening chime, no name, and the mic is not drained. The request check gets the barge-in slack
  of 0.1, as after a cut by name.
- **A bare "stop" only stops.** Nothing is sent. After a bare "wait" or "no" the ears stay open for 8 s without a sound.
- **What the brain learns** is what it learns from a cut by name: the lines heard to the end and the one he stopped, up to the word
  he went quiet on. A question he heard to its end is the one his words answer; one he never heard asks him nothing.
- **In speech control** the same talk opens the next line, so nothing said during a reply is lost (#25). A bare "stop" over a reply
  stops the reply and leaves speech control on.
- **Not while he talks to others**: on a call, with guests, dictating into another window, and in a practice talk or the tour the
  name is needed. A block the canceller could not clean counts for nothing, so for about the first 4 s of talk after a start the name is needed too. If
  one of these begins just after he went quiet, he goes on.
- Nothing of it leaves the box: the words come from the local Whisper, never from the hub's cloud fallback.

`ears.talk_over` 1 turns it on (Interrupt him just by talking in Settings; 0, the default, leaves it to the name), and `ears.barge` 0
turns both off. Without the model or the print, or with `talkover = false` under `[modules]`, the name is what stops him.

### How well it works

It is off because it does not catch enough yet. The bar was nine of ten cut-ins for every kind and no false stop in ten hours.
**No kind reached nine of ten, and the first three here are far below it.** Over all of them 406 of 524 were caught, 77%.

| The owner talks over him | Stopped | Stopped too late |
|---|---|---|
| Somebody else talking in the room | 23 of 44 (52%) | 6 |
| Music in the room from something other than the computer | 27 of 44 (61%) | 5 |
| The owner's voice at about a sixth of its loudness | 28 of 44 (64%) | 5 |
| On his guard, as after a video in the room | 34 of 44 (77%) | 5 |
| Over a reply, recordings of all ages | 49 of 59 (83%) | 5 |
| Just after a reply, recordings of all ages | 49 of 59 (83%) | 0 |
| Noises in the room | 37 of 44 (84%) | 4 |
| Music from the computer | 37 of 44 (84%) | 5 |
| Over a reply, recordings of the last three weeks | 70 of 83 (84%) | 5 |
| Just after a reply, recordings of the last three weeks | 52 of 59 (88%) | 0 |

One word and nothing else, with the plain voiceprint from before and as it is told now (#1095). The takes are never from the recording
the word itself came from:

| | At the first try | Said again within 6 s |
|---|---|---|
| The owner's own "no" and "stop", plain voiceprint | 30 of 94 (32%) | 48 of 94 (51%) |
| The same, the word taken out, without takes | 42 of 94 (45%) | 58 of 94 (62%) |
| The same, with takes of the word | 48 of 94 (51%) | 70 of 94 (74%) |
| 19 public speakers, plain voiceprint | 40 of 48 (83%) | 42 of 48 (88%) |
| The same, the word taken out, without takes | 43 of 48 (90%) | 44 of 48 (92%) |

So nine of ten at the first try is not reached for the owner. His words there are 26 the ears had kept, most of them the quick first word
of a dictation, and only four are "stop". Words said on purpose, as in the step under Your voice, should do better, which is still to be
measured. The name stops him either way.

Strangers do not get through more often than before. Over his voice, 1402 times "no" passed 0.2% before and 0.2% now, and 1359 times
"stop" 1.6% before and 1.5% now. The bars were set on these same words. In the hours below, which played no part in that, strangers said a
word the check was asked about 33 times, and it let none through.

What must not stop him:

| | Stopped |
|---|---|
| 11.8 hours of other sound over his replies, about an hour each, judged with three takes of "stop" and six of "no": people talking, music with people talking, singing in the room, music in the room, a video and music from the computer, single words such as "stop" from strangers, coughing, typing, noises in the room and his own voice alone | 0 times |
| The owner's "yeah" and somebody else's words, in either order, 111 of them less than 0.16 s apart | 0 of 153 |
| "Mm", "yeah" and the like from the owner | 0 of 8 |

Going quiet for nothing is not rare: about 107 times an hour in all that sound, half a second each. With only his own voice in the room it
is about 11 times an hour. It was about 50 before #1111, all of them where a crowded box had lost a piece of the mic's sound.

Measured on 2026-12-23 on the desk box, the two rows with "yeah" the day before, when a lone word was still told by the plain voiceprint: the owner's kept dictations said over his replies in
simulated rooms, through the real playback, canceller, noise filter and watch. A cut-in counts when he stops within 4 s. Off his guard he
goes quiet 0.37 s after the first word (0.9 s in nine of ten) and has stopped for good after 1.7 s (2.8 s). Of the first three words
1099 of 1218 are kept, so the canceller does not swallow them. The box was busy, with a load of 2 to 11, but the bench keeps its own clock.

Before somebody else's words were kept apart from the owner's it caught 9 of 10 in most kinds, and stopped for the wrong voice. What
is missing is a voice check that knows the owner better: under music, beside another voice and when quiet the owner's score comes out
between 0.36 and 0.44, where the closest strangers are. Two models judging together got 9% more of quiet speech over the bar and
nothing more under music (#1096).

Limits the bench does not show: the owner talking to somebody else in the room while he speaks stops him, since it is the owner's voice
with real words in it, words said just between two parts of one answer can be lost, and of a line said in two only the second half is
sent when the first was too little to tell his voice by.

## Other sound goes quiet while he talks

`voice/duck.py` turns every other app's stream down while a conversation is on: from the
listening chime through thinking and the reply, and the whole of speech control and dictation
to Diablo. The sound comes back the moment the conversation ends, with no linger. It works per
stream, on each playback stream's PipeWire soft volume (`pw-dump` to read, `pw-cli set-param`
to write), so his master volume is never touched, and it looks again every 0.25 s, so a video or
song that starts mid-conversation goes down too.
Diablo's own voice and chimes (`Diablo`, `pw-play`, `diablo-voice`) are never touched, and
neither is an app his gvoice rules mark "nothing".

Discord in a call is left alone too, by the duck and by the holds: no dim, no mute, no pause, while
he talks to Diablo and while a reply plays. A Discord client that holds a microphone is in a call.
Joining one mid-conversation brings a turned down Discord back up at the next look, and without a call it goes
down like any other app.

- It never writes the volume pactl and the mixer show. WirePlumber saves that one per app and
  hands it to the app's next stream, so ducking through it once left a chat app and the
  browser saved near silent for good (#513). The soft volume is never saved: a stream that
  closes while down leaves its app as it was. Any write to a stream's props, even one that keeps
  its volume, puts the mixer volume back in charge, so the duck says its level again on every
  0.25 s look. An app the old pactl duck left saved low (an orphan in an old `ducked.json`) has
  its next stream that starts at that level lifted back, for up to 14 days.
- Afterwards each stream's soft volume goes back to its own volume, which is exact. A volume he
  changes while it is down wins at once, since a mixer write beats the soft one, and stays.
- What is down is in `~/.local/state/diablo/ducked.json`: a crash gives it all back on the next
  start, a stop gives it back on the way out, and a `pw-dump` that does not answer keeps the
  list to try again. The ears own it, so a hub restart cannot strand anything. On start and
  every 30 s with no conversation on, a safety net lifts any stream whose soft volume still
  sits below its own.
- The holds above leave the dims to it: a stream it turned down is never dimmed by a hold as
  well. A hold's own dims go through the same soft volume, never through gvoice and pactl, so
  the duck and a hold can never take each other's lowered level for a stream's own. Pauses
  and mutes still go through gvoice as before.
- A paused video never plays again before its sound is back (the owner: "There shall never be a
  moment where video is playing that was playing before, where there is no audio"). A hold that
  is about to resume a player first has the duck give the sound back and waits for it. When the
  conversation is over, the hold skips its gap and the duck's end hands straight on to it, so
  the sound and the video come back in one step, the sound first. A player resumed in the
  middle of a conversation, such as after he stops talking and Diablo thinks, gets its sound
  back and stays up for the rest of that conversation.
- Settings, in `~/.config/diablo/duck.json` (`{"on": true, "level": 20}`), on the central card's
  Settings under Ears: the switch and the level (10, 15, 20 or 30 percent of each stream's own
  volume). `POST /v1/ears/duck` on 127.0.0.1:8758 takes `{"on", "level"}`.
- "Don't turn it down", "stop ducking", "keep the music up", "leave the sound alone" keep the
  sound up for the rest of that conversation: no duck, and the holds take nothing either, no
  pause, no dim, no mute. The ears handle it with no model; a line that asks for more than that
  keeps the sound up and still goes on to the brain. The brain's
  `keep_sound_up` tool does the same from any channel (`on` false turns it down again): the hub's
  `POST /v1/ears/duck` sends a `duck` event, and `presence/busy.py` hands it to the ears. Asked
  between conversations, it holds for the next one if that starts within 10 minutes.

## Offers from the hub

`POST /v1/ears/say {"text", "ask", "persona"}` on 127.0.0.1:8758 takes a line the hub says on its own, an
offer from hub/parts/desktop/proactive.py or a check-in from hub/parts/desktop/checkins.py (docs/proactive.md), which `voice/quiet.py
say` or `tell` sends over ssh; `DIABLO_SAY_AS` in their environment becomes `persona`, the voice it is
said in (meals as Milim, the rest as Diablo). The ears queue it like a
finished answer, so the main loop says it at once and the question window opens after it. They refuse
with 409 and the reason while he talks to Diablo, dictates, or something else waits to be said.

## Back after a restart

After every restart of the hub, one he ordered or one after an update, the orb shows up at the desk by itself in its
listening state, with the listening chime, and his next words are taken without the name. It is the window that opens
after a spoken question (`ears.question_follow_s`), with no question in it, so a command works in it as after a wake. Silence
closes it with no sound. `restart.listen` off switches it off, and so does `ears.follow_s` 0.

`hub/parts/desktop/back.py` decides, once per start of the hub. For up to two minutes it waits until the ears have
reported to this very process, the orb's event stream is open on it (`GET /v1/events?orb=<box>`), the brain's session is up
and no turn runs. The ears report again every 2 s for the first 90 s a hub does not answer, so this takes seconds. It waits out a
dictation, and for a sign that he is at the desk: the pointer or the focused window moved, or he said something there, in the
last `proactive.active_min` minutes. It stays away with the screen locked, while he sleeps, with guests, in streamer mode, in
a call or a recording, with a window fullscreen, during practice, in the quiet hours, and when he talks to Diablo already. One he ordered
himself also opens in the quiet hours. Restarts within 10 minutes of the last time he was shown open nothing, except one he ordered.

Then `python3 -m voice.quiet open` posts to `POST /v1/ears/open {"key"}` on 127.0.0.1:8758. The ears look at the lock, a
call, guests, dictation and practice once more and refuse with 409 and the reason, or open the mic in the main loop. A key counts once.

The line about the restart in the app is written after the mic has closed and his turn is over, 3 minutes at most, so it
never holds up what he says (the `restart line waits` hook). It is never spoken. Each start leaves one row in the hub's
`restarts.jsonl`: `listening`, or `quiet` with the reason.

`tests/test_back.py` holds the order, the quiet cases and the repeats.

## Reading a message aloud

Every line he says at the desk is kept as Opus with the time of every word, under
`$XDG_DATA_HOME/diablo/spoken` (voice/spoken.py), one file per line and persona, up to 8 GB, the ones heard
longest ago first to go. A line another voice
stood in for is kept apart and never read back. It never leaves the box. `DIABLO_SPOKEN` moves it or turns it off.

`POST /v1/ears/read {"text", "persona", "message"}` on 127.0.0.1:8758 reads a chat message aloud in that
persona's voice, which is how banditshell's chat window does it. The message is split into the sentences
he would say; the ones he said before come from the kept audio at no cost, the rest go to the voices of
`tts.order` and are kept in turn. His mouth, the hold on other sound and calling his name over it work as
for any reply. The card in presence.json carries `message`, the id the caller gave, so the caller follows
its `said` word times, and the orb leaves that card out. `POST /v1/ears/read/stop` ends it. A second
message takes the first one's place; while he is talked to it is a 409 with `why`.

## Setup, in the desktop app

`deploy/ears-install.sh` installs openWakeWord into `.venv-voice`, the `diablo-ears` command
with zsh and bash completion, and enables the service. Until a model exists the service waits
and sends one desktop notification per boot that points at the app.

The setup page (in the old desktop app, being rebuilt around the orb) shows his state, how well he knows the
voice, live bars for the mic, the speakers and the wake score against its threshold, the last
wakes and why each was answered or refused, and the setup itself: what he is saying, a dot
per name heard so far, a Done button, and the learning's progress.

The setup runs inside the service (`voice/ears_train.py`, a `Session`), which hands it the
mic only while it records. The learning runs as `python -m voice.ears learn` in a capped scope
and reports JSON lines, with the mic back in the ears' hands: he answers as usual while he
learns, and the new model loads by itself when it is written. The page talks to the service's
control panel, `voice/ears_api.py`:

| Call | What |
|---|---|
| `GET /v1/ears` | state, model numbers, live levels, last wakes, wakes kept since the last learning, the session |
| `POST /v1/ears/train` | `{"fresh", "retrain"}` starts a session; during a turn it starts once he has finished his reply |
| `POST /v1/ears/train` with `{"word": "stops"}` | starts the step that learns how he says "stop" and "no" |
| `POST /v1/ears/stops/forget` | forgets how he says them |
| `POST /v1/ears/train/done` | ends the name step and keeps every name it heard |
| `POST /v1/ears/train/stop` | stops it, or the start still waiting, takes kept |
| `POST /v1/ears/listen` | `{"on"}` turns listening for the name on or off |
| `POST /v1/ears/review` | `{"action", "id"}` one step through the near misses |

It binds to 127.0.0.1:8758, and POSTs need `X-Diablo-Ears: 1`, so a web page cannot start a
session. `diablo-ears train` and `status` still work from a terminal
over the same API.

## What the setup records

One open recording of his name, said as many times as he likes with a short break each time.
There is no tick, and nothing is said about a take. The loudness curve does the splitting
(`wake.name_takes`): every run of sound 12 dB over the room is a take, and the quiet between two
is the break. A take is kept on the audio alone, never on what the model or the recogniser makes
of it: if he says it his way every time, that way is learned. Only four things leave a sound out,
and the card names the take and the reason: cut off by the start of the recording, cut off by
its end, shorter than 0.2 s (a click), or longer than 2 s (not one word, and more than a training clip holds). Anything under 0.1 s
is a tap and not a take at all. Two names run together count as one take. Each name is saved
with up to 0.3 s of room on each side, never reaching the next one, the breaks are saved as this
room (`samples/room/*-names.wav`), and the whole recording is kept in `samples/recordings`
(newest 20, set aside with the takes on a start over), so takes can be cut again later.

Training uses every saved take as it was said (`wake.take_word`), first sound to last, and only
drops one with no sound in it. Before it trains, it asks the installed model which takes it
sleeps through (`wake.missed_by_model`); those are the ways of saying the name it does not know
yet, and each is learned twice as often as the rest.

The step ends on Done, after 10 s of quiet once he has said it 10 times, after 45 s with no name
at all, or at five minutes. Stopping keeps every name heard so far.

Takes from older setups stay and keep training: near words in his voice (`samples/notname`),
noise he made (`samples/noise`), read sentences and free talk (`samples/speech`) and the room.

The service also keeps a 2 s clip of everyday sound about every 20 s while asleep, when
something happened and nothing scored like the name (`samples/ambient`, newest 4000 kept).
Everything from this mic that is not the name is what stops the model from learning "this
microphone" instead of "Diablo".

RNNoise (`voice/denoise.py`) cleans the mic stream before anything listens, and every
recording before training, so training hears what the live mic hears.

## Every wake teaches him

Every wake that gets as far as a turn keeps the 2 s the detector fired on, labelled by what
came after it (`ears.wake_label`):

- Nothing said within the 6 s, or only noise: a misfire, `samples/live-neg`.
- He says it was not him, a short line such as "I didn't say it", "the video did", "that
  wasn't me" or "false alarm" (`ears.misfired`): a misfire too. Diablo plays the low note and
  goes back to sleep, and nothing he is working on is touched.
- Anything else he says, a request, "never mind" and "dismiss" included: he really called,
  `samples/live-pos`.
- A request refused by the voice check, or speech to text that failed: kept as neither.

A wake refused because the speakers said the name is a misfire as well. The newest 2000 of
each are kept per name, about 130 MB a folder. Beside each clip a `.json` notes the name that
fired, when it was heard, the detector score, the voice check and how the turn ended; training
reads only the `.wav`. Training puts each in as the detector heard it plus copies at other levels over
other noise: calls as the name, misfires as the hardest negatives. Misfires never set the
threshold, since their label is only a guess from what followed.

The Your voice page lists each name's recordings in two groups (`voice/wakeclips.py`,
`GET /v1/ears/clips`): Activation recordings, every real call from `live-pos` with its score,
and Training recordings, the setup takes in `pos`. Each plays back through the speakers
(`POST /v1/ears/play`, the detector ignores its own name while it plays) and deletes on a
second press (`POST /v1/ears/clips/delete`). Misfires train but are not listed.

Once 20 wakes have been kept since the model was trained, the ears start a quiet learning by
themselves (`Controller.autolearn`), at most once every 6 hours and never beside a setup. It
says nothing, and he keeps answering through it.

## Near misses, judged by him

A sound that scored under what a wake needs, or a wake the voice check refused, wakes nobody but is
kept as one short clip for him to judge (`voice/modules/nearmiss/nearmiss.py`): those are often him, and they are the
calls the models most need. One utterance gives one clip, from 2 s before its highest moment to half
a second after it, in `~/.local/share/diablo/wake/unconfirmed` with the name, the score and the time
beside it. The loop only compares scores the detector already made, and a thread writes the file.

The floor is 0.2 for two frames in a row, measured on 2026-12-12. Of 62 takes of "Milim" her model
had never seen, 24 did not wake her; 12 of those passed this floor, and a lower one found no more,
since the rest scored almost nothing. Both names together came up about 6 times an hour over 10.7
hours of other people's speech, music and noise, and about once an hour over 25 hours of his dictation.

Nothing is kept while he dictates, while a recording plays, when the speakers carried the same sound,
or while guests are over. Guest mode lives on the hub, so its answer to each `POST /v1/ears/report`
says whether guests are over; without a fresh answer the ears take it that they are. Clips never leave
this box, are readable by his user only, and go unreviewed after 14 days or past the 200 most
promising.

He asks Diablo or Milim to go through them, and the hub's `review_wake_clips` tool takes one step at a
time (`python3 -m voice.quiet review`, `POST /v1/ears/review`): it plays a clip through the same queue
as `play_at_desk`, so the question "was that you?" waits until the clip is over, and his answer comes
in the window after it. The most promising come first. Yes files the clip in that name's `live-pos`,
no in its `live-neg`, cut to the 2 s up to its highest moment as a wake is, and the next learning
picks both up with no further check. Judged clips are marked `reviewed` and never pruned. An answer
must name the clip he heard, so a repeated call never files the next one. Skipped clips come back once
the rest are judged, and where he stopped is kept in `~/.local/state/diablo/wake-review.json`.

## His dictations

gvoice keeps the audio of every dictation in `~/.local/share/gvoice/clips`, and the text in
`confidence.jsonl`. A drop-in, `~/.config/systemd/user/gvoice.service.d/keep-clips.conf`,
raises its budget from 1 GB to 200 GB, so nothing gets pruned. Every training takes in
the clips it has not seen yet (`voice/dictation.py`): each is cleaned with RNNoise, then
kept as wake features and resemblyzer pieces under `wake/dictation/`. The audio itself
stays with gvoice.

A clip is left out when its text says Diablo, when it has under a second of speech or no
text, or when its voice sits under 0.70 against the average of all his clips. One that says
Milim is left out for her. The text gvoice writes down misses words, so every usable clip is
also scored by the name's own model, and the 4 s around its five highest moments go back
through whisper (`double_check`), once per name. The piece runs 0.8 s past the moment the
model fired: cut where the name ends, whisper leaves the name out, and a clip that said both
names counted as two false wakes against Milim's model (2026-12-12). A held out clip a newly
trained model wakes on is listened to again the same way before it counts.
The first scan, 902 clips and 9.2 h, kept 798 clips and 8.3 h: 43 said the name (9 of them
only found by listening again), 46 had too little speech, and 15 did not sound like him.

- Four in five clips train as negatives, a window every 0.16 s. The fifth is held out.
  The threshold must give zero wakes on it too, and `talk_fires` in the metrics counts them.
- A second voiceprint, `talk.npy`, is the average of up to 20,000 1.6 s pieces of his
  talk. It checks the request he speaks after the chime, before anything goes to speech
  to text: under `talk_min` plays the low note and he sleeps. One word is too little for
  resemblyzer, so the wake word itself stays checked against the print of his takes.
  Measured against 40 LibriSpeech strangers, his own "Diablo" scored 0.59 on the talk
  print and a stranger's half second 0.49, while 1.6 s of his talk sits near 0.83 and
  1.2 s of a stranger's near 0.52.

## Training and the false wake budget

Everything lives in `~/.local/share/diablo/wake/`:

| What | Where |
|---|---|
| his recordings of the name | `samples/pos/*.wav` |
| wakes from everyday use | `samples/live-pos`, `samples/live-neg` |
| his near miss sentences, the room | `samples/speech`, `samples/room` |
| near misses in the piper voice, and in many Kokoro voices | `samples/confusable`, `samples/voices` |
| 850 h of other audio as features, negatives | `acav_head.bin`, 7.4 GB, the first 2.4M rows of openWakeWord's ACAV100M set |
| 11 h more, never trained on | `validation_set_features.npy` |
| his dictations, as features | `dictation/*.wake.npy`, `*.voice.npy`, `index.json` |
| the model and its numbers | `diablo.onnx`, `diablo.json`, `speaker.npy` |

Each recording is placed 60 times into 2 s clips with speed, gain, reverb and room or pink
noise. The model is a small network over 16 openWakeWord embedding frames, trained on the GPU.
Training goes in rounds (`wake._fit_mined`): after the first, the negatives it liked most, out of
all 850 h and his own talk, go into every batch of the next, twice over. Three of these from
different seeds are averaged into the one model that is installed, which loses false wakes each
made by chance.
A fifth of the recordings are held out first to measure recall, and to pick how many 80 ms
blocks in a row the score has to hold (`patience`). The threshold is then the lowest one, never
under 0.97, that never fires on the 11 h validation set or on his held out dictations, with a
little to spare on the raw score (`wake.quiet_threshold`), so the
measured false wakes are zero by construction. `diablo-ears status` prints the numbers and
`diablo-ears meter` shows the live score.
