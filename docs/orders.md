# Standing orders

He says one sentence, "when a parcel mail comes in, put it on my list" or "when the build fails, look into it", and from
then on it happens by itself. A line in the conversation says what was done. The part is `hub/parts/orders/`, and its runs
stand in the history of scheduled work (hub/parts/reminders/schedules.py), on the same page.

## What starts one

A part tells of what happens with `triggers` and `happened.tell` (hub/happened.py, docs/components.md). On a hub with
everything on that is a new mail, a parcel, a failed build, a review or an issue on GitHub, a watched T3 thread that
stops, a device that goes or comes back, something new in a connection, and a call of a web address. Work at a time is scheduled work, docs/proactive.md.

| part of an order | what it does |
|---|---|
| `kind` | the trigger it waits on |
| `filters` | narrows it by the trigger's fields. A comma means any of them. Who something is from has to be that very address, or an address at that domain or below it. Other fields hold the words, or are the option |
| `only_if` | a condition in words, for what no filter can say. A model without any tool answers yes or no, `orders.judge.model` and `orders.judge.effort` |
| `text` | his sentence: what to do |
| `may` | what it does without asking: `[{"do", "to"}]` |
| `cap` | most runs a day, 10 by default |
| `model`, `effort`, `lands`, `notify` | as in scheduled work |
| `look` | for `connection.poll` alone: which tool of a connection, with what, how often |

A login code, his own mail and Spam never start one.

### Something new in a connection

`connection.poll` calls a tool of one of his connections (docs/connections.md) every so often and starts on each thing it did not
list before. No model is called until something is new. `look` is

    {"tool": "calendar-list_events", "arguments": {"calendar": "work"}, "every": 15, "key": "", "changed": false}

- Only a tool he always allows is called, and that is checked again before every call. A key of his never leaves the connection.
- `every` is from 5 minutes to a day, and two checks are never closer than 5 minutes, whatever he changes. The checks of a day are counted against what that makes of a day, so an edit, a pause or a
  restart adds none. The page shows both numbers.
- The first look only learns what is there, and so does the first after a pause, with another tool, inputs or `key`, or on another server
  of that name, or when no look worked for 30 days. A lone object without an id and plain words may be an error, so they count from the second look in a row,
  and one that says it is an error (`error`, `status: error`, "try again later") is a check that failed.
- An answer of another form than before, such as words where a list was, is a check that failed. Nothing starts, and what came meanwhile starts with the next list.
- `finding.py` finds the list in the answer: structured, JSON as text, or points in words; more than 5000 things are too many. A thing is told from the others by `key`, a field of
  it or names with dots between them, else by its id, number or link, else by all of it. With `changed` a thing that reads differently
  starts it too, each time, and so does a lone object without an id, such as the state of a door. One that was away for about a month may be new again, or 90 days when it started the order before.
- One look starts at most 50; the rest come with the next. The order's `cap` counts as always.
- While a check fails it looks up to four times less often. After three in a row he is told in the conversation, once a day, and the page says why.
- What a connection lists has no proven sender, so work in a project always asks first here.

A server that can tell of a change by itself (`resources/subscribe`) is looked at the same way: the hub keeps no line open to a server.

### A call of a web address

`web.hook` starts on a call of an address he made on the Schedules page (`hooks.py`). A program sends `POST /h/<secret>` with JSON, a
form or plain words, and hears `{"ok": true}` at once; the run comes after.

- The hub is on his own network, so what can call an address is his: Home Assistant, a script, an app on one of his devices. A service on
  the internet cannot reach it, and nothing here opens the hub to it. The page says so.
- The secret in the address is all a call needs. It stands with the keys of his connections, in a file no setting, backup or standby has. The
  table holds only its print, and the log of requests shows `/h/...`. Only a device that counts as his can make an address, copy it, test it or delete it.
- With a signature key a call has to carry the HMAC-SHA256 of its body, as Gitea, Forgejo, Grafana and GitHub send it: `X-Hub-Signature-256`, `X-Gitea-Signature`,
  `X-Forgejo-Signature`, `X-Grafana-Alerting-Signature`, `X-Signature-256` or `X-Signature`. A call without a good one gets a 401 and starts nothing.
  Nothing but the body is signed, so a body that came before with a good signature starts the order again as a call nobody vouches for. The hub
  remembers a print of each signed body for good, for every address with that key.
- A body has at most 64 KB and ten seconds. An address takes 30 calls a minute and reads 30 at once, and someone who guesses an address gets 20 a minute.
  At a signed address a call without a good signature does not count, and signed bodies that came before count apart, so neither keeps a new one out.
- A call with a number of its own (`X-Gitea-Delivery`, `X-GitHub-Delivery`, `Idempotency-Key` and the like) counts once. Without one, the same body within ten
  seconds is the same call.
