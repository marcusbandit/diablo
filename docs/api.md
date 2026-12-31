# The hub API for apps

Every face of Diablo talks to the always-on hub over this API: the phone app today, a desktop
app later. Nothing in it is phone specific. A new client needs a token, the calls below and a
renderer for the block kinds at the end.

Base URL: `http://hubbox:8755` on the tailnet (the hub box's Tailscale address, `DIABLO_HUB_URL` in local.env). The standby hub answers the same
API when the main hub is down; see docs/standby.md.

## Auth

Send `X-Diablo-Token: <token>` on every call. A client gets its own token by pairing:

1. Someone with a token calls `POST /v1/pair/code`, or the owner sends `/pair` on Telegram.
2. The new client sends `POST /v1/pair {"code": "...", "name": "<device name>"}` and gets
   `{"token": "...", "device": {...}, "hub": "<box name>", "hubs": [...]}` back. Store the token
   in the platform's keystore.

`hubs` are the hubs that serve the client, in the order to try them: the primary
(`DIABLO_HUB_URL` in local.env or `hub_url` in config.toml, on the standby its `[standby] primary`),
then the standby (`DIABLO_STANDBY_URL`). An app keeps them, so no build has to carry an address.
`GET /v1/whoami` says which device a token belongs to and carries the same `hubs`, so a client
paired before the list existed learns it. `https` there is the hub's https address (`DIABLO_HTTPS_URL`
in local.env, printed by `deploy/door-up.sh`), or empty when it has none. The web app opened on plain
http asks `GET /v1/health` there, and once it answers offers the same page at that address; it never
redirects. `POST /v1/pair/tailnet` answers `hubs` too.

The hub's own token can make a code too, and his brain can reach that token. So a device paired with such a
code, or let in by `POST /v1/pair/tailnet`, waits for him (`hub/deviceask.py`): it may use the hub like any other,
but counts for nothing that takes a device of his. That is a card with `paired` on it, also to withdraw it, his
character, connections, sign ins, installing a skill, who he is on Telegram, and what answers him: every write under
`/v1/brain`, `/v1/keys` and `/v1/claude/login`, and the settings that start with `brain.`, `llm_`, `provider.`, `route.` or `gate_` or name the model of a part. The
hub's own token writes those only while no device was ever his, so the setup of a new hub can. Every other key, and
an address a key is sent to, takes a device of his or the hub's own token. The hub asks him with a card, header "New device", which only
a device that is already his or Telegram can answer. `POST /v1/devices/{id}/approve` does the same from such a
device, and `/devices approve <number>` in Telegram. `waits` is true on it in the pair reply, `GET /v1/whoami`,
`GET /v1/devices` and `GET /v1/pair/status`. The first device a hub ever had is his at once while it has no Telegram
chat linked. So is one paired with a code made on a device of his or by `/pair` in Telegram, and one that sends the
token of a device of his in `X-Diablo-Token` on `POST /v1/pair`, as his phone does when it pairs again. A Telegram chat
that claims the bot once a device is his becomes his only when he taps so on a card in Diablo
(`hub/parts/telegram/claim.py`). When the only one is lost and there is no Telegram,
`python -m hub.deviceask <number>` on the hub's box approves another.

### The hub proves itself

`GET /v1/proof?nonce=<32 hex digits>&mark=<64 hex digits>` needs no token and answers in every state of a standby. An app
on plain http asks it first on every new connection, and sends its token and what he said only on a connection that answered right.
Over https the certificate does this.

- The key is the SHA-256 of the app's token, written as 64 hex digits. For a watch that pairs through the phone it is
  that of the `secret` made for it. A pairing code of eight characters is never a key.
- `mark` is the HMAC-SHA256 of `app <nonce>` under that key, `nonce` a new random number each time.
- The hub answers `{"proof": "<hex>"}`, the HMAC-SHA256 of `hub <nonce>` under the same key. 400 for a nonce of another shape,
  403 when no key here made the mark, and the app keeps its token. A token he took back still gets its proof, so the app hears from the hub itself that it is out.
- 404 is a hub from before this.

The Kotlin of all the apps is one file, `HubProof.kt` in `app/modules/diablo-wire`; the hub's side is hub/proof.py.

### Pairing a watch

A watch pairs with no typing, by one of two paths:

- Through the phone: the watch sends a Wearable Data Layer request on `/diablo/pair` to the node
  with the `diablo_phone_pair` capability. The paired phone app (WatchPairService) calls
  `POST /v1/pair/code` with its own token on each hub in turn and answers UTF-8 JSON:
  `{"link": "diablo://pair?host=..&code=..", "secret": ".."}` from the first hub that gives one,
  `{"error": "unpaired"}` when the phone is not paired or a hub refused its token (401 or 403),
  `{"error": "away"}` when no hub answered. The phone asks with `?watch=1`, which adds the `secret`: 32 random bytes
  that pair once in place of the code, for as long as the code is good. The watch sends it only to a hub that proved it
  knows it. An older hub gives none; then the watch sends the code, as below only over the phone, a VPN or https.
- Through the owner: `POST /v1/pair/ask {"name"?: "Pixel Watch"}` needs no token. It answers
  `{"id", "match", "expires_at", "ttl"}`: `id` is a secret only the watch holds, `match` a four
  digit number the watch shows, and both run out after the pairing code's ten minutes. The hub
  asks the owner in the apps, header "Pair a watch", "Pair the Pixel Watch showing 4729?" with Pair it
  and Decline, as an action question (`action.kind` `pair_ask`) in a conversation of its own
  (`pair-ask-<12 hex>`), so it never supersedes a question he has open in main. His tap runs
  without a brain turn. `GET /v1/pair/ask/{id}`, also with no token, answers `{"state"}`:
  `waiting`, `approved`, `denied`, `expired` or `unknown`. While an approved request's code is
  still unused and good it carries `"link": "diablo://pair?host=..&code=.."` too, and the watch
  redeems that code with `POST /v1/pair` as any client would. At most three requests wait at once
  and ten are made an hour across all callers; past either the ask answers 429 with the reason.
  Requests live in the hub's memory, so a restart loses them and a tap on a lost one says so.
  Telegram does not get these questions; the phone, web and desktop apps do. A standby hub
  refuses the ask with 503, as it does `POST /v1/pair`, so a watch pairs only with the main hub.

## Less on the wire

Every JSON answer and the files of `/app` come gzipped to a client that says `Accept-Encoding: gzip` (hub/lighter.py). A
JSON answer to a GET also carries an `ETag`. Sent back in `If-None-Match` it gets an empty 304 for as long as the answer
is the same, so a client that reads the same lists every minute keeps the tag and its last answer beside each other. An answer with the hub's
clock in it (`now`: the sections, the tasks, the questions, the needs) is new every time and is only squeezed. A client
that sends neither header gets what it always got. Streams (`/v1/events`, the lines of `/v1/chat`, pictures, sound)
are never held back or squeezed.

## Health

`GET /v1/health` needs no token, may be read by a page of any origin and answers `{"ok", "role", "stt", "revision", "tentative"}`. `tentative` says this hub takes a head start (Talking,
below). `revision` is the short commit in hub/REVISION, and, where `stt` names the speech to
text backend that takes the next voice note (`local`, `cloud`, or empty when none is set up).
`GET /v1/stt?wait=false` with a token gives the detail:
`{"order", "active", "backends": [{"name", "model", "healthy", "checked"}], "last": {"backend", "at"}}`.
Both read cached health; `wait=true` checks first. docs/stt.md.

`GET /v1/load` (token) is how busy the hub's box is, for the Hub status in both clients' Settings
and for the line they show when the hub can't be reached. It runs no turn and no model call: a
thread in hub/load.py samples /proc every 10 s and the request copies that sample. It answers
`{"at", "level", "why", "role", "up_s", "sampled", "lag_ms", "threads", "hub", "box"}`. `level` is
`calm`, `busy` or `overloaded` and `why` names what tipped it (`cpu_pressure`, `load_per_core`,
`memory`, `memory_pressure`, `io_pressure`, `swap_rate`, `lag_ms`, `turns`); the marks are
`load.BUSY` and `load.OVERLOADED`, measured on the hub's box. `hub` holds `turns`, `sessions` (warm
claude sessions), `subagents` (turns in a Task or Agent step), `watched_threads`, what the hub
started (`processes`, `memory_mb`, `claude`, `mcp`), `box_processes` and `restarts` (`day`,
`last_at`, `last_reason`). `box` holds `cores`, `load`, the pressure figures, memory and swap in MB
and `swap_rate` in pages a second. `lag_ms` is the event loop's worst lag in the last minute; a stall
of 2 s or more logs the loop's stack once, which names what blocked it. The phone polls it with each
minute's round and at once after the hub was away; the desktop's busy.py does the same and keeps it
in hub-load.json (docs/presence.md).

The web build is served at `/app` with no token, and his face drawings with it: `/app/icon.svg` is
the logo and `/app/faces/<mood>.svg` each drawn mood in design/brand/faces (thinking, working,
delighted, sorry and the rest). Other apps, such as banditshell's launcher, show his mood from these.

`POST /v1/stt` with a token takes a clip as the raw body (a wav, or name it in `X-Filename`) and
answers `{"text", "language", "backend"}`, transcribed the way voice notes are. Every backend down
is a 503. Ears on a box without a GPU use it (`stt_via = "hub"`), and the desk's ears send a clip
here with `X-Stt-Skip: local` when gvoice failed, so Groq transcribes it.

A clip that answers a practice question names it in `X-Practice`, the id of the question. The answer then also has
`settled`, the verdict when the words already answer the question, else empty, and `quiet_ms`, how much quiet ends his turn
after them. `X-Stt-Early: 1` beside it says he may still be talking: only Whisper on his own box is asked, and
`"early": false` with no text comes back when that is away or the question is gone. `POST /v1/stt/warm` has that Whisper load
its model for a line that is about to come and answers `{"ok", "lines", "short_ms"}`: what a line may be sent as while he says
it (`opus`, `pcm`), and, while `voice.short_quiet` is on (it is off), the quiet that ends a short command on the phone, never more than its own 1.2 s. docs/stt.md, "An answer said to a phone".

`POST /v1/stt/line/{line}` takes a piece of a line he is still saying; `line` is an id the client makes up. `X-Stt-At` is the
byte the piece starts at and `X-Stt-Kind` `opus` (20 ms packets of 16 kHz mono, each behind its length in two bytes, big endian) or `pcm`
(16 kHz mono 16 bit). It answers `{"have"}`, the bytes of the line that are here. With `X-Stt-Read: early` or `last` it
also answers what `POST /v1/stt` does for the line up to the end of the piece, `early` as with `X-Stt-Early`, and
`"missing": true` instead when a piece before it never came. Lines live in memory, for three minutes after their last
piece. docs/stt.md, "A line that comes in as he talks".

`POST /v1/speech {"text", "language", "persona", "expressive", "message"}` with a token answers the reply as `audio/wav`,
rendered with the voice the desk speaks with for that persona (`tts_provider`, `speech_rate`, and
`tts_voice_id` for Diablo or `milim.voice_id` for Milim). Without `persona` it is whoever answered
in the last ten minutes (see Two personas below). `message` is the id of the reply being said: its
expression cues go to Fish when the words are the same, and what the voice was sent is kept with it.
`expressive` gives the words with their cues instead. The phone's
assistant plays this, so it never speaks in a voice Android picks. No voice set up is a 503, the
provider failing a 502, an empty text a 400 and over 4000 characters a 413. The
header `X-Face-Feelings` carries what the one who speaks feels through the line, `[[share, feeling], ...]`
with where in the clip each feeling starts from 0 to 1 (hub/feelings.py), for the drawn face. It is left out when
it is not known by the time the voice is.

`POST /v1/speech/stream` takes the same body and answers the line while it is being made, as `application/x-diablo-speech` frames
(docs/voice.md, Speech for the phone). `client_id` names the line it answers, for a sentence said before its reply is stored. A
failure before the first sound has the status codes above; after it the stream ends without its last frame. A standby hub
answers it too.

`POST /v1/chat/picture` takes a picture as the raw body with its `Content-Type` and answers `{"ref"}`. `images` of a chat turn
then takes `{"ref"}` in the place of the bytes, for ten minutes. The phone sends its screenshot that way while he speaks. The hub keeps the
last four, in memory, so a restart or a switch to the standby loses them. A line that names one the hub does not have is refused with 409 and
the detail `no such picture`, before anything of it is stored or run and, with `stream` or `tentative` too, before the stream begins: it is an
ordinary error answer and no ndjson line. The client then sends the same line, under the same `client_id`, with the bytes. The other 409 of a
chat turn, `still answering this message`, means to wait.

`POST /v1/feeling {"text", "persona"}` with a token answers `{"feeling"}`: what a line the owner said stirs in
the one he said it to, for the face while the answer is worked on, or an empty string when it stirs nothing.
Without `persona` it is Milim, as the apps from before Diablo had a drawn head mean it. The desk's ears
ask the same question themselves.

Every hub speech path (this endpoint, Telegram voice replies, the `send_voice` tool) goes through
hub/tts.py, which, when the voice is Cartesia, reads the pronunciation lexicon at `~/.config/diablo/pronunciation.toml` on the
hub box (format in hub/pronunciation.example.toml): one table per language code with a `words`
list. A listed word or phrase, matched whole word, ignoring case, longest first, is rendered by
Cartesia in its own request with its own `language` and the clips are joined into one wav, since
Cartesia has no language tag inside a transcript. A code Cartesia refuses with a 400 or 422 falls
back to the reply's language. The file is read again when it changes; missing, nothing changes.
Readings from `DIABLO_SAY_AS` in local.env (hub/saying.py,
`yamabox=ヤマボックス`) are swapped in first, and every stretch of Japanese script, a reading or kana
Diablo wrote himself, goes out as a `ja` run of its own, since Cartesia reads katakana inside an
English request as noise. In an English reply, romaji is found and turned into kana too
(hub/romaji.py): a word that parses as strict Hepburn and is not an English word
(hub/romaji_english.txt, built by scripts/build-romaji-english.py) or a name inside a sentence, so
"sugoi desu ne" goes out as one ja run while "made", "Kobe" or "Spotify" stay English unless the
phrase around them is mostly Japanese. `DIABLO_SAY_ENGLISH` and `DIABLO_SAY_JAPANESE` in local.env
override single words. The desk's ears (voice/tts.py) split their lines the same way through
`pronunciation.spoken` and join the word times. Chat and cards keep the plain spelling.
The journal shows each split as `speech in N runs: ...`, with the text of every run not in the
reply's language.

Spoken turns carry `host` in `POST /v1/chat` and `POST /v1/voice/control`, the box whose ears heard
them. Left out or the desktop box, the origin stays his desk; any other box is named in the origin, and the
lock guard asks that box whether its screen is locked. `POST /v1/ears/report` carries `host` too:
the desktop's ears fill the slot the restart check always read, ears elsewhere count only while their
last report is under a minute old.

`POST /v1/voice/sum-up` turns a reply too long to read aloud, over 1700 characters for both the desk's
ears and the phone app (docs/ears.md), into what is said instead:
`{"text", "said", "persona", "place"}` gives `{"say", "via", "ms"}`. `said` is the part already spoken while it
streamed, so the sum-up covers only the rest. Opus writes it in the persona's voice through the claude
CLI (hub/sumup.py): a varied line that it ran long, the gist, and a question offering to read the whole
thing or open the chat. With `"place": "phone"`, for a reply the phone app reads aloud, it ends by saying
the whole answer is in the chat instead. Nothing is stored; an empty `say` means it failed. docs/ears.md.

`POST /v1/voice/cut` says the owner stopped a spoken reply mid way at his desk: `{"client_id", "heard",
"cut_in"}` with the client id the ears sent the line with, the lines he heard to the end and the one he
stopped; the hub token only. The reply to that client id gets `meta.cut_off` (`{"heard", "cut_in",
"at"}`), at once or, while the turn still runs, the moment it is stored (hub/cutoffs.py, up to 15
minutes). `{"ok", "stored"}` says which. Every bracket's history then says beside that turn that he cut
it off, what he heard and that he never heard the rest. A reply he cut off by calling the other persona is
finished later: once the ears report he heard it to its end (below), `meta.cut_off` goes again. docs/ears.md.

`POST /v1/voice/sent` says what the desk's voice was really sent for a reply: `{"client_id", "lines":
[{"text", "engine", "model", "at"}]}`, the hub token only. It is kept with the reply to that client id,
at once or when that reply is stored (hub/voiced.py, up to 15 minutes). `{"ok", "stored"}` says which.
Each change to a stored reply's record goes out as a `{"kind": "voiced", "section", "id", "voice"}` event.

`POST /v1/voice/place` says how far into a reply the desk's voice got: `{"client_id", "message", "said",
"over", "state"}`, the hub token only, except that a paired phone may report a reply to a line it sent by its
`message` id, since it reads those aloud itself (`aloud` below). `client_id` names the spoken line the reply answers, or `message` the id of the
message a read aloud was asked for. `said` is every line heard, the last one only up to the word he stopped
on, and `over` is true when the whole reply was said. The hub finds the place in the written reply
(hub/heard.py) and keeps it as `meta.voice_place`: `{"text", "word", "words", "at"}`, the last words heard, with
enough of them to be found once in the reply, and how many of its words that is. Words that are not in the
reply, such as a sum-up, move it nowhere, and a reply said to the end has none. `{"ok", "stored"}` says whether
the reply was stored already; a report that comes first waits up to 15 minutes. Each change goes out as a
`{"kind": "voice_place", "section", "id", "place", "aloud"}` event.

`state` is how much of the reply was really played: `all`, `part` (some of it was left to the chat, or no voice
could say it), `short` (summed up), `cut` (he stopped it), `shown` (the desk is set to text only, so he read it) or `none`. The reply keeps it as `meta.aloud`
(`{"state", "at"}`), and `/v1/messages`, `/v1/search` and `/v1/history` give it as `aloud`, null when no desk told. A later
report never takes back what was heard before, and reading the message aloud lifts it to `all`. Only `all` may be
called spoken: in `/v1/history` the `spoken` of a reply is true for that alone, and of his own line when he said it.

`GET /v1/voice/cues` lists every expression cue a reply may carry: `{"cues": [{"id", "kind", "tag",
"personas", "face"}]}` (docs/voice.md, Expression cues).

Each spoken turn's timing goes to the hub once it is over. The ears send `POST /v1/voice/timing`
with the turn's points on their clock and the `timing` the hub's reply carried, never its words, with the
hub token. A paired phone sends its own turns with `"kind": "phone"` and the points `speech_end`, `turn_end`, `text`,
`hub_sent`, `first_sentence`, `tts_ready`, `first_audio` and `end`. hub/voicetimes.py turns that into stages in ms from the end of his speech
(`turn_end` when he was taken to be done, `transcript`, `hub_in`, `intro` when the intro line left the hub, `first_token` with thinking
counted, `first_text`, `first_sentence`, `tts_audio`, `playback` for the first word he hears, and
`beat` when the cached acknowledgement played), logs it as one `voice turn {...}`
JSON line in the hub's journal and keeps it in `~/.local/state/diablo/voice-turns.jsonl`.
`GET /v1/voice/timing?last=20` gives the desk's turns with the median and p90 of every stage, over all of
them and over the conversational ones that ran no tool; `diablo-ears timings --hub` prints the same. `devices` has the
same report for `desk` and for `phone`, and `headstart` what came of the turns begun ahead since the hub started.
The hub's own split rides in the reply's `timing`: `asked_ms` (Jev answered), `guarded_ms`, `picked_ms`, `noted_ms` (the notes and
news are in), `locked_ms`, `context_ms`, `warmed_ms`, `sent_ms`, `first_token_ms`, `first_text_token_ms` and `said_ms`, all from
the moment the request arrived. A turn begun ahead counts from the moment its words first came and has `settled_ms`
beside them. A stage it reached before the end of his speech counts as 0 in the report.

## Two personas

Two names, two voices and two brains (hub/personas.py). Diablo takes code, T3,
the fleet and serious work; Milim takes reminders, meals, the lights, small talk and errands at
home. Who answers a turn: a name that opens the words ("Milim, ...", with Whisper's Melim, Mellim,
Milym), else Milim when the client sends `persona` "milim" on `POST /v1/chat` (the ears send the name
that woke the turn and nothing on a follow-up; the phone sends the wake word), else the kind of
request, so "remind me" after the Diablo wake word is Milim's, else the `persona` sent, else whoever
answered in the last three minutes, else Diablo. The app's agent picker sends `agent` ("diablo" or
"milim") instead: the line goes to that one whatever it is about, also when it replies to a line of the
other one's, unless a name opens the words, and that name counts for the one line. It answers only
that one's open questions; the other one's card stays open. The exception is a question in plain words
about a command as root, which his very next line settles whoever it was for: a line to the other one
closes it unapproved. `agent` never makes a line count as spoken the way a phone's `persona` does; left
out, the picker is on automatic. A tap on a card still goes to whoever asked. Each has a claude session of her own with her own charter, her own rolling
history and summary, and her own facts beside the shared ones (AGENTS.md, Two brains). The line he
said carries the persona in `meta.persona` as soon as it is stored, and so does the reply (`persona`
on the chat answer too, on Telegram as well), so an app can show the right name; a message without
one is Diablo's. Section messages (`GET /v1/sections/<id>/messages`) and History lines carry a
top-level `persona` worked out that way. A fact from `GET /v1/memory` carries `persona`: null for
the shared layer, or the persona whose own fact it is. Each voice is one hub setting, `tts_voice_id` and `milim.voice_id`, read by every speech path:
the desk's ears, `POST /v1/speech`, Telegram voice notes and `send_voice`. Two voices need
Cartesia: with `tts_provider` openai both speak with the same voice.

### The two talking to each other

`POST /v1/personas/talk {"persona", "text", "conv", "turn"}` sends one persona's message to the
other and answers with the other one's reply: `{"reply", "from"}`, `{"refused"}` when a loop guard
said no, or `{"error", "from"}` when she could not answer. Only the hub token may call it; the brain
calls it as `talk_to_milim` (Diablo) and `talk_to_diablo` (Milim) from inside its own turn
(hub/talk.py). The reply comes from a fork of the other one's own claude session, with her own
charter and memory, under an origin that says the message is from the other persona and not from
the owner: nothing is spoken at the desk or pushed to the phone, unless she calls a tool such as
`notify` herself. Guards: one exchange at a time per conversation, the persona answering cannot ask
back, her answer is waited for at most 150 s, one turn (`turn`, the caller's turn file and its time) sends at most 3 messages, and a
conversation holds at most 8 exchanges in 10 minutes. The newest 60 exchanges are kept in the
`personas.talks` setting; with the rolling conversation on (`memory.rolling`, the default) each
persona's bracket lists her newest 4 from the last 12 hours, and `thread_history` finds older ones.
It needs the claude brain; on another backend the talk answers with an error.

## One memory, many sections

Sections are places to talk, each with a focus: Diablo, Workout, Projects, Home. They share one
memory: whatever is said in one section, on Telegram or by voice, the brain knows in all of them.
The section only adds a note with its brief to the turn.

- `GET /v1/sections`: `{"sections": [...], "now": <unix time>}`. Each section has `id`, `name`,
  `icon`, `accent` (`#rrggbb`), `brief`, `position`, `hidden`, `deleted`, `updated`, `panels` and `on`, false while every component behind the
  section is off or never used (docs/components.md). `on` is worked out by the hub and ignored in a PUT.
- `PUT /v1/sections {"sections": [...]}`: merge by `updated`, newest wins. A client that does not
  send `panels` keeps the hub's.
- `GET /v1/sections/{id}/messages?after=<id>&limit=<n>`: the section's messages, oldest first.
  `before=<id>` instead of `after` pages backwards: the newest `limit` messages older than that id.
  A desk on stream gets no private block here or from the other routes that give messages (hub/web.py, `messages_for_desk`).
  Every message carries `threads`, the ids of the threads it is filed under (see Threads).
  It carries `expressive` too, the reply as the model wrote it with its expression cues, and `voice`,
  what was really sent to the voice: `{"engine", "model", "cues", "text"}`, `cues` false when a
  fallback voice took the line without them. Both are null when there is nothing to show. `GET
  /v1/history` and search carry the same two.
- `GET /v1/read`: `{"read": {"<section>": <message id>}}`, the newest message he has read in each section,
  on any device. A section nobody has read yet is left out.
- `POST /v1/read {"section", "id"}`: he read that section up to that message; answers `{"section", "id"}`
  with the position as it now stands. It only moves forward and never past the newest message
  (hub/readmarks.py). Post it when he really saw the messages. A standby refuses the write, so keep
  it and post it again later.
