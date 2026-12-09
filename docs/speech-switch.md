# Language switches inside a spoken line

A reply with a Japanese name in it ("The sakura thread will clear the caches") is said by two
voices: the reply language for the line, Japanese for the name (hub/pronunciation.py,
hub/romaji.py). Cartesia takes one language per request, so the line needs more than one request.
This page is how they are joined, and why (hub/speechjoin.py).

## What it sounded like before

Each run was its own request: "The", then "サクラ", then "thread will clear the caches.", the
PCM laid end to end. Measured on 2026-12-09 on three lines of a real reply, at -45 dBFS in 5 ms
frames:

- Every clip comes back with its own lead and tail silence: 45 to 110 ms at the start, 95 to 185
  ms at the end. Glued together, a switch held 140 to 210 ms of silence. One request of the same
  sentence leaves 0 to 80 ms between words.
- Each piece is said as a whole utterance. "The" alone took 355 ms of sound, against 160 ms inside
  the sentence, with a falling sentence end on it. That is the forced comma.
- Nothing came from the player. The runs of one line were already one buffer on one open stream;
  between lines the pause is the speaker's 0.25 s breath, which is meant.

Whisper hearing the old audio wrote full stops around the name ("...I chose Rust-Upsew. <name>.
Builds like the other boxes.") and lost the short pieces altogether: "The" in line 1 and the
name itself in line 3 never made it into the transcript.

## What it does now

1. The whole line goes out as one request in the reply language, each foreign run written in Latin
   letters in its place: romaji for kana (`romaji.from_kana`), the word itself for a listed Latin
   word. Its rhythm, pitch and pauses are those of one sentence.
2. Each foreign run is a request of its own language, beside the first. Its clip is trimmed to its
   sound, with 15 ms kept at each end.
3. The foreign clip replaces the stand-in's words, found from Cartesia's word times. A cut sits in
   the pause before or after the stand-in: first between the two words' times, then anywhere
   within 60 ms of the word time (a frame at least 12 dB under its surroundings, or under -45
   dBFS), crossfaded over 8 ms. A comma, quote or bracket on the stand-in goes with it. Where the
   words run together with no pause (line 3, "on <name> is"), the cut sits 20 ms inside the stand-in
   so the English words on both sides stay whole, crossfaded over 30 ms.
4. When that cannot be done, the runs are said one by one as before, but every inner edge is
   trimmed and the runs are joined with 20 ms of silence and faded edges. That covers a run with
   kanji (no Latin spelling), a stand-in glued to English ("sakura's"), and word times that do
   not line up with the transcript. A language the voice refuses keeps the stand-in, said in the
   reply language.

The desk (voice/tts.py) and the hub (hub/tts.py: the phone's speech and Telegram voice notes) both
go through `speechjoin.speak`. The hub now reads Cartesia's streaming endpoint like the desk does,
so it gets word times too.

## The clip cache

A foreign clip, once trimmed, is kept on disk: `~/.cache/diablo/speech-clips/<sha256>.pcm` with its
word times in `.json`, keyed by the transcript, its language, the model, the voice and the speech
rate, and the trim settings. A word said before is not asked for again. Runs over 40 characters
are not kept, so whole Japanese sentences do not fill it. Past 32 MB the least recently used clips
go until it is under 80% of that. `DIABLO_SPEECH_CACHE` moves it (a path) or turns it off (`off`).
A broken or unwritable cache only costs a request.

## Before and after

Three lines of the reply that prompted this, rendered through `Speaker._cartesia` on the desk box, old code against new.
Silence is the longest run under -45 dBFS between the middle of the word before the switch and the
middle of the switched word, and the same on the far side.

| Line | Before (ms) | After (ms) | After, second time (ms) |
|---|---|---|---|
| 1. "The <name> thread will clear the caches." | 125 / 135 | 25 / 10 | 25 / 10 |
| 2. "...and I chose rustup so <name> builds like the other boxes." | 190 / 110 | 25 / 60 | 10 / 20 |
| 3. "A thread on <name> is fixing the mic..." | 135 / 60 | 0 / 10 | 0 / 10 |

Each <name> is a four or five kana box name in romaji, the same name in lines 1 and 2. The second
rendering took no Japanese request: the clip came from the cache, and line 2 of the first
rendering already reused line 1's. Whisper on the new audio heard every word, the name included,
and no sentence break around it: "...and I chose Rustup so <name> builds like the other boxes."

Splicing costs 11 to 19 ms of CPU per line. The English request is longer than its old pieces and
took 0.65 to 0.85 s against 0.5 to 0.65 s; lines after the first are fetched while the one before
plays, so only the first line of a reply can notice.
