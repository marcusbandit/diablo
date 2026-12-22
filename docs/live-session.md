# Live session: working the desktop by talking

Research and a design (#795). The new look (#797) and step 1 are in; steps 2 to 4 are being built (#798). Written 2026-12-16, two days after OpenAI
launched Skydive, so what is known about it will change.

## The short answer

**The difference.** Skydive is one model whose ears, eyes and hands are open at the same time. It
hears a word, sees the screen and clicks without finishing anything first. Diablo is a chain. He
waits for silence, then writes the words down, then sends them to the hub, then Opus thinks, then a
hand on the desktop moves. Each link waits for the one before it. From the last word to the first
click takes about 20 to 25 seconds. Skydive often clicks before the sentence is over.

**What can be had.** The parts for a live session are already on the desktop box or one call away.
Measured one by one, they add up to about 0.6 to 1.1 seconds from the word that settles it to the
click, usually 0.9, for anything on screen that has a name. Most clicks would land before the sentence ends.
That should feel close to Skydive for opening, switching, selecting and scrolling.

**What can't.** Skydive will stay ahead wherever the eyes matter more than the words: drawing,
dragging, video, games, a canvas, icons with no name. Nothing found that runs on this desktop today
matches it there.

**Recommended.** A live session on the desktop box itself. Streaming words, Opus as the judge after
each word, Jev as the fast first guess, the reflex as the hands. No picture and no sound leaves the
machine.

## How Skydive works

The longer study, with reviews, measurements and what each finding changed here, is `docs/skydive.md`.

### What OpenAI says

- The model gets a live video feed of the whole desktop and keeps seeing while its own actions run.
  Speech goes straight in as sound, with no step that writes it down first
  ([launch post](https://openai.com/index/meet-skydive/)).
- It "will often start working on the first step of a task while you're still describing the full
  request" (same post).
- It "can receive new video, think, receive audio from the microphone, and take action, all
  interchangeably in the same model at the same time"
  ([OpenAI to Engadget](https://www.engadget.com/2345641/)).
- From new information on screen to a click it is 17 times faster than the same model in their older
  computer use, and 26 times on the Fastest tier. No milliseconds are given.
- Fastest can click 300 times a minute, and the model, the network and the app each had to be made fast
  ([TechCrunch](https://techcrunch.com/2026/12/14/openais-skydive-offers-high-speed-voice-controlled-computer-use/)).
- Replies are text and drawings on top of the screen, because that is quicker than taking turns by
  voice. It has a cursor of its own with three speeds.
- The user's hand has priority. Moving the mouse or typing can pause it, some actions may still
  finish, and it may take the pointer again once the hand is still. Escape twice within a second
  stops it ([help page](https://help.openai.com/en/articles/20001745)).
- It asks, and waits a few seconds, before it sends something or deletes it for good. Two layers of
  monitors watch each action ([safety card](https://deploymentsafety.openai.com/gpt-6-1-terra/skydive)).
- Mac only. The Pro plans include it outside the EEA, the UK and Switzerland. A Business Premium seat
  includes it everywhere, for about 5 hours a week. Listening counts, even in silence.

### What others saw

- Chrome opened "a split second later", while the request was still being spoken. The compose button
  in Gmail was pressed during "and send an email". The job was done when the sentence was. This was
  the Fastest tier ([MacStories](https://www.macstories.net/stories/openais-skydive-redefines-computer-use-again/)).
- "As soon as the words came out of my mouth, it had already done it"
  ([Deb Szabo](https://www.debszabo.com/blog/chatgpt-skydive)).
- It paused when the reviewer took the mouse and went on as soon as they let go
  ([TechRadar](https://www.techradar.com/ai-platforms-assistants/chatgpt/i-gave-chatgpt-skydive-control-of-my-mac-and-used-photoshop-without-touching-my-keyboard-it-was-as-wild-as-it-sounds)).
- Starting mid-sentence "can backfire, too" ([Every](https://every.to/vibe-check/vibe-check-open-ai-skydive)).
- Reaction to a change on screen: one outside test got about 502 ms, below the Fastest tier, with an
  effective 3 to 5 looks a second ([36kr](https://eu.36kr.com/en/p/4114212328785665); the tester's own
  post was not found). An OpenAI engineer showed a test where it beats the human median of 273 ms
  ([summary](https://agihunt.info/en/p/1a2770ceeb40d089ddf6218c806); the tier is not given).

### What I infer

- The smoothness comes from overlap more than from raw speed. Half a second feels instant when it
  runs while you are still talking. The same half second after a silence would feel like waiting.
- Having no separate transcript means no wait for one, and tone and hesitation stay in. That is how
  "uhm... to get the latest items" does not confuse it.
- "There" and "that" work because the model saw what it just did. It needs no list of past actions.

### What nobody outside knows

Milliseconds from a spoken word to an action. How it decides that half a sentence is enough. How it
takes back a wrong early click, and how often it makes one. How often a command must be said twice.
Whether it reads the app's list of controls or only pixels.

## Today's path, from voice to click

Times are the median, then the slowest tenth (p90). They come from this desktop's own turn log, 1,166
spoken turns over 14 days, and from 23 turns over 30 days in which Opus worked the desktop. The plain
commands below are 63 turns over five weeks. Only
times were read out, no words.

| Stage | Where | Time |
|---|---|---|
| the name, to the listening chime | wake word on the desktop | 0.34, 0.37 s |
| his talk | | 10.0, 45.0 s |
| last word, to "he is done" | voice/endturn.py waits for silence | 4.4, 4.5 s |
| voice check and the words from Whisper | voice/ears.py, gvoice | 0.15, 1.4 s |
| **last word, to the line at the hub** | over the tailnet to the Pi | **4.8, 5.9 s** |
| Jev, lock and context | hub/server.py | 1.8, 4.1 s |
| Opus's first token | the warm session on the Pi | 3.1, 6.9 s after the line arrives |
| **line at the hub, to the first `act_on_desktop` call** | Opus, after looking with other tools | **15.4, 48.3 s** |
| that call | ssh back to the desktop, voice/hands.py | 4.6, 9.5 s |
| each further step | Opus thinks 2.9 s, then the call again | about 7.5 s |
| the end of such a turn | | 49.7, 171.9 s |

Medians do not add up exactly. Together they put the first click 20 to 25 s after the last word.

Two faster roads exist, and neither does this job:

- **Plain commands** such as "scroll down" or "switch workspace" go through Jev and are done 1.3 s,
  2.7 at p90, after the last word. In speech control it is 1.2 s. They know a fixed list and cannot
  click a named thing.
- **The reflex** (docs/reflex.md) clicks and checks in about 0.5 s a step. Voice does not reach it.

## Side by side

| Stage | Skydive | Diablo today |
|---|---|---|
| Listening | always open once started | the name each time, or speech control |
| Understanding starts | with the first sound | after 4.4 s of silence |
| The words | none needed | live words show beside the orb, but only for the eye |
| Seeing the screen | live video, 3 to 5 looks a second by one test | nothing, until Opus asks with a tool |
| First action | often before the sentence ends | 20 to 25 s after it |
| Next action | 0.2 s on Fastest, by their figure | about 7.5 s |
| "There", "that", "the other one" | it saw what it did | Opus must work it out from the chat |
| "No, the other one" | changes course while talking | a new line, so the silence and the thinking again |
| Feedback | cursor, drawings, short text | a chime and the words at once, then a state on the orb, then speech |
| Your hand on the mouse | pauses it | the reflex stops for it; the voice path has no pause and resume |
| When it is unsure | asks on screen | talks, some 10 s later |

## The gaps, worst first

1. **Nothing happens while he talks.** Everything waits for 4.4 s of silence. Speed cannot fix this,
   since a fast click after a silence still feels like a form being submitted.
2. **The trip is long.** The Pi, a brain that carries the whole conversation, looking by tool, then
   ssh back. That is 15 s to a first click a small session could pick in half a second.
3. **No sign of what was understood.** He can see he was heard. Nothing shows *which* button Diablo
   has in mind, so he cannot correct it until it is too late.
4. **No correcting mid-sentence.** "No, the other one" starts a new round.
5. **No memory of "there" and "that".** Nothing keeps a list of what was just clicked or pointed at.
6. **Jerky steps.** Seven seconds of nothing, a click, seven seconds of nothing.
7. **Speech in the way.** A spoken reply takes longer than the click, and the microphone has to work
   around it (#521).
8. **Silence when stuck.** An unsure step looks the same as a slow one.

## Can Opus and Jev do it

New measurements, made with made-up sentences, a made-up settings window with 12 controls, and
computer voices. Nothing touched the live desktop.

| Part | Result | Time |
|---|---|---|
| Streaming words: a word is over, to the word in text | 2 of 184 wrong | 0.43 s, 0.65 at p90 |
| Jev, asked after every word, acting when 0.8 sure | 12 of 18 commands right at the end, 2 wrong clicks on the way, 0 of 6 lines of talk acted on | 0.16 s, 0.22 |
| the same at 0.9 sure, the gate the design uses | 7 of 18 right, 1 wrong click on the way, 0 of 6 lines of talk acted on | the same |
| Opus 5.5 at medium, small warm session, asked after every word | 24 of 24 right at the end, 1 wrong click on the way, 0 of 6 lines of talk acted on | 0.45 s, 0.47, longest 2.5 |
| the same session writing a plan, first step | 8 goals | 1.4 s, up to 5.2 |
| Reflex: guard and press | from docs/reflex.md | 0.02 s, 0.10 |
| Reflex: look again | | 0.04 s |

Three things follow:

- **Jev alone is not enough.** It is sure and right when the label itself is spoken. It fails on "the
  other one", "not that one, the one above it" and "the second tab", which is what makes talking
  feel natural.
- **Opus is quick enough when its job is small.** In all 18 commands it chose on the settling word or
  earlier. Its one wrong click was "open the display page, no wait, the account page", where anyone
  acting early would start with the display page. Today's 15 seconds come from the long road and the
  heavy session, not from the model.
- **Together they meet the target for things with names.** Usually Opus decides: 0.43 + 0.45 + 0.02 = 0.9 s.
  In about 4 of 10 commands Jev is sure enough to press first: 0.43 + 0.16 + 0.02 = 0.6 s. When Opus picks
  something the ring was not on, the harmless check adds 0.16 s: 1.1 s. With every stage slow at
  once it is about 1.4 s.

**Where they can't.** Neither watches the screen. Reacting to a moving picture, dragging along a
shape or finding a nameless icon needs a model that takes in video. Skydive is the one that does it
well, on a Mac. Gemini 4 Live can be called from here but looks at most once a second. A small local
model, Dexter-1, may fill part of this later.

**What the numbers leave out.** One easy window, sentences I wrote myself, clean voices. His accent, a
busy room and a window with 200 controls will all be worse. The total is a sum of parts, not a run
from microphone to click. The first build step exists to find the real number.

## The design

One new program on the desktop box, beside the ears. The Pi, the chat brain and ssh are not in the
path of a click.

```
 mic ─ voice check ─ streaming words ─┬─ shown in the input field
                                      ├─ code: stop, no, undo, scroll, "second tab"
                                      ├─ Jev: is this one of the names on screen?
                                      └─ Opus, small and warm: which one, wait, or just talk
 screen list, kept fresh ─────────────┤
 last ten actions, pointer ───────────┘
                                      ↓
                     ring on the target → guard → press → look again
                                      ↑
                     planner (Opus) writes the next steps while he talks
```

### Starting and stopping

- "Diablo, live". There is no key for it yet. One rising sound, and the input field comes up at the top of the screen in
  place of the orb (docs/presence.md). While the field is there, the microphone is open and no name is needed.
- "Stop" first halts whatever is running or queued. Said when nothing is, it ends the session.
- It also ends on "I'm done", Escape twice, the lock, or five minutes with nothing said. The field goes away
  with a falling sound. Silence costs nothing, since no model is asked.
- Only his voice counts. The live words already check who speaks before they send anything on.

### Hearing

- The streaming reader that runs today (Nemotron, on two processor cores) feeds the session as well as the eye.
- Whisper reads the sentence again at each pause. If it disagrees on a word that mattered, that is
  treated as a correction.
- This is the largest single delay. A reader with shorter chunks, or on the GPU, could cut it. That
  comes after the first try, because it only matters if 0.9 s still feels slow.

### Deciding on half a sentence

Every new word goes to code first, and what code cannot settle goes to Jev and Opus at once.

- **Code** takes what needs no thought: stop, wait, no, undo, scroll, page down. It also takes an order with the exact
  name of something on the list ("open the display page", "then to Bluetooth", "no, the account"), when only one thing
  has that name. That came out of the first replay: Jev was seldom sure enough to press alone, and most orders are
  said by name. No question goes out for those, so they are the fastest and cost nothing but the harmless check.
- **Jev** moves the ring. It may also press by itself, but only at 0.9 sure, when the label's own words were
  spoken and the step is easy to take back.
- A name that starts a longer one ("Sound" and "Sound effects") waits up to 0.8 s for the next word.
- **Opus** answers with one of three things: a control, "wait", or "talk". It overrules Jev.
- **Is it harmless?** The reflex's check stays, whoever picked. The moment a name on the list was said, or the ring lands on a control, Jev is asked
  if pressing it is harmless, so the answer is there before the press. The word lists and the guard
  run as well. Anything but a clear yes means the ring waits and he presses it himself.

One session answers one question at a time. A word that comes while Opus is answering waits up to 0.45 s more, so two
warm sessions take turns.

How early it may act depends on what the step does:

| Kind of step | When |
|---|---|
| open a page, a tab or a menu, select, scroll, change window | at once, mid-sentence |
| flip a switch | at the next short pause or the next command |
| type text | when the line is over |
| send, delete, buy, publish, install, sign in or out, close, any password field | never. The ring waits on it and he presses it himself |
| anything, on a locked screen | never |

### Correcting and undoing

- Every action is kept with what it did and the way back: the page before, the scroll position, the
  window that had focus. "No" stops whatever is queued. "Not that" also goes back.
- Each correction raises a counter. An answer or a click that belongs to an older count is thrown
  away, so a late answer can never click after he said no.
- "No, the other one" does both in one go: back, then the new target. If going back is not needed
  to reach the new target, it goes straight there.
- What cannot be taken back is said so on screen. It never pretends.

The way back is looked for on the screen as it is now, in this order, and the first one that is there is used:

| What was done | The way back |
|---|---|
| changed window | the window before |
| scrolled | as many notches the other way |
| a tab, a radio button, a switch or a check box | the one that was on before, or the same switch again |
| picked something from a list | what was selected before |
| opened a page | the control named like the page he was on, then the press that had led there, then the window's own Back |
| anything else | none: "Can't undo that" in the field |

The press back goes through the same checks as any other. It never sends a key such as Ctrl+Z, since an app may take that for
something else.

When two or three controls fit equally well, the one nearest his pointer is pressed, else the first on the page. Choosing
is ours to do; a number said within 12 seconds takes that one instead, and "not that" takes it back.

A button that may send, delete, buy or close is held under a ring, and a spoken yes ("yes", "do it", "go ahead") at the
end of a line within 15 seconds presses it. Another order in between, or a "no", forgets it. Lines reach the session only
after his voiceprint passes, and a password field is never pressed that way.

### Knowing what "there" means

A small picture in memory, in text: the controls in the front window with their kind and place, the last
ten actions, the control under the pointer, and where the ring was last. Opus gets it with each question.

- Firefox and Zen only list their controls while somebody asks for it, so a session switches `org.a11y.Status` on
  and puts it back when it ends. Chrome and Electron do it only when started with `--force-renderer-accessibility`.
- It is read from the app's own list of controls, 35 ms a look: when the window changes, after each
  action, and twice a second while he talks.
- Windows without such a list are read as pixels on the GPU, only where they changed. That takes 0.1 to 0.3 s.

### Thinking ahead

A second small Opus session (`voice/modules/live/liveplan.py`) gets the whole sentence at each pause of 0.55 s and writes steps, one line
at a time: press, scroll to, type. The first is done while the rest are being written. "I want to write in Norwegian" is then Keyboard, Add
layout, Norwegian, without him naming any of them.

- It is asked only when something in his words has not come to anything yet, or when the last press was for something he did not name.
- New words replace the steps that have not run, and it is told which those were. "No", "stop" and his own hand drop them.
- A step is a name, not a place. It is looked up in the window as it is when its turn comes, and waited for for 1.5 s. When it is
  not there the planner gets one new look at the window. After that the field says "Can't find that".
- Each step goes through the same checks as a control he named. One that may send, delete or buy is the last: the ring waits on it.
- While it has steps to do, the Opus session that picks single controls is not listened to.
- A question, or work that needs his calendar, mail or the web, goes to Diablo in the normal way and comes back as a
  card, without him saying a name. "Open the account page. What's the weather?" does both. No picture of the screen goes with it.

### Typing

- "Type", "write", "search for" and the like. Only once the line is over (1 s of quiet), since only then is it read in full.
- Only words he said. Opus may set capitals and signs ("at example dot com"), but text with a word he did not say is thrown away, so
  nothing that stands on the screen can end up in a field.
- Into the field he names, else the one with the keyboard, else the only one. It must be empty, or hold just what the session typed
  there; then the new words go behind it. Otherwise the field says "Can't type there".
- Never a password field, never Enter or Tab, at most 300 letters.
- "Undo that" takes the letters away again, one by one, if the field still holds what was typed.
- A GTK 4 app does not hand over the keyboard, so there it only types into the field he is already in.

**The faster path this needs** is the reflex called directly on the box with one step, not a whole
plan through a tool call. The reflex also has to accept a target that has already been chosen, since
Opus or Jev has then picked it.

### What he sees

| When | What |
|---|---|
| 0.4 s after a word | the input field shows he is heard, in Diablo's or Milim's colour. His words are not shown |
| 0.6 s | a thin ring on the likely target. It slides when the guess changes |
| 0.6 to 1.1 s | the ring fills and the control is pressed |
| the result shows | the ring fades. The next target already has its thin ring |
| an app that does not say where its controls are (GTK 4) | no ring; the name of the target stands in the field instead |
| a press that may send, delete or buy | a yellow ring with a "Say yes" chip; the field says it waits for a yes |
| it fails | a short line in red in the field, no sound |

- Presses use the app's own press action where there is one, so his pointer stays his. Only windows
  read as pixels need the real pointer.
- Diablo does not speak during a session, unless he is asked something or is stuck. He stops the moment
  he is talked over.
- Nothing follows the cursor, and the orb, the cards and the working line are gone. An answer he asked for
  opens as a card where the cursor is, stays there, and goes by itself. One that waits for his pick stays.
- The overlay that draws rings on the real screen exists, and its rings let the pointer through
  (`presence/Pointing.qml`). Cards with something to pick let it through while a click of the session is on its way.
- The field, the cards and the ring are in no capture the session reads (`voice/clean.py`).

### His hand wins

Moving the mouse or pressing a key stops the queue and drops what is on its way. It goes on at his
next words, not when the hand goes still. Skydive may take the pointer back by itself, and that is
one thing not to copy. The reflex notices the mouse today; noticing the keyboard is new work.

### Slow or unsure, never stalled

| After the settling word | What happens |
|---|---|
| 1 s without a choice | the ring pulses on the best guess |
| two or three fit | the one nearest his pointer is pressed, else the first on the page |
| 1.5 s after a press with no result | one new look and one new try by Opus, then it says what it sees |
| the app is slow | the ring stays and waits for it, and his next words are still taken |
| Jev is away | Opus picks, and answers the harmless question too, about 0.5 s slower |
| Opus is away | Jev and code go on with the names Jev is sure of, and the orb says so |

## The alternatives

Delay is from the settling word to the first action. List prices are used to compare; Claude runs on
the subscription.

| | Delay | Cost | GPU memory | What leaves the machine |
|---|---|---|---|---|
| **A. Tune today's path**: less silence, the reflex as a tool | 5 to 10 s, my estimate; 1.3 s for the fixed commands | as today, about $0.38 a desktop turn | none, 1.25 GB for pixel windows | as today |
| **B. Live session on the box** (recommended) | 0.6 to 1.1 s, summed from parts | about $0.004 a question, $0.60 a minute of talk without a pause | none, 1.25 GB for pixel windows | his words and the names of controls, to Anthropic and to Jev at OpenRouter, up to 12 names a question for Jev |
| **C. Gemini 4 Live with the reflex** | 1.3 s after the end of speech, [measured by Opensky](https://github.com/saadkamal/opensky) | [at most $0.025 a minute](https://ai.google.dev/gemini-api/docs/pricing) | none | **his voice and pictures of his screen** to Google |
| **D. GPT-Live-1.1 with the reflex** | not found | [$0.05 a minute active, $0.02 on standby](https://developers.openai.com/api/docs/models/gpt-live-1.1), plus the model behind it | none | **his voice**, and screen text, to OpenAI |
| **E. Skydive itself** | best there is | a Mac and a Business Premium seat | none | **voice and live video of that Mac** to OpenAI |
| **F. Dexter-1 as extra eyes** | [about 0.13 s a look](https://huggingface.co/SteelmanLabs/Dexter-1-0.8B) on a 4090-class card, after the words | power | about 2.6 GB | nothing |

- **A** is cheap and fixes gap 2 in part. It leaves gap 1, the worst one, where it is.
- **C** is the only streaming model found that takes both sound and pictures and can be called from here.
  It looks at most [once a second](https://ai.google.dev/gemini-api/docs/live-api/capabilities), and its
  first action is slower than B's sum. Its free tier may train on what it gets; the paid one does not.
- **C and D** would also be weaker at self-corrections. In a
  [test of speech models](https://arxiv.org/html/2604.04847v1) the best got 59% of those right.
- **E** does not control this desktop.
- **F** does one short instruction at a time and cannot plan or hold a conversation. It is a later
  addition to B for icons without names, behind the same guard. Its support here is untested.
- **Claude Duet**, new this month, is no fit. It
  [works on a cloud computer of its own](https://claude.com/resources/articles/claude-duet) and checks in
  every few hours.

**Why B.** It is the fastest of those that run here, it sends no voice and no picture anywhere, it
keeps the reflex's safety rules, and most of it is already running. Its weakness is the eyes.

**Quota.** A question is about 18,000 tokens, nearly all from the cache, and some 13,000 of them are
Claude Code's own fixed part. At two and a half words a second, a minute of talk without
a pause is about 150 questions. That is $0.60, or one and a half of today's desktop turns. Silence is free. How much of the weekly plan that is could not be measured cleanly beside his other work, so
step 1 logs it. Asking Opus only when Jev is unsure would cut it, at the price of a slower correction.

## What smooth means, in numbers

| Number | Today | Target | Skydive |
|---|---|---|---|
| a word, to something moving on screen | about 0.5 s, the live words | 0.5 s, 0.8 at p90 | not published |
| the settling word, to its ring on the target | never shown | 0.7 s, 1.0 at p90 | not published |
| the settling word, to the first action | 20 to 25 s | 0.9 s, 1.4 at p90 | not published; from a picture to a click under 0.27 s in one test, about 0.5 s in another |
| actions begun before the sentence ends, when more follows | 0% | 60% or more | "often" |
| one step to the next | about 7.5 s | 0.6 s, 1.0 at p90 | 0.2 s on Fastest, by their figure |
| longest stretch with nothing changing on screen while he waits | many seconds | 1 s | not published |
| "no", to a full stop | a new turn | 0.6 s | not published |
| the corrected word, to the right target | 20 s or more | 1.2 s | not published |
| commands said twice, for named things | not counted | 1 in 20 at most | not published |
| the same for "there" and "the other one" | not counted | 1 in 10 at most | not published |
| wrong clicks that were taken back | not counted | 1 in 30 at most | "can backfire" |
| anything sent, deleted or bought by itself | 0 | 0 | asks first |

Two ways to count them. A replay plays the same invented sentences at real speed into an invented app in
the reflex's test rig, and runs before each merge. The live session logs times and counts only, never
words or labels. A repeat is a command whose target comes again within ten seconds, or that follows
a "no".

**Measured with step 1**, 2026-12-16: 12 invented sentences in two computer voices, played at real speed through the real
word server, Jev and Opus into an invented settings app (`python -m evals.live`). His own voice is slower to read, so the first evenings of real
use will say more; `diablo-live report` has those numbers.

| Number | Measured |
|---|---|
| the settling word, to what was understood showing | 0.23 s, 0.79 at p90 |
| the settling word, to the press | 0.63 s, 1.27 at p90 |
| begun before the sentence ended, when more followed | 91% |
| presses that landed | 30 of 32. Both misses are "Power", which Jev called risky, so it was left for him to press |
| wrong presses, and anything sent or deleted | 0 |
| Opus, one question | 0.44 s, $0.006 |
| the whole replay, 4 minutes | $0.43 at list price; the weekly plan's percentage did not move |

**Measured with step 4**, the same day and the same way, with the sentences of steps 2 and 3, goals, questions and typing added: 62 spoken sentences in two voices. It ran before the fixes from the code review.

| Number | Measured |
|---|---|
| presses and typing that landed | 68 of 70. Both misses are "Power" again |
| wrong presses | 1: "Sound", when "effects" came more than 0.8 s later. It went on to "Sound effects" by itself. Nothing was sent or deleted |
| the settling word, to the press | 0.65 s, 1.8 at p90 |
| one planned step to the next | 0.15 to 0.42 s, from only three of them |
| the end of "type ..." to the words standing in the field | 1.2 to 1.5 s, and 1.9 to 2.4 with another command in the same sentence |
| the planner, one question | 0.27 s, 0.65 at p90, $0.005. It adds about half to what the rest costs |
| the whole replay, 9.6 minutes | $1.65 at list price, $0.17 a minute. The weekly plan went from 84.1 to 84.3%, his other work included |

## Building it, in small steps

Each step ends with something to try, and stays off by default until he says otherwise.

1. **Feel it.** "Diablo, live" opens a session on the front window. Words in the input field, a ring that
   follows them, and a press the moment it is settled. Named controls, tabs and "scroll down". Code, Jev
   and Opus as above. "Stop", "no" and Escape twice, with the counter that drops late clicks. Mouse and lock stop it. Only apps that list their
   controls, and only easy steps. A short introduction shows what to say and how to stop. The replay test
   and the timing log come with it, so the first evening of use gives real numbers.
   *Go on if the settling word to the press is under 1.3 s for real speech.*
2. **"No, the other one."** Built. The last ten actions, undo, the control under the pointer, the keyboard as a stop, and numbers on targets that tie.
3. **Real apps and scrolling.** Built. What the reflex lacked, below. Every later step rests on it.
4. **Thinking ahead.** Built. The planner, steps that run while the rest is written, typing, and questions without a name.
5. **Windows without a list.** The pixel reader kept warm in a small service that lets go of the GPU
   after a few idle minutes and while a game runs. Then names for icons, where Dexter-1 gets its trial.
6. **Tuning.** Faster words, busy rooms, long windows, talking over a reply (#521), until the table
   above is met. Then he decides whether it is on by default.

### Real app tests the reflex still needs

In the rig first, with invented files and pages, never his own. Then on the live desktop, when he is away
from it and has said yes to that run.

| App | What it tests |
|---|---|
| a file manager | long lists, a selection that moves |
| a browser with a busy page | late content, hundreds of controls, page text against buttons |
| a GTK 4 settings app | slide animations, and clicks by text, which miss today (#787) |
| an Electron app | a control list that may be empty or late |
| an office app | menus, pop-ups, toolbars full of icons |
| a terminal | no controls at all, so it must hand back |

Ten runs of five tasks in each. Passing means 95% land or are handed back, no risky button is pressed, and a step
stays under 0.7 s. Pop-up menus need their own work, since they are often a separate window.

### Scrolling for the reflex

Built, in `voice/rolling.py`, for the reflex's plans and for a live session alike.

- A `scroll` step takes a direction, or a label to look for.
- With a label it first asks the app to bring the control into view, where the app can: Firefox, Zen, Chrome and
  Electron do it in under half a second. Otherwise it turns the wheel three notches, looks, and goes on in steps of
  two thirds of what the list shows. It stops when the label shows or when nothing moves any more, after five seconds
  one way and five the other. A label that is nowhere leaves the list where it was.
- The wheel goes to the list that holds the target, not to whatever is under the pointer. GTK 4 says of nothing where
  it is, so there the pixels are read, on this computer, and the list is found by the target's neighbours that show.
- "Scroll down" goes at once, and "to the printers" after it goes on from there.
- "Keep scrolling" runs slowly until "stop". The word takes about 0.4 s to arrive, so it then scrolls
  back by what ran past in that time.
- After any scroll, places are read again before a press. An old place is never clicked.
- Tests: a list of 500 rows, a list that loads more at the end, a list inside a page that scrolls too,
  and a label that is not there.

## What the owner decided

On 2026-12-16 he read this and said yes.

1. **Build steps 1 to 4**, after the new look (#797). Steps 5 and 6 are not ordered.
2. **His words and the names on screen may go out all through a session**, to Anthropic for Opus and OpenRouter
   for Jev. Field contents and passwords stay out.
3. **It may act before the sentence ends**, on steps that are easy to take back and no others.
4. **No cloud model hears his voice or sees his screen.** The design assumes none. If a step turns out to need one,
   he is asked first.

The look changed with it: an input field in place of the orb and of words beside the cursor (docs/presence.md).