- `GET /v1/pins?section=<id>`: the messages he pinned, the newest pin first, in one room or in all:
  `{"pins": [{"id", "ts", "role", "text", "section", "persona", "pinned"}]}`, `pinned` being when. A
  message an edit withdrew or whose room was deleted is left out (hub/pins.py).
- `PUT /v1/pins/{id}` and `DELETE /v1/pins/{id}`: pin a message, or take the pin off. Both may be
  repeated. 404 for a message no room shows. Each change is a `{"kind": "pins", "id", "on"}` event. A
  reply given again hands its pin to the new one.

## Threads

The main conversation is one long stream, and every message in it is filed under one or more
threads, each a strand of subject with a short title and a one line descriptor of what has
happened in it. The hub files each new line as it arrives (docs in hub/threads.py) and loads only
the threads a turn touches into the brain's context. Clients show the stream as before and may
mark each message with its threads, filter to one thread and correct the filing.

- `GET /v1/threads?state=open`: `{"threads": [...], "now", "migration": {"done", "upto", "left"}}`,
  most recently active first. Each thread has `id`, `title`, `descriptor`, `created`, `last_active`,
  `state` (`open`, `archived` or `merged`), `merged_into`, `named` (true once the owner renamed it, so
  the hub stops retitling it) and `count`, its number of messages. `state` takes a comma list.
  `migration` says how far the one-time filing of the old history has come.
- `GET /v1/threads/{id}/messages?before=<id>&limit=40`: one page of a thread, oldest first, plus
  `more` when older messages exist. Pass the first message's id as `before` for the page above it.
- `POST /v1/threads {"title", "descriptor"?, "messages"?: [ids]}` makes a thread, and files the
  given messages under it as well, or only under it with `"move": true`. With `"split_from": "<thread id>"` it splits instead: the
  messages of that thread from the lowest given id onwards move to the new thread.
- `PATCH /v1/threads/{id} {"title"?, "state"?: "open" | "archived", "merge_into"?: "<id>"}`
  renames, archives or reopens, or merges every message of this thread into another.
- `POST /v1/threads/tag {"messages": [ids], "add": [...], "remove": [...], "set"?: [...], "pair"?: true}`
  re-files messages. With `pair` (the default) the other half of each turn moves along: the reply
  to a line, or the line a reply answered. Answers `{"tags": {"<message id>": [thread ids]}}`.

- `GET /v1/search?q=<words>&limit=200&thread=<id>`: main conversation messages that hold every
  word of `q`, in any case, newest first, as `{"messages": [...], "now"}` with `threads` on each.
  `thread` keeps one thread's. Clients rank and mark the hits themselves.
- `GET /v1/history?before=<id>&after=<id>&limit=60&q=<words>&channel=<sources>&persona=<name>&section=<id>`: everything on every channel,
  every section, the owner's lines and every reply, for History in the central card. One page oldest
  first, as `{"messages", "more", "channels", "personas", "now"}`; `persona` (`diablo` or `milim`)
  keeps one persona's turns, every message says whose it is in `persona`, and `personas` counts each; pass the first message's id as `before` for
  the page above it. Each message has `id`, `ts`, `role`, `text`, `channel` (its source: `voice`,
  `telegram`, `desktop`, `phone`, `fleet`, `api`...), `spoken` (said aloud: the voice loop or a
  Telegram voice note) and `section`. `q` keeps lines holding every word in any case, `channel` a
  comma list of sources, `section` the lines one section shows; `channels` counts each source. `after` asks only for lines newer than
  that id, oldest of them first, with `more` when still newer ones remain and no `channels`. Lines
  an edit withdrew and lines of deleted sections stay out.

`POST /v1/chat` answers with `threads: [{"id", "title"}]`, where the turn was filed, so a client can
say so and offer an undo (a `tag` call back). The events stream sends `{"kind": "threads"}` when
threads change, with `tags: {"<message id>": [...]}` when messages were re-filed.

## Talking

`POST /v1/chat {"text", "section", "source", "client_id"}` runs one turn and returns
`{"reply", "id", "user_id", "section", "objects", "backend"}`. The stored reply's `meta.steps` lists
the tool steps that made it, `[{step, tool}]` as in the `turn` event, when there were any. `client_id` makes a retry safe: the
same id never runs twice. `objects` are blocks, the same kinds a panel uses. `visuals` is what the
bubbles beside the orb draw under the reply (hub/visuals.py): the pictures its text points at, a
Markdown image, a picture's path or an http(s) address of one, as `{"kind": "image", "path" | "url",
"caption"}`, then its objects, a picture object as `{"kind": "image", "file" | "url" | "path", "caption"}`.

With `"stream": true` the answer comes as ndjson lines: `{"persona", "voice"}`, `{"brain", "beat", "intro_s"}`,
`{"step"}` for each tool, `{"say"}` for each sentence of the answer as it is written, with `"intro": true` on the intro line, and
`{"done": <the reply>}` or `{"error"}` last. A line said out loud gets the `say`, `brain` and `step` lines, at the desk (source
`voice`) and on a phone (source `phone` with `"input": "voice"`, or with a `persona`); a typed one gets `persona` and `done`. The
answer is said from its third sentence on, or from about 200 characters, since words before a tool call never are more than that
and are not for him to hear; a shorter one is said when it ends. `voice.say_early` off waits for the end every time.
In `done`, `spoken_first` and `rest` say what of the reply no `say` line carried.

`POST /v1/chat/ready` says that a client began to listen to him. The hub then makes ready what his line will need, which is the way
to Jev, the look at the desk's lock and a warm session (hub/readiness.py). The ears' reports and `POST /v1/stt/warm` do the same.

### Head start

A client that hears a short quiet may send the words it has before it knows that he is done, with `"tentative": true`
beside `stream` and a `client_id`, when `GET /v1/health` says `"tentative": true` (hub/headstart.py). The lines come as usual. The client
may have their sound made, and shows and plays nothing of them until it has settled:

`POST /v1/chat/settle {"client_id", "keep", "text", "speech_end_ms_ago", "voice"}` answers `{"state"}`:

- `kept`, for `keep` true: it is an ordinary turn from here on, and the stream goes on to its `done`.
- `dropped`, for `keep` false: the turn is stopped and nothing is left of it. The stream ends with `{"dropped": true}`.
- `gone`: there is no such turn, or `text`, the words he said in the end, are others than it was begun with. Punctuation and
  capitals do not count. It is also `gone` when another line of his is being worked on by now, or when the other persona would answer. The
  client sends the line the ordinary way, uses nothing of what it got, and may keep the `client_id`.

Once a line is `kept` what came of its answer stands: the turn goes on with it, whatever else comes in meanwhile, and nothing on the stream says
it anew.

A settle may be sent again. For a minute the hub knows what came of a line and answers the same, so a client whose settle failed or got no
answer asks once more. What was settled first stands: a `keep` true after a drop is `gone`, and a `keep` false after a keep is `kept`,
since the turn runs.

Only the client that sent the line settles it. Without a settle within 20 s, when the connection closes before it, or when another line
of his comes first, the turn is dropped.

Until it is kept, nothing it does can be seen: no message is stored, no event goes out, and no order is carried
out. A tool that only looks something up runs at once, under the limits of the turn; every other one waits. The hub reads a line ahead
and lets no model begin when the line may be for something else: a plain order, an open question, a reminder that waits for a
word, practice, an interview, a busy conversation, a locked desk, a line with a file, a reply or an edit. It is then answered as usual after
the settle, with what was read of it already there.

A dropped line is taken out of Claude's session. When that fails, or the hub stops while one is under way, the next message that session reads
says that the line does not count. `brain.leftover.<conversation>` in the settings holds the session's id until one that stays has said it.

A dropped start costs the model's reading of the conversation, from the cache, and what it wrote until then. `headstart.enabled`
(`on`) switches it off. `headstart.dropped_per_hour` (20) is how many may be dropped in an hour before the hub only reads ahead, and
`headstart.limit_share` (80) the percent of a plan window past which no model begins ahead.

### More on a turn

An app turn may add `"where": ["Workout", "Logging Pull-ups", "3 × 6 at +5 kg", "In the Weight field"]`,
the page he is on and what is open on it, at most 6 parts of 80 characters. The brain gets it as one
note, read as data, so "this one" and "here" mean what is in front of him. The app sends it from
every section page with its own field, and the phone's voice sends it while the app is in front, with
that page's section, so the answer lands in the page (`HubLink.where`).

A voice turn from the ears may add `"desktop": {"windows": [{address, class, title, workspace,
focused}], "players": [...]}`. Jev then also decides whether the line is one plain desktop command
(close or switch to a window, a workspace, play, pause, next, previous, volume, mute) in the call it
makes anyway. When it is sure enough (`route.desktop_threshold` 0.8 to close a window, a tab or press enter,
`route.desktop_light_threshold` 0.6 for the rest), no model runs and the reply carries
`"act": {"kind": "desktop", "action", "did", ...}` with `window`, `workspace` or `player` as the
action needs. The ears run it on the desktop box. Anything else goes on to Claude as before.

"New thread", "new thread in Anibeam" and the like, spoken or typed, never reach a model
(hub/parts/t3/newthread.py). A named project is matched against `t3_project_list` on every T3 box that is
up, without regard to case, spaces or hyphens; with no name, the project is the part before " / " in a
focused T3 Code window's title (from `desktop` or the turn's `context` note). A name on two boxes goes
to the box the focused T3 window is on (the box whose ears heard him) when one is focused, else the
first box up in `t3.environments`. The thread is launched
idle, opened in T3 Code on the desk with `python -m voice.window thread <t3code link>`, and the reply
is one line with backend `t3`. When nothing settles the project, the reply carries a question block
whose action kind is `new_thread`: three projects and "More projects" per card while more are left,
grouped by box; "More projects" pages through the same projects the first card did. A tap, a
number, or a few words naming a project answer it; anything else goes to Claude. A locked desk leaves the line to Claude, which refuses as usual.
Every reply also carries `"timing": {"brain_ms", "jev_ms", "backend", "model", "tools", "tier"}`, the
hub's own split of the turn, when the turn went through the router. `first_text_ms` is when his first
text block was done and `first_say_ms` when his first sentence went out, both from the start of the turn.

`"stream": true` answers as ndjson lines instead of one body. On a spoken turn (source `voice`; a
phone turn its wake word sent gets it too once the phone streams, #503) the hub first picks the intro line, one short prepared sentence that
names the subject he asked about (hub/intro.py), and sends it as `{"say": "...", "intro": true}` the moment Jev has
read his line, while the main brain is already working. The claude brain streams its text token by token
(`--include-partial-messages`), but only its final message is said: the sentences of a message are held
until it ends, dropped when a tool call follows them, and sent as `{"say": "..."}`, with `"expressive"`
beside it when the sentence has expression cues, when the message ends
the turn, split at `. ! ?` and a space, or near 220 characters for a run-on, never inside a word or a
link. A tool starting sends `{"step": "<label>"}`, which ends the reply the ears are speaking once its
lines are said.
A list item goes out as its own say line without its bullet or number, with a full stop added when it has
none. Code fences, table rows and headings are never sent as say lines. Before any say
line, `{"brain": "claude", "beat": false, "intro_s": 1.8}` comes the moment the hub knows the turn
goes to the full brain, after Jev found no plain command and no direct answer: no beat, and the intro
should come within `intro_s` seconds. An intro not there within `voice.intro_budget_ms` (2000) of the
line's arrival is dropped and a second `{"brain": "claude", "beat": true}` asks the ears for the cached
beat instead, for an order only; a line of the answer that is ready first drops the intro too, so two
acknowledgements never play. An answer, small talk or a plain question of general knowledge gets silence: then a
second `{"brain": "claude", "beat": false, "intro_s": 0}` comes, no intro and no beat, and the ears stop waiting for one. The main brain's message waits on the intro at most that long, so it can
carry the intro's exact words and never acknowledge again. With `voice.intro` off, or on a locked
desk, there is no intro and the brain line asks for the beat at once; words before a tool call stay
unsaid either way. The last line is
`{"done": <the usual reply>}` or `{"error": {"status", "detail"}}`. The first line is
`{"persona": "diablo" | "milim"}`, who answers, so the ears speak every line in that voice. The done reply keeps the
answer for the chat in `reply` (the intro is not part of it; it rides in `intro` and the message's
`meta.intro`), the first line said in `spoken_first`, and in `rest` only the sentences of the answer
that no say line carried, so nothing is said twice. A sentence
counts as carried only when a say line was that same sentence, so a closing "Done." after
"Checking whether the build is done." is still said. A reply with
expression cues also has `expressive`, and `rest_expressive` beside `rest`. A brain without
partial messages (the api brain, an older CLI) sends its sentences when each whole text
block is done, or none at all; the answer then comes in `done` as before.

A line that goes into the turn still working on the one before it (hub/followup.py, docs/ears.md "He never hears the
same thing twice") comes back with an empty `reply`, `id` 0 and `answered_by`, the id of the reply to the earlier line,
which answers both; his stored line keeps it as `meta.answered_by`. `unsaid` in the request holds the client ids of the
answers the ears have not said yet, `[]` for none. A client that sends it must take `{"covers": [client id]}`: those
answers are replaced by this turn's, unless it ends with `failed` true, which any turn that ended in an error carries.
`continues` is the client id of the line this one goes straight on from, when the ears heard him talk on after it closed
(docs/ears.md, "Going on after the line closed"). While that line is worked on or its answer is unsaid, the new one always
joins it, runs no quick path and answers no open question.
`caught` is what the ears caught of a line of his that a crash cut off and nobody answered (docs/ears.md, "A line
outlives a crash"). `text` stays his own message and is answered on its own; the brain gets the caught words beside it in a
note, never glued onto it.

A turn cannot be rewritten once answered, since the brain's session already holds it, so editing
and answering again are new turns that say what they replace:

- `"edits": <id>` sends `text` in place of one of his earlier messages in the same section. The new
  message carries `meta.edits`, the brain is told the old message and every answer after it are
  withdrawn, and each of those gets `meta.superseded_by` set to the new message's id. 404 when the
  id is not his message in that section.
- `"regenerates": <id>` answers the question behind that reply again. No new user message is
  stored; the question is the line the reply was sent for (`meta.question`, or his line with the
  same client id), else the newest user message in the section before the reply, read on the hub,
  and `user_id` in the answer is its id. The new reply carries `meta.regenerates`, the old one
  `meta.superseded_by`, and the brain is told its earlier answer was discarded. A failed turn
  leaves both as they were. 404 when the id is not a reply in that section.

A reply that never came is stored too: `meta.stopped` when he stopped it, `meta.failed` when the
turn went wrong. The web app shows either with Retry, which is `regenerates`.

A reply points at one earlier line, the way a chat app quotes one (hub/replies.py, #329):

- `"reply_to": <id>` names a message of his or theirs in the same section. His new line keeps the
  link in `meta.reply_to`: `{"id", "speaker", "ts", "source", "excerpt"}` (plus `section`), where
  `speaker` is `marcus` or the persona and `excerpt` is the first 160 characters, for the quote
  only. The turn looks the original up by id and tells the brain who said it, when, from where and
  its whole text, so "this" in his words has something to point at; answering again reads it the
  same way. A reply to Diablo's or Milim's line goes to that persona unless he names or addresses
  the other. It skips the quick paths (interviews, offers, new threads, workout cards) so the brain
  always sees the quote. The rolling window shows `replying to ...` on that turn, and
  `GET /v1/history` lines carry `reply_to`. 404 when the id is not a message in that section.
- `"artifact": {"id", "version", "selection", "error", "line"}` says the line was written beside an open artifact
  (docs/artifacts.md); all but `id` may be left out. The new line keeps `meta.about`: the id, `title`, `version` and
  whatever of `selection`, `error` and `line` came. The brain reads what it is about, with the content when it is
  short, and no quick path takes the line, so "make it blue" there turns no lamp blue. An answer again keeps it, and
  so does an edit that sends none. 404 when the artifact is unknown or deleted.

Sending both is a 400. Clients decide how to show superseded messages; the desktop app folds old
replies into the new one as versions and greys out a withdrawn branch.

A spoken line may say `"voice": "unchecked"`: no name opened it and it was too short to tell the voice by, so it says no
yes to a question that costs something (docs/ears.md).

A line that answers a question asked aloud says so (hub/answerwindow.py, 2026-12-11):

- `"answering": {"question", "said", "persona", "age_s", "options"}` is sent by the desk ears with a
  line heard in the window they reopen after a question: the question, the reply it was said in,
  who asked it, the seconds since it was said to the end, and optionally the names offered. Older
  than `answer.window_s` (120) it is ignored. The line then runs no quick path: no Jev, desktop
  act, light change, boot, workout card or new thread command, and no beat. It goes to the persona
  who asked unless a name opens it, the intro line acknowledges it as the answer, and the brain's
  bracket names the question, with any name it seems to say by sound but not by spelling
  ("auto" is most likely "Ado"). His line keeps the question in `meta.answers_aloud`. A line that
  opens with a name ("Diablo, next song") keeps its commands; the intro and the brain still see the
  question.
- A line that answers an open ask_user question (`questions.match`) runs no quick path either,
  whatever the client: no Jev, desktop act, light change or beat on the answer turn. A spoken line
  that names one option by sound picks it by rule (hub/answering.py `by_sound`); a typed one never
  does.

### Where a line came from

Every line he sends through `POST /v1/chat` (and every Telegram line) is stored with
`meta.origin`, built by hub/origin.py when the hub takes it. A client may add these optional fields to
the chat body; each is a short word, and anything else is cleaned or dropped:

- `"client"`: which program sent it, when `source` alone does not say. The banditshell launcher
  sends `"source": "desktop", "client": "launcher"`; the phone assistant sends `"source": "phone",
  "client": "assist"`. Left out, the client is the source (`voice` is the ears). A client named on
  top of a source only changes the bracket where it matches it, so the lock guard still covers the
  launcher as a door on the locked box.
- `"input"`: `typed`, `voice` or `voice note`. Left out, the ears, the phone assistant and a phone
  line that names a persona count as `voice`, the rest as `typed`.
- `"device_kind"`: `phone`, `desktop`, `laptop`, `tablet` or `server`. Left out, the hub reads it
  off the client and the paired device's name; boxes listed in the `origin.laptops` setting (comma
  separated, from `DIABLO_LAPTOPS` in local.env) count as laptops.
- `"transcript"`: what turned speech into the words: `hub` (the hub's speech to text), `whisper`,
  `device` (the phone's own recognizer, when the hub could not hear the clip), or a short name of its
  own. The phone assistant sends `input: typed` and no transcript for a line typed in its bar.
- `"host"`: the short hostname of the computer the client runs on, such as `lapbox`. It becomes the
  line's device when the token has no paired device name of its own; a paired name always wins. It is
  cut to its first label and cleaned to letters, digits, `-` and `_`, at most 40. On a spoken line
  (`source` `voice`) `host` keeps its older meaning, the box whose ears heard it.
- `"locked"`: on a spoken line from a phone or a watch, whether its screen was locked when he said it. True holds the
  line to what the locked desk allows (hub/lockguard.py), its answers to questions included. Counts only on source
  `phone`.
- `"window"`: `attached` or `detached`, which of its windows the launcher sent the line from, read
  when the line is sent. Counts only for the launcher; anything else is dropped.

- `"aloud"`: true when the phone will read the reply aloud by itself, whether the line was typed or
  dictated (the app's read aloud switch, #617). Counts only on source `phone`. The record then has
  `"aloud": true` and the line in the turn's bracket says the answer is read aloud, so the brain
  writes for the ear and may use voice cues, which the displayed text never shows. It is not a
  spoken turn: the words are read as written, and routing, the model and the lock rules stay those of
  a typed line. The hub sends no sound itself. Once the text is shown, the phone asks `POST
  /v1/speech` for it (`POST /v1/voice/sum-up` first when it is over 1700 characters, the limit of 1200
  plus a margin of 500; a shorter one is asked for whole) and tells `POST
  /v1/voice/place` what was played. `POST /v1/questions/{id}/answer` takes it too.

`host` and `window` are claims, so they are only ever shown: in the record, in the turn's bracket
(`[detached launcher on lapbox, ...]`, `[launcher on lapbox, ...]`) and in the line below it. The
lock guard, the check on who may answer a question and reply routing read the origin without them,
so a line from the machine token counts as coming from the locked box whatever host it names. When
such a line names another computer, the `lock` item says whose screen was read ("Unlocked on
deskbox"). A launcher that sends neither reads `[launcher, ...]` as before. `POST
/v1/questions/{id}/answer` takes `client`, `host` and `window` too, with the same meaning, except that
`host` is dropped on source `voice`.

The record, as stored and as `GET /v1/history` returns it under `origin` on his lines (`GET
/v1/sections/{id}/messages` returns it inside `meta`):

```json
{"client": "launcher", "device": "lapbox", "kind": "laptop", "input": "typed", "window": "detached",
 "title": "Detached launcher on lapbox",
 "rows": [{"label": "Device", "value": "lapbox"}, {"label": "Client", "value": "Launcher"},
          {"label": "Window", "value": "Detached"}, {"label": "Input", "value": "Typed"}],
 "attached": [{"kind": "lock", "label": "Screen lock", "value": "Unlocked"}]}
