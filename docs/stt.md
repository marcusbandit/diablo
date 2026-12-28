# Speech to text

Every path that turns Diablo's audio into words, and where its model runs.

| path | where it transcribes | model |
| --- | --- | --- |
| Ears, wake then request (voice/ears.py) | gvoice daemon on the desk box, `GET /file/<wav>` on 127.0.0.1:8756, Groq through the hub when it fails | large-v3-turbo int8_float16, RTX 3090, or Groq whisper-large-v3-turbo |
| Ears end-of-turn checks and early reads | the gvoice daemon only | large-v3-turbo |
| His words in the chat while he still says them (voice/livewords.py) | diablo-livewords on the desktop box, a Unix socket, on the CPU | Nemotron 3.5 ASR streaming 0.6B, int8, through sherpa-onnx; SenseVoice small in coach mode, told the speech is Japanese where a question asks for it; all of it read again as a whole by diablo-stt |
| Dictation checks (voice/dictation.py) | the gvoice daemon only | the same |
| gvoice dictation itself | in process on the desktop box | the same, two copies |
| Ears on a box without a GPU, `stt_via = "hub"` in its config.toml | the hub, `POST /v1/stt`, which uses hub/stt.py below | diablo-stt on the desktop box, or Groq when it is not up |
| Wake word (voice/wake.py) | in process on the desktop box | openWakeWord features and diablo.onnx, no transcript |
| Telegram voice notes (hub/parts/telegram/bot.py, hub/stt.py) | diablo-stt on the desktop box, Groq when it is not up | large-v3-turbo int8_float16, or Groq whisper-large-v3-turbo |
| Phone assistant (bubble and overlay, app/modules/diablo-assist Talk.kt) | records until 1.2 s of real quiet, 2.2 s when the words leave something open, a tap, or 8 minutes (app/modules/diablo-assist Endpoint.kt). The sound goes to the hub while he speaks ("A line that comes in as he talks" below); Android's on-device recognizer hears the same audio only to show the words live | Whisper on the desk box while he speaks; a line it did not read, `transcription.phone.backends`, then the desk's order |
| An answer in practice said to the phone (the same, and the practice page) | the hub, while he still talks and again at the end ("An answer said to a phone" below); Google's speech model on the phone, or Android's recognizer, shows the words live in the language the question expects | Whisper on the desk box, Whisper at Groq, then ElevenLabs |
| Phone and desktop app screens | they send text | none |

## The desk's fallback (voice/stt.py)

On a box with `stt_via = "gvoice"`, the default, the request's words come from gvoice, with a
1 s connect and a read timeout of 5 s (`stt_local_timeout_s` in config.toml) plus a second for every
10 s of audio. Over 372 clips gvoice took 0.20 s at the median, 1.65 s at p99 and 3.42 s at worst. A refused connection, a timeout, an
error status, a missing token or a bad answer sends the same wav to the hub's `POST /v1/stt` with
`X-Stt-Skip: local`, so the hub hands it to Groq with its own key and model before diablo-stt on
the same GPU, which it tries only when Groq fails. A busy daemon (409 or 503, he is dictating) is asked again twice, 1.2 s
apart, before the clip goes to the hub. A refused connection, a timeout or a missing token skips
gvoice for 30 s, doubling to 5 minutes while it keeps failing; an error answer or a bad body does
the same only the second time in a row. One served clip resets it. End-of-turn checks, early reads,
spoken dictation, voice training, dictation checks and `diablo-ears recheck` never fall back, so
they never pay for a cloud call.

Each request logs one line from `diablo.stt`: `stt served by local in 0.24s`, or as a warning
`stt served by hub cloud in 0.62s, local failed (ConnectError: ...)`. The turn's timeline in
turns.jsonl carries `stt_via` (`local` or `hub cloud`), and `diablo-ears timings` prints it.

## Live words (voice/livewords_server.py)

`diablo-livewords.service` writes down the request while the owner is still saying it, only so the
screens can show it (docs/ears.md "His words while he says them"). It is apart from everything above:
no other path waits for it or reads its text. Its own models run on two CPU cores. The first is a streaming transducer, which
reads each stretch of sound once and only ever adds to its text: quick, and never corrected.

