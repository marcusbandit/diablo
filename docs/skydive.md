# What Skydive does, and what live mode takes from it

Skydive is the voice computer control in OpenAI's ChatGPT Mac app, launched 2026-12-14. Live mode
(`docs/live-session.md`) does the same job on Linux, with real input on the desktop he uses. This
note collects what is known about Skydive, says how it most likely works, and maps each finding to a
change in ours. It drives issue #824.

Tags: **official** is OpenAI's own page or help article, **seen** is a reviewer who used it,
**guess** is our reading.

## What it does

### Hearing and starting

- Voice goes into the model as audio tokens, with no transcription step first. The screen goes in as
  a continuous video feed of the whole desktop, also while actions run. **official**
  ([announcement](https://openai.com/index/meet-skydive/), [MacStories](https://www.macstories.net/stories/openais-skydive-redefines-computer-use-again/))
- It starts before the sentence ends. "By the time I was saying 'uhm... to get the latest items...',
  Skydive was already in the Shortcuts app's editor." **seen** (MacStories). In the Gmail demo it had
  pressed compose while the request was still being spoken. **seen**
- It tells by itself when it is being spoken to, "the vast majority of the time". **official**
  ([VentureBeat](https://venturebeat.com/orchestration/openai-unveils-skydive-a-persistent-audio-visual-agent-that-controls-your-entire-computer-by-voice-in-near-realtime))
- Talking to it mid-task makes it "confused and sluggish". Left alone it is fast. **seen**
  ([MindStudio](https://www.mindstudio.ai/blog/skydive-hands-on-first-impressions))

### Speed

- 502 ms from a screen change to the first click, measured blind by an outside tester on the Fast
  setting. **seen** ([36kr](https://eu.36kr.com/en/p/4114212328785665))
- OpenAI quotes 17x faster reactions on Default and 26x on Fastest against its older computer use,
  and about 5x end to end on OSWorld. **official** ([help center](https://help.openai.com/en/articles/20001745),
  [aiposthub](https://www.aiposthub.com/openai-skydive-26x-speed-gemini-claude-computer-use-20261215/))
- Two separate settings: model speed (Default, Fastest) and action speed (Deliberate, Balanced,
  Fast), the second covering how fast the pointer clicks and types. **official**
  ([Learn: Skydive](https://learn.chatgpt.com/docs/features/skydive))
- "The model, the network, and the client all have to perform at incredible speeds." (Hileman,
  OpenAI) What is left after that is the app itself: "the thing you're waiting for is the computer,
  the software, or the website to load". **official** (VentureBeat)

### The pointer and his hands

- It drives the one real pointer. Moving the mouse or typing pauses it, and it may take the pointer
  back when he stops. "Some actions may continue." **official** (Learn), **seen**
  ([TechRadar](https://www.techradar.com/ai-platforms-assistants/chatgpt/i-gave-chatgpt-skydive-control-of-my-mac-and-used-photoshop-without-touching-my-keyboard-it-was-as-wild-as-it-sounds))
- Stop cancels the current action. Esc twice within one second stops the task. **official** (Learn)
- Steering by voice mid-task works without a pause: "I redirected Skydive to my work Gmail account".
  **seen** (TechRadar). Typed follow-ups share the session (Cmd+D). **official**

### Silence and feedback

- It says nothing while it works: "no 'yes, sir!' reply or even 'Starting task'". **seen** (TechRadar)
- A small panel at the top centre shows short activity lines; replies are on-screen text, which
  OpenAI calls "faster to iterate on than turn-by-turn voice". **official**
  ([DataCamp, quoting the docs](https://www.datacamp.com/blog/openai-skydive))
- Overlays (arrows, circles, notes) are for teaching, not for every action. **official**, **seen**
  ([debszabo](https://www.debszabo.com/blog/chatgpt-skydive))
- A failure shows as a short on-screen message. **seen** (TechRadar)

### Risky actions

- It pauses a few seconds before sending a message or deleting a file. **official** (MacStories,
  [MacRumors](https://www.macrumors.com/2026/12/14/openai-skydive-real-time-mac-control/))
- Approval comes from an Approve button, or from the audio channel itself: the demo approved sends
  with a finger snap. **seen** ([vanja.io](https://vanja.io/chatgpt-skydive/))
- Two safety tiers: cheap activation probes that escalate to a faster reasoning monitor. **official**
  ([TechCrunch](https://techcrunch.com/2026/12/14/openais-skydive-offers-high-speed-voice-controlled-computer-use/))

### Where it fails

- Moving targets: it "misses when things move". **seen**
  ([theaibridges](https://theaibridges.substack.com/p/chatgpt-skydive-tested-on-mac))
- A wrong first choice (the iCloud mailbox instead of the work one), corrected by voice. **seen**
- Literal readings of loose speech ("without a timer" got a timer). **seen**
  ([HN](https://news.ycombinator.com/item?id=50895017))
- "If it makes a mistake, it makes that mistake faster too." **seen** (theaibridges)

## How it likely does it

- **One model, always looking.** **guess** Audio and video stream into one realtime model over
  WebRTC ([Latent Space](https://latent.space/p/ainews-template-substack-style-6ccd999f58f86e89/)),
  so there is no "look, then ask, then act" round trip: the model already has the screen when the
  words arrive. Whether it also reads the accessibility tree is not published.
- **Acting on a prefix.** **guess** The first step of a request is cheap to take back (open an app,
  press compose), so it is taken as soon as the words make it likely. Later steps wait for more words.
- **The app is the bottleneck.** **guess** Once the model is fast, the cost is how long each app takes
  to react, which is why reviewers saw it "flying around" in native apps and waiting on slow sites.
- **The clone that runs on Linux** (`github.com/saadkamal/opensky`) shows the same order with
  ordinary parts: built-in phrases run before any model (266 ms from end of speech to pixels for a
  spoken scroll), the accessibility tree first and a screenshot only on failure, the real pointer
  with a 5 px movement threshold to pause, and paying, deleting and running commands never approved
  by voice alone.

## Ours today, measured

Live mode hears words through the streaming word server, reads the front window over AT-SPI, and has
three judges: code (`voice/modules/live/liveclauses.py`, `named()`), Jev, and two warm Opus processes (one picks
a control, one writes steps). Input is ydotool and wtype; reads are hyprctl and playerctl.

From his own session logs (aggregate numbers only):

| | Before |
|---|---|
| Real sessions, minutes, actions | 8, 65 min, 16 |
| Actions done by the clause path | 16 of 16 |
| Opus and planner questions per action | about 60 |
| Clause search, median and p90 | 1040 ms, 2079 ms |
| Sessions that ended "locked" one second in | 123, in a two minute loop |

Primitive costs on his box: hyprctl 4 ms, a ydotool or wtype spawn under 1 ms, playerctl 9.5 ms. The
AT-SPI walk of a browser window is the big one, 0.6 s median before any input.

`python -m evals.livespeed` replays common orders through the real `Eye._clause` against a fake
desktop with those measured costs, and nothing reaches his screen. Milliseconds from the clause being
recognised to the action verified:

| Order | Before | After | After, just looked |
|---|---|---|---|
| Search on the page | 1616 | 1128 | 532 |
| Open a new tab | 1090 | 188 | |
| Go to the site's home | 698 | 89 | |
| Pause | 1141 | 65 | |
| Resume | 1142 | 65 | |
| Play a video by name | 3182 | 2095 | 1501 |
| Fullscreen | 1182 | 656 | 60 |
| Next tab | 246 | 54 | |

Replaying lines word by word through the session with judges that count questions: ten of his real
orders went from 120 Opus questions to 99, and four made-up lines of chatter from 39 to 9. An order
still asks on every new word, which is what lets it act mid-sentence.

"Just looked" is the common case in a session: the eye read the window less than a second before,
and that reading is used instead of a new walk. Play a video still waits about a second for the site
to start the video, which is the app being the bottleneck, as with Skydive.

## What we take, and what it changed

| Skydive | Ours, before | Change | Where |
|---|---|---|---|
| Sees the screen while words arrive | Each clause walked the tree again | The eye's last look is handed to the action when it is under 1 s old, began 0.8 s or more after the last act, and the window title has not changed since | `Eye.fresh`, `voice/hands.py` `tree=` |
| Clicks and types at a "Fast" action speed | 60 ms between keys, fixed sleeps after each key | 12 ms between keys; no sleep after keys that are confirmed by polling | `desktop.KEY_GAP_MS`, `hands.open_url_in_browser` |
| Waits for the app, not a timer | Fixed waits (0.6 to 2.5 s) before checking | Polls the end state every 40 ms and stops at the first change | `hands._until`, `_until_window` |
| Prefers what the app already offers | Asked Jev whether to use the keyboard or the mouse | The app's own shortcut whenever it has one; the media key for a lone player | `shortcuts.known_first`, `hands.media_action` |
| Never undoes its own success | Pressed k after every video click, pausing the ones that autoplayed | k only when the page shows a player and none is playing | `hands.play_matching_video` |
| Hears loose speech | "search for X and..." searched "X and"; "find me the newest version, ..." searched "me the newest version" | Trailing joiners and leading pronouns go; a filler query takes the words after the comma; "newest episode" is not part of a creator | `liveclauses._clean_query`, `is_filler`, `subject` |
| Thinks when there is something to think about | Opus was asked on every partial word | Asked only with an order word, a correction, a number, a name on screen, after an action, or once the line is over; the planner the same while he talks | `live.cued`, `Session.ask`, `Session.plans` |
| Leaves the pointer where it acted | Moved the pointer back after every press | Stays where it clicked, as Skydive's does | `Eye._press` |
| Never starts when it cannot act | The session and the ears asked two different lock checks and disagreed, so a session started and ended twice a second | The ears start a session only when the session's own check says unlocked | `ears.live_locked` |
| Takes an approval through audio | A held risky button needed a second order | A spoken yes at the end of a line within 15 s presses it; never a password field | `live.YES`, `Session.by_code`, `vet` |
| Picks and lets him correct | Two equal fits waited for him to say a number | The one nearest his pointer, else the first on the page; a number takes the other, "not that" takes it back | `Session.tie` |
| One model family for the thinking | The warm Opus processes could fall back to a small model for side calls | They get the same Opus pinning as the hub | `Warm`, `hub.models.ENV` |

Already in place from steps 1 to 4 and kept as they are: silence while acting, the real pointer
with his own hand pausing it, mid-sentence action, interruption by voice, and failures shown quietly.

## Still to take

- **Retry once when nothing changed.** A click with no visible effect gets one fresh look and one
  more try, the way Skydive recovers from a wrong first choice.
- **The on-screen look.** Its split of the text, status and replies in one fixed place and notes only beside what
  they are about, is an optional mode: docs/presence.md, The text panel. Colour, and hiding his words during
  control, are in the separate design pass of #824.