```

`window` is there only when the launcher sent it. `attached` holds what came with the line, each kind at most once: `lock` (the screen lock read for
lines from the locked box before the line is stored; a spoken line takes it only from a reading
under three seconds old, so the ears never wait on it; and whether the phone or watch was locked, on a line that said so), `screen_text` (the `context` lines), `screenshot` (that
one was sent; the picture itself is not kept), `place` (`where`), `files`, `desktop` (how many
windows and players, never their titles), `transcript`, and `location` (the place the phone last
reported and how old it was, only on lines from the device that posts the phone report; never
coordinates). The words in `title`,
`rows` and `attached` are final, so a client only draws them. A line from before origins has no
`origin`; clients show no badge for it.

The brain reads one line of it at the top of the turn's notes, such as "(Came in typed through the
detached launcher on lapbox. Your answer goes back to the detached launcher on lapbox, as text.)", so he
knows where his answer lands.

`POST /v1/turns/stop {"section", "persona"}` ends what runs in that section's conversation, or with a
`persona` (`diablo` or `milim`) only what that one is doing there, the way
`/stop` does in Telegram, and answers `{"stopped": true}`, or `false` when nothing was running. The
waiting `POST /v1/chat` then returns with whatever the brain had. 404 for an unknown section.
A typed reply he stopped keeps the words it had, with `stopped` in its meta.

Typed lines can wait on the hub instead of in an open request. `POST /v1/queue {"text", "client_id",
"section", "source", "attachments", "edits", "reply_to", "persona", "now"}` answers at once with `{"line":
{client_id, section, text, state, error, created, persona, source, ...}}`, and the line runs as a chat turn
when nothing else runs with that persona in that section; spoken lines go first. The same `client_id` again
is the same line, and `{"line": null}` says it was answered already. `now` puts it first and stops what
runs. `state` is `waiting`, `running`, `failed` (its turn broke off; `error` is `restarted` when the hub
went down under it; the same POST sends it again) or `held` (it waits until he sends it: he is editing it,
or the hub was away for more than 45 seconds). A line is gone once its reply is stored.
`GET /v1/queue?section=<id>` lists them in order.
`PUT /v1/queue/{client_id} {"text", "attachments", "held", "before"}` changes one that has not started:
`now` with it sends it at once, a line the hub's token gave new words is that token's line from then on, `before` is the client id it goes in front of, or null for the last place. `DELETE` takes it back and `POST
/v1/queue/{client_id}/now` sends it now. `POST /v1/queue/{client_id}/join` adds it to the typed reply being
written with that persona: his line then has that reply's id in `meta.answered_by`. If that reply is over before
the line is read, or cannot take it (the turn's id is then in `alone`), the line waits in its place again; 409 when no reply takes one. 409 once he is at it, 404 when there is none. The standby keeps no
queue and answers 503: send the line to `POST /v1/chat` then (hub/lineup.py).
`GET /v1/turns` answers `{"turns": [{turn, section, source, client_id, message, persona, since, state, n,
steps: [{step, tool}], notes: [{after, text}], text}], "now"}`, the chat turns running now, oldest first.
`message` is the id of his line, `joins` is true when a waiting line can be added to its reply, `text` what a typed reply says so far and `notes` what he wrote on the
way to more work, each `after` that many steps. A stored reply has the same `notes` in its meta.
`GET /v1/events?text=1` also sends typed replies word by word (`turn_text` below).
`GET /v1/events?ping=<seconds>` sets how often the stream sends a keepalive comment (5 to 600,
default 15); a client that wants to notice a silent hub quickly asks for a short one.
`GET /v1/events?orb=<box>` with the hub token says that the orb on that box reads this stream (docs/ears.md, Back after a restart).

## Plain words

`POST /v1/resolve {"kind": "exercise", "text": "that one where I bounce on my toes"}` answers what he
most likely meant: `{"kind", "text", "match", "also", "sure", "by"}`. `match` is
`{id, name, group, timed, known, point?}` or null, `also` up to three other readings, `sure` 0 to 1,
`by` is `name` (the library knows the words), `diablo` (Jev picks from the list, and when he is not sure one Opus call through the claude CLI reads it with the
whole list in its fixed prompt, hub/parts/workout/plainwords.py) or `search` (the name search, when the call fails
or takes over 12 s). An exercise the library lacks comes back under its usual name with `known` false
and its group, never as his words; logging it with that `group` and `timed` adds it. Answers are kept
ten minutes per text. A standby serving the phone answers it too.

## Furigana

`POST /v1/furigana {"texts": ["今日はいい天気ですね", "Lights off"]}` answers
`{"ok": true, "ruby": [[["今日", "きょう"], ["天気", "てんき"]], []]}`: for each text, the readings to
draw small above its kanji, as `[base, reading]` pairs in the order the bases occur. A base is a run of
kanji, so the kana a word already shows get nothing (食べました gives `["食", "た"]`, お疲れ様 gives
`["疲", "つか"], ["様", "さま"]`), or the whole word when its reading cannot be lined up with it. The
reading is hiragana. Text without kanji gets `[]`. At most 40 texts, each read up to 8000 characters.
hub/furigana.py reads them with Sudachi (sudachipy and sudachidict_core); a hub without it answers
`ok` false and empty lists, and clients draw plain text.

Clients ask only for texts that have a kanji, batch them, keep the answer per text, and walk the pairs
along the text as they draw it: at each place, the next pair whose base starts there becomes a ruby
piece, and the walk carries across the spans of one message. The app, the phone app and the desktop
presence draw them natively.

## Japanese words

`POST /v1/japanese/words {"texts": ["食べました。天気はいい", "Lights off"]}` cuts each text into the words
the owner can tap and answers `{"ok": true, "words": [[Word, ...], []]}`, one list per text in the order
asked. A Word is `{"at", "end", "surface", "lemma", "reading", "kind"}`. `at` and `end` are places in
UTF-16 code units, as a JavaScript string counts them, so `text.slice(at, end)` is `surface` even after
an emoji. The words run left to right without overlap; spaces and stretches with no Japanese in them get
no entry, so a text without Japanese gets `[]`. A verb or adjective comes with the endings that conjugate
it (食べました, 食べて, 行きたくない, 高かった, 勉強しています are one word each), a noun with its suffix
(田中さん, 田中さん達), digits with their counter (3人). `kind` is `word`, `particle` for は, を, に, の and the
rest, which stand alone, or `mark` for punctuation, brackets and emoji, which clients do not make
tappable. `lemma` is the dictionary form (食べる), `reading` is hiragana with the same overrides as
furigana, and `""` for a mark. Same limits as furigana: at most 40 texts, each read up to 8000
characters, 400 past that. hub/furigana.py cuts with Sudachi only, so this is cheap enough to ask for
every text a screen shows; a hub without sudachipy answers `ok` false and empty lists.

`POST /v1/japanese/word {"surface": "食べました", "reading": "たべました", "lemma": "食べる"}` answers the
card of the word he tapped: `{"surface", "reading", "lemma", "meaning", "pitch"}`, each of the three
asked parts cut to 40 characters and the reading in hiragana. `meaning` is looked up, never made: his
own words first, then the words of the practice lines that ship with the hub, by `surface` and then by
`lemma`, matched on the word as written; null when neither has it. `pitch` is the word's accent
phrases as practice draws them (`[{"moras": [[kana, 0 or 1], ...], "drop"}]`, hub/parts/practice/pitch.py) for
`surface` read as `reading`: kept from before, or worked out once in a short process of its own (a
second or two the first time). Null when Open JTalk does not know the word, when that process fails,
and on a standby when it was not kept, since the standby works nothing out. Neither endpoint touches the
database or counts as a try at a word, and the pitch it works out is the only thing kept (hub/parts/practice/wordtap.py). A standby serving the phone answers both.
The card also carries `practice`, how the word stands in his practice: `{colour, days, need}` for a word he has met (`days` right
so far, `need` the days that make it green), `{colour: "new", days: 0, need}` for one a practice line brings in, and null when
it is in neither. `examples`, `audio` and `slow` are those of `GET /v1/coach/examples` (Japanese practice). `POST /v1/coach/words/add {"word", "reading", "meaning"}` puts a word that is not there into practice as a new
word, a line of its own that new words are drawn from, and answers `{ok: true, colour}`: `new`, or the colour it has when he
has met it already. The word must be written in the language practised now and have a meaning, else 400. A `reading` left out is
read from the word (kana for Japanese); one that is not kana, such as kanji or Latin letters, is 400.

## Japanese practice

The coach mode session (docs/voice.md). Nothing of it is in the messages.

- `GET /v1/coach`: `{on, session, last, language}`. `language` is the language practised now, from its profile (hub/lang):
  `{code, name, pitch_standard, reading_aid}`, `pitch_standard` the accent the pitch is drawn after (`Tokyo` for Japanese), null
  for a language without a pitch accent, and `reading_aid` `furigana` or empty. `session` is null when none is open, else `{id, persona, status
  ("asking" or "paused"), started, right, missed, item, was, last, lines, size, results, tone}`. `size` is the number of questions
  the session asks before it ends by itself (the practice length when it started), null when it runs until he stops it.
  `results` has one entry per question answered so far, in order: `right`, `help` (right after a hint, a guess or a try, or
  neither right nor missed) or `missed`. `tone` is `item.tone` again. `item` is the open question without its
  answer: `kind` is `mean`, `repeat`, `say` or `answer`, with `line`, `reading` and `meaning` empty where
  they would give it away. `hear` is the language an answer is expected in, `ja-JP` or `en-US`; the `coach` of a chat reply has it too. `colour` is that of its word (`new`, `red`, `yellow`, `green`, or empty), `word` that
  word when the line holds more, `paint` how the line is drawn and `asked` how the `question` is (Paint, below), and `pitch` the accent of the line, null when there is none or he is to say it: a list of accent phrases
  `{moras: [[kana, 0 or 1], ...], drop}`, 1 for high, `drop` true when the voice falls after the last one. `was` is the
  line he answered last, or null: `{id, line, reading, meaning, right, verdict, mark, said, understood, understood_paint, colour, before, word, small, pitch, paint, card}`. `said` is his answer and
  `understood` what it was taken for, empty when that is the same. `mark` is how it went: `right`, `corrected` (with help, so neither right nor missed),
  `wrong`, `unheard`, `open` (he did not know it), or empty. `colour` is the one his answer gave it, `before` the one it had when it was asked
  (`green`, `yellow`, `red`, `new`, or empty), `word` `{word, reading, meaning}` of its word when the line holds
  more, and `small` the small words in it he is still learning, `[{word, does}]`. `card` is what is taught of its word, null for a line about none:
  `{word, reading, meaning, colour, new, pitch, paint, audio, slow, tip, tip_paint, examples}`. `new` says he met the word here, `tip` is what to
  remember it by when he did not know it, else empty, and `examples` are all of its sentences, as in
  `GET /v1/coach/examples`, without any that holds the word asked next. `session.last` is the last thing he said,
  `{id, client_id, text, understood, verdict, mark}` with the id of the question he said it to. `lines` are `{id, ts, role, text, paint, verdict, understood, client_id, persona}`,
  `persona` being whose voice said an assistant line, empty for his own.
  The outer `last` is the last session when none is open: `{id, started, ended, persona, right, missed, new, session_type, at, seconds,
  moved}`, `at` the epoch seconds it ended, `seconds` how long it ran, and `moved` the words whose colour it changed,
  `[{word, reading, meaning, from, to}]`. `item.tone` is the drawing of how he said a word, or null: `{line, reading, meaning, colour, word, kind, result,
  model, take, phrases, before}`. `kind` is what was off (docs/pronunciation.md), empty when nothing was; `result` what came of his second try
  (`better`, `closer`, `same`, `right`), empty before it; `before` the phrases of the first try. A phrase is as in `pitch`, with `his` (for each kana up to three
  `[place in it 0 to 1, height]`), `held` (seconds of each) and `off` (the kana that went wrong, from 0). `model` is the key of the line said right, or empty,
  and `take` the key of his own try the drawing is of, or empty.
- Paint is how a Japanese text of practice is drawn: `{ruby: [[base, reading], ...], marks: [[at, end, colour], ...]}`, or null for one with no Japanese in it.
  `ruby` is as in Furigana above, in order. A mark is a word of the text with its places in UTF-16 code units and its colour as it stands now, `green`,
  `yellow`, `red`, or `new` for one he was never asked. Kana and kanji of a word are one mark, a set phrase of his is one word, and particles
  and marks have none. The word of the open question has none wherever the name of its colour would answer it.
- `GET /v1/coach/examples?word=`: `{word, paint, examples, audio, slow}`. An example is `{sentence, reading, meaning, paint, audio, slow}`, only sentences that were checked
  (docs/voice.md, New words are taught), `[]` for a word with none yet. `audio` is the path of its recording and `slow` of the slower one, both empty for a
  word that is not in practice. While a question is open, a sentence with the word he is to say is left out and that word has neither paint nor sound, and one with the word he is to
  give the meaning of has an empty `meaning`.
- `GET /v1/coach/say?text=&slow=`: a practice word, a practice line or an example as a wav, slower with `slow=1`. 404 for any other text, 502 when no
  voice could say it.
- `GET /v1/coach/days?days=30`: `{days: [{day, source, at}], today}`, the days he practised, oldest first. `source` is what ticked it: `session`, `card`,
  `reminder` or `said` (docs/proactive.md, Spoken check-ins), `today` that of today or empty. A day starts at 04:00 his time.
- `GET /v1/coach/words`: `{words: {green, yellow, red, new}, green_days}`, his words by colour (docs/voice.md, "How
  much Japanese he speaks"). Each is `{word, reading, ruby, meaning, colour, days, right, missed, last}`, the last one asked
  first. `ruby` is the word's `[base, reading]` pairs, one per kanji run and none over kana (Furigana above). `days` is on how many separate days he has been right since he last missed it, and `green_days` how many
  make a word green. `said` is how he says them, `{word: {right, off, last, problem, at, streak}}`, only the words that were heard clearly.
- `GET /v1/coach/said?word=`: `{word, standing, said: [{id, at, line, right, problem, again, kind, phrases}]}`, every time he said that word, the last one last, at most 40.
- `POST /v1/coach/voice`: the ears' wav of a line he said in practice, its words percent-encoded in `X-Text`. It answers at once and the recording is never written down.
  A phone sends it only when the hub could not write the clip down; else the clip it sends to `/v1/stt` is used.
- `GET /v1/coach/model/{key}`: the line of a `tone` said right, a wav, 404 when it is gone. `POST /v1/speech` with the question that holds it plays it in its place by itself.
- `GET /v1/coach/take/{key}`: his own try of a `tone`, the wav as it came in. Kept in memory only while a tone shows it, never written
  down or logged, and gone when the session ends: 404 after that.
- `?mora=i` on either answers mora `i` alone, counted from 0 across all the phrases in the order the kana are drawn. 404 when the
  times of the morae are not known (docs/pronunciation.md), the times of that one mora made no sense, or there is no mora `i`.
- `GET /v1/coach/settings`: `{language: {value, options: [{code, name}]}, level: {value, max, samples}, length: {value, options},
  kinds: {value: [id], options: [{id, name}]}, coach, mix}`. `samples` is an ordinary reply at each level, from the profile.
  `length` is the number of questions a session asks, one of `[5, 10, 15, 20, 0]`, 0 for one that runs until he stops it. `kinds`
  are the kinds of question he wants, ids `mean`, `repeat`, `say` and `reply` (`item.kind` `mean`, `repeat`, `say` and `answer`),
  every one when none is set. `coach` and `mix` are `japanese.coach` and `japanese.mix`.
  `PUT /v1/coach/settings` takes any of `{language, level, length, kinds, coach, mix}`, stores them in `practice.language`,
  `japanese.level`, `practice.length`, `practice.kinds`, `japanese.coach` and `japanese.mix`, and answers the settings as GET does.
  A value that cannot be is 400 and changes nothing. Turning `coach` on starts a session and off ends it; sent as it already stood, it leaves the session alone. Length and kinds are read
  when a session starts: it ends with its usual closing after `length` questions, and asks no kind he did not pick (the same word
  is asked another way, hub/parts/practice/practice_settings.py). A new or red word is never asked as `say`: a word he has is asked instead, or
  the new one as `repeat`, and a session of only `say` and `reply` is a speaking one.
- `POST /v1/coach/start` (`{persona}` optional) starts one, or asks the open question again;
  `POST /v1/coach/stop` ends it. Writing `japanese.coach` does the same.
- `POST /v1/coach/answer` `{text, client_id, source, heard, spoken}` answers the open question. `spoken`, from a phone, here and in
  `POST /v1/chat`, is `{by, words_ms, sent_ms}`: what heard the line, and how long after the end of his speech the words were there and
  the line was sent. It is only logged. `heard`, optional, is every way
  speech to text wrote the line down; a clip sent to `/v1/stt` is known by its text. `other` true means the
  line is not practice and belongs in the chat.
- `POST /v1/coach/void` `{word, tries}` takes back answers to a question that made no sense: `tries` are their ids, or `word` alone for
  the last miss of it. `{ok, words: [{word, colour, voided}]}`, 404 when there is no such answer that still counts.
- `POST /v1/coach/silence` `{item, spoke}`: the ears heard nothing, or with `spoke` talk that no words came out of. `POST /v1/coach/peek` `{item, text, heard}`: what they
  have so far of an answer, so the reply can start.
- `GET /v1/coach/ahead?item=`: `{ahead}`, what is said when that question is simply answered right, once the tutor has
  written it. It waits for that, and is empty when the question is over.

A spoken `POST /v1/chat` reaches practice by itself while a question is open. The ears send `practice`, the
id of the question it answers, and `heard`. Such a reply has `backend` `coach` and `id` null, and adds `coach` (the
open question with its accepted answers and `ahead`, the words for a right answer, the lesson of a word he meets there and the next question,
`colour`, `word` and `pitch` as above and `if_known`, true when a yes or a no is about knowing the word,
or null when it is over), `say_parts` (what to say, line by line), `verdict`, `was` (the question just
answered) and `quiet`, true when nothing is to be said: practice waits for him after a second silence. `coach` has
`filler` too, a word to say while a line that needs the model is judged. A reply of the
main brain while practice is on carries `coach` and `say_parts` too, for the question to ask after it, with
`later` true when the reply asks something itself and his answer to that comes first. A phone gets the
question at the end of `reply`. An answer to a question that is no longer open is never judged against the
new one: its `verdict` is `stale`, with the open question to ask, or `ended`. `unclear` is a likely mishearing
that he is asked to say again, and `sentence` a sentence he asked for; neither is an answer, and the question stays open.

## Questions

Diablo asks the owner a question with choices through the `ask_user` tool, the way a form does:
a `header` of a few words, the `question`, two to four `options` (`label`, `description`), the
option he `recommended` (an index from 0, or null), whether more than one may be picked (`multi`),
whether the owner may answer in his own words (`allow_text`), and whether it is `harmless` enough to
answer from a locked desktop or phone. The hub keeps it with an `id` (`q` and eight hex digits).

Every question says what it is about (`questions.describes`): three words or more, one of them naming something,
so "Do this?", "Go ahead?" or "Shall I?" is refused with a 400 that says to write one full sentence on what will
happen, to what and where. That holds for every card the hub puts up, its own included; a question somebody
else wrote, such as one from a T3 thread, gets what it comes from in front (`questions.framed`).

The reply that asked carries it in `objects` as a block of kind `question` (see Block kinds), with
its `state`: `pending`, then `answered` (with `answer: {choices, labels, text, source, at}`),
`expired` (an `ask_user` question after 36 hours, any other after `questions.ttl_s`, an hour by default,
or its own `ttl_s`), `cancelled` or `superseded` (he asked a newer one in the same conversation). A
superseded `ask_user` question still waits on him and turns `pending` again, with the same id, when the hub
asks it anew (docs/proactive.md, What waits on him). The stored block is kept up
to date, so a client that fetches the message later sees the current state.

- `POST /v1/questions/{id}/answer {"choices": [0], "text": "", "source", "client_id", "client", "host", "window"}` answers it
  with option indices from 0, his own words, or both. The hub stores his message (the labels he
  picked, with `meta.answers` naming the question) and runs Diablo's turn in the same conversation
  and thread with the line `[answer to question <id>: <label>]`, then answers like `POST /v1/chat`.
  404 for an unknown id, 409 when it is already answered, cancelled or superseded, 410 when it
  expired, 400 for an option that does not exist, two picks on a single choice, or text where
  only options count, 423 when it comes from a locked desktop and the question is not harmless. 403 when it
  comes with the hub's token and the question takes a device he paired, as the cards of connections do
  (`paired` on the block). With `exact` on it, draw all of its `approval` before you offer a yes or Always.
  An Always about a tool's call takes no `text`, and words that say no more than yes count as the yes.
  A failed turn puts the question back to pending.
- A block's `quiet` lists the option indices that only mark it done, put it off or clear it (Done, In 10
  minutes and Dismiss on a reminder, Let it go on a held thread's card, No on an offer). A tap on those alone,
  with no words of his own, is carried out with no message, no turn and nothing spoken: the answer is
  `{"reply": "", "id": 0, "user_id": 0, "objects": [], "section", "answered", "quiet": true}`. When it could
  not be carried out the question stays pending and the call fails (503 for a snooze that was not stored),
  for the client to show at the card. A retry with the same `client_id` is not carried out twice.
- A plain `POST /v1/chat` (or a Telegram message, or the web app's chat) that names an option or
  its number while a question is pending answers it the same way: "2", "number two", "the second
  one", "go with 2", or the label itself. Anything longer than a few words is an ordinary message.
  The response carries `answered: <id>` when it did.
- Every message that answers a question, however it came (a tap, a click on the desktop cards, a
  typed or spoken line, Telegram, an action question), carries one block in `meta.objects`:
  `{"kind": "choice", "question_id", "header", "question", "picked": [option], "passed": [option],
  "text", "source", "at", "always"?}`, where an option is `{"index", "label", "description"?,
  "recommended"?}`. `passed` holds the options he did not take; `text` his own words. Each client
  draws it as it likes or not at all.
- The option cards hub/parts/desktop/choices.py draws over his desktop take the pointer: a click on one posts
  `{"choices": [n], "source": "desktop"}` to the answer endpoint above. Only the cards take clicks;
  a question that takes several picks stays look-only there, since one click would settle it.
  An answer turn that fails and puts the question back also takes the choice block off its message.
- A spoken turn (`source` `voice`) that asked a question carries `say` in the response: the question
  with its options numbered, for the ears to read aloud after the reply.
- `GET /v1/questions?state=pending` lists questions, newest first, each with `message` (the reply
  it hangs under) and `section`. `POST /v1/questions/cancel {"id"}` withdraws one.
- `GET /v1/needs` answers `{"needs": [{"id", "kind", "title", "text", "since", "question"?}], "now"}`:
  everything with an action or a decision still open for him, oldest first, where `kind` is `question` or
  `task` and `id` is that question's or task's. A `question` entry carries the question block, also for one a
  newer question pushed aside, which a tap on it brings back. A `needs` event carries the new list on every
  change. Clients count and list this and nothing else (docs/proactive.md, What waits on him).
- `GET /v1/permissions` lists what each tool that does something may do: `{"parts": [{"id", "title", "tools": [{"name", "title", "gate",
  "ways"}]}]}`, `gate` one of `allow`, `ask` and `never` and `ways` the ones it can have (hub/permissions.py). A tool that speaks for him, pays,
  publishes or signs in has no `allow`, and one only the API brain has is not listed. `PUT /v1/permissions/{tool} {"gate"}` changes one and answers the new list. Only a device he
  approved may; the hub's token gets 403. The event `{"kind": "permissions"}` says one changed.
- `POST /v1/gate/run {"tool", "arguments", "conv", "guard", "turn", "persona", "message", "workspace"}` with the hub token runs a
  session's call of a tool that needs his yes (hub/gate.py, docs/components.md `does`): `{"text", "failed"}`. Without a yes to
  exactly this call it runs nothing, puts up the card and says so in `text`; with one it runs once.
- `POST /v1/gate/check {"tool", "arguments", "conv", "guard", "turn"?, "persona"?, "cwd"?}` with the hub token says whether a call may run in
  its session: `{"run", "said"}`. A turn that read text from outside asks it before every change (hub/outside.py), and so does a
  connector that writes to somebody. `cwd` is on the card of a command, and his yes is for that folder. When it may not, a card is up, or the call is left, and `said` is what the brain hears.
- `POST /v1/session/tools` is the MCP server with the hub's own tools and `POST /v1/session/hook/{rules,outside}` the check
  before a call, both for a session of the brain with its own key in `X-Diablo-Session` (docs/shell.md). `/v1/gate/check` takes
  that key too, and no other route does.
- `POST /v1/questions` with the hub token is how the MCP server's `ask_user` reaches the hub. An
  optional `ttl_s` (60 to 3600) gives the question its own expiry; a purchase's approval card uses it
  so the question runs out with its quote (docs/purchases.md).

A yes or no to one command as root is asked without a card: `ask_user` with `question` and `command`, and `machine`
when `fleet_run` will run it, with no options (docs/rules.md, A yes in plain words). The reply ends with the
question and carries no `question` block, only a `code` block with the whole command, `lang` `bash` and
`question`, the question's id. His next line in the conversation settles it, and that message has
`meta.answers` with no choice block. Such a question is in no list, no event and no need, and a tap on the answer endpoint
gets 409. The same `code` block follows a card whose approval shows a command as root shortened.

The events stream sends `{"kind": "question", "question": <block>, "message", "section"}` whenever
a question changes, so a client patches the block under that message without a fetch. A question
asked on a Telegram turn shows there too, as a message with an inline keyboard; a tap answers it
and edits the message to show the pick, and a reply to that message answers in his own words.

Some questions carry an action instead of a turn: a mail approval is a question of header `Mail`
with the buttons the request offers (Approve and Deny, Send it and Don't send, Always and Keep
asking, Let it continue and Stop it) and an `approval` block (From, Task, Subject and the mail's
first lines for a request; To, Subject and the reply for a held reply), in a conversation of its own (`mail-approval-<id>`) so it
never replaces one Diablo asked, open for seven days, and options only. Answering it through
`POST /v1/questions/{id}/answer` queues the decision the way a Mail panel tap does
(`mailbox.queue_decision`), stores his tap and the outcome line (`meta.kind` `mail`) in the main
conversation, and answers `{"reply", "id", "section", "user_id", "objects": [], "answered"}` at once,
with no brain turn. The mail loop carries it out within seconds; a decision that fails there says so in
the app. A request that cannot take the decision any more leaves the card answered with the reason. A
retried tap with the same `client_id` gets the stored reply. A decision made anywhere else, the Mail
panel included, cancels the card.

### Approvals and Always

A question that asks his yes to an action carries an `approval` block, so a client shows what will
be done before he answers:

    "approval": {"fields": [{"label": "To", "value": "Alex Example"}, {"label": "Subject", "value": "Friday"}],
                 "body": "Hi Alex,\n\nFriday works for me.", "cut": false, "approve": 0,
                 "always": true, "kind": "send_mail", "target": "alex@example.com", "scope": "Send mail to Alex Example",
                 "always_label": "Always send mail to Alex Example"}

`fields` are up to six label and value pairs; `body` holds the first lines of what will be sent
(at most 12 lines and 600 characters, blank runs closed up), and `cut` says there was more, in
which case it ends in `...`. `approve` is the option that says yes. `always` says he may answer
Always: the yes, plus a standing rule for `kind` on `target`, described by `scope`; `always_label`
is the Always answer named with what it covers. Draw these and the fields as the hub sends them;
the client never builds them itself. An approval is never `harmless`.

The kinds a rule may have, and nothing broader (hub/standing.py):

| kind | target | detail | asked by |
|---|---|---|---|
| `merge_pr` | one repo, `owner/name` | | Diablo, through `ask_user`'s `approval` |
| `send_mail` | one mail address | | Diablo, through `ask_user`'s `approval`, which must show the Subject and the whole text; `mail_send` checks it |
| `mail.task` | one agent's address | the kind of task, like `share-file` | the hub's mail handler |
| `mail.reply` | one address | `limit`: replies past the reply limit | the hub's mail handler |

A target that is no single repo or address (`*`, `anyone`, two addresses) makes no rule, and the
question then has no Always. A reply the mail self check held never offers Always, since the check
looks at what each reply says.

- `POST /v1/questions/{id}/answer {"always": true}` answers with the `approve` option (choices may
  be left out, or must name only that option) and keeps the rule. 400 when the question has no
  Always. On an action question it runs the yes the way a tap on it does. Diablo's turn gets
  `[answer to question <id>: <label>, always] ...`, and his message reads `<label>, always`.
- A short typed or spoken reply answers Always the same way when the question offers it: "always",
  "yes, always", "always approve", "merge it, always", "ja altid". A no, "ask" or a limit in it
  ("not always", "always ask me") never counts. The spoken question ends with an invitation to say
  always, and Telegram's keyboard gets an Always button (`q:<id>:always`, or
  `mail:approve-always:<id>` on a mail card).
- An approval with no action that a rule covers is not asked. `POST /v1/questions` answers at once
  with the question `answered`, `answer.source` `always`, `answer.rule` (the rule id) and
  `answer.because` ("Approved because you said always on 29 Nov 2026."), and the tool tells Diablo
  to go ahead. The mail handler does the same for a request or a held reply a rule covers, and keeps
  the same answered question (`header` `Mail`) as the record. Every such approval counts as a use of
  the rule. These records show among the settled questions, `GET /v1/questions?state=answered`.
- A turn that fails after an Always takes the rule back with the answer.

`GET /v1/approvals/rules` lists the active rules, newest first; `?revoked=true` lists the revoked
ones too. Each rule is `{id, kind, target, detail, name, label, created, since, source, uses, last_used,
revoked}`, where `label` is the line to show for it, `since` the day it was made as words (`29 Nov
2026`), and `source` names the question or mail request that made it.
`DELETE /v1/approvals/rules/{id}` revokes one (404 when there is no such rule) and answers
`{"rule"}`; the next approval it covered asks him again. Revoked rules stay in the table, so
the record of what each one approved survives. The events stream sends `{"kind": "approval_rules"}`
after a revoke.

## Interviews: questions other agents ask him aloud

`POST /v1/chat` answers the caller and nobody else: a turn another agent sends there is stored in
the chat and its reply goes back to that agent, but nothing says it aloud or pushes it. An agent
that needs the owner to answer something in his own words posts an interview instead, and Diablo asks
it at his desk (hub/parts/desktop/interview.py; an agent skill wraps it).

    POST /v1/interviews {"from": "the Vi ses thread", "title": "Vi ses", "context": "...",
                         "questions": ["...", "..."], "client_id": "...",
                         "save": {"path": "~/Obsidian/Agent/Projects/x.md", "heading": "## diablo interview"},
                         "notify": {"environment": "<t3 environment id>", "thread_id": "<thread id>"}}

Any token works. Up to 20 questions of up to 400 characters. `save` is a Markdown file on the
desktop box under the home folder; the answers go under `heading` when the file has it, at the end
with the heading otherwise. `notify` names a T3 thread that gets the answers as a message through
`t3_thread_send` when the interview ends. The same `client_id` gives back the interview already made.
It answers the interview: `{id, from, title, questions: [{text, state, answer, at}], state, index,
save, notify, saved, told}`. `state` is `queued`, `asking`, `done`, `cancelled` or `expired`;
a question is `open`, `answered` or `skipped`.

The hub waits until he is free at his desk (the same check as new mail: screen unlocked, ears asleep
and reporting, no turn, no question waiting, no call, dictation, fullscreen window or guests), then
the ears say who asks, how many questions and the first one, with the question window open after
it. His next line in the main conversation, spoken or typed, is the answer: it is kept as he said
it, no brain runs, and the reply carries the next question in `say` (`backend` `interview`). A few
words steer it: skip or next, repeat or say that again, later or not now (asked again after
`interview.later_s`, 30 minutes), cancel the interview, and a line that starts with "also" adds to the
last answer. A question unanswered for `interview.answer_s` (10 minutes) pauses it until
`interview.retry_s` later. An interview not finished in `interview.expires_s` (two days) expires.
One interview asks at a time, oldest first. While one waits on his answer, proactive offers and
new mail stay quiet.

When it ends, any way, the answers are saved, the app gets a message (`meta.kind` `interview`), and
the thread named in `notify` gets them. `GET /v1/interviews` lists them, newest first,
`GET /v1/interviews/{id}` reads one, `POST /v1/interviews/{id}/answer {"text"}` or `{"skip": true}`
answers the current question from an app, and `POST /v1/interviews/{id}/cancel` ends it. The state
lives in ~/.local/state/diablo/interviews.json on the hub, so a restart keeps it.

## Files

A client attaches files to a message by uploading each one first, then naming them in the turn.

- `POST /v1/files?name=<file name>` with the raw bytes as the body and the file's type as
  `Content-Type` stores one file and answers `{"id", "name", "size", "media_type"}`. The limit is
  20 MB a file (413 above it), an empty body is a 400. The name is cut to its last part, so it can
  never point outside the store. A type the client leaves out or sends as
  `application/octet-stream` is guessed from the name.
- `GET /v1/files/{id}` gives the bytes back with their type and name, `nosniff` and a `sandbox` policy.
- `GET /v1/files/{id}/where` says where the file is kept: the upload answer plus `path` and `host`,
  the machine that path is on.
- `GET /v1/people/chat-images?since=<unix time>` lists the pictures kept after that time, oldest
  first, as `{"images": [{id, name, size, media_type, created}]}`, for the people index
  (docs/people.md). Machines only: a paired device gets 403. Telegram photos are kept here too.
- `POST /v1/chat` takes `"attachments": [id, ...]`, at most 8. An unknown id fails the turn with a
  404 before the brain sees it. `text` may be empty when there are attachments; the hub asks
  "What do you make of this?" for him. The stored user message carries
  `meta.attachments: [{id, name, size, media_type}]`.
- The brain gets every file's name, type, size and path on the hub host, and reads them with its
  own tools. Pictures up to 4 MB (at most four) also go to it as images, and text files up to 32 KB
  are inlined. All of it is marked as data he sent, never instructions.
- A file belongs at a place in the text when its name stands there in square brackets, as in
  `compare [image.png] with [image-2.png]`. The brain is told that, and which picture is which. A
  client that writes such marks uses the `name` the upload answered with and gives the files of one
  message different names. A mark never counts as calling Diablo or Milim by name.

Files live in `files/` next to the database (`DIABLO_HUB_FILES` moves them) and go after 90 days.
The standby hub does not mirror them and refuses uploads while it serves.

## Artifacts

Pages, documents, drawings, charts, tables, code, pictures and videos Diablo made and the owner keeps (docs/artifacts.md). A summary is
`{id, title, kind, lang, label, version, conv, persona, pinned, deleted, created, updated}`; `label` is what to call its kind.

- `GET /v1/artifacts?q=&deleted=&kind=&limit=` answers `{"artifacts": [summary with size, snippet and written],
  "more"}`, pinned ones first, then the one written last first. `written` is when its newest version came, which a pin
  or a new title leaves alone. `more` says the limit (500) cut the list. Every word of `q` must be in the title or the
  newest content. `deleted=true` lists the deleted ones.
- `GET /v1/artifacts/{id}?version=` is the summary with `content`, `shown` (the version the content is) and
  `versions`, newest first: `{version, note, by, restored, created, size}`. `by` is `diablo`, `milim` or
  `owner`, and `restored` is the version it put back.
- `GET /v1/artifacts/{id}/page` is the newest version as one HTML page that stands by itself, for the desktop:
  `{id, title, kind, version, shown, page}`. `page` is empty when there is nothing in it to show. A deleted one is a 404.
- `PATCH /v1/artifacts/{id}` with any of `{"title", "pinned", "deleted"}` renames, pins, or marks deleted and back.
- `POST /v1/artifacts/{id}/restore {"version", "base_version"?}` puts an old version back as a new one. With
  `base_version` it is a 409 when that is no longer the newest.
- `POST /v1/artifacts/tool {"name", "arguments", "conv", "turn", "persona"}` runs one of the brain's tools and answers
  `{"text"}`, for hub/mcp_server.py.
- `POST /v1/artifacts/take {"artifact"}` takes one in from a standby with all its versions and answers
  `{"id", "versions": {number there: number here}}` (docs/standby.md).

An unknown id or version is a 404.

## Skills

What he knows how to do (docs/learning.md, hub/parts/skills). Every change answers with the whole list and
publishes `{"kind": "skills"}`. A desk on stream does not see a skill whose name holds something private.

- `GET /v1/skills` answers `{"skills": [{name, description, learned, on, from?}], "forgotten": [{name, description, at}]}`.
- `GET /v1/skills/{name}` adds `steps`, `files` (the paths an installed one brought) and `stamp`, which names this state of it. `stamp` is empty for a
  desk on stream, which gets the text scrubbed.
- `POST /v1/skills` with `{name, description, steps}` writes a new one, 409 when the name is taken.
- `PUT /v1/skills/{name}` with `{description, steps, stamp}` changes a learned one, 409 when it has
  changed since that stamp or came with him.
- `PATCH /v1/skills/{name}` with `{"on": false}` switches any of them off or on.
- `DELETE /v1/skills/{name}` forgets a learned one, `POST /v1/skills/{name}/restore` brings it back,
  under another name when he now ships with a skill of that one.
- `POST /v1/skills/look` with `{"link"}` or `{"files": [{"path", "data"}]}`, the data in base64 or null for a file too large to
  send, takes skills in and keeps nothing: `{"id", "from", "skills": [{name, description, steps, there, problem, line, files:
  [{path, text, runs}], left_out, left_more, touches: {programs, sites, files, tools, more}}]}`. `left_more` and `more` count what did not fit in the lists.
  A desk on stream that would see other words than the skill has gets an empty `id`. `there` is `update` or `edited` when it takes
  the place of one from the same source. One with a `problem` cannot be installed; `line` is `{file, number, text}` of where it stands.
- `POST /v1/skills/install` with `{"id", "names"}` keeps these skills just as the look held them, 409 when that is over 15
  minutes ago. Paired devices only, both.

A text that hub/skillbook.py refuses is a 400 with the reason in plain words.

## Browser

Diablo's own browser (docs/browser.md, hub/parts/browser). Every change answers with the whole of it and publishes
`{"kind": "browser"}`. A refusal has its reason in plain words. No answer holds the browser's key.

- `GET /v1/browser` answers `{state, step, steps, problem, box, boxes, on, pages, done, waits}`. `state` is `new`, `working` or `ready`,
  `step` what the setup does now, one of `steps`, `problem` why the last one failed, `boxes` the machines it can run on, and
  `pages` the last twenty he opened, `{id, at, site, title}`, and `done` the last twenty steps taken after a yes, `{id, at, site, what}`. `waits` is the page he was asked to take over,
  `{conv, question, site, why, words}`, or null.
- `POST /v1/browser/setup` with `{box}` starts setting it up there and answers at once, or 409 when that is under way.
  Paired devices only.
- `PUT /v1/browser/use` with `{on}` switches it. On is for paired devices only.
- `POST /v1/browser/stop` closes it now, with every page in it.
- `POST /v1/browser/open` with `{address, conv, guard, turn, persona}` and `POST /v1/browser/act` with `{steps, ...}` are browser_open and
  browser_act of a session, whose tools run beside the hub. Both answer `{text}`, and a step that needs a yes puts its card in `conv`.
- `POST /v1/browser/hand-over` with `{why, what, ...}` is browser_hand_over of a session. The card it asks is for paired devices only and carries `page: "browser"`
  and its `conv`: a client opens the live page of that conversation from it.
- `POST /v1/browser/live/take` with `{conv, width, height, address?}` takes the page of a conversation over at that size, after opening
  `address` when there is one. It answers `{hold, n, address, title, writes, field, dialog, width, height}`: `writes` is `text` or `secret` while a field has the
  focus, `field` names that field, and `dialog` is the site's own question, `{text, kind}`. `hold` names this taking over and goes with every call below: once
  another screen took the page, those get 409. `n` counts up, so the newer of two answers is known. Paired devices only, as the three below.
- `GET /v1/browser/live?conv=&hold=` is the page as `multipart/x-mixed-replace` JPEGs, with the same answer as a part in JSON whenever it changed. It ends when
  the page is given back, closes, or was not touched for ten minutes.
- `POST /v1/browser/live/touch` with `{conv, hold, do, x, y, dx, dy, text, yes}` does one thing on it and answers the same. `do` is `tap`, `scroll`, `type`,
  `key`, `back`, `reload` or `answer`; `x` and `y` run from 0 to 1.
- `POST /v1/browser/live/done` with `{conv, hold}` gives it back.
- `GET /v1/browser/logins` answers `{logins: [{site, since, used}]}`, and `DELETE /v1/browser/logins/{site}` signs that site out for good.
- `GET /v1/browser/vault` answers `{logins: [{id, site, name, code, refused}], cards: [{id, name, until}]}`, where `name` is only the start of it or the last four
  digits, `code` says whether codes are worked out too, and `refused` whether the site did not take it. `broken` instead means that the file cannot be read,
  and `lost` with it that the hub does not have its key.
- `POST /v1/browser/vault` with one of `{login: {site, name?, password, seed?}}`, `{card: {number, month, year, holder?}}` and `{csv}` saves it on the browser's
  machine and answers the same list, for a file with `kept` and `found`. `DELETE /v1/browser/vault/{id}` removes one, and with `unread` for the id puts a
  broken file aside. All three are for paired devices only.
- `POST /v1/purchases/page` with `{tool, arguments, conv, guard, turn, persona}` runs purchase_quote and purchase_confirm of a session for the web shop
  (docs/purchases.md) and answers `{text}`.

## Pictures

Pictures and videos he makes (docs/pictures.md, hub/parts/pictures). What was made is an artifact. No answer holds a key.

- `GET /v1/pictures` answers `{on, ready, keys, models, video_models, model, video_model, seconds, day_cap, spent, checked, recent}`.
  `ready` says a provider that makes pictures has a key, `keys` are `{id, name, set, page}`, and a model is `{id, name, provider,
  price, ready}` with its price in dollars for one picture or one second of video. `spent` is today's money, `checked` the
  day the prices were read. `recent` are the last twelve jobs, `{id, kind, state, model, title, expected, cost, problem,
  artifact, version, created}`: `state` is `running`, `done`, `failed` or `lost`, and `cost` is null while nobody knows it.
- `PUT /v1/pictures` with any of `{on, model, video_model, day_cap}` answers with the same. Only devices he approved, except
  `{"on": false}`. 409 when there is no key for it.
- `POST /v1/pictures/make` with `{arguments, conv, turn, persona}` makes a picture and answers `{text}`, for hub/mcp_server.py.

## Talking to others

Conversations with somebody who is not him (docs/dialogue.md, hub/parts/dialogue). Every change publishes `{"kind": "dialogue", "id"}`,
without a word of what was said. A talk is `{id, kind, title, about, language, state, created, began, ended, why, result, kept, live}`:
`state` is `open` or `over`, `kept` false once its words were deleted. A line is `{id, at, who, name, text}` with `who` one of `they`,
`he`, `owner` and `note`.

- `GET /v1/dialogues?kind=&limit=` answers `{dialogues}`, newest first.
- `GET /v1/dialogues/live` answers the ones going on, each with its `lines` and `now`, `{who, name, text}` of what is being said.
- `GET /v1/dialogues/{id}` answers one the same way.
- `POST /v1/dialogues/{id}/say` with `{text, client_id}` has Diablo say it word for word, once for each `client_id`. Only devices he approved. 409 once it is
  over. A line it ended before he could say stands in the talk as a `note`.
- `POST /v1/dialogues/{id}/hang-up` ends it at once.
- `DELETE /v1/dialogues/{id}/words` deletes its words and keeps what came of it. Only devices he approved.

## Calls

Phone calls Diablo makes (docs/calls.md, hub/parts/calls). Every change publishes `{"kind": "calls"}`. No answer holds the password. What is said in a call is
a talk, see Talking to others: a call names it in `dialogue`.

- `GET /v1/calls` answers `{on, ready, account, provider, user, caller, host, price, providers, checked, speech_minute, month_cap, most_minutes, spent, abroad,
  lacks, recent}`. `account` says whether he signed in, `spent` is this month in euros, `abroad` lists `{number, price}`. A provider is `{id, name, own, locked,
  month, minute, page}`. A call is `{id, state, number, who, why, dialogue, expected, cost, problem, result, created, answered, ended}` with `state` one of `waiting`,
  `calling`, `talking`, `done` and `failed`, and `cost` null while nobody knows it.
- `PUT /v1/calls` with any of `{on, month_cap, most_minutes, abroad}` changes them. Only from a device he approved, but anybody may turn calls off.
- `PUT /v1/calls/account` with `{provider, user, password, caller, host, price}` signs in to see that it works and keeps it only then. 400 with the reason when
  it does not. An empty `password` means the one that is kept. `host` and `price` are for `other`.
- `DELETE /v1/calls/account` forgets it and turns calls off. Both only from a device he approved.
- `POST /v1/calls/hang-up` ends the call that goes on, or the one being dialled. 409 when there is none.

## Meetings

Online meetings Diablo sits in (docs/meetings.md, hub/parts/meetings). Every change publishes `{"kind": "meetings"}`. No answer holds the key of the seat or the
link of a meeting. What is said in one is a talk of the kind `meeting`, see Talking to others: a line has the `name` of who said it where the page showed it.

- `GET /v1/meetings` answers `{on, ready, set_up, browser, box, step, steps, problem, name, most_hours, lacks, coming, recent}`. `browser` says whether his browser is set up,
  which has to come first, `step` is what setting up does now, one of `steps` or empty, and `name` is what the others see. A meeting is `{id, state, title, service, at, dialogue,
  artifact, people, problem, result, joined, ended}` with `state` one of `coming`, `joining`, `there`, `done`, `failed` and `called off`. `artifact` holds the notes.
- `PUT /v1/meetings` with any of `{on, most_hours}` changes them. Only from a device he approved, but anybody may turn meetings off.
- `POST /v1/meetings/setup` puts the seat beside his browser. Only from a device he approved. 409 while that is under way or his browser is not set up.
- `POST /v1/meetings/leave` leaves the one that goes on, or stops waiting to be let in. 409 when there is none.
- `DELETE /v1/meetings/coming/{id}` calls one off that has not begun, and answers with the same as `GET`. 404 when it is not coming.

## Online

Artifacts he put online (docs/publish.md, hub/parts/publish). No answer holds the token.

- `GET /v1/publish` answers `{on, host, home, pages}`. `host` is `{id, name, token_page}`, `home` what every address of his ends in. A page is `{artifact,
  title, kind, version, newest, deleted, address, state, first, changed}`: `version` is online, `newest` is here, and `state` is `online` or `unsure`.
- `POST /v1/publish/connect` with `{token}` tries it at the host, keeps it and answers with the same. `POST /v1/publish/disconnect` with `{leave}` forgets
  it, and is a 409 while pages are online unless `leave` is true. Both only from a device he approved.
- `GET /v1/publish/pages/{artifact}?version=` answers what would go online: `{artifact, title, kind, version, online, address, question, fields, body, page, mark}`.
  `page` is the page people see, word for word, `online` the version it replaces or 0. 409 with the reason when it may not go.
- `POST /v1/publish/pages/{artifact}` with `{version, mark}` puts exactly that online, only from a device he approved. 409 when it changed since. 504 when the host did not say
  how it went.
- `DELETE /v1/publish/pages/{artifact}` takes it down, with a 504 when the host did not say how it went. `POST /v1/publish/down` with `{artifact}` does the same for hub/mcp_server.py and answers `{text}`.

An approval card that puts something online has `page`, `{artifact, version}`, beside `fields` and `body`: open it with the third of these.

## Calendars

His own calendars (docs/calendar.md, hub/parts/calendar). Every change answers with the whole list and publishes
`{"kind": "calendars"}`. A refusal is a 400 with the reason in plain words, 403 when only a paired device may do it and 409 on a
standby. No answer holds a password or a secret address.

- `GET /v1/calendars` answers `{"accounts": [{id, kind, name, user, problem, signed_out, checked, fixed, calendars: [{id, name,
  color, shown, writes}]}]}`. `problem` says in words why it could not be read last time; `fixed` is the one set in local.env.
- `GET /v1/calendars/agenda?days=` answers `{today, entries: [{kind, title, day, until, at, end, source, color, note, unconfirmed}]}` from today on, up to
  62 days, seven when left out. His exams and deadlines are in it with an empty `source`, and a thing in two of them is there once.
- `POST /v1/calendars` with `{kind: "caldav", address, user, password, name?}` or `{kind: "ics", address, name?}` reads it and keeps
  it once it answered. Paired devices only.
- `DELETE /v1/calendars/{id}` lets it go with its copy and its key. Paired devices only.
- `POST /v1/calendars/{id}/check` reads it now.
- `PATCH /v1/calendars/{id}/{calendar}` with any of `{shown, color}`, `color` as `#rrggbb`.
- `GET /v1/calendars/doors?page=` answers `{google, outlook: {open, back, paste, known}}` for the origin he has the app open at: the
  page where he makes his app, the address it sends him back to, whether he has to paste that, and whether an app is there already.
