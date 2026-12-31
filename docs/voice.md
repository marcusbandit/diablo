# His voice: which provider says a line

Every spoken line, at the desk (voice/tts.py) and on the hub (hub/tts.py: the phone's speech and
Telegram voice notes), goes through the voices in the setting `tts.order`, first to last, until one
says it (hub/voices.py). The default order is `fish,cartesia,openai,kokoro,piper`.

- A cloud voice takes part only when it is set up. Fish Audio once a key is found, Cartesia or
  OpenAI when `tts_provider` names it. With no Fish key the order is what it was before Fish.
- A voice that fails for good hands the line to the next one. One that refuses for want of credits (a
  402) is skipped on the desk and on the hub, Fish for ten minutes at a time and Cartesia, whose plan
  renews once a month, for six hours. The hub tells the owner once.
- At the desk a reply is said in one voice (below, One voice for one reply).
- On the desk the local voices always come after the cloud ones, whatever their place in
  `tts.order`: Kokoro when it is installed and the order names it, then Piper, always last. The
  hub has no local voice, so when every cloud voice fails the phone and Telegram get text.
- The acknowledgement bank (voice/phrases.py) and the lip sync tuner are made in the first set up
  cloud voice. Fish voices are kept apart from Cartesia ones (`fish-<voice id>` folders), so a
  switch never mixes two voices.

## One voice for one reply

On 2026-12-14 single pieces of coach replies came out in Kokoro between pieces in Milim's own voice.
Opening a question asked Fish for every line kept ready for it and for the question itself, 5 to 7
requests at once. Fish takes 5 at a time on pay as you go (`ratelimit-limit-concurrency`), answers the
rest with a 429 and names no time to come back, and each refused piece went to the next voice alone.

- Every spoken line takes one of four places at Fish first (`fishaudio.PLACES`, hub/slots.py). The fifth is
  left to the other box that speaks with the same key. A line made ahead (`keep_ready`, the
  acknowledgement bank) uses at most three of them and waits while a spoken line does, so the line asked
  for now starts now. One kept ready that is asked for before its turn came moves to the front, and one
  whose question is over is not asked for any more.
- A 429, a 5xx or a broken connection is tried again in the same voice, after 0.15 s, 0.3 s, 0.6 s and
  so on, for up to 6 s when Fish is full and 2 s when it fails. A Retry-After holds every line until
  then, unless it is longer than that. A request silent for 15 s counts as failed.
- Only then does the next voice take the line, and the rest of the reply with it (`tts.Reply`), even when
  Fish is back before the end. Fish is left alone for a minute after that, so the next part of the same
  answer does not switch back. A reply takes a Fish voice picked for its own turn, and keeps it when a
  newer turn begins while it is said.
- A line made ahead is made in the voice in front or not at all, and it is only used in a reply that is in
  that voice. What another voice said is never kept as the chosen one (voice/spoken.py).

## Speech for the phone

`POST /v1/speech/stream` answers a line while it is still being made (hub/speechframes.py, hub/tts.py `stream`,
hub/oggopus.py). Fish is asked for Opus at 32 kbit/s and its packets go on as they come; any other voice is turned into Opus
by ffmpeg as a whole. The body is frames, each a letter, its length in two bytes (big endian) and that many bytes:

| Frame | Holds |
| --- | --- |
| `h` | once, first: `{"codec": "opus" or "pcm", "rate", "skip"}`, where `skip` is the samples to leave out at the start |
| `s` | one 20 ms Opus packet, or a piece of 16 bit mono samples |
| `f` | once, when they are known: `[[share, feeling]]`, for the face |
| `e` | the line is whole; a stream that stops without it broke off |

The phone (app/modules/diablo-assist) reads the reply as it is written, `POST /v1/chat` with `stream`: each `say` is shown at
once and asked for at once, with one more line being fetched while one plays (Lines.kt). Short sentences go together, up to
300 characters. One AudioTrack plays the whole reply (Speaker.kt). Reel.kt cuts the silence before the first sound and after
the last of every line, leaves 160 ms between two, and so the microphone opens again when he is really quiet. A hub
without the endpoint is asked for the wav of `POST /v1/speech`.

On 2026-12-23 on the hub's own box, with made-up lines and Fish: the first playable sound after 0.13 to 0.18 s, the whole of a
4.7 s line after 0.63 to 0.79 s, 25 KB where the wav took 220 KB or more.

The phone keeps on its own whether replies are said there (`assist.talk.setTalkAloud`, on by default). When it is off nothing asks for speech
and nothing takes the sound from other apps. Practice clips he taps still play.

## The first sentence plays while it is made

Fish has the first piece of a line after about 140 ms and the last one after 680 ms (medians of 2021 lines), and the desk used
to wait for the last. The first sentence of a reply now starts once 0.3 s of it is in (voice/growing.py, `START_S`), and
the rest is added to the clip as it plays (`playback.Output.add`). The lines after it are fetched ahead and come whole.

- The mouth and the caption follow the pieces: loudness and the word times so far, then the aligner's once the line is whole.
- When the network runs dry the sound fades out over 10 ms (`DRY_S`), waits until 0.25 s more is in (`REFILL_S`) and goes on
  from the sample it stopped at, as after a hold. No word is lost.
- When the connection breaks off part way, the line is asked for again from the first word that was not all there.
- Only Fish's lines grow. A line from the clip cache or of another voice comes whole, as before.
- `tts.grow` 0 waits for every line whole.

