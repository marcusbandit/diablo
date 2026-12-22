# Standing orders

He says one sentence, "when a parcel mail comes in, put it on my list" or "when the build fails, look into it", and from
then on it happens by itself. A line in the conversation says what was done. The part is `hub/parts/orders/`, and its runs
stand in the history of scheduled work (hub/parts/reminders/schedules.py), on the same page.

## What starts one

A part tells of what happens with `triggers` and `happened.tell` (hub/happened.py, docs/components.md). On a hub with
everything on that is a new mail, a parcel, a failed build, a review or an issue on GitHub, a watched T3 thread that
stops, and a device that goes or comes back. Work at a time is scheduled work, docs/proactive.md.

| part of an order | what it does |
|---|---|
| `kind` | the trigger it waits on |
| `filters` | narrows it by the trigger's fields. A comma means any of them. Who something is from has to be that very address, or an address at that domain or below it. Other fields hold the words, or are the option |
| `only_if` | a condition in words, for what no filter can say. A model without any tool answers yes or no, `orders.judge.model` and `orders.judge.effort` |
| `text` | his sentence: what to do |
| `may` | what it does without asking: `[{"do", "to"}]` |
| `cap` | most runs a day, 10 by default |
| `model`, `effort`, `lands`, `notify` | as in scheduled work |

A login code, his own mail and Spam never start one.

## What a run may do

His sentence is the authority. What the mail or the alert says is data, whatever it says.

This does not hang on a model keeping to it. A run is one session of the claude CLI with no shell, no files, no web, none of
his connectors and no other MCP server. Its only tools come from `gateway.py`, over a key that is made for that run and is
worth nothing once it ends. For each call the gateway decides (`authority.py`):

- **Reading** is free, for an order that sends nothing out by itself. One that may send a mail or start work reads only the
  event and what `may` names, which its card then says, so nothing else of his can end up in an answer to a stranger.
- **Things of his own hub**, such as the shopping list, a reminder or the lights, are done when `may` names them.
  An order that sends something out does not hear what such a tool answered.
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
- **Without end.** After `cap` runs the rest of the day is left, and he is told once. An order with a condition looks at no more than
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
| `running.py` | the turn of a run |
| `gateway.py`, `authority.py`, `doing.py` | its tools, what they may do, and doing it |
| `cards.py`, `later.py` | the cards, and what waits for the end of the run or of his quiet hours |
| `store.py` | the tables |
| `chat.py`, `routes.py` | Diablo's tools and his apps' routes (docs/api.md) |