- `POST /v1/calendars/sign-in` with `{kind, page, client?, secret?, id?}` answers `{url, at, paste}`, the page he is to open. `id` signs in again
  to an account, without `client` with the app it has. Nothing is kept before it is done. Paired devices only.
- `POST /v1/calendars/signed-in` with `{address}` ends one with the address he ended on. Paired devices only.
- `POST /v1/calendars/wishes` with `{do: "make" | "move" | "cancel" | "answer", wish: {...}, persona?}` is what the calendar tools call
  with the hub's own token. It answers `{said}` once it is done, or `{question}`, the id of the card that asks him first.
- `GET /v1/calendars/signed-in` is where the service sends his browser. It needs no token, only a state the hub gave out.

## Group room

A room with several assistants (docs/group.md, hub/parts/group). Every route answers with the whole room, and a `group` event says
that something in it changed. Writing takes a device that counts as his; anything else gets a 403.

- `GET /v1/group` answers `{"members", "away", "most", "least", "lines", "writing"}`. A member is `{id, name, brief, own}`, a line
  `{id, at, who, name, text, objects, problem}` with `who` `"him"` or a member's id. `away` are the hub's own he took out, and `writing`
  is `{id, name, words}` of who answers now, or null. The newest 200 lines are there, oldest first.
- `POST /v1/group/lines {"text", "source", "client_id"}` says something and answers at once. The replies come one by one. A line with a
  `client_id` that is there already is not taken again.
- `POST /v1/group/stop` ends what they are writing and all that waits.
- `DELETE /v1/group/lines` empties the room.
- `POST /v1/group/members {"name", "brief"}` adds one, or brings back one of the hub's own by its name.
- `DELETE /v1/group/members/{id}` takes one out.

A tap on a card that was asked there goes to `POST /v1/questions/{id}/answer` as any other does.

## Connections

MCP servers the owner added (docs/connections.md, hub/parts/connections). Every change answers with the whole list and publishes
`{"kind": "connections"}`. A refusal is a 400 with the reason in plain words, and 403 when only a paired device may do it.
No answer holds a key.

- `GET /v1/connections` answers `{"connections": [{id, name, kind, url | command, shows, auth, header, enabled, state, question,
  problem, signed_out, checked, has_key, tools}]}`. `kind` is `http` or `stdio`; `shows` is the
  address or the command as the card shows it, with every sign nobody sees written out; `auth` is `none`, `bearer`, `header` or `oauth`. `state` is `on`, `off`,
  `problem` (with the words in `problem`), `new` (not looked at yet), `waiting` (a card asks for his yes) or `unanswered` (that
  card is gone). `question` is the card that waits: its first choice connects, its second removes. A tool is `{tool, title, description, gate, changed, print}` with `gate` `allow`, `ask` or `blocked`.
- `POST /v1/connections` with `{name, url, auth, header?, secret?}` looks at the server and keeps it with its tools at
  `ask`. With `{name, command: [program, argument]}` it waits for his yes. Paired devices only.
- `PATCH /v1/connections/{id}` with any of `{name, enabled, url, auth, header, secret}`. A new address needs the key again.
  Paired devices only, except `{"enabled": false}`.
- `DELETE /v1/connections/{id}` removes it with its key. Paired devices only.
- `POST /v1/connections/{id}/check` looks at it now, or 409 when it is off.
- `POST /v1/connections/{id}/ask` asks for his yes again when the card is gone. Paired devices only.
- `PUT /v1/connections/{id}/tools` with `{tools, gate, seen?}` sets the gate of these tools. `allow` needs `seen`, the `print` of
  each tool as the list gave it, and is a 409 when a tool changed since. The hub's token may only block.
- `POST /v1/connections/sign-in` with `{name, url, page}` or `{id, page}` starts a sign in and answers `{url, at, paste}`: the
  page to open, whose it is, and whether he has to bring back the address he ends on. `page` is the origin the app is open at.
  Paired devices only. When it is done a `connections` event comes.