Every line loses the silence around it: Fish leaves about 0.3 s at the end of a clip. 0.06 s of it stay, and the
0.25 s of breath between two lines are the ears' own. So the state, the other sound and the mic all come back when the
last word is over.

The connection to Fish opens at the wake (`fishaudio.warm`): a cold one costs about 260 ms on the first line.

## Clips at the desk never sit under a reply

A sound Diablo plays on the desk, such as a voice sample, is his own, and he never talks over it
(voice/clips.py). On 2026-12-11 he played samples with `nohup pw-play` over ssh, ended his turn, and
the reply came out on top of the third clip.

- The proper way is the hub's `play_at_desk` tool. It copies the files from the hub's box to
  `~/.cache/diablo/clips/` on the desktop box and runs `python3 -m voice.quiet clip FILE...`, which
  posts them to the ears (`POST /v1/ears/clip`). The ears load them and play them through the same
  Speaker as every reply, back to back with 0.6 s between. Queued clips go first: a reply asked for
  while they wait or play starts after the last one. His name cuts them off, the queued ones too,
  so his turn is not held up. The tool answers at once with their length. Paths not on the hub's
  box are taken as already on the desktop box.
- The safety net: before every line, the instant acknowledgement included, the Speaker looks for a
  clip player started in the last 10 minutes outside the ears' own process tree: pw-play, pw-cat,
  paplay, aplay, ffplay, mpv playing sound only with no terminal of its own, or a shell whose
  command plays them in turn. It waits until none has run for 1.2 s, so the gap between two clips
  of a loop does not let the reply in, for at most 3 minutes. His name ends the wait. A player still
  going at the cap, and whatever its shell starts after, is not waited for again. The ears' own
  chimes, a pw-play carrying `application.name = "Diablo"`, Spotify, the browser, music he plays
  with mpv in a terminal and an mpv playing a video are never waited for; the duck turns those down
  instead. With nothing playing the check costs a scan of /proc and no wait.

## Fish Audio

hub/fishaudio.py, model S3 Pro (`fish.model`, default `s3-pro`). One request per line on the
documented streaming endpoint with word timestamps, `POST /v1/tts/stream/with-timestamp`: raw 16 bit
PCM at 24 kHz and word times, so a line goes through the same splicing (docs/speech-switch.md),
captions and mouth as Cartesia's. The connection is kept alive between lines. Fish's Python SDK wraps
the same endpoint; plain httpx keeps the Pi's hub venv, which cannot install packages, and the ears
free of another dependency.

| Setting | Default | What it does |
| --- | --- | --- |
| `fish.api_key` | empty | the key; also `fish_api_key` in config.toml, `FISH_API_KEY`, or the keyring |
| `fish.voice_id` | `678035d6b95945398596c1137bbde937` | Diablo's default Fish voice, deep and dramatic, Japanese |
| `milim.fish_voice_id` | `91f2fedea8bc4465a6c668b2776be809` | Milim's Fish voice; falls back to his while empty |
| `fish.model` | `s3-pro` | the Fish model |
| `fish.latency` | `balanced` | `low`, `balanced` or `normal` (best quality) |
| `fish.speed` | `1.22` | Diablo's Fish pace, `prosody.speed`, 0.5 to 2.0 |
| `milim.fish_speed` | `1.15` | Milim's Fish pace |
| `fish.volume` | `0` | Fish's loudness in decibels, `prosody.volume` |
| `tts.order` | `fish,cartesia,openai,kokoro,piper` | the order voices are tried in |
| `voice.vibes` | `on` | now and then a spoken turn invites a mood voice that fits the reply |
| `voice.vibes_chance` | `0.15` | how often, 0 to 1 |
| `voice.cues` | `on` | expression cues go to Fish; `off` sends it the plain words |

When the paid model refuses a line for want of credit (a 402), the line goes to Fish's free tier,
`s3-pro-free`, then `s2.1-pro-free` (fair use, no `low` latency), before any other voice. The paid
model is asked again every ten minutes, so the voice goes back to it by itself once the account has
credit. Free lines are logged under their own model at no cost, and are never kept in the clip cache
or the acknowledgement bank, so the paid voice never plays free-tier audio.

The key is looked up in that order: the hub setting, `fish_api_key` in
`~/.config/diablo/config.toml`, the `FISH_API_KEY` environment variable, then the desktop keyring:

```bash
secret-tool store --label "Diablo Fish Audio" service diablo account fish-audio
```

### Expression cues

Both personas may write Fish's directions into a spoken reply: `[satisfied]` at the start of a
sentence, `[sighing]` or `[break]` where it falls, `<whisper>...</whisper>` around a few words.
hub/cues.py holds the one catalogue of them, taken on 2026-12-12 from Fish's documentation (Emotion
control, and the S3 Pro page for the pairs). Each entry has an `id` that never changes, its kind, the
tag Fish reads, who may use it, and `face`, empty for now, where an expression in assets/faces can be
named. `GET /v1/voice/cues` serves it. The charters' section on cues is built from it, so a cue is
added or taken from a persona in one place. Diablo has no laughing cue; Milim may laugh or chuckle.

- A reply is read once, when the brain hands it over, into a `cues.Line`: a `str` holding the normal
  text, with `expressive` beside it, exactly as written. Everything that does not ask for cues gets
  the normal text: captions, notifications, Telegram, pushes, threads, summaries, history, search and
  every voice but Fish.