**Read again as a whole** (voice/whole.py, `Rereader`). While he talks, everything he has said so far goes to diablo-stt
(`POST /v1/read`), a Whisper apart from gvoice, so it never queues in front of the real request. A reading starts every 0.6 s of
new talk and at each pause, then rests three times as long as it took, 1.5 s at most, so the GPU is his for most of the time. A
line longer than 16 s is closed at a pause and read on from there. In coach mode the prompt says that the talk is about Japanese
and what was last said to him, which makes Whisper write a Japanese word inside an English sentence in its own script. A reading
that goes in circles, or is the prompt read back, is thrown away. In coach mode the quick words wait up to 1.8 s for the first
reading; when diablo-stt is away or the GPU is full they show as they come. The finished line in coach mode is read the
same way (`stt._mixed`), with the plain English reading kept beside it for the tutor.

The prompt pulls towards the word in the question. An unclear "ticket", said when asked what 聞く means, came back as 聞く in 2 of 12 cuts of the
clip with the question in the prompt, and in none without it (2026-12-28, #1138). Leaving the question out is no cure, since the examples in the
prompt then leak in its place. So after a question for the English of something (`english`), a short answer is the plain English
reading, which has no prompt. The whole reading of it stands only when it holds Japanese that is not from the prompt (`whole.prompted`).

Whisper now and then leaves a phrase out, most often a Japanese one before or inside a long English sentence. The words it
does write carry their times, so diablo-stt sees which speech no word covers, also under a short word that lasts far too
long, reads that stretch on its own, as Japanese unless it is clearly English, and puts it in its place (`Engine._filled`). A stretch that is unsure, goes
in circles or is there already adds nothing. A word or two in which Whisper hears no Japanese is what the quick reader wrote
when that one hears nothing but Japanese (`Rereader.put`), and is left to the second look in the finished line.

Measured on 2026-12-14 on 31 invented lines said by voices, English with 62 Japanese phrases in it, sent in real time. The after
column is the mean of three runs, with the lowest and the highest: the timing moves a good deal from run to run.

| | Before | After |
| --- | --- | --- |
| Japanese phrases right at the end of the line | 3 of 62 | 45 (43 to 48) |
| right 1.5 s after he said them | 2 | 33 (30 to 36) |
| English words wrong | 88 of 452 | 21 (11 to 29) |
| a phrase stands as it stays, median after it was said | 1.64 s | 0.9 s (0.4 to 1.2) |
| the first words show | 0.55 s | 0.97 s |
| words rewritten on the way | 1247 in 431 updates | 270 in 188 |

Reading skipped stretches again is worth about six of those phrases (38 and 39 in two runs without it). The GPU sat at 27 to 37 % on
average with the desktop in use. What still fails is a word said in a strong accent, which may come out
in katakana as it sounded, and now and then a Japanese word between two English ones that Whisper leaves out.

In coach mode (`japanese.coach` on, and every practice turn) he mixes Japanese into English, which
that model cannot write: it picks one language per utterance, so Japanese inside English came out as
English that sounds like it, short Japanese often as nothing, and told to write Japanese it dropped the
English. There SenseVoice small (int8, through sherpa-onnx, on the CPU) reads instead, phrase by phrase:
the utterance is cut at pauses of 0.35 s (Silero), so each phrase gets its own language, and the open
phrase is read again every 0.4 s. Its words may change until the pause closes it; closed phrases stay.
Only English and Japanese are shown. Outside coach mode nothing changes.

Where a practice question asks for Japanese, the ears ask for `japanese`: SenseVoice is told the speech
is Japanese, both for the phrases shown while he talks and, with `whole`, for one reading of the
finished clip that the answer is judged by. That reading is empty when Silero finds no speech, and the
lone こ SenseVoice writes over a tone is dropped. A second reader trained on Japanese alone goes over the same clip, a
ReazonSpeech zipformer (int8, on the CPU), once as it is and once leaning to the word asked for. The three models hold 2 GB.

Install it with `deploy/livewords-install.sh`. Without it, or with it stopped, the ears work the same
and no words show.

## Language

The ears never take the dictation's language. Every clip they send gvoice carries its own,
`GET /file/<wav>?lang=en` by default (`stt_language` in config.toml), so the owner setting his
dictation to Japanese or to auto no longer turns his English turns into Japanese. On 2026-12-11
gvoice decoded in Japanese from 12:15 to 13:36, and English requests came back as invented
Japanese sentences.

English pinned still writes clear Japanese in kana and kanji: large-v3-turbo was trained without the
translate task. Japanese with a foreign accent, and Japanese inside an English sentence, came back as
romaji, as English that sounds like it, or not at all.

So the Japanese is heard twice (voice/bilingual.py). The first pass is the English one, with each
word's time and probability. An English line ends there. A line with a Japanese looking word, a word
stretched over seconds of speech, or a short line the pass was not sure of gets a second look: the
clip is cut at its pauses, the doubtful pieces are asked for their language, and the Japanese pieces,
or the Japanese words inside an English piece, are decoded from the sound as Japanese and put back in
their place. Romaji is never just turned into kana, since that would keep a mishearing; only a
Japanese decode that itself answers in romaji is. The personas and the words in `DIABLO_SAY_AS` and
`DIABLO_SAY_ENGLISH` (local.env) are names and stay as they are, misheard or not.

Measured on 2026-12-12 on 200 of his own clips and on 142 made with Kokoro, English lines, Japanese
lines and lines that mix both, said by English voices reading Japanese sounds and by a Japanese
voice. A Japanese line counts as right when its kana reading is right.

| clips | right before | right now | written in script before | now | median time before | now |
| --- | --- | --- | --- | --- | --- | --- |
| English, made (40) | 35 | 35 | | | 0.14 s | 0.14 s |
| English, his own (170) | | | | | 0.24 s | 0.02 s more on average |
| Japanese, English voice (40) | 7 | 26 | 9 | 30 | 0.15 s | 0.39 s |
| Japanese, Japanese voice (20) | 16 | 16 | 17 | 19 | 0.14 s | 0.38 s |
| mixed, English voice (28) | 1 | 16 | 2 | 20 | 0.16 s | 0.40 s |
| mixed, Japanese voice (14) | 4 | 11 | 4 | 11 | 0.16 s | 0.38 s |

Of his own 200 clips 30 changed, nearly all of them holding Japanese. One
English clip gained a Japanese word he may not have said. One word alone is still the hardest: 犬 was heard
as English in every voice. The whole second look
has 2.5 s and a tenth of the clip's length, then the English pass stands. `stt_japanese = "off"` in config.toml turns the second look off. It needs a
gvoice whose `/file` takes `words`, `pieces` and `detect`; an older one keeps the English pass.

The settings compared on 2026-12-11, before the second look: `auto` dropped a short English tail after
Japanese and garbled accented Japanese at twice the time, and large-v3 pinned to English translated
the Japanese.

`stt_language = "auto"` splits the clip at pauses and detects each part among `stt_languages`;
`ja` pins Japanese. A gvoice without the parameter ignores it and uses the dictation's language.
The setting covers gvoice only: a clip that falls back to the hub, and every clip from a box with
`stt_via = "hub"`, is still detected by Groq or diablo-stt on its own.

## While practice asks for Japanese

A word said alone is the hardest case above: a model told English writes a short Japanese word as
whatever English sounds like it, which then read as a command or a remark. So while the open practice
question is one he answers in Japanese (say it in Japanese, say it after me, answer in Japanese), the
Japanese reading comes first (hub/japanesefirst.py):

- At the desk the clip is read by gvoice in English, by SenseVoice told it is Japanese and ReazonSpeech (diablo-livewords,
  while gvoice works), and, only as far as needed, by gvoice told Japanese, on the whole clip, and on the speech alone
  when one of those two is missing.
- A whole sentence of English with Japanese in it is taken from the reading of the whole clip (voice/whole.py).
- On the hub (`POST /v1/stt`, so the phone and a box without gvoice) the backend is told Japanese
  and English side by side. It is told the expected word (`prompt`; ElevenLabs never is) only when an unbiased reading already came close to it.

The first reading that is the word asked for is taken. English stays English when it steers practice
("I don't know", "hint", "skip", "in a sentence", "end coach mode", also heard as code mode), holds a name, is a whole confident sentence, or
when SenseVoice told Japanese still heard English. Silence, noise and another word are never made into
the right answer. Whisper told Japanese can translate an English word, so when the English heard is the
meaning asked about, only the two local readers, which write down sounds, can still find Japanese in the clip. A
question that expects the English meaning is heard in English: "Read again as a whole" above.

gvoice told Japanese is not enough alone: on short real recordings it made up a sign-off and missed words
that SenseVoice told Japanese read in 0.1 to 0.2 s, while SenseVoice left English as English.

**Every reading goes along.** One text is not enough for a short word in an accent: an English F at the front of a Japanese word
comes out as another word, or as an English one. The ears send all of them (`heard`), the hub keeps those of a clip
it wrote down itself, and the tutor reads them together, by sound (docs/voice.md, Coach mode).

**Leaning to the word** is for when a reading came close and none is clearly another word. ReazonSpeech then counts with
the word asked for as a hotword. How much it leans (`LEAN`, 2.0) was set on 2026-12-14 on kept recordings of real
answers, each also read while leaning to words of practice that were not said:

| Lean | Right word found, of 67 | Wrong word heard, reader alone, of 1050 | Wrong word heard, with the check before it, of 6593 |
| --- | --- | --- | --- |
| none | 19 | | |
| 1.5 | 24 | 3 | 0 |
| 2.0 | 28 | | 0 |
| 2.5 | 28 | 11 | 1 |
| 3.5 | 31 | 14 | |

The 1050 are each recording with the words most like it. The check let the reader lean at all in 55 of the 6593.

## An answer said to a phone

In practice the phone waits for nothing it can have done before his turn ends (app/modules/diablo-assist, Coached.kt, Talk.kt):

- A question comes with the language its answer is expected in (`hear`), and when the microphone opens for it the phone has the
  hub warm Whisper on the desk box. That lets go of its model after 10 minutes idle and takes 2 to 8 s to load it.
- At every pause of 0.3 s the phone sends what he said so far (`X-Stt-Early`). The hub writes it down, says whether that
  settles the question and how much quiet ends his turn after it, by the same rules as the ears (`answers.quiet_s`), and the tutor starts
  on a line that needs it. A clear answer ends the turn as soon as that comes back. Any sound after it makes it
  stale, and the next pause sends the whole line again. When the turn ends, its words are there already.
- Only Whisper on his own box reads early, so nothing paid or counted is asked several times a line. With the desk box off the
  pause alone ends the turn, 3.5 s on the practice page, 1.2 s in the overlay, and the clip goes once.
- When no speech to text of the hub hears the clip, what the phone wrote down itself is the answer, and the recording follows
  for the look at how he said it (docs/pronunciation.md). When that is empty too, the clip waits for the hub.

**The coach has to see his mistakes.** On 2026-12-15, 19 made-up lines with wrong particles, wrong endings, restarts, fillers and
corrections in the middle of a sentence, in Japanese, English and both, said by Kokoro's voices:

| What wrote it down | Mistakes put right | One reading, sent from the desk box |
| --- | --- | --- |
| Whisper large-v3-turbo on the desk box, told Japanese for Japanese and English for English | none; "I, I think" once as "as I think" | 0.2 s |
| The same at Groq (10 of the lines, then its limit) | none; the same "as I think" | 0.3 to 0.8 s through the hub |
| ElevenLabs Scribe v3 | 食べるました became 食べました, and "I, I think" lost its restart | 0.6 to 6.8 s through the hub |
| Whisper told the wrong language | six of the twelve Japanese lines came back as English sentences of its own, and mixed lines lost one of the languages | 0.2 s |

A Japanese word alone inside an English sentence is still often misheard as English (天気 as "thank you"), by all of them.

So while a question is open:

- Whisper comes before ElevenLabs, whatever `transcription.phone.backends` says, and ElevenLabs is never told the word it should hear.
- An English sentence that stands against a Japanese one is checked by a third reading that is told no language, and goes when that one is Japanese.
- The matcher counts a long line with another particle or ending as right, since the ears mishear. Such a line is a slip
  (`answers.slipped`): it never ends the turn at once, and the tutor answers it, so he is told.
- An unsettled line in answer to "what does it mean" is heard as Japanese too, for the tutor to read beside it. A word or two is not: that is his
  English answer, and Japanese would only be found in the sound of it (#1138).
- Google's speech model on the phone (ML Kit, advanced mode) and Android's recognizer are only for the eye, and for when the hub has
  nothing. Whether they tidy what he says could not be checked without his phone: the model runs on no emulator. `HearProbe` (adb only)
  plays a wav through it and logs what it wrote and how late.

The two readings go out side by side, and the whole step, with the readings it adds, took 0.59 s at the median and 1.9 s at most for 18 of those lines, sent
from the desk box itself. The old way, 15 clips from 2026-12-13 to 15 by ElevenLabs, took 3.3 s at the median and 14.9 s at
most, after the pause. The hub logs each answer said to a phone: `practice answer heard by local: words after 1040 ms, reply after 1310 ms, right`, counted from
the end of his speech. The phone logs the same under DiabloTalk.

## A line that comes in as he talks

A line said to the phone is written down by the time he is done with it (app/modules/diablo-assist, Upload.kt, Hearing.kt,
Coached.kt; hub/sttlines.py):

- Opening the microphone asks `POST /v1/stt/warm`, which has the desk box's Whisper load its model and names what a line may be
  sent as. An older hub names nothing, and then the whole clip goes at the end as before.
- The sound goes up about every half second to `POST /v1/stt/line/{line}`, as 20 ms Opus packets at 24 kbit/s, about a tenth of the
  wav. A practice answer goes as samples, since its recording is judged for how he said it (docs/pronunciation.md). Each piece
  says which byte it starts at, so one sent twice changes nothing and a lost one is sent again. A hub without the start of the line,
  after a restart or on the standby, says `missing` and gets it all.
- At a pause of 0.3 s the phone asks for a reading of the line so far (0.8 s once he has talked for 20 s). Only Whisper on
  his own box reads early. When he says nothing after it, that reading is the line, and nothing is sent or read again.
- What was read also says when he is done, by the rules of voice/endturn.py, ported to Thought.kt: words that leave something
  open wait 2.2 s, a short complete command ends after `ears.silence_short_s` (kept between 0.5 and 1.2 s), and every other
  line ends after the 1.2 s it always did. tests/test_phone_endturn.py and ThoughtTest.kt read the same made-up lines,
  app/modules/diablo-assist/android/src/test/resources/endturn.json, so the two ports cannot drift apart unseen.
- Without an early reading the last piece asks for one, from `transcription.phone.backends` as before. When the pieces do not add up, the whole
  clip goes to `POST /v1/stt`.
- The hub keeps the sound in memory until its last reading is answered or the line comes in as a chat turn with `"input": "voice"`,
  which also ends one whose early reading was the last. Anything else goes when nothing came of it for 180 s and the next line begins.

### The head start

At a pause of 0.35 s, with a reading of everything so far that leaves nothing open, the phone sends the line ahead of his being
done (Ahead.kt): `POST /v1/chat` with `stream` and `tentative`, only to a hub whose health says `tentative`. Nothing of the
answer is shown or said until his turn has ended by the ordinary waits and `POST /v1/chat/settle` answered `kept`. When he goes on, the
line is dropped at once. It is tried twice a line at most, and never in practice, dictation or a line with long pauses. A hub that
says `gone` gets the line the ordinary way, as a new line. When the answer to the settle was lost it goes under the id it has, so the hub runs it once.

## hub/stt.py

`transcription.backends` lists backend names in order, `local,cloud` by default. Each name reads
`transcription.<name>.base_url`, `.model`, `.api_key`, `.health` (`on` or `off`) and `.timeout`
in seconds. `cloud` falls back to the older `transcription_base_url`, `transcription_model` and
`transcription_api_key`. A backend needs all of base_url, model and api_key to be used. An empty value means the default, so
turn a backend off by leaving its name out of `transcription.backends`, and its health check with
`off`.

A backend with health on is asked `GET <base_url>/health` first, 0.8 s timeout, answer cached for
5 s, so a sleeping desktop costs under a second. A request that fails on the network, times out, has its key refused or gets a 502 to 504 marks that
backend down, and so does a second failure in a row of any other kind, so one bad clip does not.
The wait starts at 5 s and doubles with every failure in a row, up to 5 minutes, and a served
request resets it, per backend and URL. An empty transcript lets the next backend try the clip, and
empty comes back only when every backend heard nothing. Each request logs one line,
`stt served by local (large-v3-turbo) in 0.32s`, naming the model the server says it ran, with what was skipped. `GET /v1/health` names the
active backend and `GET /v1/stt` (token) gives the detail, both from the cached health, refreshed
in the background so neither waits on a sleeping desktop; `healthy` is null until the first
check. The POST connects within 2 s, so a box that fell asleep inside the cache window is skipped
quickly.

`POST /v1/stt` takes `X-Stt-Skip`, a comma list of backend names to try last for that clip, and
answers with the backend that served it.

A backend's `.kind` is `openai` (the default, `POST <base_url>/audio/transcriptions`) or
`elevenlabs` (`POST <base_url>/speech-to-text` with `xi-api-key`, `model_id`, and the right forms
of `hearing.words` as `keyterms`, which ElevenLabs charges 20% more for). `eleven` is set up that
way with `scribe_v3`; it needs only `transcription.eleven.api_key`.

`X-Stt-For` names the caller. When `transcription.<caller>.backends` is set, that order serves
it instead of `transcription.backends`, so the phone can use a paid service while the desk's
fallback and Telegram voice notes stay on the free ones. Only the phone sends it today. An open practice question changes the order
("An answer said to a phone" above).

## Words it gets wrong

`hearing.words` holds one rule per line, written like the gvoice vocabulary:
`Right = wrong, other wrong`. Every transcript the hub makes (hub/hearing.py) has the wrong
forms replaced by the right one, whole words in any case. The phone reads the same rules from
`GET /v1/hearing`, biases its live recognizer towards the right forms and fixes what it shows.
Names of real people and places belong on the hub, never in the repo.

The same lines can stand in `~/.config/diablo/hearing.txt` on the hub's box, the easier place for a
long list: `hub/hearing.example.txt` shows the form, `DIABLO_HEARING` names another path, and it
is read again on every use. The standby hub needs its own copy. A line may also be a name alone,
which replaces nothing.

The hub tells diablo-stt and Groq the file's names that open with a capital, in the Whisper prompt,
up to 400 characters, and logs how many did not fit. The setting's names and lower case phrases
such as `call Alex` stay out, since Whisper could write them over a noise. A reading with nothing in
it but the prompt's words is taken again without it. Coach mode gets no such prompt, so Japanese
keeps its own script. ElevenLabs gets the names of both as keyterms. The phone's own recognizer is
biased only by rules with a wrong form, so a name alone does nothing there.

The desk ears hear through gvoice, which has its own vocabulary in the dictation project
(`~/Projects/voice`), in the same line form. A place name it gets wrong goes there and in
`hearing.txt`.

A new tier, such as a smaller model on the standby box, is settings only: add its name to
`transcription.backends` and set its keys.

## diablo-stt on the desktop box

voice/stt_server.py, run by deploy/diablo-stt.service from .venv-stt. OpenAI compatible
`POST /v1/audio/transcriptions`, `POST /v1/read` (bare 16 kHz samples, with the prompt in `X-Prompt`, so no log of the address holds it, for the live words) and `GET /v1/health` on the tailnet address, port 8757, behind
the bearer token in ~/.config/diablo-stt/token. The hub needs that token as
`transcription.local.api_key`; the setup's voice step (`diablo setup voice`), run on a box with an NVIDIA GPU,
installs the service and sends the hub this box's tailnet URL and the token; on any other box it
leaves the setting alone. A refused key logs a warning every 10 minutes while notes fall back to Groq.

It loads one large-v3-turbo int8_float16 model (about 1.3 GB of VRAM) on the first request,
only when the GPU has 2.5 GB free, and after 10 minutes idle the process exits so the CUDA context goes too, and systemd starts
an empty one that holds no VRAM. With the GPU full, or for a minute after
the model failed to load, it answers 503, so the hub uses Groq and a game keeps its VRAM. The unit caps it at 4 GB of RAM,
no swap and four cores. `DIABLO_STT_MODEL`, `_COMPUTE`, `_IDLE` and `_MIN_FREE_MB` in
~/.config/diablo-stt/env change those.

Install or update: `deploy/stt-install.sh`.

## Ears on another box

A laptop runs the same diablo-ears as the desktop box, with `stt_via = "hub"` and the hub's machine token in
~/.config/diablo/config.toml. The wake word, the recording, the reply and any desktop act stay on that
box; only the clip goes to the hub, which hands it to diablo-stt on the desktop box the way it does a voice
note, so a sleeping desktop costs a Groq call, not a failed turn. The turn names the box (`host`),
so the brain knows where he was heard and the lock guard checks that box's screen.