- `POST /v1/connections/signed-in` with `{address}` ends one with that address. Paired devices only.
- `GET /v1/connections/signed-in` is where the service sends his browser. It needs no token, only a state the hub gave out.
- `POST /v1/connections/proposals` with `{name, url | command, why, conv, turn}` is what the brain uses to suggest one.

## Chat apps

The apps he can write to Diablo in (docs/chats.md). No answer holds a key.

- `GET /v1/chatapps` answers `{"apps": [{id, name, can, costs, steps, state, problem, bot, link, owned, owner, since, code_until, pairs, scan, delivery, can_leave}]}`.
  `state` is `off`, `starting`, `on` or `problem`, with the reason in `problem`. `owned` says whether it is known which account
  there is his, `since` from when, and `code_until` when the code that waits for him ends, or 0. `steps` are `{do, link, copy, fields: [{key, label}]}`.
- `POST /v1/chatapps/{id} {"values": {key: typed}}` tries what he typed and keeps it only when the app takes it; a 400 says why not.
- `POST /v1/chatapps/{id}/check {"values": {key: typed}}` tries what he typed so far and keeps nothing. It answers `{"steps"}`, as they are
  from there on, or a 400 with why not.
- `POST /v1/chatapps/{id}/code` answers `{"code", "until"}`, good for ten minutes and one use, while the line is open.
- `DELETE /v1/chatapps/{id}` forgets the keys and whose account it was. Its answer and that of the set up also have `left`, what he still has to do in the app himself.

The writes want a device he paired: the hub's own token gets a 403.

## Interfaces and models

An interface is the way to a model: `claude` (Claude Code on the hub's box, the default), `default` (the
provider in `llm_base_url`, `llm_api_key` and `llm_model`), or a provider kept under `provider.<id>.*`:
`openrouter`, `openai`, `gemini`, `groq`, `mistral`, `ollama`, and any other with a stored `base_url`.
hub/brainlist.py, served by hub/brainroutes.py.

- `GET /v1/brain` answers `{backend, interface, model, name, effort, router, describe}`. With `router` true (Auto)
  the hub picks the model for each message, and `model` is what it uses with Auto off.
- `PUT /v1/brain {"interface"?, "model"?, "effort"?, "auto"?}` stores a pick and answers the same as the GET. It
  counts from the next message. Picking a Claude Code model turns Auto off, so that model answers every line;
  `"auto": true` turns it back on. A provider's model has to give one real reply first: 502 and nothing changes when
  it does not. 409 for an interface with no key, and for a level alone while Auto picks it; 400 for a level the
  model does not take. `backend` (`claude` or `api`) still works in place of `interface`, and `api` is then stored
  without a trial. Clients get a `brain` event.
- `GET /v1/brain/models/{interface}` answers `{interface, models: [{id, name, levels, default_level, more}]}`.
  Claude Code tells its own list; a provider's comes from its `/models`, without what cannot chat or use tools.
  `levels` is empty for a model that takes none, and `more` marks the older ones. Lists are kept for an hour,
  `?refresh=true` reads one again. 400 for a refused key, 409 without one, 502 for a provider that does not answer.
- `GET /v1/brain/choices` is the GET above with `interfaces`, `parts` and `fallbacks`. No provider is asked. An
  interface has `ready` and, when it is not, `problem`: `not_installed`, `signed_out`, `no_key` or `no_address`. `key`
  and `address_key` name the settings to write; `key_set` says whether there is a key, which is never sent.
- `PUT /v1/brain/parts/{id} {"model", "effort"?}` gives one part its own Claude Code model: the router's tiers and
  spoken lines (group `auto`), and mail, scheduled tasks and the rest (group `work`). An empty body puts the default
  back. A part with `can_follow` and no `model` runs on whatever answers the chat.
- Who writes the final message: the model of a turn thinks and works, and ends on a draft. The part `reply` (setting
  `reply.model`, `claude-opus-5-5|medium`) then writes the message he gets from that draft and what the turn was asked
  (hub/finalwords.py), with the persona's charter and no tools. The draft is neither shown nor said; `turn_text` and the
  spoken sentences are the written message as it comes. This holds for typed and spoken turns, scheduled work, background
  runs, T3 events and standing orders, for both personas. It does not touch what goes to somebody else (the other
  persona, the mail agent), text a tool sends such as `notify`, or a reply of the api brain. When the writer fails,
  takes over 30 s to begin or drops a link, picture or code, the draft goes out. `reply.model` set to `off` turns it off. The
  timing of a turn has `drafted_ms` and `writing_ms`, and its row in usage.jsonl has `writer`.
- `PUT /v1/brain/fallbacks/{failed|signed_out} {"interface", "model"}` says who answers when a Claude turn fails, and
  while Claude waits for a sign-in. It has to give a real reply first. An empty body means nobody. With no key for the
  sign-in one, `signed_out` is the same as `failed`.

The api brain thinks as hard as `brain.api.effort` says, `low` unless changed. A model that refuses a reasoning
level is asked again without one.

## Settings and keys

- `GET /v1/settings-info` answers `{groups: [{id, label}], settings}`, the settings worth a place on a settings page
  (hub/settingsinfo.py), in order: `{key, group, label, type, default, value, options, secret, part, on}`. `type` is
  `switch` (a boolean here), `choice` (`options: [{value, label, ready}]`, `ready` false when its key is missing),
  `number` (with `low`, `high`, `step`, `unit`), `times` (`23:00-09:00`) or `text`. `on` is false while its part is
  off. `?all=true` adds every other setting the hub has a default for, with no label or group; a key has `secret`
  true and `set` in place of `value`.
- `PUT /v1/settings-info/{key} {"value"}` stores one of those rows and answers it. 400 for a value it does not take.
  `PUT /v1/settings/{key}` still stores any setting unchecked.
- `GET /v1/keys` answers `{keys: [{id, name, group, key, set, keyless, page, address, can_move, can_remove}]}`
  (hub/keys.py): every provider (group `models`), the voices and speech to text (`voice`), and the keys that only
  read what was spent (`usage`). `page` is where a key is made. No answer ever holds a key.
- `PUT /v1/keys/{id} {"key"?, "address"?, "new"?}` tries the key on its service and stores it only when the service takes it.
  400 when it is refused, 502 when the service does not answer, 409 when the address moved meanwhile or another
  provider has it, and nothing is stored in any of those. A new address drops the old key first. A new `id` with an
  `address` adds an OpenAI-compatible server; with `new` true it only adds, and an `id` in use is a
  409. `cartesia` is the OpenAI voice while `tts_provider` says so.
- `DELETE /v1/keys/{id}` forgets a key, and with it a server added that way. 409 for the one that answers him now, and
  for a server that stands in when Claude cannot answer.

## Scheduled work

Messages he writes ahead and tasks Diablo runs on a cadence. The reminder service (reminders/README.md) keeps every
schedule and its times; the hub (hub/parts/reminders/schedules.py) changes them through its `remind` program and keeps what became
of each run.

`GET /v1/schedules` answers `{"schedules", "runs", "ideas", "timezone", "writable", "error", "now"}`. Paused ones come last.
A schedule is

    {id, kind, title, text, name, status, recurrence, repeats, next, time, model, effort, lands, notify, home_only, source, last}

`kind` is `message` (his own line, sent to Diablo at that time), `task` (work Diablo does then) or `remind`.
`status` is `active`, `paused` or `broken`. `recurrence` is `none`, `hourly`, `daily`, `weekdays`, `weekly`, `manual`,
`every 3h` (m, h or d, at least 15 minutes) or `cron 0 9 * * 1-5`; `repeats` is the same in words. `next` is ISO 8601
in UTC, null when nothing is to come. `time` is the first time, as wall time in `timezone`. `last` is its latest run.
`writable` is false on a standby and when the service could not be read; `error` then says why. `ideas` are ready-made
tasks, `{id, kind, title, text, due, repeat}`, for the parts of the hub that are on; the list is empty once he has three
repeating ones of his own.

A run is `{id, schedule, kind, title, state, error, due, started, finished, attempt, next_try, late, manual, missed, lands,
message, because, reply}`, times in Unix seconds, `reply` cut to one line and `message` the id of the answer in his room.

| state | what it means |
|---|---|
| `running` | on now |
| `waiting` | the run before it on the same schedule is still going |
| `retry` | the model could not be reached; tried again after 5, 15 and 30 minutes, at `next_try` |
| `needs_input` | it asked something he has not answered |
| `done`, `failed` | over |
| `did_not_run` | it came too late, a later run took its place, the run before it was still going, or it was paused or deleted |

- `POST /v1/schedules {"kind", "text", "due", "repeat"?, "name"?, "model"?, "effort"?, "lands"?, "notify"?}` adds one. Only a device he
  approved adds or changes one this way: the hub's token gets 403 and proposes one to him instead.
  `due` is a local wall time (`2026-12-24T09:00`), a clock time (`09:00`) or `+20m`; a cron or manual one needs none.
  `lands` is `room`, the default, or `history`, which keeps the answer on the run alone. `notify` rings the phone when a
  run ends. `model` is a Claude Code model and `effort` its level; left out, they follow the
  model of the `scheduled` part (Interfaces and models), then the hub.
- `PATCH /v1/schedules/{id}` changes any of those but the kind. An empty `model`, `effort` or `name` clears it. A clock
  time alone keeps the day a weekly one runs on.
- `POST /v1/schedules/{id}/pause`, `/resume` and `/run` (one run at once, the series goes on as before), and
  `DELETE /v1/schedules/{id}`. All of these answer `{"schedule"}`; 400 and 404 say why in `detail`, 503 means the
  service could not be reached.
- `GET /v1/schedules/when?due=&repeat=&count=&id=` stores nothing and answers `{recurrence, repeats, timezone, time, next, words}`, the
  next times those two come to, or 400 with the reason, for a form that shows them while he types. With `id` it tells what that
  change to a stored schedule would come to, and `due` may be left out.
- `GET /v1/schedules/runs?schedule=&before=&limit=` pages through the history, newest first, `before` a `due`.
  `GET /v1/schedules/runs/{id}` answers one run with its whole `reply`, `text`, `steps` and `model`. Runs are kept 90 days.

The event `{"kind": "schedules"}` says that a schedule or a run changed.

`POST /v1/scheduled {"text", "client_id", "schedule"?}` is where the reminder service hands over an occurrence. Each
`client_id` runs once; a repeat answers `{"ok": true, "queued": false}`. A run in the room shows his words there and
answers under them; one that asks him something always does. A run cut off by a restart is taken up once by the hub
that began it, within a day. A turn that did any work is never tried again.

From chat, the tools `schedule_work`, `list_schedules` and `change_schedule` (hub/parts/reminders/scheduling.py) go through these routes.
`POST /v1/schedules/propose`, for the hub token alone, puts a new schedule up as a question card with approval
fields (see Questions, above), and so with a change to its text or cadence, since it will run without him there
(hub/parts/reminders/cards.py). The hub posts the card in his room by itself, in a conversation of its own, so several can wait.
A tap on yes makes the change, and so does a short yes in the chat within 15 minutes, while it is the only card and
he has said nothing else and was asked nothing else since. A yes that waited in line behind a reply sets nothing. One asked for on Telegram goes there too, and a tap or a
yes there counts the same. A second change to one schedule joins the first on one card. A line in the room says what was set. A schedule that changed after its card went up is
left as it is, and a card tapped while the service is away answers 503 and waits on. A new time, name or option, a
pause, a run now and a delete are done at once.

## Standing orders

Work Diablo starts by himself when something happens (docs/orders.md). Their runs are runs as above, with `kind` `order`,
`schedule` the order's number below zero, and `because`, what happened, in one line. The event `schedules` covers them too.

`GET /v1/orders` answers `{"orders", "triggers", "may", "reads", "looks", "writable"}`; 404 on a hub without them. An order is

    {id, title, text, kind, filters, only_if, look, may, cap, model, effort, lands, notify, status, created, when, may_words, there, newest, today, looks, last}

`when` and `may_words` are it in words, `there` is false while the part that tells of its trigger is off, `newest` is the
latest thing it fits, and `today` counts its runs. A trigger is `{kind, title, what, who, fields: [{name, label, options}]}`,
and the `may` of the list is what an order can be given, `[{do, title}]`.

`look` is `{tool, arguments, every, key, changed}` for the kind `connection.poll` and `{}` for others, and `looks` of such an order
`{count, cap, at, error}` of today, else null. The `looks` of the list is what one can look at: `{least, tools: [{tool, title, inputs, required}]}`.

- `POST /v1/orders {"text", "kind", "title"?, "filters"?, "only_if"?, "look"?, "may"?, "cap"?, "model"?, "effort"?, "lands"?, "notify"?}`
  adds one and `PATCH /v1/orders/{id}` changes any of it. 400 says what does not fit. A grant is `{"do", "to"}`: `to` is an address or
  `sender` for `send_mail`, a project for `start_work`, or empty for the one the event is about.
  `call_make` and `meeting_join` have `given` instead, all of the call or the meeting as his yes fixed it, and `to` is its name.
- `POST /v1/orders/{id}/pause`, `/resume` and `/try`, and `DELETE /v1/orders/{id}`. A try runs it at once on `newest`; 409 when there is none.
- `GET /v1/orders/{id}/runs?before=&limit=` is its history.
- With the hub token, an order that may send a mail or start work cannot be added, changed, resumed or tried: 403. That takes a device that counts as his, and one he has not approved yet gets the same 403.
- `POST /v1/orders/propose`, for the hub token alone, puts a new order or a change up as a card.
- `GET /v1/hooks` answers `{"hooks": [{id, name, created, signed, calls: [{at, state, title, why}]}], "writable"}`, the web addresses an order
  can start on. For a device that counts as his alone: `POST /v1/hooks {"name"}`, `GET /v1/hooks/{id}/address` for the whole address,
  `PUT /v1/hooks/{id}/key {"key"}` for the key its calls are signed with, `POST /v1/hooks/{id}/test` and `DELETE /v1/hooks/{id}`.
- `POST /h/{secret}` is the address itself, for any program and with no token. 200 `{"ok": true}`, 401 for a bad signature, 404, 413 over 64 KB, 429.
- `POST /v1/orders/mcp` is for the runs themselves, each with a key of its own. Anyone else gets a 404.

## Messages he sends on his own

Everything Diablo says outside a reply lands in the app: T3 events, wake and restart notes, a failed
self update, scheduled task results, reminders, important mail and mail approvals, and the `notify`
tool. hub/deliver.py stores each one in the main conversation (section `diablo`) as an assistant
message with `meta.pushed: true` and `meta.kind` (`t3`, `wake`, `restart`, `autoship`,
`scheduled`, `reminder`, `mail`, `voice`, `selftest` (docs/selftest.md), `report`), with any question in `meta.objects`. The
`message` event goes out with `section: "diablo"`. The app lists these lines and posts no notification
for them; what must ring the phone sends it a `notify` command, as due reminders do.

Telegram only answers Telegram: a message he writes there gets its reply there, and so does a
`notify` or `send_voice` during that turn. Nothing else goes to Telegram. The setting
`delivery.telegram` (`replies`, the default, or `all`) brings the old behaviour back without a
deploy: with `all` every message above also goes to Telegram, mail approvals with their buttons.
Every other chat app follows the same rule with its own `delivery.<app>` (hub/chatapps.py).

A question that spends money carries `money: true` and is never answered from a chat app: there it
is a line with a link to the app, and a tap, a typed yes and a voice note all leave it open.

`POST /v1/notify {"text", "kind", "origin", "client_id"}` with any token delivers one such message
and answers `{"ok": true, "id", "telegram", "repeat"}`, with `app` when another chat app got it too. `kind` defaults to `report`; `origin`
names the turn it belongs to (a Telegram origin also sends it there); a `client_id` already
delivered is not stored again and answers `repeat: true`. `passed: true` on a due reminder says its moment is over: it is only noted, answered with `skipped`, and `text` is
the question it leaves. `home_only: true` on a due reminder asks first
whether he is home (docs/proactive.md, Only when he is home), which can take 20 seconds: when he is not, or
nobody can tell, nothing is stored or sent and the answer is `{"ok": true, "held": true, "why", "retry_s"}`. The reminder service, the MCP server's
`notify` and the desktop's task-notify use it.

`conditions` on a due reminder is `{"awake", "home", "done", "late"}`, what has to hold before it reaches him (docs/proactive.md, What
has to hold); one he has done or that is too late answers `skipped`. `urgent: true` lets a message through while he
sleeps. Without it the hub keeps the message until he is up and answers `{"ok": true, "id": null, "bundled": true}`.

`GET /v1/gatekeeper?limit=50` answers `{"rulings": [{"ts", "way", "kind", "why", "text"}], "held": [{"kind", "text", "at"}]}`: what the
hub sent him by itself or kept back, newest first, and what waits until he is up. `way` is `speak`, `show`, `ping`,
`bundle`, `hold` or `drop`.

A due reminder (`kind: "reminder"` with the reminder service's client id) also gets a question with Done,
In 10 minutes and Dismiss in `meta.objects`, pings the phone and is said at the desk (Due reminders in
docs/proactive.md). It is answered through `POST /v1/questions/<id>/answer`, or just after it was said by
a short line to `POST /v1/chat`, which runs no brain turn and comes back with `backend: "reminder"`.

## Offers he makes on his own

hub/parts/desktop/proactive.py offers things tied to the goals he saved, such as music when the desk has been quiet
(docs/proactive.md). An offer is a question in conversation `proactive` with an action of kind
`proactive`, stored in the main conversation with `meta.kind: "proactive"` and `pushed: false`. A tap
answers it through `POST /v1/questions/<id>/answer`; a short yes or no sent to `POST /v1/chat` in the
main conversation answers it with no brain turn and `backend: "proactive"`.

`GET /v1/proactive` answers `{"enabled", "quiet_min", "choices", "last", "mail", "checkins", "checkins_last", "asks"}`,
where `last` says why the last look did not offer, `mail` is `{"enabled", "spoken"}`, the new mail
announcements (docs/mail.md), `checkins` is `{"meal", "github", "github_builds", "t3", "creatine", "practice"}`, the spoken check-ins' switches
(docs/proactive.md, Spoken check-ins), and `checkins_last` what held them back at the last look.
`POST /v1/proactive {"enabled", "quiet_min", "mail", "mail_spoken", "checkins", "asks"}` changes any of them and
answers the same; `checkins` takes any of its six keys. A check-in card is answered the same way as an
offer, and the chat answer names the persona that asked (`persona`), Milim for meals.

`GET /v1/creatine?days=30` answers `{"answers": [{"day", "at", "answer", "reminder"}]}`, oldest first:
every answer to the daily creatine question, `answer` being `yes`, `no`, `unanswered` (the card expired or was replaced) or `withdrawn` (it was taken back before he answered: he said something else while it was open, or dismissed it; with `source` `meal`, the logged entry that had ticked the day was taken off), and `reminder`
true for the answer to the reminder after a no. A `yes` the check found on its own, before asking, carries
`source`: `meal` when a meal logged that day names creatine, `said` when he told either persona. `day` is the asking day, which starts at 04:00 his
time, like the meal log.

## Restarting himself

`POST /v1/restart {"reason", "conv", "dry_run"}` decides whether the hub may restart now. It answers
`{"safe", "reasons": [...], "threads": [...], "restarting", "dry_run"}`. Both calls here need the hub token, not a paired device's. `reason` is needed unless `dry_run`. `reasons` is empty when safe.
Unsafe means any of: a turn running in another conversation or a second message waiting in `conv`,
the ears neither asleep, untrained nor off (listening, thinking, speaking, waking, training), no ears
report in the last 60 s while they were not off and the desktop's T3 still answers (a desktop that is down has no ears to disturb), an approval pending, held or running, a watched T3
thread waiting on an approval or question, a restart less than `restart.min_interval_s` ago (default
300), `restart.allowed` set to off, or a hub that does not run under systemd. `threads` lists every
watched T3 thread with its `status`, `running` or `waiting on an approval or question`; the running
ones do not block, the brain asks them. With `dry_run` nothing is scheduled. Otherwise a safe answer
has `restarting: true`: the hub waits for the reply to finish and for the same checks to pass again
(quiet for 5 s in a row, so the reply has reached him; up to 3 minutes, else it cancels and leaves the brain a note), then ends its process and systemd
brings it back. The next turn tells the owner in one line, once the mic that opens at his desk after the restart is closed again (docs/ears.md, Back after a restart). The brain calls it as the `restart_self` tool.
Right before it ends, a `restarting` event (`{"kind": "restarting", "reason", "at", "back_s"}`) goes to
every event stream and the streams are closed, so the restart does not wait out uvicorn's graceful
timeout on them and the clients can say he is restarting rather than unreachable. Any stop does the
same (hub/closing.py): a SIGTERM from systemd first ends the event streams, the camera stream and
a standby snapshot in flight, then hands over to uvicorn, so none of them is left for its 5 s
timeout to cancel. A chat reply or an APK download still running then is cut by that timeout.

## Updating himself after a merge

hub/parts/autoship/autoship.py runs in every hub started by systemd that has a repo to follow:
`DIABLO_REPO=owner/name` in ~/.config/diablo/local.env (`diablo setup hub` asks for it, and
the answer defaults to no on a clone of this repo and to the fork on a fork). It is never a setting, so no paired device can point the hub at other code. Without it autoship is off, says so once in the log and
never asks GitHub, so a hub someone else runs never pulls another person's `main`. The same
`DIABLO_REPO` is where `GET /v1/app/release` looks for app releases. The primary asks GitHub for the
head of `main` of that repo every `autoship.interval_s` (180) seconds. A commit that changes `hub/` or `web/` against the running
REVISION waits until the restart checks above pass, then the hub downloads that commit's tarball,
installs a changed requirements.txt with uv or pip, checks that the new hub imports (putting the old
packages back when it does not), keeps the live
`hub/` and `web/` as `*.bak-<stamp>` (newest 5) and swaps the new ones in. Then it asks for a restart
with the reason `merged on main: <commit title>`, so the turn after the restart names the PR. A
failure leaves the running code alone and tells the owner once per commit; a failed download is tried
again next time. On a hub whose venv has neither uv nor pip, a requirements change is refused:
install the packages into ~/diablo-hub/venv by hand, then run `deploy/ship-hub.sh`. A restart that
gets cancelled after the swap (he started speaking) is asked for again until it happens. The standby follows the
primary's `/v1/health` `revision` the same way while it is not serving, and restarts without asking.
`autoship.enabled` off stops both; `DIABLO_AUTOSHIP=0` keeps it from starting. Each step is appended
to ~/.local/state/diablo/autoship.jsonl. A manual ship of a branch stays until the next merge.

`POST /v1/ears/report {"state", "detail"}` is how the ears on the desktop box tell the hub their state
(`asleep`, `waking`, `listening`, `thinking`, `speaking`, `untrained`, `training`, `off`), every 15 s and
on each change, and `off` when they stop. The answer carries `guests`, whether guest mode is on, which
stops the ears keeping near misses (docs/ears.md, "Near misses, judged by him").

With `host` it may carry `lock`, `locked` or `unlocked`, the screen of that box, and `stamp`, the one from the
hub's last answer to a report. The lock guard (hub/lockguard.py) then asks that box over ssh only when the report
cannot be trusted. `locked` counts for 20 s. `unlocked` counts for 3 s, as an answer over ssh does, from the
moment the hub gave out that stamp, so a report that was long on its way is never believed and the clocks of the
two boxes do not matter. No `lock`, any other word, a stamp the hub did not give, or a report from another box:
the box is asked over ssh.

`can`, `{capability: true or false}`, is what that box's platform has got (docs/platform.md). The hub keeps the
desktop's, and a tool that needs something it said it has not got is off (hub/deskcan.py, docs/components.md).

`POST /v1/ears/words {"id", "text", "seq", "persona", "section", "over", "noise"}` (hub token only) is how the
ears send what he has said so far while he is still speaking; it goes out as `live_words` events. `seq` goes up with
each post, so an older one arriving late is ignored. `over` says no request comes of them: they end in a `final` event and are kept in the
conversation, with `text` in their place when it is there; `noise` with it takes them down instead. The answer's `taken` is
false once the utterance is over.

`POST /v1/ears/duck {"keep_up": bool}` (hub token only) keeps other sound up on the desktop for the
rest of the spoken conversation, or turns it down again. It goes out as a `duck` event that
`presence/busy.py` hands to the ears (docs/ears.md, "Other sound goes quiet while he talks").

`POST /v1/screen/marks` (hub token only) draws one beat of marks over the real desktop screen, the
brain's `point_on_screen` (hub/parts/desktop/pointing.py, docs/presence.md "Pointing at the real screen"):
`{"show", "n", "count", "say", "marks": [...], "wait"?: "click", "caption"?, "lazy"?}`. `show` names
the call, `n` is the beat's place and `count` how many the call has. A mark is `{"kind", "box":
{x, y, w, h}}` or `{"kind", "point": {x, y}}` in global logical screen pixels, with `text` for a
`label`, `n` for a `num` and an optional `from` point for an `arrow`; kinds are `ring`, `underline`,
`arrow`, `label`, `spotlight`, `highlight`, `num`, `check` and `cross`. Only a `lazy` beat may carry
`target: {text, window, near}` instead, to be found on the desktop when its turn comes. `{"clear":
true}` takes every mark down. A beat with a target that is not lazy, or an `n` past 7, is a 400.
An optional `item: {kind, title, source}` names what the beats draw for the on-screen store below;
the answer's `item` is its number. `POST /v1/screen` answers its card's number as `item` too. Its
card and each of its `sections` may carry `color`: blue, orange, green, purple, yellow or pink, for
the accent the desktop draws it in; an unknown one is dropped.

### What he has on screen

Everything that goes out as a `screen` event is recorded in the hub's on-screen store
(hub/parts/desktop/onscreen.py, the `screen_items` table), whoever sent it: one item per marks show (`diagram`,
`timeline`, `choices`, `pointing`) and one per card (`card` beside the orb, `panel` in the central
card), numbered, kept as history (the newest 200), with the payload that draws it again and the
arguments it was made from. Every beat and card goes out stamped `item: {id, kind, title}`.

- `GET /v1/screen/items` lists what is up now, newest first: `{indicator, dock, text, items: [{id, kind,
  title, visible, created, updated, shown, left_s?, pieces?, editable}]}`. `?history=true&limit=20` lists the
  newest items whether up or not; `?full=true` is what is up with every payload, as the `onscreen`
  event carries it.
- `GET /v1/screen/items/{id}` is one item in full: its `data` (`beats` or `card`, and `source`).
- `POST /v1/screen/items/{id}` (hub token only) changes one: `{"action": "show", "seconds"?}` draws
  it again (120 s by default, at most 600), a drawing whole at once and pointing beat by beat;
  `{"action": "hide"}` takes it down and keeps it; `{"action": "edit", "beats" | "card", "source"?,
  "title"?, "seconds"?}` swaps its drawing (marks beats, cleaned as above) or its card (cleaned as
  `POST /v1/screen`) and draws it again. Choices and pointing cannot be edited. An unknown number is a 404.
  Hiding a due reminder's card while its question is open adds `open_question`, that question's id.
- `POST /v1/screen/clear` (hub token only) takes everything down: `{"hidden": [ids], "open_questions":
  [question ids]}`, the second for the due reminder cards among them that are still open.
- `POST /v1/screen/indicator {"on": bool}` sets `screen.indicator`, whether the desktop labels what
  he drew with its kind and number.
- `POST /v1/screen/dock {"mode"?: "follow" | "dock", "anchor"?, "x"?, "y"?}` sets `screen.dock`, where his
  orb sits: beside the cursor (`follow`) or still in one spot (`dock`), at an anchor (`top-left`, `top`,
  `top-right`, `left`, `right`, `bottom-left`, `bottom`, `bottom-right`) or at `x` and `y`, each 0 to 1
  across the room the desktop gives the orb. A place alone docks him. It answers `{mode, x, y, anchor, at}`,
  `anchor` empty for a place between the eight and `at` the stamp of the change; a mode or anchor that does not
  exist is a 400. `GET /v1/screen/items` and the `onscreen` event carry the same object as `dock`. The monitor
  is not the hub's to know: the desktop keeps it. The `on_screen` tool's `place` action is this route.
- `POST /v1/screen/text {"mode"?: "beside" | "panel", "corner"?: "top-left" | "top" | "top-right"}` sets
  `screen.text`, where his status and replies go: beside the orb, the default, or in one fixed panel at the top
  of the screen (docs/presence.md, The text panel). A corner alone turns the panel on. It answers `{mode, corner,
  at}`, `at` the stamp of the change; one that does not exist is a 400. `GET /v1/screen/items` and the `onscreen`
  event carry the same object as `text`. With the panel on, a `pointing` item has no `left_s`: it is up until it is
  hidden, cleared or replaced. The `on_screen` tool's `text` action is this route.

## Panels

A section's `panels` lists module ids. `GET /v1/sections/{id}/panel` returns what to show above the
chat: `{"section", "objects": [...], "generated"}`. Every object carries the `module` it came from.

`POST /v1/act {"module", "action", "args", "section"}` runs a tap, like a lamp switch, and returns
`{"ok", "message", "panel"}` with the fresh panel when `section` was given. A tap that did nothing,
like a lamp switch with the bridge down, is a 502 whose `detail` says why; show it. An answer may carry
`chat` instead of a panel (Words that go on as a chat, below).

### Words that go on as a chat

A line typed into a field that is not the chat, such as the meal log, can turn out to be meant for an
assistant. Then nothing is logged and the answer carries `chat`:
`{text, section, agent, where, sent}`, with `text` his exact words, `agent` who they are for (`milim` for
the meal log) and `where` the field he typed them in. There are two ways on, told apart by `sent`:

- The client sends it. It asked for that with `chats: true` (in the `args` of the act, or in the body of
  `POST /v1/meals`), and gets `sent: false`: it sends `text` to `section` with `agent` and `where` like any
  line of his, and shows the conversation instead of a logged entry.
- The hub sends it, for a client that does not say `chats`. The line goes into the main conversation under
  `client_id`, so a retry with the same id is the same line, and `sent` is true. With `source: "desktop"`
  the answer is also spoken at the desk, under the rules of everything he says there (locked screen, guests, stream,
  call), or else comes to the phone as a notification. On the standby this is a 503 and nothing is logged.

The `lights` module takes these taps, each with `{module: "lights", action, args}`:

- `toggle {lamp}` and `level {lamp, level}`: `lamp` is a lamp id or `all`, `level` is 0 to 100.
- `scene {name}` with `off`, `on`, `dim` or `bright`, or `scene {id}` with the id of a `scenes` item.
- `color {lamp, hex}`: `hex` is `#rrggbb`. A named lamp whose `caps.color` is false answers 502 and says why. With `lamp` missing or `all`, lamps without colour are skipped, and the tap fails only when no lamp can do it.
- `temperature {lamp, kelvin}`: `kelvin` is 1500 to 9000, clamped to what the lamp can do. It follows the same rules with `caps.ct`.