- Only a tag in the catalogue is a cue. `[1]`, `[x](link)`, `items[break]`, checkboxes, other tags and
  anything in code stay in the reply. So does a catalogue word used as a word: a button called
  `[Break]`, or a mood that was `[happy]` at the end of a sentence.
- Sentences keep their own cues when a reply streams. A pair open over a sentence end is closed there
  and opened again on the next one, and a cue alone on a line goes to the line after it.
- `pronunciation.acted` swaps readings and kana in between the cues. A cue the persona never uses, and
  half a pair, are left out. The pairs are documented for S3 Pro only, so the `s2.1-pro-free` fallback
  gets the brackets without them. Fish's word times leave cues out, so captions need no change.
- The message keeps both: `text` and `expressive`. What a voice was really sent, after readings and
  fallbacks, is kept in `voiced` with the engine and model (hub/voiced.py). Messages from before this
  have neither.

At the desk the ears keep the cues through the stream, the follow-on lines and the rest of the answer.
The reply card, the mouth and the eyes work from the normal words. A reply cut to its first sentences
and one summed up are said without cues. After each part of a reply the
ears report what each clip was sent (`Speaker.sent`, `POST /v1/voice/sent`).

On the desktop, Voice cues on a spoken card and in History switches both to the expressive text, kept in
`presence-settings.json`. The card shows a cue only when the voice was sent it, between the words its
mark follows, and names the voice. "Cues not spoken" means a backup voice said the line.

The quick intro line may open with one cue. Lines the hub writes itself, such as reminders and the
acknowledgement bank, carry none.

`[excited]` belongs to nobody and is left out before Fish, because it strains the voice as much as an
exclamation mark does. `[shouting]` and `<forceful>` still work but are not in the charters' lists: they
are for when he asks for a shout.

### Exclamation marks
No voice is sent one. A voice takes the mark as an order to raise itself, so `saying.calm` (hub/saying.py)
turns it into calm punctuation right before every engine, at the desk and on the hub: a full stop at the
end of a sentence, a comma where the sentence goes on, a question mark for `?!`, and one mark for a run of
them. Japanese gets `。` and `？`. A `!` that is code, such as `!=`, stays. No word comes or goes, so word
times, captions and the mouth line up as before, the screens show the line as written, and `voiced` holds
what the voice got. The charters and the other prompts ask for none in the first place.

Audio in `voice/spoken.py` is named by the calmed words, so a clip made from a shouted line is never read
back.

Measured on Fish S3 Pro on 2026-12-13, 396 takes of three English and three Japanese lines in both voices.
Each cell is the median pitch in Hz and the level in dB.

| Line ends with | Diablo en | Diablo ja | Milim en | Milim ja |
|---|---|---|---|---|
| `!` | 261, -15.8 | 253, -15.3 | 339, -16.1 | 308, -14.9 |
| `.` | 218, -16.8 | 139, -20.1 | 253, -17.5 | 218, -17.6 |
| `[calm]` and `.` | 167, -20.2 | 149, -24.3 | 224, -19.9 | 204, -19.1 |
| `[happy]` and `.` | 267, -16.8 | 192, -18.5 | 305, -17.2 | 305, -16.1 |
| `[excited]` and `.` | 290, -15.4 | 173, -17.9 | 344, -16.0 | 300, -14.5 |
| `[shouting]` and `.` | 302, -13.2 | 188, -17.7 | 420, -14.5 | 351, -13.6 |

The full stop alone brings both voices down, so no line gets `[calm]` by itself, practice lines apart
(Coach mode).

### Pace

Each Fish voice has its own pace, `fish.speed` for Diablo and `milim.fish_speed` for Milim, instead
of sharing `speech_rate` with Cartesia, Kokoro and Piper: the same multiplier reads much faster on
Fish, and the two Fish voices read at different natural speeds. Both are calibrated so a spoken reply
runs at about 200 words a minute.

Measured on 2026-12-11 through the desk's own fetch path: the test passage and three typical replies,
each cut into sentences the way the ears cut a reply, every sentence fetched as the speaker fetches
it, joined with the speaker's 0.25 s breath and trimmed of the silence at both ends. Words divided by
that duration:

| Voice | At 1.2 (the old `speech_rate`) | Calibrated |
| --- | --- | --- |
| Diablo then, `4ded8557` | 241 wpm | 0.98 gives 200 wpm |
| Milim, `91f2fedea` | 209 wpm | 1.15 gives 202 wpm |

S3 Pro follows `prosody.speed` almost linearly. Short lines read faster than whole replies, so the
pace is calibrated on whole replies, never on the acknowledgement bank. Playback adds nothing: a clip
of 3.0 s at 24 kHz plays for 3.005 s on the desk's stream, and the stream opens at each clip's own
rate.

The deep Japanese voice `678035d6`, Diablo's default since 2026-12-11, reads slowly: 181 words a minute at
1.0 against the British voice's 233 by the catalogue's method (below), which gives 1.26. His live pace was
set to 1.22 for this voice, and the default and the catalogue follow that.