- What was sent is data, like a mail. Work in a project starts by itself only when the order names the address, the call was signed and its body is new.

## What a run may do

His sentence is the authority. What the mail or the alert says is data, whatever it says.

This does not hang on a model keeping to it. A run is one session of the claude CLI with no shell, no files, no web, none of
his connectors and no other MCP server. Its only tools come from `gateway.py`, over a key that is made for that run and is
worth nothing once it ends. For each call the gateway decides (`authority.py`):

- **Reading** is free, for an order that sends nothing out by itself. One that may send a mail or start work reads only the
  event and what `may` names, which its card then says, so nothing else of his can end up in an answer to a stranger.
- **Things of his own hub**, such as the shopping list, a reminder or the lights, are done when `may` names them.
  An order that sends something out does not hear what such a tool answered.
- **A phone call and a seat in an online meeting** are fixed down to the last word on the card of the order, and his own sentence has to name
  the person and the reason, or the meeting. A run has nothing to fill in, so what set it off never gets into them (docs/calls.md, docs/meetings.md).
  What sets one off has to be an event nobody else can write, or a filter says whose word counts and that sender is proven. An event in his calendar
  proves nothing about who made it, so only one he made himself sets off a call, and never a change, since nothing says who made that. An order that could never pass this is refused when it is made. What did not
  come of a call or a meeting the hub tells him itself in the conversation, whatever the run says and wherever its answers go. When the hub restarted between writing a call down and
  making it, he hears that nobody can tell, and it is not tried again. Something of more than a day ago sets off neither, unless he tries the order by hand.
  Any edit but the name, the model or where the answer goes drops the call that waits and the seat that was taken, and he is told.
- **What others see**, a mail or work in a project, goes only to whom `may` names, once in each run. `sender` is the address
  the mail came from, and only when the mail's sender was checked and the answer goes to that very address. Work starts only for
  an event nobody else can write, or when a filter says whose word counts and that sender is proven. The thread is given his
  sentence, and the event as data.
  A mail with a key, a card number or a login code in it is held for him, whoever it goes to.
- **Everything else** is not done. It is held, and a card asks him with all of it on it, at most three from one run. The hub then
  does exactly what the card shows, once. An edit of what the order is about takes its cards
  down. Buying, paying, a shell and changing what Diablo remembers are never offered.

What the order names is done also after the run read a mail, since the order is his word. The line a run leaves in the conversation,
and what `order_change` reads of runs, mark the turn that sees it as holding somebody else's words (hub/outside.py), unless only this hub
could tell what happened.

The card or the form that makes an order lists what it may do. When that sends something out or starts work, only a device
that counts as his can say yes, change it or let it run again: the hub's own token, which the brain can reach, gets a 403.

## What never happens

- **Twice.** A run is named by the order and the event's key, so an event told again starts nothing, also after a restart or on
  the hub that takes over. What a run does is written down before it is done; one that a restart cut off is taken up once and
  told what is done already. A run that did anything is not tried again after an outage.
- **In a circle.** An order leaves out the thread an order started and the mail an order sent. Something on the same thing it
  acted on in the last six hours, or whose work is still going, is left with a line in the history.
- **Without end.** After `cap` runs the rest of the day is left, and he is told once. An order that may call has one call a day instead: a run in which
  nobody was called uses up nothing, a call that waits counts, and there are at most ten runs. Its mail and its work go out once a day too. An order with a condition looks at no more than
  200 things a day.
- **At night.** A card and a ring of the phone wait until his quiet hours are over (`mail.quiet_hours`, else `proactive.night`). The
  line in the conversation makes no sound.

Until he makes an order, mail is told of and sorted as before; an order comes on top and changes none of it.

## By talking

`order_add` puts up a card with the whole order, and nothing stands before his yes. `order_change` lists, pauses, resumes,
deletes, tries and edits. An edit is a card too. Neither works in a turn that a mail or an order started. Try runs an order now,
for real, on the newest thing it fits.

## Files

| file | what it holds |
|---|---|
| `orders.py` | makes, changes and lists them |
| `taking.py` | an event comes in: which orders start |
| `polling.py`, `finding.py` | the looks at connections, and the single things in an answer |
| `hooks.py`, `hookroutes.py` | the web addresses, and the calls that come in |
| `running.py` | the turn of a run |
| `gateway.py`, `authority.py`, `doing.py` | its tools, what they may do, and doing it |
| `cards.py`, `later.py` | the cards, and what waits for the end of the run or of his quiet hours |
| `store.py` | the tables |
| `chat.py`, `routes.py` | Diablo's tools and his apps' routes (docs/api.md) |