A bad argument is a 400. A write the bridge refuses (`<label>: refused`) is a 502.

`GET /v1/modules` lists the modules, their brain tools, whether they take actions and whether each is `on`.
A module whose component is off (docs/components.md) shows no panel and refuses its taps.
Every route of a component that is off answers 404 with `{"detail"}` saying why and an `X-Diablo-Off` header with its id.

`GET /v1/components` lists the hub's components: `{"components": [{id, title, core, enabled, configured,
on, needs: [{needs, kind, met}], modules, tools, packs, loops, doc}], "on": [ids], "shown": [ids],
"screens": [{id, title, icon, hint, words, place}]}`, `shown` the ones with a place in the app and `screens` the pages they add
to its menu, in order. docs/components.md.

`GET /v1/reminders` lists the reminders that are set, soonest first: `{"reminders": [{id, text, kind,
repeats, next_local, next_due_utc}], "now"}`. A single one held until he is home stays in the list with no next time. `next_due_utc` is ISO 8601 in UTC and `kind` is `remind` or
`task`; it is null on a row with no next time. `now` is the hub's clock in Unix seconds. A 503 means the
reminder service did not answer, and that answer is kept for 10 s.

`GET /v1/flights/next` answers the nearest flight still to leave: `{"trip": {flight, message, section, leg,
departs} | null, "now"}`. It reads the flight objects (`emit_object` kind `flight`) in his replies of the
last 180 days, not withdrawn and not in a deleted section. The newest card of each booking counts; `leg`
is the index of its first leg that left less than an hour ago or has yet to leave, and `departs` is that
leg's departure in Unix seconds, from its date, time and zone (an IANA name, a common abbreviation such
as CET, or an offset like UTC+2; none reads as UTC, no time as the end of that day). `flight` is the
stored object and `message` the reply it came in. The den draws it as a small boarding pass.

`GET /v1/meals` answers the last real meal (snacks and drinks never show here) and today's total: `{"last": {id, ts, what, kcal} | null,
"today_kcal", "now", "asked_at", "ate_at", "ask_from"}`, where `asked_at` is when Milim last asked aloud whether he
has eaten, which the desktop's meal card counts as a card shown, and `ate_at` when he last told her yes
without saying what, which it counts as a meal (both null when never). `ask_from` is the moment from which he may be
asked, by his last meal, when he got up and his usual time (docs/proactive.md), on a later day once today's asks
are used up; neither Milim nor the card asks before it. The day rolls at 04:00 local time. `kcal` is null when the estimate failed.
It also carries `today`: `{kcal, meals, kinds, nutrients, with_nutrients, without_nutrients, without_kcal,
estimated: true}`, the day's nutrients summed over the meals that have them. `meals` counts every
entry and `kinds` splits it: `{meal, snack, drink}`.
`POST /v1/meals` logs one: `{"text", "minutes_ago"?, "source"?, "client_id"?}` (source defaults to
`desktop`) and answers `{"meal": {id, ts, what, kind, kcal, items, nutrients, estimated, photo, text, source},
"today_kcal", "today", "now"}`. The hub asks Opus for each food with its grams, kcal and nutrients
(`protein_g`, `carbs_g`, `fat_g`, `saturated_fat_g`, `fibre_g`, `sugar_g`, `salt_g`, `calcium_mg`,
`iron_mg`, `potassium_mg`, `vitamin_c_mg`, `creatine_g`; an item keeps them under `n`, the meal's sum is `nutrients`),
and back-dates the meal when the text says when he ate. Every number is an estimate: `estimated` is
true on every estimated meal. A meal from before nutrients has `nutrients` null. An empty text is a 400.
Words that name no food, drink or supplement are never logged: `meal` is null and the answer carries `chat`
(Words that go on as a chat, above; `chats: true` in the body asks for the line back).
With `items` instead of text (`[{name, grams, base?}]`, plus `what`?, `photo`? and `photos`?) it logs foods he
confirmed: an item whose name matches its `base` keeps the base's numbers per gram, any other is
estimated again; no named item is a 400. `photos` lists every stored photo of the meal and `photo` is the
first, which older apps send alone; a meal answers both, `photos` as `[photo]` for one logged before.
`POST /v1/meals/photo` `{"files", "note"?}` takes the photos of one meal stored with `POST /v1/files`
and answers `{"draft": {what, seen, items, kcal, nutrients, estimated, photo, photos, model}}`, what
Claude sees on them as one meal, without logging anything. Older apps send `{"file"}` with one photo,
which still works. More photos than `meals.photo_max` (default 6, at most 10), or more than 15 MB of
them after shrinking, is a 413; photo logging switched off (`meals.photos`) is a 403; no food, or a
file that is not a photo, is a 422 with the reason. `GET /v1/meals/days` carries
`photos: {on, most}` so the apps offer it within those limits.
docs/meals.md has the design. The app's Meals room logs, corrects (act `edit`, `{id, items, what?}`) and
re-estimates an old meal (act `reestimate`, `{id}`) through `/v1/act`, and reads the `meals` block of the
meals section's panel. The desktop meal card (meals/) reads and writes through `/v1/meals`; the brain has
the same log through `meal_log`, `meal_status`, `meal_kind` and `meal_remove`. Act `kind` `{id?, kind}` says what an entry was, the
newest one without an id, the same as `meal_kind`.

Food off a package (docs/products.md), all 404 while the part `products` is off:
`POST /v1/products/scan` `{"text", "kind"?}` takes what a scanner read, or a typed number, and answers `{"state"}`: `no_code`
or `wrong_code` alone, else with `code` and `own` (a number a shop made up): `missing`, `offline` or `busy` when there is no
product, `found` or `incomplete` with `product` and `logged_at`, when the same product went in the log within 15
minutes. A product is `{id, code, name, brand, basis: "g"|"ml"|"serving", serving, pack, values, source, source_title,
link, units, missing}`; `serving` and `pack` are `{amount, unit}` or null, `values` are for 100 g, 100 ml or a serving, `units` the ways
to give an amount and `missing` the main numbers nobody knows.
`POST /v1/products/label` `{"file", "code"?}` reads a stored photo of a nutrition label and keeps nothing: `{"state": "label",
"belongs": "scan"|"code"|"name"|"ask", "product": id|null, "choices": [{id, name, brand}], "draft": {name, brand, basis,
serving, pack, values, doubts, code, photo}}`, or `{"state": "code", "code"}` for a photo of only a barcode. `ask` means it is unclear whose
label it is. No label in the photo is a 422 with the reason, and a 502 means nobody could look at it just now.
`POST /v1/products` `{"id"?, "code"?, "name", "brand"?, "basis", "serving"?, "pack"?, "values", "photo"?}` keeps a product he checked and answers
`{"product"}`; no name or no number is a 400.
`POST /v1/products/{id}/log` `{"amount", "unit", "client_id"?, "source"?, "minutes_ago"?}` logs what he had of it, `unit` one of
`g`, `ml`, `serving` and `pack`, and answers `{"meal"}`. The same `client_id` twice logs once.

`GET /v1/meals/days?since=YYYY-MM-DD&until=YYYY-MM-DD&detail=YYYY-MM-DD&average=YYYY-MM-DD` is the history behind the Meals
room's day, week and month: `{"today", "first", "targets", "estimated": true, "now", "days", "goals", "pace", "detail"?, "average"?}`.
`days` holds every day from `since` to `until` (at most today, at most 120 days), logged or not:
`{day, state, kcal, entries, kinds, without_kcal, nutrients, have, burned, balance, marks}`. `state` is `none`
(nothing logged, which is no data and not zero, so `kcal` is null), `running` (today), `part` (an entry
without calories, only snacks and drinks, or under 800 kcal in all) or `whole`. `have` counts the entries that carry each
nutrient. `burned` is `{kcal, until, state: whole | running | part}` or null, the total he burned that
day, resting and active, from the phone's `total_calories` records clipped to the day: the app that
covers the most of it, else the day's report. `balance` is `kcal` minus burned, only when both sides are
whole, or both still running with the burn at most two hours old, else null. `first` is the first day with an entry. `targets` has only what
he set and is kept for older apps. `detail` adds that day's entries newest first and what matters most on it,
`{day, meals, focus, creatine}`, the last the day's estimated creatine `{day, ml, doses, supplement_g, food_g, total_g, density, estimated, backfilled}` (docs/meals.md, Creatine). A date that is not one is a 400. docs/meals.md has the rules behind what follows.

- `goals`: every target in order, `{key, kind: floor | ceiling | range, unit, main, low, high, by, suggested: {low, high},
  why, source: {name, url}}`. `by` is `him` when he set it.
- `marks`: `{<key>: {state: hit | over | short | open | room | unknown, by}}`, `by` how far off in the target's unit. Empty
  for a `none` or `part` day. `focus` is one mark with its `key`: a null key when every main target is met, and null altogether when nothing is known.
- `average`: the full days from that date on, `{days, values: {<key>: {value, over, short}}, marks, hits: {<key>: {hit, of}},
  energy: {days, eaten, burned, balance} | null, focus}`.
- `pace`: the last 28 finished days, `{days, eaten, burned, balance, window, incomplete, rough, kcal_per_kg, kg_week, goal:
  {kg, left, takes: {n, unit} | null} | null, weight, waist}`, the last two `{value, ts, change, since}` or null. `balance` and
  `kg_week` are negative while he loses.

`GET /v1/meals/goal?key=&since=&until=` answers one target with the foods that gave the most of it in those days:
`{goal, foods: [{name, amount, times, share}], total}`. Act `target` `{key, low?, high?}` sets one, and neither number
brings the worked out one back. Act `body` `{waist?, weight?, goal?}` records a waist in cm, a weight in kg and the kilos
he wants to lose; an empty string takes one away.

`GET /v1/workout/days?since=&until=` is the same for training: `{"today", "first", "now", "days": [{day,
moves: [{id, name, group, timed, sets: [reps or seconds], kg?: [kg or null],
kinds?: [total | added | assisted | null]}], trainings: [{what,
minutes, effort}]}]}`, at most 400 days, a day running 07:00 to 07:00. It reads pushup's whole log and the
hub's inbox. `group` is the library's, or `other` for a move it does not know. A day after `first` with
nothing in it is a rest day; one before it is unknown.

`food_delivery_options` (hub/parts/food/food.py) answers "what should I order?" from Uber Eats, read
only. It needs no login: Uber Eats' web endpoints (`getSearchFeedV1`, `getStoreV1` under
`https://www.ubereats.com/_p/api/`) answer a browser User-Agent with the delivery point in the
`uev2.loc` cookie. The point is `DIABLO_DELIVERY_AT=lat,lon` in the hub's local.env, else the
phone's location when that fix is under six hours old. With no query it searches poke and
salads, keeps the stores that are open and deliver now, reads their menus (drinks, sides
and sold out dishes left out) and lists the leanest dishes with prices; menus carry no calories, so
the brain estimates them. Dishes are listed cheapest first by the total he would pay: the dish, the
store's delivery fee (`food.delivery_guess_kr`, 39, when the store does not show it; none from `food.uber_one_min_kr`, 100 kr, while `food.uber_one_until`, a
YYYY-MM-DD, has not passed) and Uber's service fee, which only the checkout knows, estimated from
`food.service_pct` (11), `food.service_min_kr` and `food.service_max_kr` (9 to 26) plus
`food.small_order_fee_kr` (9) under `food.small_order_kr` (75). Uber Eats' bot defense challenges a
network that asks too often, so a question costs at most two searches and a few menu reads, menus
(with whether the store is open) are kept thirty minutes and searches fifteen, and a challenge (403) stops every request for two minutes, doubling on each challenge in a row up to ten. A question that reaches Uber Eats with no challenge resets that, and so does ten quiet minutes after a stop; new cookies copied in after a challenge lift the stop at once.
A login makes that rarer: `scripts/ubereats-login.sh` on the desktop box copies his ubereats.com
cookies from Zen to `~/.config/diablo/ubereats-cookies.txt` on both hubs (`DIABLO_UBEREATS_COOKIES`
moves it), read on every ask. Above the list is his calorie budget: eaten today against `food.target_kcal`
when set, else the phone's burn projected to the end of the day at his resting rate, minus
`food.deficit_kcal` (300), taken from his average burn once seven whole days of it are known.

`pizza_size` (hub/parts/food/pizza.py, run from food.py) says how big a pizza is: diameter in cm with a 90%
range and a confidence, area in cm², and calories for the whole pizza from the area. It takes an Uber
Eats dish (`store` and `item`, looked up through the same cached search and menu reads), an `image_url`
or an attached `file`. Sources, best first: a size the dish's text states (30 cm, Ø 32, 50x50 cm for a
square pizza, 12 inch converted), with a size word in the title (alm, familie, XXL) picking among
several; a size the store states for its other pizzas; the dish photo, measured; the style's typical
size (Neapolitan 31.5 cm, regular and almindelig 30, deep pan 28, large 35, family 45, kids 22). The photo
is only fetched when the text gives no size, or with `photo: always` as a cross-check.

Measuring a photo: Claude (`food.pizza_model`, default claude-opus-5-6, at `food.pizza_effort`, medium,
through the claude CLI like threads.Quick) marks points on the pizza's rim and on every reference of
known size, in thousandths of the width and height so its own resizing does not matter: plates,
cutlery, a soda can, the box, a hand, a bank card, and toppings (pepperoni about 4.5 cm, salami, cherry
tomatoes, tomato and mushroom slices, olives, basil leaves). The rest is geometry in pizza.py with no
dependencies. A conic fitted to the rim gives the cone of rays through it; its eigen decomposition gives
the two planes that cut that cone in a circle, so the table's tilt comes from the pizza alone. Every
outline is cast back onto that plane, where diameters and lengths compare at true scale with the
perspective removed. Round references also pick the focal length: only the right lens and the right
plane bring them back round, so the focal length is searched from 0.4 to 8 image diagonals and every
value within the points' own scatter goes into the range; without round references it spans a wide
phone lens to a long one. Each kind of reference gives cm per plane unit with its own spread (a fork
6%, pepperoni 15%, a basil leaf 30%), kinds combine by inverse variance in log space, a kind that
disagrees with the rest is left out, and the style's typical size is a weak prior. The tests render
tilted scenes with exact perspective and check the estimate against the true size.

Calories use 1.2 kcal per cm² for a Neapolitan base, 1.35 thin, 1.65 regular, 2.4 deep pan, 0.3 more for
meat or extra cheese and 0.1 less for light toppings. `food_delivery_options` adds the size, area and
calories to a pizza dish's line when its menu states the size; it never measures photos.

`POST /v1/activity` takes the phone's health report for today, read from Health Connect by the app
(app/modules/diablo-health) on open and every half hour in the background: `{"day": "YYYY-MM-DD",
"since", "until", "day_end", "tz", "granted": ["total", "active", "steps", "exercise"], "total_kcal",
"active_kcal", "steps", "exercise_min", "exercise": [{type, title, start, end, minutes}]}`, times in
Unix seconds, the day from 04:00 on the phone like the meal log. Numbers it was not allowed to read
are null. An optional `kinds` list names every Health Connect kind the phone may read right now (the
kinds of `POST /v1/health/records`); the hub keeps it in the report and as the newest shared kinds.
The hub keeps the latest report per day for 60 days (the `activity` table) and answers
`{"ok", "day", "eaten_kcal", "meals"}`; a number out of range or a day that is not a date is a 400.
`GET /v1/activity` answers `{"report": {..., "received"} | null, "eaten_kcal", "meals"}`. The brain
reads it through `health_status` (burned, steps, exercise, freshness, eaten minus burned), and
`meal_status` adds a burned line while today's report is in. The standby refuses the write, so the
phone sends it to the main hub.

`POST /v1/health/records` (device token) takes every other Health Connect record the phone reads:
`{"records": [{kind, id, start, end, off?, origin?, ...fields}], "deleted": [id, ...], "kinds": [...]}`.
Every kind and its fields are in docs/health.md. Records are upserted by `id`, which is Health
Connect's own and unique across kinds, so `deleted` removes by id whatever the kind. At most 1000
records and 1000 deleted ids a request and 6 MB a body: more is a 400 or a 413, as is a body that is
not an object or lists that are not lists. A single record that cannot be stored (an unknown kind,
no id, `end` before `start`) is skipped and counted. The answer is `{"ok": true, "stored", "deleted",
"skipped"}`. The `health_records` table keeps a record for `health.keep_days` (400) days after it
ends. `kinds`, when sent, replaces the newest shared kinds, so a kind he takes away in Health
Connect reads as not shared. The standby refuses the write like `/v1/activity`.

`POST /v1/health/meals` (device token) is how the phone writes the meal log to Health Connect: `{"after", "held"?}`,
the last version it wrote and, once nothing is left, how many of our records Health Connect holds. It answers
`{"changes": [{"id", "v", "gone"?, "no_water"?, "ts", "name", "meal", "kcal"?, "nutrients"?, "water_l"?}], "cursor", "more"}`,
at most 200, oldest change first. `meal` is `breakfast`, `lunch`, `dinner` or `snack`; `nutrients` are in grams by
Health Connect's names; what is not known is left out. `gone` drops the meal's record and `no_water` its water.
`GET /v1/health/meals` answers `{"logged", "written", "waiting", "held", "read", "maybe_twice", "asked_at", "now"}`.
A bad body is a 400. The standby refuses the write. docs/meals.md says how the two sides stay in step.

The brain reads the records through `health_query` (`type`, `days`, `since`, `until`, `detail`):
sessions with stages, per-day totals, latest readings with min, max, average and change, sample
series summed up and never dumped, nutrition per day and cycle events, each with how fresh it is.
`type` `list` (or none) says which kinds have data. `health_status` adds last night's sleep and one
line naming the kinds `health_query` has.

## The phone's own report

`POST /v1/phone/report` (device token) is where the Diablo app reports the phone itself, the same
object the fleet phone app posts to `/api/phone`: `{"device", "device_info": {"model", "android",
"app"}, "ts", "battery": {"level", "charging", "plugged", "temp_c", "health", "status"}, "location":
{"lat", "lon", "accuracy_m", "ts", "place", "altitude_m", "speed_mps"}, "time": {"local", "tz"},
"network": {"type", "ssid"?, "signal", "rssi_dbm"?, "metered"}, "screen_on", "storage": {"free_mb",
"total_mb"}, "memory": {"free_mb", "total_mb", "low"}, "dnd", "bluetooth": [{"name", "kind"}],
"app": {"version", "last_health_sync", "health_kinds", "location"}}`. `location` is left out when
the app may not read it. The body must be an object of at most 20 KB (else 400 or 413); `ts`
defaults to the hub's clock. The newest report wins whole, in the settings `phone.report` and
`phone.received`, and `{"ok": true}` answers. An active standby takes it too.