When he is asked to speak slower or faster, `set_speech_rate` takes a multiplier of the normal
pace, 1.0 being normal. It writes `speech_rate` as given, for the other voices, and, while Fish is in
`tts.order`, the speaking persona's Fish pace as her calibrated pace times it. So 1.1 makes Milim
1.26 and Diablo 1.08, and 1.0 brings both back to 200 words a minute. The pace applies to English
only; Danish and Japanese runs go out at 1.0, as on Cartesia. The acknowledgement bank folder carries
the pace (`fish-<voice>-0.98x`), so a change records the bank again, and once the new bank is
complete the same voice's banks at other paces are removed.

### Changing the voice

The voice and model are plain hub settings, no code change needed. Set them in the hub's Settings
API or in the hub's settings table:

```bash
curl -X PUT "$HUB/v1/settings/fish.voice_id" -H "X-Diablo-Token: $TOKEN" \
  -H "Content-Type: application/json" -d '{"value": "<reference id>"}'
```

`fish.voice_id` is the Fish reference id, the 32 hex characters at the end of a voice's page on
fish.audio. `milim.fish_voice_id`, `fish.model`, `fish.speed`, `milim.fish_speed` and `fish.volume` work the
same way. The hub reads them for
every line and the desk picks them up within a minute, with no restart.

The voices were picked by scoring Fish library voices against each persona's Cartesia voice with
the same speaker encoder the ears use (resemblyzer), on the Cartesia voice's own sample and phrase
bank. Any Fish voice id works; the library is at fish.audio.

Fish S3 Pro reads English and Japanese mixed in one request, so a reply goes to Fish whole, never
cut into runs (the owner asked for this on 2026-12-11). Readings from hub/saying.py and kana for known
romaji words such as wakaranai are swapped in place (`pronunciation.whole`), kana and kanji stay as
written, and `language` is the reply's language. Sending `en`, `ja` or no language read a mixed line
the same way, so the reply's language stays, which also keeps the persona's pace. The free
fallback, s2.1-pro-free, reads a mixed line the same way. Words the lexicon lists under another
language, such as a Danish place name, ride in the same request and Fish reads them as it can.
Only Cartesia,
which takes one language per request, still cuts a reply into runs and joins them
(hub/speechjoin.py).

### Usage

Fish bills UTF-8 bytes of text, about $15 per million on S3 Pro. Every line is logged as service
`fish`, unit `bytes`, priced at that list price (GET /v1/usage, docs/api.md). The hub reads the
account every five minutes: the wallet's credit left and what was topped up when the key may read it,
else the key's own spend limit (`GET /apikey/self`; Fish's default keys are scoped and cannot read
the wallet). Those are the limits the spend watch warns on. Fish is marked out only when every Fish model refuses a line.

### Setup

The voice step of `diablo setup` (docs/setup.md) offers Fish Audio first: it plays the voice's sample,
says what it costs, opens the API keys page, takes the key, says a test line with it and shows the
time to first sound and the credit left. Enter skips it. A key on an account with no API credit is
kept, and he speaks on the free tier until credit is added under API Billing.

## The voice catalogue

hub/parts/voices/voicebook.py keeps a catalogue of Fish voices sorted by gender and mood, so a reply's voice is
chosen on purpose instead of being one setting the desk rereads once a minute. Male voices are
Diablo's, female ones Milim's; neither picks from the other's.

The catalogue is a JSON file outside the repo, `~/.config/diablo/voices.json` on the hub's box (the
Pi and the standby; `DIABLO_VOICES` names another path). deploy/voices.example.json shows the shape:
each voice has its Fish id, a name, a gender, mood tags (`sexiest`, `calm`, `dramatic`, `playful`,
`formal`, `warm`, `mysterious`, `menacing`, `soft`, `cheerful`, or any other word), language notes
and its calibrated pace. A missing file leaves each persona in her plain setting's voice.

- `choose_voice` (mood, voice or neither): the persona's next spoken reply goes out in a voice of her
  gender that the mood, name or id names; a mood several voices share picks one of them. The pick is
  stored as `voice.pick.diablo` or `voice.pick.milim`. Picked on a spoken turn, it is bound to that
  turn's message, so only that turn's reply is said in it, never a turn running beside it; picked on
  a typed turn, it is for the next spoken reply. A pick nothing speaks within 15 minutes lapses.
  `keep` writes it to the plain setting, `fish.voice_id` or `milim.fish_voice_id`, and moves her
  pace with it: `fish.base_speed` (`milim.fish_base_speed`) takes the voice's calibrated pace, and
  her Fish pace becomes that pace times her multiplier, so the phone, the acknowledgement bank and
  `set_speech_rate` follow the new voice too. A locked desk may pick but not keep. With neither, it
  lists her voices.
- `catalogue_voice` (fish_id, gender, moods, name, language, remove): adds or changes a voice by its
  Fish id or link. Name and languages default to what Fish says about the voice, the gender to Fish's
  own tag, then to the speaking persona's. The pace is measured on adding: the new voice and the
  British voice, whose pace is known (0.98), read the same passage at 1.0, and the known pace is
  scaled by how much faster the new one reads. Measuring both the same way cancels the method's
  bias; it puts Milim's British voice at 1.12 against the 1.15 measured above.
- The pace a catalogue voice speaks at is its calibrated pace times the persona's multiplier, her
  Fish pace over the calibrated pace of her default voice, so `set_speech_rate` moves every voice of
  hers alike.
- Vibes: with `voice.vibes` on, a spoken turn carries a `[voice vibes]` note about one time in
  `voice.vibes_chance`, listing her moods; the brain picks a voice if one fits, or leaves it.

