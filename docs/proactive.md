# Proactive goals

Marcus asked on 2026-12-07 for Diablo to act on his goals without being asked: "If I say I would like
to listen to music more, you are supposed to just start." hub/proactive.py is that, as a small
framework. A goal is a trigger read from the desk, a question (one spoken line plus a yes or no card)
and an action that a yes runs. Music is the first one.

## How a goal turns on

A goal runs only while a kept fact carries its tag: `goal/music` for music. The charter tells the
brain to save such a fact when he says he wants more of something, so saying the goal turns it on and
letting the fact go turns it off. With no goal saved the loop does not even look at the desk.

## What the hub looks at

`proactive.run`, started with the hub (not on the standby), looks every `proactive.poll_s` seconds
(60). It runs `python3 -m voice.quiet probe` in the desktop checkout over ssh (`hub/desktop.py`),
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
Speak aloud at the desk (docs/mail.md, hub/mailnews.py). It reads `GET /v1/proactive` and writes
`POST /v1/proactive` `{"enabled", "quiet_min", "mail", "mail_spoken"}` with the hub token.

## Adding a goal

Add a `Goal` to `GOALS` in hub/proactive.py: its tag, header, question, a few spoken lines, the yes and
no labels and the lines said after, a `trigger(desk, cfg)` that returns None when the moment is right
or the reason it is not, and an `act()` that returns `(ok, why)`. Desk work belongs in voice/quiet.py
as another verb. The shared blockers and limits apply to every goal.