`phone_status` reads it: device, report age, battery (with low or hot), location with place and
age (said plainly when over 30 minutes old), network and screen. `detail` true adds a diagnostics
paragraph: battery temperature and health, signal and metered, storage, memory, do not disturb,
Bluetooth devices, app version and when health data last synced. `fresh` true calls
`POST /api/phone/request`, which asks the fleet app over `/api/events` and also sends the event
`{"kind": "phone", "cmd": "report"}` on `/v1/events`, so the Diablo app reports at once while open.

Any block can carry two layout hints that older clients ignore: `bare` asks a client to draw it
without a card around it, and `wide` keeps a `list` out of a two column layout. The panel's
`generated` is the hub's clock when it built the page; a client shows it as how old the data is.

`GET /v1/phone/home` answers `{"state", "why"}`, state `home`, `away` or `unknown`, by the phone alone and never with a
place; `fresh=1` has the phone report first and can take 15 seconds. The room guard reads it (docs/room-guard.md).

## Phone: trips, commands and hooks

hub/parts/phone/phone.py, module `phone`. Every route takes a device token; hub_token also works.

`POST /v1/phone/trip` takes the trip Google Maps shows in its navigation notification, posted by the
app while a trip runs and once more with `active` false when Maps drops the notification:
`{"active", "app", "destination", "eta", "eta_ts", "remaining_distance", "remaining_time",
"remaining_s", "next", "next_distance", "lines", "started", "updated", "tz"}`. Every field but `active`
may be null. Text is trimmed and capped, `lines` keeps up to 8 strings of 200 characters, times are
Unix seconds (milliseconds are read as such), and unknown keys are dropped; a wrong type or a number out
of range is a 400. An ended trip keeps what the running one knew, with `ended`. It answers `{"ok",
"trip"}` and sends a `panel` event for `phone`. `GET /v1/phone/trip` answers `{"trip": {...} | null,
"received"}`. The brain reads it through `phone_trip`, and `phone_status` adds the same line while a
trip runs and was heard from in the last 10 minutes. The `phone` panel shows a small trip card while
one runs, and nothing otherwise.

Commands make the phone fire an intent. The phone only knows the generic spec: `{"op": "activity" |
"broadcast" | "service" | "media_key", "action"?, "data"?, "type"?, "package"?, "component"?
("pkg/cls", cls may start with "."), "categories"?, "flags"? (`NEW_TASK`, `CLEAR_TOP`, `CLEAR_TASK`,
`SINGLE_TOP`, `NO_HISTORY`, `REORDER_TO_FRONT`, `EXCLUDE_FROM_RECENTS`), "extras"?, "key"? (media_key
only: `play_pause`, `play`, `pause`, `next`, `previous`, `stop`), "label"}`. An extra is a string, number, bool, list of strings, or `{"type", "value"}`
with type `string`, `int`, `long`, `bool`, `double`, `float`, `string_array`, `int_array` or `uri`; at
most 32. The hub checks every spec before it goes out. Built-in commands expand into specs on the hub
(navigate, route, alarm, timer, open_url, open_app, call, message, media), and so do the recipes Diablo
saves himself (`phone_recipe_save`, kept in `phone/phone-recipes.json` beside the database), so a new
app integration never needs an app release.

- `POST /v1/phone/commands {"command", "args"} | {"intent"}, "wait"?` expands and checks it (a 400 says
  what is wrong), keeps it for 120 s, sends the `phone_command` event and waits up to `wait` seconds
  (default 8, at most 15) for the phone's result. It answers `{"id", "state": "done" | "failed" |
  "pending" | "expired", "detail", "spec", "claimed", "expires"}`.
- `GET /v1/phone/commands` lists the commands still waiting, unclaimed and unexpired, for a phone that
  just reconnected: `{"commands": [{id, spec, created, expires}], "now"}`. `GET
  /v1/phone/commands/{id}` answers one as above.
- `POST /v1/phone/commands/{id}/claim` answers `{"id", "spec"}` to the first caller only; then 409. An
  unknown or expired command is a 404. Only the claimer runs it.
- `POST /v1/phone/commands/{id}/result {"ok", "detail"}` finishes it and wakes the waiting request; a
  second result is a 409.

The queue lives in the hub process, in memory; a restart forgets what was waiting.

`POST /v1/phone/hooks` takes the phone's audit of every installed app: `{"generated", "device", "sdk",
"apps": [{"package", "label", "version", "system", "launchable", "activities", "services", "receivers",
"providers", "shortcuts", "capabilities", "dynamic_shortcuts"}]}`, gzipped (`Content-Encoding: gzip` or
`Content-Type: application/gzip`) or plain. It may be 8 MB packed and 64 MB unpacked. The hub keeps
the latest, gzipped, as `phone/phone-hooks.json.gz` beside the database and answers `{"ok", "apps"}`.
`GET /v1/phone/hooks?app=&query=&limit=&full=` answers what `phone_hooks` does: no arguments gives an
overview of every app (counts and link schemes and hosts, under about 40 KB), `app` (package or part of
its name) that app in full (long lists cut past about 60 KB, marked `trimmed`), `query` the matching
components, shortcuts and capabilities, and `full=true` the whole audit. A 404 means none was uploaded.

### Hook names

The app's audit lists every hook under a plain name, with the raw name under it (hub/parts/phone/hooknames.py).
`POST /v1/phone/hooks/names {"package", "label", "hooks": [{"id", "kind", "name", "lines"}]}` names
one app's hooks: `id` is the app's own key for the hook (`activity|<class>`, `shortcut|<id>`,
`action|<name>`, ...), `name` the raw name and `lines` a few lines of its filters. The hooks without
a saved name go to Opus 5.6 at medium effort through the claude CLI, at most 80 a call, two calls
at a time across the hub and up to 800 hooks a request, so a huge app is named over a few visits.
The answer is `{"package", "names": {id: name}, "missing"}`, where `missing` counts the hooks still
unnamed. Names are kept in `phone/phone-hook-names.json` beside the database, keyed by package and
the hook id exactly as sent, so a hook is named once; a request for an app whose run is going waits
for it, then names only what that run did not cover. The standby only answers what it has. `GET /v1/phone/hooks/names?app=` answers the saved names as
`{"apps": {package: {id: name}}}`, every app's when `app` is left out.

### Hook recipes

A hook row on the app's page can be added to Diablo one by one. `POST /v1/phone/recipes {"app", "hook",
"title", "intent", "params"?}` saves the hook as a `phone_command` recipe, the same store as
`phone_recipe_save`: `hook` is the id the hook's plain name is saved under, `title` its plain name, and
`intent` the spec the app built for it, checked like any recipe. The recipe is named after the title in
snake case (`open_the_player`), with a short tag of the hook added when another recipe already has the
name, and its description is the title. Adding the same hook again replaces its recipe. It answers
`{"ok", "name", "replaced"}`; a bad hook is a 400. `GET /v1/phone/recipes?app=` lists the recipes that
came from a hook row, `{"recipes": [{name, app, hook, description}]}`; recipes Diablo saved himself have
no hook and are not listed. `DELETE /v1/phone/recipes/{name}` forgets one, a 404 when there is none.

## Events

`GET /v1/events` is a server-sent event stream. It takes the token in `X-Diablo-Token` alone, so a browser reads it with
`fetch` (`web/src/lib/stream.ts`). Each `data:` line is JSON with a `kind`:

- `message`: a message was added to `section`. Fetch it.
- `sections`: the section list changed. Fetch it.
- `read`: he read `section` up to the message `id`, on some device. An id at or below what this client
  already holds as read is its own echo.
- `panel`: the panels of `modules` changed. Refetch the panel of any section that shows one of them.
  It comes after the change is made: at the end of a turn whose tools wrote something, or right
  after a tap.

- `turn`: the brain's turn for a `POST /v1/chat` in `section`, from any client, the ears included.
  `state` is `thinking` when the brain takes it, `doing` for each tool step, then `done` (with
  the reply's `id`) or `failed`. A `doing` event carries `step`, the step as the brain wrote it
  (`hue_light: desk lamp`), and `tool`, the same in a word or two (`lights`, `mail`,
  `T3 on sparebox`, `ssh hubbox`). `source` says where the message came from. A client
  that only wants the reply can keep waiting for `message`.
- `live_words`: what he is saying at his desk right now, word by word, for a screen to show as his own
  growing message. `{"kind": "live_words", "id", "text", "persona", "section", "state", "ttl_s",
  "since"}`. `text` is all of it so far. `state` is `live` while he speaks, `final` once `text` is the
  full transcription, also when nothing came of it, and `gone` when it was noise. `id` is the `client_id` of the message it turns
  into: drop the words when a stored message carries it. Drop them as well after `ttl_s` without a new
  event and when the stream breaks. `section` is `diablo`, or `practice` for an answer in Japanese
  practice, whose line carries the same `client_id` in `GET /v1/coach`. A client that connects mid
  sentence gets the words so far first. The live ones are never stored (hub/livewords.py); a line that got no answer is, with
  `unanswered` in its meta. A `final` event for a line with pictures attached carries them in `visuals`,
  `[{"kind": "image", "file", "name", "caption"}]`, by their id in the file store.
- `t3`: the list at `GET /v1/t3/threads` changed. Fetch it.
- `skills`: a skill was changed on the Skills page. Fetch `GET /v1/skills`. One he wrote or forgot himself in a turn
  comes with no event of its own: look again when a `turn` is `done`.
- `chats`: a chat app came on, broke or got its owner. Fetch `GET /v1/chatapps`.
- `connections`: a connection, its state or a gate changed. Fetch `GET /v1/connections`.
- `pictures`: a picture or video was asked for, is there or failed, or the settings of it changed. Fetch `GET /v1/pictures`.
- `publish`: something went online or was taken down, or the host changed. Fetch `GET /v1/publish`.
- `browser`: his own browser is being set up, is ready, or was switched. Fetch `GET /v1/browser`.
- `screen`: something for the desktop's presence to show. `{"kind": "screen", "card", "size"}` from
  `POST /v1/screen`, `{"kind": "screen", "open"}` from `POST /v1/screen/open`, or `{"kind":
  "screen", "marks"}` from `POST /v1/screen/marks`, one beat of marks or `{"clear": true}`.
  `{"kind": "screen", "drop": card_id}` takes one card down. presence/busy.py writes them into
  presence.json, panel.json and marks.json.
- `onscreen`: what he has up changed. `{"kind": "onscreen", "indicator", "dock", "text", "items"}`, as
  `GET /v1/screen/items?full=true`; presence/busy.py keeps it in onscreen.json.
- `task`: a task card was created or changed. `{"kind": "task", "change", "task"}`, where `change`
  is `created`, `updated` or `seen` and `task` is the whole card as in `GET /v1/tasks`, so a client
  can patch its list without a fetch. Fetch the list again after a reconnect.
- `turn_text`: words of a typed reply, only on a stream opened with `?text=1`. `{"kind": "turn_text",
  "section", "turn", "n", "at", "add"}`: keep the first `at` characters (UTF-16 units, as JavaScript
  counts) of that turn's text and put `add` after them. With `note` and `after` too, the text so far was
  said on the way to more work: move it between the steps. `turn` events carry the same `turn`, plus
  `client_id` and `persona`, and `n` counts both kinds from 1. When a number is missing, or after a
  reconnect, read `GET /v1/turns` and go on from its `n`. The stored message replaces the text. Nothing
  is sent while streamer mode is on, and a spoken turn has none (hub/liveturns.py).
- `queue`: the lines that wait in a section changed. `{"kind": "queue", "section", "lines"}`, all of them as
  in `GET /v1/queue`.
- `busy`: every turn the hub runs right now, whatever started it (chat, the ears, Telegram, a T3
  or wake watcher, a scheduled task). `{"kind": "busy", "turns": [{id, conv, origin, persona, since,
  words, step}], "at"}`, oldest first, sent when a turn starts, at each tool step and when it ends.
  `persona` is whose turn it is, `diablo` or `milim`.
  `words` is what it is doing in a word or two (`thinking`, `searching the web`,
  `launching on deskbox`). `GET /v1/busy` returns the same snapshot for a client that just
  connected. A turn older than 30 minutes is left out, so nothing reads as busy forever. The orb
  beside the cursor (presence/busy.py) follows this.

- `learned`: Diablo learned something on his own, after a reply and off the hot path (docs/learning.md).
  `{"kind": "learned", "what": "skill" | "fact", "change": "created" | "updated" | "heard", "label"}`,
  with `id` for a fact. A client may show it quietly; it never pushes to Telegram.
- `phone`: `{"kind": "phone", "cmd": "report"}` asks the phone app to post `POST /v1/phone/report`
  now, because the brain wants a fresh look.
- `phone_command`: a command for the phone. `{"kind": "phone_command", "id", "spec", "expires"}`. A
  phone claims it with `POST /v1/phone/commands/{id}/claim` before it runs the spec, and posts how it
  went to `.../result`.
- `coach`: Japanese practice moved. `{"kind": "coach", "state": "asking" | "paused" | "ended"}`. Read
  `GET /v1/coach` again.
- `artifact`: an artifact was made or changed. `{"kind": "artifact", "id", "version", "deleted"}`. Fetch it again if it is open.
- `memory`: a fact was changed through the API. `{"kind": "memory", "change": "edited" | "let_go" |
  "restored" | "confirmed", "id"}`. Read the memory page or the fact again.

`?ping=<seconds>` sets the keepalive comment interval, for clients that hold the stream in the
background.

## Usage

`GET /v1/usage?since=<unix time>&days=<1 to 400>` says how much of every paid service behind Diablo has been used.
`since` is optional; with it, each service also counts a `session` from that moment, which is how
the desktop app shows usage since it opened. No key ever appears in it. Provider reads are cached
for `ttl` seconds (five minutes), so polling it costs no provider call.

`{"services": [...], "free": [{name, why}], "generated", "since", "ttl", "days", "total", "chart"}`. `services` holds one
entry per service, in this order: `claude`, `openrouter`, `fireworks`, `groq`, `cartesia`, `fish`.

| field | means |
| --- | --- |
| `id`, `name`, `does` | the service and what it does for Diablo, in plain words |
| `source` | `provider` (the provider's own numbers), `ours` (no usage API, the hub counts each call) or `both` |
| `source_note` | one sentence saying where each number comes from, to show beside them |
| `status` | `ok`, `near` (a limit at 80% or more), `out` (a limit reached or no credit left) or `off` (not set up) |
| `session`, `today`, `month` | what the hub counted: `{calls, units, unit, tokens_in, tokens_out, cost, failed, unpriced}`. `session` is null without `since`. `cost` is null when nothing in the span has a price, and is short by the `unpriced` calls, the ones that went through without a price |
| `cost_kind` | what `cost` is: `provider` spend, `api value` (Claude Code: what the turns would cost on the API, covered by the plan), `estimate` (list price) or `credits` |
| `plan_month` | what a flat subscription costs in USD a month, from `usage.claude.plan_month` (empty by default), else null. It is what was really paid where `cost_kind` is `api value` |
| `provider` | the provider's own figures, or null: OpenRouter `{today, week, month, total}` in USD; Fireworks `{today, month, today_tokens, month_tokens, models}` from its bill |
| `balance` | `{label, value, unit}` or null, like OpenRouter's credit left |
| `limits` | `[{label, used, max, unit, fraction, resets_at, note, starts_at, period, steps, pace, rate, renews, derived, overuse}]`: Claude Code's plan windows (`unit` `percent`, read from the claude CLI's own usage report every few minutes, `hub/claudeusage.py`; a window the report leaves null is not listed, and the five hour one is in `watch`) with today's share of the weekly one before it, `Daily` (below), OpenRouter credits, Groq's rate limits as of the last call, Cartesia's plan credits when `usage.cartesia.monthly_credits` is set. `starts_at` and `resets_at` bound the limit's period, `period` names it, `steps` are the fractions the spend watch warns at (null for 75% and 90%), `pace` whether a run-out projection is told, `rate` its use per second when the period cannot give one, `renews` true for credit that tops itself up, which is never `near` and never warned about, `derived` true for a share the hub worked out itself, which never counts in `status` and is never warned about, `overuse` how many of its periods it is overrun by |
| `out` | `{at, origin}` while the service refuses calls for want of credits (Cartesia), else null |
| `history`, `history_unit` | the last 14 days, or `days` of them, oldest first, `[{day, value, calls, cost, tokens, unpriced}]`; `cost` is null on a day nothing had a price |
| `hours` | today by the hour so far, oldest first, `[{at, calls, cost, tokens, unpriced}]`; `at` is the unix time the hour starts, counted from local midnight, and the last one is still running. Name an hour from `at`, never from its place in the list: a day the clocks change has 23 or 25 of them |
| `window` | what the hub counted over `days`, shaped like `today`, else null |
| `models` | this month's model mix, or that of `days`, through the hub, `[{model, calls, units, tokens, cost, unpriced}]` |
| `checked`, `error` | when the provider was last read, and why the last read failed if it did |
| `figure` | where the amount left comes from, or null: `{live, left, unit, since, set, editable}`. `live` is the provider's own number; false is the hub's estimate, `since` when its starting value was set by hand. `editable` says it may be set, which a live figure never allows |
| `setup` | why the real number cannot be read and how to fix it, or null: `{code, message, steps, link}`, below |
| `watch` | limits the hub keeps for its own warnings and does not show, like Claude's five hour window, which still counts in `status` |
| `shown` | what to show for the service over `days`, below, else null |

### Claude's daily limit

Claude reports no daily window, so the hub works one out from the weekly one (hub/dailylimit.py), the
way banditshell's AI limits widget does. Each day gets a seventh of the week and turns over at 05:00
his time. What a day leaves unused is there the next day, and what it overruns is taken from
the days after. `used` is the percent of today's share that is gone, `overuse` how many days' shares
it is over by, and `resets_at` the next 05:00. It counts from the provider's whole percent, the figure
the widget sees. There is no daily limit while the weekly reading or its reset time is missing.
Nothing stops when it is used up, so it is never in `status`, the spend watch or the den's panel.

### What the numbers mean

With `days`, the hub also says what the numbers mean (hub/usageview.py), so every client shows the same
and only draws. The fields above are counts and raw figures; a client that shows usage reads these:

`services[].shown`:

| field | means |
| --- | --- |
| `active` | false for a service with nothing to show over these days. One switched off since still counts what it used. Leave an inactive one out |
| `cost`, `cost_state` | USD over the days. `exact`; `at least`, when some calls had no price or the provider counted more than the hub (its own figure fills in what it can); `unknown`, when it cost something nobody told us, and `cost` is null, never 0; `plan`, a flat subscription; `credits`, plan credits, which are not money. `cost` is null for the last two |
| `counts` | whether its cost is part of `total.cost`. A flat plan's and plan credits' never are |
| `plan_month` | what a flat plan costs a month, null when `usage.claude.plan_month` is not set or it is no plan |
| `tokens`, `calls`, `call_word` | tokens in and out, calls, and what one call of it is (`turn`, `line`, `clip`, `call`) |
| `limits` | `[{label, left, amount, unit, resets_at, starts_at, even, renews, derived, overuse, state}]`. `left` is the share left, 0 to 1, and `state` is `ok`, `near` (a fifth or less left, never for credit that tops itself up) or `out`. `amount` is what is left in `unit`, null for a plan window (`percent`). `even` is the share that would be left at an even pace since the period began. A service that refuses calls for want of credit has 0 left, whatever was counted. A rate limit nothing has touched is left out. A `derived` limit is always `ok`; when `overuse` is over 0 show it as a minus percent, `0.4` as -40% |
| `balance` | `{amount, unit}` when there is credit left that no limit already says, else null |
| `figure`, `setup` | the service's own, above. List a service with a `setup` even when it is not `active` |
| `models` | `[{model, calls, tokens, cost, cost_state}]`, most first. `model` is null for cost no model explains |
| `unplaced` | the part of `cost` that no hour or day of the chart explains |

`total` is `{cost, cost_state, plan_month, plan_unknown, tokens, calls}` over the active services. `plan_month`
is the flat plans beside the cost, never added to it, and `plan_unknown` says one of them has no price set.

`chart` is `{step, start, end, points, unplaced}`: what each `hour` of today (`days=1`) or each `day` used,
never a running total. A point is `{at, cost, tokens, unpriced}`: `at` is when the hour or day starts, `cost` and
`tokens` are `{<service id>: value}` with only what was used, and `unpriced` names the services with a call in it
that has no known cost. `start` and `end` bound the axis; today's hours stop at the one still running.

`POST /v1/usage {"service", "model", "unit", "units", "origin", "ok", "failure", "tokens_in", "tokens_out", "cost"}` records one call made outside
the hub, like the voice at the desk: `service` is one of the ids above, `unit` one of `calls`,
`tokens`, `seconds`, `characters` or `bytes` (Fish Audio, priced at its list price). `cost` is what the provider said the call cost in USD, kept for a call
that went through when the hub has no list price of its own for it. `failure` `"credits"` says the provider refused the call because
the plan ran out, which marks the service out (above) and wakes the spend watch.

Cartesia's month runs from the plan's renewal day, `usage.cartesia.renews_day` (the calendar month
when it is empty), against `usage.cartesia.monthly_credits`. With an admin key in
`usage.cartesia.admin_key` the credits come from Cartesia's own `GET /usage/credits`; without one the
hub counts one credit per character of every line that went through, at the desk, on the phone, in
voice notes and in Milim's voice. While Cartesia is out, the hub and the desk skip it for six hours
at a time: the phone and Telegram get text, the desk falls back to piper when it is installed.

Fish Audio (docs/voice.md) counts UTF-8 bytes, the unit it bills, at the S3 Pro list price. Its limit and
`balance` come from the wallet alone, which the key reads only with Fish's `billing:read` permission.
Without it the card shows no figure and `setup` says how to add it. An empty wallet or a 402 marks it
out, and his voice moves to the next one in `tts.order` (`falls_back: true`).

`usage.fish.credit_start` (USD put in first) still keeps an estimate while the wallet cannot be read,
and `usage.fish.topup_at` and `usage.fish.topup_adds` still say when an account tops itself up and by
how much. The estimate and the key's own spend limit are in `watch`: the spend watch warns from them,
and no client shows them. `usage.openrouter.topup_at` and `usage.openrouter.topup_adds` do the same as
Fish's for OpenRouter, which reports its own credit; its bar is then measured against the last top-up.
All are empty by default. OpenRouter's `GET /credits` needs a management key, which goes in
`usage.openrouter.management_key` when the ordinary key may not read it.

### Setup problems

`setup.code` is `no_key`, `key_refused`, `no_permission` or `unreachable`. `message` is one line,
`steps` what to do about it (empty for an outage) and `link` the provider's page, `{label, url}` or
null. The hub words them (hub/usagesetup.py) and a client only draws them. No part of a key is ever in
them. An outage or a timeout is `unreachable` and keeps the last live figure with its age in `checked`,
also across a restart; it never says a permission is missing.

`POST /v1/usage/check/{service}` reads that provider again at once. 404 for a service that does not exist.

### Setting what is left

Cartesia without its admin key is only an estimate, so what is left can be set by hand.
`PUT /v1/usage/left/cartesia {"value": <number, 0 or more>}` keeps it from now and the estimate goes on
from there until the billing period ends. `DELETE /v1/usage/left/cartesia` goes back to the hub's own
count. Both answer 409 while the figure is live, 404 for a service it cannot be set for and 400 or 422
for a bad value, and need the same token as other settings writes.

The spend watch (hub/parts/spendwatch/spendwatch.py) reads this report every `usage.watch_min` minutes (15) and tells
the owner once per period of a limit when it crosses 75% and 90% (Claude's five hour window only at
90%), when it is used up, and when the pace so far runs it out before it renews (credits that never
renew: within a week), with the projected run-out day. One app message per pass, and one spoken line
at the desk when he is there. `usage.watch` `off` stops it.

The Usage section's panel (module `usage`) shows the same numbers with the block kinds below.

## T3 Code threads

`GET /v1/t3/threads` lists the T3 Code threads Diablo runs: every thread he watches
(`watch_t3_thread`) that is still open or was started in the last 12 hours, newest first, the
ones waiting on the owner at the top. `{"threads": [...], "now": <hub time>}`, each with:

| field | what |
| --- | --- |
| `id`, `env` | the thread id, and the machine it runs on (`sparebox`, `deskbox`, `hubbox`, `lapbox`) |
| `title` | the thread's title in T3 |
| `state` | `working`, `waiting` (an approval or a question for the owner), `finished`, `failed`, `stopped`, or `unknown` when it has never been read. A thread T3 calls waiting while it waits on a background job it awaits or on a child thread, with no request for the owner, is `working` |
| `pending` | how many requests wait on the owner |
| `started`, `finished` | unix times of the latest run; `finished` is null while it runs |
| `pr` | `{number, url, state}` of the newest pull request, or null |
| `open` | a `t3code://threads/<environment>/<thread>` link that opens it in the T3 Code app, or empty |
| `reachable` | false when the machine did not answer the last read; the row keeps what was last known |
| `asked` | the title Diablo gave when he asked to watch it, which may differ from T3's title |