How the voice reaches the desk: the hub sends it with the turn. The `{"persona"}` line of a streamed
`/v1/chat` answer carries `voice` (`persona`, `id`, `name`, `speed`, and `once` for a pick), a pick
made during the turn goes out as its own `{"voice"}` line before the next spoken line, and the done
answer carries the voice the rest is said in. The speaker (voice/tts.py) says that persona's lines in
it for the rest of the turn; when the next turn or an offer starts it goes back to its settings copy
until the hub names a voice again. So a change of voice,
a pick or a new default, is heard on the very next spoken reply.

## How much Japanese he speaks

Two things decide it: his green words say which Japanese Diablo and Milim may use, and his level says how
much of it and in what shape (hub/parts/practice/japanese.py).

**Only green words.** Every word has one colour, worked out in hub/parts/practice/green.py from his tries and nothing else:

| Colour | What it means |
|---|---|
| new | never asked |
| red | missed the last time, or only just met |
| yellow | right the last time and more than once since the last miss, still to be repeated |
| green | right the last time, and on `japanese.green_days` (3) separate days since the last miss |

Neither a level nor time passing makes a word green, any number of right answers on one day counts as one
day, saying a word after the voice proves nothing either way, nor does a right guess after he said he did not know it or a right answer moments after he was told, and a green word he misses, by ear or
saying it himself, is red until it has earned green again. Outside
practice the two use green words only, in replies and in the intro line, and the phrases of
hub/parts/practice/practice_words.py made of nothing but green words and particles. Two things are free of it: when he
asks for Japanese or what a word means, and practice itself. When he speaks Japanese first, the words he
just used may be said back too. With no green word that fits, the reply is English.

A word met in kana and in kanji, みず and 水, is one word with one history: two spellings with the same
reading and a shared meaning, unless their kanji differ, so 橋 and 箸 stay two. `coach.settle()` merges
them, and writes the words, tries and cards as they were to `japanese-<date>.json` beside the database
first. A new try in either spelling goes to the one word.

He sees the list by colour in the app's Japanese room, and either voice answers "which words are green" or
"what colour is 水" with `japanese_coach` and the action `words`.

**The level** runs from 0, a single word, to 5, short replies in simple Japanese. It is one number for both personas, in the setting
`japanese.level` as `<level>@<epoch it was set>`. It rises one level every
`japanese.days_per_level` days (21) up to level 2 on its own, and a little each time he writes or
speaks Japanese himself, up to 5. He moves it by asking for more or less Japanese, which calls the
`japanese_level` tool. A plain number written to the setting is a level set now. His own Japanese is
Japanese script, a romaji phrase, or one of a list of everyday romaji words; a machine or a lamp
scene with a Japanese name inside an English line does not count, and neither do mail or scheduled
task turns. The standby reads the level and never raises it.

Not every reply carries Japanese. A turn gets a `[japanese]` note in its bracket by chance, more
often at a higher level, that lists the green words and names where in the reply one could go, and
always when he used Japanese himself, so the reply answers in kind. Without the note the reply stays
English. The intro line gets the same treatment: now and then it may open with a green word that can
open a line, such as もちろん, and any other Japanese its writer adds is cut out before it is said.
`japanese.mix` off stops both.

## Coach mode

Coach mode is Japanese practice by voice that runs by itself (hub/parts/practice/practice.py). He turns it on and off
by saying so ("let's practice Japanese", "stop"), in the app's Japanese room, or with the switch
in its settings, which writes `japanese.coach` (`on` or `off`). It asks one question at a time and goes
on to the next until he stops it.

A session is a sub chat of its own: what is said in it is kept in `coach_sessions` and `coach_lines`,
never in the messages, and the main conversation gets one line when it ends. Only what belongs to
practice goes there. An order, or a question about anything else, goes to the main brain as ever,
and the practice question is asked again after the reply.

There are four kinds of question, most of them listening: what a line means, say it after me, say this in
Japanese, and a small question in Japanese to answer in Japanese.

