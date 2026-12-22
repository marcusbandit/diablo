# Streamer mode

While the owner streams or records his desktop, viewers see his screen and hear his speakers. Streamer
mode keeps everything personal off that desk. It lives in hub/streamer.py; the OBS watch on the desk
is voice/onair.py.

## When it is on

The mode is `auto`, `on` or `off`, kept in `~/.local/state/diablo/streamer.json` on the hub.

- `auto`, the default: on while OBS on the desk streams, records or runs its virtual camera. The
  ears ask OBS over obs-websocket every 3 s, with the password from OBS's own config, and report to
  `POST /v1/streamer/obs` on every change and every 30 s, each box for itself: the mode is on while
  any box's OBS is live. An open OBS that cannot be asked counts
  as live. A live report that goes quiet keeps the mode on for six hours; only a fresh report that
  OBS stopped ends it.
- `on`: on until he turns it off.
- `off`: off, even while OBS is live.

Diablo sets it with the `streamer_mode` tool when the owner says he is going live or asks for it. A
voice in the room may turn it on, never off or back to auto: a stream's text to speech alert plays
through the speakers the microphone hears. Turning it off takes a typed message (phone, Telegram,
the desktop app) or `POST /v1/streamer {"mode": "off"}`. `GET /v1/streamer` shows the state, and
every change is published as a `streamer` event and logged to `streamer.jsonl`.

The spoken lines the ears report as heard carry the scrubbed words; hub/heard.py matches them back
to the stored reply (`streamer.restore`) before it marks the place.

## What it does

Only the desk is on stream. His phone, the watch and Telegram are untouched, and the stored
conversation keeps every word.

- Words: every line the ears speak and the reply, objects and visuals of a turn from the desk
  (`to_desk` in hub/server.py), the spoken sum-up, and the history, questions, needs, tasks and
  screen items the desk reads (`for_desk`) pass through `streamer.scrub`. It replaces with the word
  "hidden" every private detail hub/private.py knows (addresses, phone numbers, mail addresses,
  his full name, locations, secrets, the box's own values) and the same shapes when it does not know
  them: mail addresses, phone numbers, street addresses, coordinates, tailnet and LAN addresses,
  home paths, keys and card numbers.
- Cards: every event on the desk's `/v1/events` stream goes through `scrub_event`. Mail, parcel and
  reminder cards never show there; every other event is scrubbed, except his own live words, which
  the stream heard already. Other subscribers, his phone among them, get every event in full, and the
  screen store keeps the full card. Places, maps and flights are dropped from replies.
- The desk's readers: `/v1/messages` and `/v1/facts` are scrubbed for the machines too, so a pool
  worker that reads facts while he is live sees "hidden" in place of his details.
- Tools: on a turn from the desk, the tools that read his private life are refused
  (those a part marks `private`, hub/tools.py: mail, health, calendar, meals, purchases, his taste, workouts, reminders, stored
  facts, where he and his phone are, phone commands, the room camera, parcels, the vault, old chats,
  shell commands on any box, and `emit_object` for places; plus the session's own Bash, Read, Grep
  and Glob), in the MCP server, the api agent and a Claude PreToolUse hook. Diablo then offers to send it to his phone with notify.
- The turn: a turn from the desk carries a `[streamer mode: ...]` line telling the brain he is live
  and what not to say.
- Unasked speech: `proactive.desk_call` holds every say, tell and ask while the mode is on, and the
  mail news, check-ins, due reminders and offers count it as a reason the desk is not free, so those
  reach his phone instead.