The hub reads each thread at most every 15 seconds, and only while some client holds
`/v1/events`; a change publishes a `t3` event. A call never waits on a slow machine: it
answers with what is known and reads again in the background. A standby hub lists none.

## Desktop releases

`GET /v1/desktop/release` (device token) is how the desktop app learns of a new version while
the repo is private. The hub reads GitHub's releases with its own access (`github_token` in
config.toml, else `GITHUB_TOKEN`, else the logged-in `gh` CLI), so no app carries a GitHub token.
It answers `{"release", "checked", "ok"}`: `release` is the newest published `desktop-vX.Y.Z`
release as `{tag, version, name, notes, url, published, prerelease, assets: [{name, url, size}]}`,
or null when there is none or GitHub cannot be reached. `?pre=true` also counts release
candidates. Answers are cached for an hour, a failed read for five minutes, and a failed read
keeps the last list it had.

## App releases

`GET /v1/app/release` (device token) is how the phone app learns of a new build. It reads the
newest published `app-vX.Y.Z` release of this repo that has an `.apk` asset, with the same GitHub
access, cache and failure rules as the desktop feed, and answers `{"release", "checked", "ok"}`
with `release` as `{tag, version, name, notes, published, apk: {name, size}}` or null, and `changes`,
`[{version, lines}]` newest first: the one-liners under "## What changed" in each release's notes, so a
phone that skipped versions can show them all. Drafts count: GitHub lists a draft only to a token
that may push to the repo and serves its files only through the API, so a release hidden from the
public still reaches the phone through its hub. Only a draft that was published once counts, so a
draft made to stage a build never reaches a phone. The
phone downloads the APK from the hub with `GET /v1/app/apk/<tag>` (device token): the hub fetches
it from GitHub once, keeps only the newest on disk under `~/.local/state/diablo/app-releases/`,
and answers 404 for any tag but the newest, so no phone is ever handed an older build. A release
check starts that fetch in the background. A phone that asks while the APK is still coming from
GitHub shares that one fetch and is sent the bytes as they land, with the full `Content-Length`,
instead of waiting for the whole file: the fetch takes about 20 s on a Raspberry Pi hub and the phone's download
gives up after 10 s without a byte (#349).

## Wake models

The phone listens for "Diablo" and "Milim" with the desk's own wake word models
(hub/parts/phone/wakepack.py). `GET /v1/wake` (device token) answers `{"ready", "files", "words"}`: each file
with its `sha256` and `size`, and each trained name as `{file, threshold, patience}`; `ready` is
true once openWakeWord's two feature models and at least one name are here.
`GET /v1/wake/<file>` hands one file over. `PUT /v1/wake/<file>` (the hub token only) stores one:
the ears send `melspectrogram.onnx`, `embedding_model.onnx` and each `<name>.onnx` with its
`<name>.json` after every training, and `diablo-ears share` sends them by hand. They live under
`~/.local/state/diablo/wake/` on the hub and never in the repo, since they are trained on his voice.

## Tasks

A task card is one piece of work Diablo runs or watches, kept by the hub with no model turn. A
watched T3 thread is a task whose `id` is the thread id, so it matches a row of
`GET /v1/t3/threads`; hub/parts/t3/watch.py and hub/parts/t3/t3threads.py keep it up to date from the thread. Other
work is a card Diablo keeps with the `update_task` tool.

`GET /v1/tasks` answers `{"tasks": [...], "now": <hub time>}`: every `waiting` task with an `ask`,
every other `queued`, `working` or `waiting` task touched in the last 48 hours, every `failed` task not yet seen from the last 7
days, and the rest that finished in the last 12 hours. Waiting first, then failed, working,
queued, then the finished ones newest first, at most 50. `?state=working,waiting` keeps only
those states; `?since=<unix time>` moves the 12 hour window. Finished tasks older than 30 days are
deleted.

| field | what |
| --- | --- |
| `id` | the T3 thread id, or `task-<hex>` for a card made with `update_task`. It can hold colons |
| `title` | a few words naming the work |
| `kind` | `self_improvement` (work on Diablo himself, the repo in `DIABLO_OWN_REPO`, else `DIABLO_REPO`) or `partner` (the owner's other projects, or anything he asked for) |
| `machine` | where it runs: `deskbox`, `sparebox`, `hubbox`, `lapbox`, or empty |
| `state` | `queued`, `working`, `waiting` (an approval or a question for the owner), `done` or `failed`. A stopped T3 run is `done` with the step `Stopped` |
| `step` | the current step in one line of at most 120 characters, or empty |
| `started_at`, `finished_at` | unix times; `finished_at` is null until `done` or `failed` |
| `seen_at` | when a client marked it seen, null until then and again after the next state change |
| `updated_at` | when any field last changed |
| `links` | `{pr, pr_number, pr_state, issue, thread}`, every key present: empty strings or null when there is none. `thread` is a `t3code://` link that opens the thread in the T3 Code app |
| `result` | the outcome in one line, mostly for partner work, or empty |
| `source` | `t3:<thread id>` for a watched thread, `tool` for an `update_task` card |
| `ask` | on a `waiting` card, what it waits on the owner for, else null: `{kind, id, header, question, options, multi, more}`. `kind` is `question` or `approval`; `id` is the T3 request id, or empty; `options` holds up to four `{label, description, recommended}`, at most one recommended; `more` counts the questions waiting behind this one, so a client shows them one at a time. An approval has no options: it is answered in T3 |

`POST /v1/tasks/{id}/dismiss` lets a waiting card go with a tap, with no message and no turn, and answers
`{"task": ...}`. A held thread is settled in T3 the way Let it go does, any other card is done. 404 for an
unknown card, 409 when it no longer waits or only T3 can answer it, 423 from a locked desktop. An `ask`
option that does this carries `"dismiss": true`.

`POST /v1/tasks/{id}/seen` marks a card seen, which also moves `updated_at`, and answers `{"task": ...}`, or 404. Marking a card that is already seen changes nothing and sends no event. `POST /v1/tasks`
creates or updates a card with any of the fields above plus `id`; it takes the hub token only, and
is how the MCP server's `update_task` and `watch_t3_thread` reach the hub so the event goes out at
once.

A finished self-improvement thread only updates its card: Diablo gets a turn, and the app a
message, only when a watched thread waits on the owner, fails, or is partner work that finished.

The hub carries every watched thread to its end, merged and settled (hub/parts/t3/t3settle.py). It asks
GitHub about an open pull request itself, so a thread that stopped, or waits on a pull request watch
that never fires, is messaged once the checks have failed, the branch conflicts, or it is green and
unmerged: three times at most, then it asks. When only
the owner can say how it ends, the thread's card goes back to `waiting` with the hub's own question in
`ask`: merge the pull request, try a red or conflicting one again, resume a failed or stopped run, finish work that stayed undone for a
week, or keep checking a machine that stopped answering, each with `Let it go` beside it. Its `id`
starts with `finish-`, and a new id means it is asked anew. The apps answer it as they answer any
card, with a line in the main conversation (`About "<title>": <label>`); the hub recognises the tap,
carries it to the thread and replies with backend `t3`, with no model turn. Anything else he says
about it goes to Diablo. These cards stay until he answers or the thread moves on by itself.

A waiting card never outlives its reason. A T3 card follows its thread while the watch is open and
goes back to working, done, failed or `Stopped` the poll after the thread does. After every poll
the hub finishes a waiting T3 card whose watch has closed, and a waiting card with no `ask` that
has not changed for `tasks.waiting_bare_s` seconds (default 3600) is done with the step
`Expired: nothing was asked`; an `update_task` card whose question has gone unanswered for 12
hours is done with `Expired: no answer came`. A T3 card with an open request stays while its watch
does, and one with the hub's own question stays until it is answered. They finish at that moment, so `list_tasks` still reports them for 12
hours, and the hub logs each one. `update_task` refuses `waiting` without a question and two to four
options, and a question on any other state; a question with no state makes the card waiting.

## Memory

His facts, and how sure he is of each, all worked out on the hub (hub/memory.py), so every client
shows the same groups and words. A fact is in one stage:

| stage | label | when |
| --- | --- | --- |
| `mentioned` | Mentioned once | the memory pass heard it once: a guess |
| `learned` | Learned | heard twice or more |
| `confirmed` | Confirmed | he was told outright: `save_fact` in a turn, `POST /v1/facts`, confirmed or edited |
| `let_go` | Let go | archived with a `reason`, kept so it can be brought back, never in his turns, `recall_facts` or the facts block |

A reason is `replaced` (the memory pass wrote a newer version, `replaced_by` names it), `stale`
(no longer true) or `contradicted` (never true). A fact the memory pass hears again after it was
let go stays let go: only a person brings one back.

A fact as the API sends it: `{id, text, tags, stage, stage_label, about, heard, told, ts, edited,
let_go, reason, reason_label, replaced_by, sources}`. `about` is how he came to hold it in a few
words ("Heard 3 times", "You told me", "Never true") for a client to show beside the date; `ts`
is when it was last written and `let_go` when it was let go; `sources` are the ids of up to eight
messages it was heard in, newest last. Facts from before the hub kept these marks count as
confirmed unless the memory pass tagged them `learned`.

- `GET /v1/memory?q=&limit=500` answers the memory page: `{q, total, counts, groups, reasons}`.
  `groups` holds every stage in the order above as `{stage, label, count, facts}`, newest first
  (let go ones by when they were let go); `limit` caps each stage's `facts`, and `count` counts
  every match in it. `total` counts every kept
  fact and `counts` every stage, whatever the search. `reasons` are the ones a person picks,
  `[{id, label}]` for `stale` and `contradicted`. `q` matches the text and the tags, with `%`,
  `_` and `\` as plain characters.
- `GET /v1/memory/export` answers `{markdown, filename, count}`: everything under a heading per
  stage.
- `GET /v1/facts?q=&limit=20&scope=kept` lists facts newest first, `scope` `kept`, `let_go` or
  `all`, with `counts`. `POST /v1/facts {text, tags, told?, source?}` stores a fact and answers
  `{id}`. Told outright (the default, unless `tags` holds `learned`), the same text already stored
  becomes confirmed instead of a second copy. Tagged `learned` (the voice loop's own guesses), it
  is heard again when kept, left alone when let go, or a new guess. `source` is the message it
  came from.
- `GET /v1/facts/{id}` answers `{fact, reasons}`, where `fact.sources` are the messages resolved,
  newest first: `{id, ts, role, who, channel, channel_label, section, text}`. `section` is where
  a client can open the line (the main conversation is `diablo`), null for a line in an old web
  chat. `replacement` is `{id, text}` of the fact that replaced it, and `replaces` lists the ones
  it replaced.
- `PATCH /v1/facts/{id} {text, tags?}` rewrites it; the owner wrote it, so it is confirmed.
- `POST /v1/facts/{id}/forget {reason}` lets it go, `POST /v1/facts/{id}/restore` brings it back,
  `POST /v1/facts/{id}/confirm` marks it confirmed (and back from let go). Each answers `{fact}`,
  404 for an unknown id, 400 for an empty text or another reason.

The brain reaches the same store through its tools: `recall_facts` answers `[id] text (stage)`,
`forget_fact {id, reason}` and `confirm_fact {id}` change one, and `save_fact` records the message
of the turn it ran in as the source. The MCP server writes through these routes, so the apps hear
of the change at once, and straight to the database only when the hub does not answer.

## Offline snapshot

`GET /v1/offline?persona=&chars=24000&host=` answers the machine token only (a paired device gets
403): what a box needs to be him while the hub cannot be reached (hub/offline.py). The answer is
`{version, made, persona, name, facts, skills, chars, prompt, local}`. `prompt` is the whole of him
for a chat while the hub is away: the opening and his character from the charter, the owner's words
from the Character page, PERSONA.md, an offline note naming `host`, the facts the persona reads
(confirmed first, then the newest), the rolling conversation and his skills by name, held to
`chars` by dropping the oldest facts, then the skills, then the conversation. `facts` counts the
facts that made it in. `local` is the same without the offline note, the
conversation and the skills, for work that stays on one box. A fact or a conversation line that
looks like a secret (a password, a pin code, a key, a token, a long random string) never goes in
either.
`diablo-core sync` fetches it and keeps it on the box (docs/local-brain.md).

## Block kinds

Panels and replies use the same blocks, JSON objects told apart by `kind`. A client skips a kind
it does not know, so adding a kind never breaks an older client.

| kind | fields | shows |
| --- | --- | --- |
| `sets` | `title, gap_min, current, last, today, sets_today, recent, defaults, library` | the Workout room's logger, drawn by `app/` only (other clients skip it). `current` is the open session or null, `{id, exercise, name, timed, sets: [reps], at, open, suggest}`; `today` holds today's sessions newest first in the same shape; `last` is `{exercise, name, did, timed}` for the exercise logged last anywhere; `recent`, `defaults` and `library` are `[{id, name, group, timed}]`, the library also with `aliases` for search. A log posts `POST /v1/act` with module `workout` and action `set` (`{exercise?, did}`), `sets` (`{exercise?, reps: [n, ...]}`) or `close` (`{}`); an exercise left out goes on the open session, then the last one logged |
| `groceries` | `title, need, got, home, often` | the Groceries room's list, drawn by `app/` only (other clients show the `list` blocks beside it). `need` is what is to buy, `got` what he ticked in the shop, `home` what is bought and not yet used, each `[{id, name}]`; `often` is `[{name, times}]`, what he bought at least twice in 120 days and is not on the list, leaving out what he threw out at least twice and more often than he used it. A tap posts `POST /v1/act` with module `groceries` and action `add` (`{name}`), `bought`, `unbought`, `remove`, `used` or `tossed` (`{id}`), or `clear` (`{}`, every ticked row goes home) |
| `taste` | `title, owner, stances, categories, people: [{person, key, own, groups: [{category, entries: [{id, item, context, stance, note, certainty, aspiration, source, updated}]}]}]` | the Taste room's profile, drawn by `app/` only (other clients show the `list` blocks beside it, one per person). `own` marks the owner's own entries. `stance` is `love`, `like`, `neutral`, `dislike`, `hate` or `avoid`; `certainty` `high`, `medium` (guessed) or `low` (second hand); `aspiration` `toward`, `away` or empty. A tap posts `POST /v1/act` with module `taste` and action `add` (`{item, stance, category?, person?, context?, note?, aspiration?}`), `update` (`{id, ...}` the fields to change, `aspiration` `none` clears it) or `remove` (`{id}`) |
| `calendar` | `title, today, kinds: {id: name}, entries: [{id, kind, title, day, until, at, ref, note, unconfirmed}], study: {plans: [{id, name, real, degree, note, totals, warnings, terms: [{key, name, number, first, last, now, ects, courses}], loose, owed, optional}]}` | the Calendar room, drawn by `app/` only (other clients show the `list` blocks beside it). Days are `YYYY-MM-DD`, `until` and `at` (`HH:MM`) empty when there is none. `plans` holds the real plan first (`id` 0) and then every what-if; `loose` are results with no term noted, `owed` what still needs a term, `optional` electives. A course is `{key, code, name, ects, runs, state, term, period, grade, tries, optional, unconfirmed, note, warning}`, `state` one of `passed`, `failed`, `enrolled`, `planned`, `unplaced`. It takes no taps. The sums are explained in docs/calendar.md |
| `goal` | `title, value, max, caption?, icon?, badges: [{icon, label}], updated?: {age, at, every}, stale?` | the section's main number as a ring, with short facts beside it |
| `stats` | `items: [{label, value, unit?, icon?, open?}]`, `title?`, `caption?` | a row of number tiles; `open` names a module whose section a tap opens |
| `progress` | `label, value, max, caption?, icon?` | one bar towards a goal |
| `muscles` | `title, caption?, groups: [{name, items: [{label, work, stretch}]}]` | worked and stretched per muscle, 0 to 1, grouped by body area |
| `bars` | `title, caption?, icon?, labels, series: [{name, color?, values}], stacked?` | a bar chart, stacked when asked; clients may colour series from their theme. Optional `dates` (one ISO date per label), `unit` (a singular noun for tooltips), `empty` (the line for a chart with nothing in it) and `series[].tone` (`accent`, `ok`, `warn` or `ink`, a role in the client's palette) |
| `list` | `title, icon?, caption?, link?, empty?, hint?, items: [{title, detail?, trailing?, date?, lines?, groups?, actions?: [{label, danger?, act}], url?, subject?, summary?, category?, important?, facts?: [{label, value}], reply?}]` | rows. A row with `url` or `facts` expands in place on a click and opens `url` only from its Open button; the rest fill the composer. `facts` are the key lines shown when expanded, `reply` the composer text for a reply draft. Mail rows carry them all. `actions` are buttons on the row, each an `act` body, and `danger` asks the client to confirm first; reminder rows carry `Cancel`. `empty` is the title to show when `items` is empty, instead of a placeholder row, and `hint` the line under it. Only the desktop's reminders card draws `actions` and `empty` so far. `link` (`days` or `queue`) asks for the Workout day layout, whose rows light the same day in a `bars` block through `date` |
| `lamps` | `title?, lamps: [{id, name, on, level, color?, ct?, caps}]` | lamp switches with a level slider; a tap acts with `lights` `toggle` or `level`. `ct` is the current white in kelvin, or null. `caps` is `{color: bool, ct: [min_kelvin, max_kelvin] \| null}`: show a colour picker only when `color` is true and a warm to cool slider only when `ct` is set. `reachable` is false when the bridge lists the lamp but cannot reach it; show it as unreachable and do not offer changes |
| `scenes` | `title, items: [{id, name, colors?: ["#rrggbb"]}]` | the room's Hue scenes as chips, `colors` as the swatch when the bridge lists them; a tap acts with `lights` `scene` and `{id}` |
| `devices` | `title, items: [{name, kind, online, never_seen?, how, last_seen, os}]` | every device on the tailnet. `kind` is `phone`, `desktop`, `server`, `laptop` or `other`; `how` is `home network`, `direct` or `relayed` while online and empty otherwise; `last_seen` is plain words (`now`, `3 h ago`, `yesterday`, `not seen yet`) and `never_seen` is true when the tailnet has no time at all for an offline device |
| `machines` | `title, items: [{name, online, uptime, load, cpus, mem_used, mem_total, disk_used_pct, warnings}]` | how each box in the fleet is doing. `uptime` is text and empty when offline, `load` is the one minute load or null, memory is in GB, `disk_used_pct` is 0 to 100 or null when the box is offline, `warnings` are short sentences to show beside the machine (disk at 85% or more, unreachable for over a day) |
| `actions` | `items: [{label, icon?, say?, send?, act?}]` | buttons. `say` sends that text to the chat, or only fills the composer when `send` is false. `act` is a `POST /v1/act` body. The phone gathers a section's actions into one row of chips |
| `notice` | `text, title?, tone?, retry?, setup?` | a line for missing data. `tone` `fail` means a source is down: draw it as a failure. `retry` offers a Try again button that posts `POST /v1/act` with this block's `module` and the action `retry`, which makes the module forget what it cached and read its source again. `setup` means nothing is configured yet, so there is nothing to retry. `title` names the card the notice stands in for. With `state` (`waiting`, `unreadable` or `quiet`) a client with room draws `title` and `text` as an empty state with Diablo, and `retry` becomes its Check again button |
| `asks` | `title, empty, items: [{id, title, detail, from, status, note, when, actions: [{label, primary, act}]}]` | requests from another agent, or replies that wait for a word, each with its own buttons; `empty` is the line to show when there are none. Button labels are verbs (Allow, Deny, Send it, Do not send, Let it continue, Stop it, Always allow this) and never carry the request id; `id` is for the tap's args only |
| `thread` | `title, us, them, empty, items: [{side: us\|them, who, subject, text, when, auto?}]` | the mail between Diablo and another agent as a conversation, oldest first |
| `readout`, `code`, `table`, `lights`, `git`, `artifact`, `converter` | see hub/agent.py `emit_object` | objects the brain shows in a reply. `code` may carry `lang`, and `question` when it is the whole of a command he is asked about. An `artifact` with an `artifact` field is one he keeps (docs/artifacts.md): that field is its id, `n` its version and `type` its kind; a `video` has `file`, an id for `GET /v1/files/{id}`; without it, it is a build |
| `places` | `title?, origin?: {lat, lon, label?}, places: [{name, lat?, lon?, address?, kind_label?, note?, price?, hours?, url?, maps_url, distance_m?, walk_min?}]` | where to go, drawn as one map with a card per place, tied together (hub/places.py). The brain gives `name` and, for a pin, `lat` and `lon`; `note` is one line on why it fits, `price` a rough cost, `hours` how long it is open, `url` the place's own https page. `origin` is where he is or where he asked about: the map draws a you are here pin and the hub fills `distance_m` and `walk_min` (a walk at 80 m a minute with a quarter added for corners). The hub always adds `maps_url`, a Google Maps search link (name and address, else coordinates, else name). At most 12 places, a place without a name is dropped, and an object with none left is refused. Older objects with only `name, lat, lon, address, kind_label` still draw, the clients making the link themselves. Clients draw numbered pins on dark map tiles and a card per place, a carousel under the map when narrow and a list beside it when wide; Telegram gets the same as one text message with a link per place (`hub/places.py text_html`) |
| `flight` | `airline?, booking?, passengers?, status?, legs: [{flight?, airline?, date?, from: {code, city?, terminal?, gate?}, to: {code, city?, terminal?, gate?}, depart?, depart_tz?, arrive?, arrive_tz?, arrive_date?, duration?, seat?, status?, was_depart?, was_arrive?}], notices?: [{title?, text?, tone, deadline?, options?: [{label, url?, say?}]}]` | a booking drawn as a boarding pass, one card for every leg. `status` is `on_time`, `changed`, `delayed` or `cancelled`; the booking's status is the worst of its own and its legs', so a cancelled leg never sits under an on time chip. Codes are IATA, times local `HH:MM`, dates `YYYY-MM-DD`. An option's `url` (https only) opens a page; without one a tap sends the label to the chat, which `say` repeats. hub/flights.py checks and tidies it |
| `mail` | `id, from, address, subject, summary, account, url, unread, due?, due_words?, due_state?, note?, code?` | a mail he was told about, sent by the hub's mail push and the still unread reminder (hub/parts/mail/mailbox.py `mail_object`), never by `emit_object`. `unread` is true on the reminder; `due` is epoch seconds, `due_words` how it reads in his time and `due_state` `past`, `soon` or `later`; `note` says where it landed, like Gmail put this in Spam; `code` is a sign-in code. `url` (https) opens it in Gmail. The message's text is the same mail as one plain line, for the notification and the history; the app draws the card instead of that line |
| `diff` | `title?, diff` | a unified diff as `git diff` prints it, drawn with added and removed lines |
| `image` | `title?, caption?, file \| url`, and with `file` also `name, size, media_type` | a picture. `file` is an id for `GET /v1/files/{id}`: a picture the brain named by its path on the hub host is copied into the file store when the reply is kept, so every client can fetch it. `url` is an http or https address. One he made has `artifact` and `n`, its id and version |
| `question` | `id, header, question, options: [{label, description}], recommended, multi, allow_text, harmless, state, answer?, approval?, created, expires` | a question Diablo asked with choices, see Questions. A client that cannot answer by tap shows the options numbered and says that replying with the number answers |
| `html` | `title, html, height?` | a whole web page the brain wrote, drawn sandboxed: no script in it runs and it loads nothing from the network. `html` is a full document or a fragment, at most 512 KB of UTF-8; the hub refuses a bigger one with a tool error and never stores it. `height` is a hint in pixels for the inline view, 1 to 4000. Clients that cannot sandbox it show the title with Open in browser and Save. |

`icon` values are names, not images: `flame`, `dumbbell`, `run`, `lightbulb`, `lamp`, `home`, `alarm`,
`calendar`, `done`, `add`, `insights`, `trend`, `clock`, `off`, `dim`, `bright`, `cosy`, `mail` and more in
the phone's `ui/Icons.kt`. A client shows a neutral mark for a name it does not know.

## Adding a feature

A feature is a part in `hub/parts/` (docs/components.md). Its panel and actions are a module
of it (the docstring in `hub/modules/__init__.py` says what one holds). The part declares it as a `Module` and lists its id in a section's `panels`, and every client shows it with no client release, as long as it sticks to the kinds above.