**It is a talk, not a test** (hub/parts/practice/tutor.py, #656). What he says to a question gets a reply to what he said: a whole sentence is
understood, a joke is played along with, a question is answered, a complaint is owned and something changes. One
model turn reads the last lines of the session, the open question, the word that comes next, how the word stands,
words he has, and every way the recognisers wrote down his line. It gives what he most likely said, whether that
answers the question (`right`, `wrong`, `unclear`, `none`, `stop`, `other`), the words he used rightly, the reply and the
next question. Code keeps the rest: which word is next, when it comes back, what is recorded, and when practice
ends.

- A long answer that mixes both languages gets more time (`tutor.within`), up to 7.5 s, and the tutor is told to take up every part
  of it. A line nobody could make out gets the same question again, word for word.
- A wrong word he was helped out of is `corrected`: no right answer and no miss, and it comes back for him to say by himself.
  Nothing counts as right unless one of the ways he was heard holds the word.
- "No, that's wrong" is about what the coach said. He is asked what was wrong with it, and the question stays open.
- The tutor is told what he has done with the open word before and which colour his screen shows for it, so what it says
  and what he sees agree.
- A plain right answer needs no turn. Its reply and the next question are written by the tutor while he thinks
  (`ahead`), so they are as quick as before.
- What the model says is made fit to be said (`tutor.usable`): no romaji, no dash, no shouting, not long. Its question is
  used only when it can be asked (`tutor.opens`): one for a meaning holds the word, and one for the Japanese never holds
  the answer. Otherwise the scene made beforehand is asked.
- When it does not answer in time (4.5 s for a short line), or there is no key, practice goes on by its own rules, described below, with
  Jev for what the matcher cannot settle and Opus where Jev is not sure or words are needed.

**The model** is the setting `japanese.tutor`, `<provider>|<model>|<effort>` (providers `fireworks`, `openrouter`, `groq`,
and `claude` for the CLI). It was picked on 2026-12-14 on the Pi, by 22 lines of practice with what should come of
each:

| Model | Effort | Right | Median | Nine in ten within |
| --- | --- | --- | --- | --- |
| DeepSeek V4.1 Flash, ultrafast router | medium | 22 of 22 | 0.76 s | 1.13 s |
| DeepSeek V4.1 Flash, ultrafast router | high | 20 | 1.21 s | |
| Kimi K3.1 Pro, ultrafast router | none | 21 | 1.01 s | |
| GLM 5.3, fast router | medium | 18 | 0.70 s | |
| Qwen4 Max | none | 17 | 1.19 s | |
| Opus 5.5, the CLI | medium | 19 | 4.12 s | |
| Haiku 5.5 | none | 15 | 1.21 s | |
| GPT OSS 120B on Groq | | 17 | 5.28 s | |

Opus writes the best replies and is too slow for talk. `python -m evals.tutor` on the Pi scores a model on invented
lines of the same kinds, with `--model` to try another. With the harder lines of 2026-12-14 the default got 79 of 81, median 0.70 s,
nine in ten within 1.5 s.

**Every question has a scene** (hub/parts/practice/practice_scenes.py, `teaching.scene`). He is in a shop, with a friend or in the rain, and
the word has one clear form there. A bare word whose form hangs on what is counted or who is spoken to is never asked
for. The scenes a word has had are kept for the session, and it gets another one the next time.

**Any word that answers the question is right** (hub/parts/practice/asking.py, #1136). It is decided in code, before and after the
model:

- The words that also fit are in what the question accepts: those the language profile names for the same English
  (`one_for_another`), and any word he knows with just the same meaning. The try is recorded for the word he said. The word that
  was asked for gets no miss and does not come back for it.
- A reply to a right answer never takes it back (`asking.agreed`): a sentence that says another word was wanted, asks for it
  again, or names the word he did not choose is taken out, whoever wrote it. The word he just said is not the next question either.
- A word with another asked in its place (`asked_instead`, うまい for おいしい) is never a question, in either
  direction, and never a new or due word. Its history stays, and it is right as an answer.
- A last sound that the transcript lost (`answers.clipped`, おいし) is a right answer, and nothing is said about it.
- A question that hints at which of two words is meant is not asked (`asking.sets_apart`).
- What he has told Diablo about practice, facts he stated himself that are tagged `japanese` and `practice` or `coach`, goes into every prompt of the
  tutor. A fact that was let go does not.

**What he said is kept whole** (hub/heardas.py, #1138). What a line was understood as, shown under his words, may only mend small
sounds the microphone got wrong: おまい for うまい, a last い that was cut off, a Japanese word written in English letters. It is lined up with
the transcript mora by mora, by reading. With a word left out, added or moved, another particle, another ending, or another word than a
real one he said, the transcript itself is kept, and the slip is for the reply. A part of a longer line that nobody can make out is
named, by the tutor (`garbled`) or because a right answer left it out, and he is asked for that part again. The rest is not judged as if it were all
he said. The second time the question is left there, and nothing is marked.

**An English answer stays English** (#1138). When he is asked what something means, a word or two of English is his answer. It is never shown or judged as
Japanese that sounds like it (`practice._in_english`). When the tutor heard Japanese in it all the same, the hub judges it as it was written down: another word, and
wrong, with its Japanese named when he has met it (`_as_he_said_it`). When the asked word comes back alone after a try that was not made out, it is more likely that
answer misheard, so he is asked once what he said (`_asked_back`).

**A small word or an ending is asked in a whole sentence.** Nobody says ですね or この alone, so the words the profile lists as
`leaning` are only asked in a line that holds them (`asking.sentence`), and any natural line of his with the word in it is right. With no such
line the word waits. An example in a hint has to hold what it shows, or it is left out and he gets how the answer starts.

**A question can be taken back.** When he says that a question made no sense or was the coach's mistake (`answers.faults`, or the
tutor's `void`), its tries no longer count: not in the colour, the counts, the cards or when the word is due, and it does not come back for
it. It is the open question, or the one before when he has not tried the open one yet. In the chat the `japanese_coach` action `void` does the same, and so does
`POST /v1/coach/void`. No try is deleted: `japanese_void` lists the ones that do not count, and the word is worked out again from the rest
(`coach.void`).

**New words are taught** (hub/parts/practice/lesson.py, #1256). The first time a word comes he guesses once, right, wrong or not at
all, and then has a short lesson before the next question: what it means when his answer did not have that told, where the voice
falls when Open JTalk knows it, something to remember it by when he did not know it, and an example read aloud with its English. A
wrong first guess goes straight to that, also with the tutor, where a word he has met before still gets a clue and a second go. The
lesson is made with the question, so its audio is ready, and it never holds the word asked next. It comes once a session and marks
nothing: his guess alone decides how the word stands. "Slower" right after it says the example again a word at a time.

**Examples are checked before he sees them.** A word's card and the screens show several sentences. The everyday words have four that ship
with the hub (practice_aids.py and practice_examples.py, their readings held to the furigana by a test). For any other word he has
met Opus writes four in the background; the hub drops one that lacks the word, is too long or reads another way than its furigana, a
second reader that did not write them drops what is not natural or not translated right, and only the rest is kept, in `coach_examples`.

**Every word wears its colour** (hub/parts/practice/paint.py): in the question, the feedback and the examples, kanji, kana and furigana
alike, blue or grey for new as the screen has it. The hub gives the places, so every screen agrees, and the open word has no colour wherever the colour's
name would answer the question.

**A word and its examples can be played** at two speeds (hub/parts/practice/aloud.py, `GET /v1/coach/say`). A word whose pitch is known
comes from the accent service, which checks it, anything else from the voice of practice. The slower one is the same recording
stretched, and each is made once and kept beside the database in `practice-audio`.

**Using a word is the best proof that he has it.** The word in a sentence of his own, inflected or negated, is kept as
`used`: its card goes up two boxes instead of one, and it weighs double in the colour, though green still takes its
separate days. Other words he has met that he uses in it are credited too, unless they stood in the question.

**The small words are explained until he has them** (hub/parts/practice/grammar.py, setting `japanese.grammar`, `on` unless he takes it back, by
voice too). For each of は, を, に and the rest the hub keeps when it was explained and when he showed he understands it. A new one
is explained in a clause, one at a time; one he was told gets a few words; after three times of showing it, on more than one day or
ten minutes after it was last explained, nothing more is said about it.

**A miss needs a word that was heard.** It is one when the readings agree on another word (`answers.clearly_other`),
whatever the model calls it, or he says he does not know it: in so many words, or inside a longer line when the tutor
names the word as missed too, since "I don't know if the microphone works" is about something else (`answers.gives_up`). Anything that sounds a little like the
answer, or like nothing, marks nothing. The second time a word cannot be made out he gets the benefit of the doubt and
the next word comes; after two such rounds it has peace until the next session. Talk about a word is no try at
it: four tries or unclear lines, or eight questions and remarks, and the tutor tells him and goes on.

**While a question is open, what he says is his answer.** A word or two is always a guess, whatever
the model makes of it: "ready", "got it", "hold it" or "stop it" is judged, never run as a command, paused
media or answered in the chat. An English line with a word of the answer in it goes to the tutor
first, however much it reads like an order, and one whose words all fit the question, "buy some water" for 水を買う, leaves practice only with his assistant's name before it
(`practice.fits`, #1138). Only these leave the question: asking for a hint, to skip or not knowing,
asking for a moment or for the word in a sentence, ending practice in words that say so ("stop", "end coach
mode"), a name (Diablo or Milim), or a whole request of its own.

**Ending it is understood when misheard.** Speech to text writes coach mode as code mode, couch mode, coat mode
and more, so `answers.ends()` takes any of those beside a word for ending, in either order and with other
words around it: "code mode end", "okay so please end the couch mode now", also when it comes with an answer.
"Don't end coach mode" and "when does practice end" do not. A line that names coach mode and nothing else that can be
made out is asked again. None of them is ever graded.

**No line is shouted.** Every line practice says, in both voices, goes to Fish with `[calm]` in front
(`practice_lines.calmly`), at the desk and through `POST /v1/speech`. The cue is in no text he reads and
no other voice gets it. Measured on Fish on 2026-12-13, five practice lines, two takes each, median pitch
and level:

| Voice | Plain | `[calm]` | `[soft tone]` |
| --- | --- | --- | --- |
| Diablo | 160 Hz, -18.5 dB | 130 Hz, -21.3 dB | 132 Hz, -23.7 dB |
| Milim | 215 Hz, -17.9 dB | 193 Hz, -19.9 dB | 192 Hz, -20.7 dB |

`[soft tone]` calms no more than `[calm]` and is much quieter, so `[calm]` it is.

**A plain answer is judged here, with no model.** What counts as right is known before a question is asked: the lines in
hub/parts/practice/practice_words.py carry every meaning a beginner could rightly give, and hub/answers.py knows the
fillers around them, near spellings and what speech to text makes of them. Japanese he says is
matched by its sound. The reply to a right answer and the next question are made with the question
itself (`ahead`), so the ears have their audio before he answers. The tutor's turn on anything else starts as
soon as the ears have the line, while they still wait to hear whether he goes on.

What follows, up to the colour of the word, is how practice goes by rule, when the tutor does not answer. Which words
come back, and what is recorded for them, is the same for both.

**A likely mishearing is asked again.** English that has the sound of an accepted answer without being it, "ready"
for "right" or "care well soon" for "get well soon", is neither right nor wrong (`answers.sounds_like()`): he is
asked to say it again, with the verdict `unclear` and nothing marked. What another practice word means
is a guess in earnest, so "water" for "weather" is wrong. When it comes out that way a second time, the judge says
whether it is right; if not, he gets the answer as a near miss, still with nothing marked.

**A missed word is taught.** After "not quite, it actually means" he hears something to remember the word by and
a short sentence with it. Asked for a sentence, he always gets one: while the
question is open it is the Japanese alone, or the English alone when the Japanese is asked for, so it never holds the
answer, and after that both. A word he is asked to repeat always comes with its meaning. The aids are made
ahead, so none of this waits for a model (hub/parts/practice/teaching.py): those of the everyday words are in
hub/parts/practice/practice_aids.py, Opus writes those of any other word he has met in the background and the hub keeps
them in `coach_aids`, and until it has, a practice line with the word in it or a plain frame stands in.

**A missed word comes back** after a minute and a half, and when he has it then, once more five minutes later
(`RETURN_S` is 90 s, then 300 s), always with three other questions in between. A word comes up four times in a session at most. A right answer within 150 s of being told the word proves nothing and is kept as `told` (`told say` when he
says it): it moves neither the colour nor the box. A right one after that is the recall that counts, and the word
is done for the session. The return is announced as one from earlier, and on the recall that counts he hears
that the word has stuck (`KEPT_IT`). What did not stick opens the next session.

**He guesses first.** Nothing tells him what a word means before he has had a try at it, not the question, the
card, the app nor a hint:

| He says | What happens |
|---|---|
| the meaning, with or without a yes | right |
| yes, and nothing more | he is asked what it means |
| no, or that he does not know | he is asked for one guess, and nothing is marked |
| then a right guess | right, and the word comes back later in the session and the next day |
| then a wrong guess, or a wrong answer at once | "not quite, it actually means", and on to the next |
| no again, or "just tell me" at any time | the meaning, taught like a miss, and on to the next |

A right guess after a no is kept as a try of its own (`guess` in `japanese_tries`): it leaves the word's colour
and its box as they were, since it proves nothing yet. Something to say in Japanese goes the same way: "I
don't know" gets the first sound and a try before the answer, and a right one after that is kept as said after the
voice, which moves no colour either. Only a word he could not say the last time is said to
him to repeat. A no at the desk waits 0.9 s, so a guess may follow in the same breath.

**The colour of the word** (the table below) stands beside the question on
the desk card and in the app by dot and name. It is not said. An answer that changes it shows the new one. Where the name of
the colour is the answer, 新しい while it is new or 赤 while it is red, it is left out. When the line holds more
than the word the colour is of, that word stands next to it.

**The pitch accent** of the line stands beside it as a staircase, one step for each kana, high or low, with a
short step down at the end when the voice falls after the last one, as in 犬. Standard Japanese has those two
heights and no middle one. hub/parts/practice/pitch.py gets them from Open JTalk and its NAIST and UniDic based dictionary
(`pyopenjtalk-plus`, MIT, the dictionary BSD), which joins words into accent phrases by rule. No model guesses
any of it: a line it does not know, or reads another way than the practice line, has no staircase. The dictionary takes
170 MB of memory, so it runs in a process of its own for a second or two when new words came in, and the answers stay in
`pitch.json` beside the database. A line he is to say in Japanese shows its staircase only after his answer.

**How he says it** is measured while the lesson goes on, and at a gap between two questions he may hear one thing that was
off, how to put it right and the line said right, and is asked to say it once more: docs/pronunciation.md. It marks no word,
and no question waits for it.

**Every question says what it wants.** The lines for each kind (hub/parts/practice/practice_lines.py) say in words whether
the English meaning or the Japanese is asked for, the first time and every time after: a repeat, a hint, a long
quiet, a return from another topic. One that the tutor wrote without naming the language gets "In English." or "In Japanese." after it. A bare word with a question mark sounds the same for both, so there is none.

**Every line he says gets something said back.** A repeat of the line to a meaning question, in Japanese, in
romaji or as whatever English it sounds like, with "shall I say it again" or not, is told that the English is
wanted. It is no wrong answer and marks nothing. Said together with a meaning, only the meaning is judged.
Where he is asked to speak Japanese, his Japanese is the answer. A question he puts after an answer ("犬. Is
that the kanji for it?") leaves the answer an answer and gets a short reply before the next question. Hints are
made here, not by a model, and point at what is asked for: the first letter of the English, or the first sound
of the Japanese. None is offered up front, only when he asks or after a first miss on a green word, which has a
second try.

**No word goes on for long.** A second try that did not get there, a wrong answer or a repeat, gets the answer
and the next question, and so does a fourth round of anything else: a hum, a moment to think, a line nothing
could be made of. The word comes back later; it is
marked as missed only when he gave a wrong answer or said he does not know it.

**Which words come** is spaced repetition, in the background (hub/parts/practice/coach.py). Each word has one card for
hearing it and one for saying it (`japanese_cards`): when it is due, and how often he got it right and wrong. A right answer moves a card up a box, and it comes back after 1,
2, 4, 8, 16, 32 and then 64 days, two boxes when he used the word in a sentence of his own; a missed one drops to the first box and comes back after 20 hours.
He works on five new or red words at a time (`coach.working()`), red ones that are due first, and the next one joins when
one of them is right on a spaced recall. The set is kept from one session to the next. Every third question
or so is another word that is due. New words join every second to fifth question, slower
while he misses many, at half that pace while 15 or more are not green yet. Lines grow longer
and harder as the number of green words grows, whatever the level above says. Words practised
before there were cards got theirs from their own tries (`japanese_tries`).

**A session ends with the words, not a score**: up to three that stuck and up to three that did not yet,
each with its meaning. A word stuck when he got it on a spaced recall, or at once without being told. The main
conversation gets one line with both lists.

The ears' side, quick turns, answers that start early, and the card on the desk, is in docs/ears.md.

Every kanji a reply shows, in the app, the phone app and the desktop cards, carries its reading in
small hiragana above it (`POST /v1/furigana`, docs/api.md).
