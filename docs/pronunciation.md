# How his Japanese sounds

Coach mode (docs/voice.md) teaches what words mean and how to find them. This is the other half: whether he said them
the way they are said in Tokyo. While the lesson goes on, the recording of what he said is measured in the
background, held against the pitch accent the practice card draws, and at a gap between two questions he hears what was
off, how to put it right, and the line said right, and may try it again.

```
phone ─ POST /v1/stt (the clip is there already) ─┐
ears ── POST /v1/coach/voice ─────────────────────┤
                                                  ▼
hub/parts/practice/practice.py ── what the line was ──▶ hub/parts/accent/accent.py ── POST /judge ──▶ accent/service.py (diablo-accent)
                                          queue of 4, one thread           on the standby hub's box, tailnet only
                                                  │
hub/parts/practice/accent_lesson.py ◀── what was measured ───────┘
   one thing, one fix, a drawing ──▶ the next gap
```

## The measurement

`accent/` is numpy with three small models and needs no GPU. One clip of a word takes about 0.2 s on one core.

1. **Morae.** `accent/align.py` lays the kana of the line along the sound: a phoneme model (pydomino's, MIT) gives a chance for
   every phoneme every 10 ms and a Viterbi search finds the one way through. When the sound fits any other kana much better
   than the line, he said something else, and there is no verdict.
2. **Pitch.** `accent/track.py` reads the pitch twice, with SwiftF0 and with WORLD's Harvest, and keeps only what the two agree on
   within a semitone. That is what catches an octave jump. Heights are semitones from his own middle, so his range and his
   voice do not matter. Devoiced vowels and consonants have no pitch and are left empty, never guessed.
3. **Where the voice falls.** Japanese pitch comes down to one thing for each phrase: the mora after which the voice falls, or that it
   never does. `accent/falls.py` is a small network over the heights of the morae that gives a chance for every place.
4. **Lengths.** `accent/beats.py` holds a long vowel, っ or ん against the other morae of the same line. Never against a clock: a
   line said slowly is not wrong for that. A last mora that is drawn out does not count against the ones before it.
5. **Stress.** One mora that is louder, longer and higher than the rest is how English and Danish mark a word. A Japanese man's voice is 7 to 8 dB
   louder by itself on the mora it falls after, so only more than that is called stress, and most mild stress goes unsaid.

`accent/judge.py` puts them together. What it may say: `no fall`, `fall`, `early`, `late`, `short`, `long`, `stress`, each with the
mora, the kind and how sure it is.

### When it says nothing

A wrong correction is worse than none, so every doubt ends in no verdict: a clip that is too short, quiet or noisy, another word
than the one asked for, two trackers that disagree, less than 60% of the morae with a voice in them, a place of the fall that is
not at least 90% sure. Besides that:

- A word that falls after its last mora and one that never falls sound the same until something follows. 橋 and 端 alone are both right
  either way.
- Where a dictionary gives a word more than one accent, each of them is right (`accent/accents.py`: UniDic and Kanjium's list).
  Where no dictionary backs the accent the card draws, the pitch is never called wrong. Of the 116 phrases in
  hub/parts/practice/practice_words.py that is so for 17.
- A length or a stress that is suspect without being sure is not told, but then the line is not called right either.
- A recording cut so close to the voice that its noise cannot be told needs as much certainty as a whole sentence.
- A noun that falls after its last mora and goes on with の: most lose the fall there, 男の, and some keep it.
- A mora is called held too long only beside two others. One that was clipped makes the next one look long.
- An ん at the very end of a line is never called short: where it dies away cannot be heard sharply enough.
- A line of several phrases needs more certainty, and neither stress nor a drawn out mora is told in one, since in a sentence anyone
  stresses and draws out what they mean.

**It does not judge single sounds.** An r, an f or a つ that comes out wrong is not measured by any of this, so nothing is
said about tongue or lips. Where the voice falls is made in the voice and not in the mouth, and the lines say so.

## How good it is

`python -m evals.accent fetch`, `train`, and then `python -m evals.accent` alone, 2026-12-15. Scored on native recordings of words that training never saw
(Tofugu and WaniKani, CC BY-SA 4.0, one man and one woman) and the same recordings with one thing changed by WORLD: the pitch of
another word laid over it, a beat cut to an eighth, a mora held, stressed or buried in noise, so what is wrong is known exactly.
The sentences are from FLEURS (CC BY 4.0), where the accent is a dictionary's guess.

| The recording | n | Called right | Called wrong | Says nothing | Found |
|---|---|---|---|---|---|
| **The steps of the card, in a quiet room** | 355 | 74.9% | **0.3%** | 24.8% | |
| **The steps of another accent, in a quiet room** | 354 | 1.7% | 71.5% | 26.8% | **71.5%**, on the right mora in 99.2% |
| A native's pitch, another accent, and right, in a quiet room | 400 | 61.8% | 0.8% | 37.5% | |
| The same, cut close | 400 | 55.2% | 0.5% | 44.2% | |
| A native's pitch falls in the wrong place, in a quiet room | 181 | 0.6% | 45.3% | 54.1% | 45.3%, on the right mora in 97.6% |
| The same, cut close | 181 | 0% | 25.4% | 74.6% | 25.4%, on the right mora in 97.8% |
| A native, the low voice | 95 | 53.7% | 4.2% | 42.1% | |
| A native, the high voice | 305 | 53.8% | 1% | 45.2% | |
| A native, in a quiet room | 376 | 59.3% | 2.9% | 37.8% | |
| With a second and a half of it on each side | 376 | 59.8% | 2.9% | 37.2% | |
| In a louder room, 17 dB under the voice | 376 | 46% | 3.2% | 50.8% | |
| A native, noise 20 dB under the voice | 376 | 52.9% | 1.6% | 45.5% | |
| 10 dB | 376 | 48.4% | 1.6% | 50% | |
| 5 dB | 376 | 31.9% | 1.3% | 66.8% | |
| As loud as the voice | 376 | 8.2% | 0.8% | 91% | |
| Only noise, or silence | 752 | 0% | 0% | 100% | |
| Cut off halfway | 376 | 0% | 0% | 100% | |
| Another word | 400 | 0.5% | 0.8% | 98.8% | |
| Another word, in a quiet room | 400 | 0.5% | 0.8% | 98.8% | |
| A long vowel, っ or ん cut short, in a quiet room | 177 | 37.9% | 17.5% | 44.6% | 14.7% |
| A plain mora held, in a quiet room | 273 | 22.7% | 22.3% | 54.9% | 13.6% |
| A mora stressed, in a quiet room | 273 | 27.5% | 17.9% | 54.6% | 11.4% |
| A whole sentence by a native | 109 | 0% | 3.7% | 96.3% | |

The rows in a quiet room are the ones that look like his clips: a third of a second of room before and after the voice, 30 dB under
it. The others are cut close to the voice, where the stricter rule holds.

The steps of the card are what a learner copies: a clean rise and a clean drop. Natives let the voice fall later, often
within the mora after the accent. A network that only knew natives called 2.3% of the right steps wrong, mostly as a fall
too soon, and caught 64.1% of the wrong ones, so the drawn steps are part of what it learns. In those two rows the words are
new to it and the shape of the steps is not: they are drawn the way training draws them, up to 0.4 of a mora late, where
training goes to 0.6. The price is that a native's own fall in the wrong place is caught a little less, 45.3% where it was 48.6%, and
that the low voice is called wrong in 4 of 95 words where it was 2.

A whole sentence asks for far more certainty (0.998, set on other sentences than these). One that is called wrong is still kept
in his history and can bring a word back, though the lesson only tells what was off in a sentence when the same thing was
off before.

So a word whose pitch is wrong is told as wrong in about half to two thirds of the tries, then nearly always with the
right mora, and it hardly ever passes as right. A wrong length or stress is mostly missed: the cuts and the stress run
from barely heard to plain, and only the plain ones are told.

Two things about the room. What is before and after the voice (`judge.spoken()`) is faded to nothing first, since hiss ahead of a word was
taken for the opening of its first vowel, which then seemed held for three beats. And how badly the sound fits the line is
measured over the voice alone: over the whole clip, silence thinned it out, and with a second and a half of it nearly any word
passed for any other.

A recording by a native that is called wrong is mostly one where the dictionary and the speaker differ: 後ろ is listed flat and
the narrator's voice plainly falls after ろ. The rows where the accent is known for certain, the first six, are the
fair ones. Whose pitch is laid over another word there is decided by a network that learned from the other half of these words, never by
the one that is scored.

`tests/test_accent.py` holds the promises: the right accent is never called wrong, a wrong one is named with its mora, and
noise, silence and a word that is plainly another get no verdict. In the table two or three other words in a hundred still get one, so the hub only
sends a clip whose words it heard as the line.

None of these are his voice, his microphone or his room. What it does with a learner's voice is only known once he practises.

### Decisions

- **No Open JTalk voices in training.** They were, until it turned out that its voices do not follow the accent they are given on
  short words: asked for 先生 with a fall, Mei's voice rises to the end. The network had learned that as right.
- **No praat-parselmouth** (GPLv3) and **no VOICEVOX** (its terms on synthetic speech).
- **Not on the Pi.** It takes 190 to 215 MB while it runs, beside a hub that needs 500 MB of the 2 GB that are free there. It runs
  where the standby hub does, which is on as much as the Pi is.

## The service

`deploy/accent-install.sh` installs `diablo-accent.service` on the box the standby hub runs on: a copy of `accent/`, its own venv,
the models (each checked against its sha256) and the native recordings. Run it again after a pull that changes `accent/`. It answers
the tailnet only, on port 8761.

| Path | What |
|---|---|
| `POST /judge` | A wav, or raw 16 bit mono at 16 kHz, with `X-Line`, percent-encoded JSON `{line, contour}`. Answers `{verdict, why, phrases, problems, times}`, `times` the `[start, end]` in seconds of each mora. |
| `POST /say` | `{line, contour}`, answers the line said right as a wav, with who says it in `X-Voice` and the times of its morae in `X-Times`, 422 when there is no version it is sure of. |
| `GET /health` | `{ok, loaded, waiting}`: whether the models are in memory, and how many requests are in hand. |

Four requests may wait and the next is told 503. The unit has a hard limit of 700 MB and one and a half cores. After a quarter of an
hour without a request the process ends and systemd starts an empty one, which takes 100 MB.

**The line said right** is a native recording when there is one of that word that the check itself finds right, and else Open JTalk's
voice with its pitch drawn anew from the steps on the card, again only when the check finds it right. Where
neither passes, he hears no model and the lesson says the words alone.

## In the lesson

- **The lesson never waits.** The clip and the line meet in `hub/parts/accent/accent.py` by their words, go on a queue of four and one
  thread asks the service. Away, slow or busy, the clip is dropped and nothing is tried twice; after a failure the service is
  left alone for a minute.
- **The recording is never written down.** It is in memory until it has been looked at, 45 seconds at most. `japanese_said` keeps
  what was measured: the word, right or not, what was off, and the drawing. A clip without a verdict leaves nothing.
- **His take, beside the model.** A clip that practice puts beside a tone stays in memory as his take while the tone shows it, so a screen can play
  his try next to the line said right (`tone.take`, `GET /v1/coach/take/{key}`). Takes are never written down or logged, and all
  of them are dropped when the session ends, or at once when the session the clip was from is already over.
- **One thing at a time.** Of what was off he hears the one that changes the word most: where the voice falls goes before
  stress, and that before a length. It is told when it is beyond doubt (97%) or the same thing was off before, at a gap between
  questions, at most once in 4 questions and 90 seconds. Older than 4 minutes it is let go.
- **The question that was ready stays ready.** The try stands between two questions, counts as neither right nor missed and moves no
  card. He can pass, or say nothing, and the lesson goes on.
- **The second try** is measured like the first. At the next gap he hears whether it is right now, closer, or the same, and nothing when that
  cannot be told. It waits while the next question is about the same word. He is also told when a word he used to say wrong is right, and every eighth time that one simply was.
- **The words that went wrong come back.** `accent.returning()` gives them to `practice.choose()` as something to say: minutes later, and the next
  day when it was off more than once in a row. Each comes once in a session, and three of them at most. This history is apart from the colours. Knowing a word and saying it are two things.
- **No model writes any of it.** The lines are in `hub/parts/practice/practice_tones.py`, filled in with the morae that were measured.

The setting `japanese.accent` turns it off. `DIABLO_ACCENT_URL` on the hub points it at another box than the standby's.

## The drawing

`GET /v1/coach` and the practice part of a reply carry `tone` on the open item: the phrases with their steps, his voice on the
same scale (0 the low step, 1 the high one, five semitones apart, moved to fit but never stretched), how long he held
each mora, the morae that went wrong, and for a second try the one before. `model` and `take` are the keys of the line said right
and of his own try.

**Each mora alone.** The service says where each mora starts and ends: `times` (`[[start, end], ...]` in seconds of the clip) in
what `/judge` finds, and the same for the line said right in the `X-Times` header of `/say`, moved to fit the room trimmed off
around it. The hub keeps them with the take and the model, and `?mora=i` on `GET /v1/coach/take/{key}` or
`GET /v1/coach/model/{key}` answers mora `i` alone, counted across all the phrases in the order the kana are drawn, so a tap on a
kana plays it. A service from before this answers no times, and those ask 404. `presence/ToneGraph.qml` draws it at the desk and
`app/src/ui/ToneGraph.tsx` in the app. The web app's Japanese page (`web/src/views/Japanese.tsx`) lists every word he has said, the ones
that are wrong first, with each time he said it drawn under the other (`GET /v1/coach/said?word=`), under
its checked examples in his colours, to be heard at two speeds (`GET /v1/coach/examples?word=`).
