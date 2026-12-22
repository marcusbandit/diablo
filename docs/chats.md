# Chat apps

Diablo answers in the chat apps the owner already has. It is the one conversation he has everywhere: a line in Slack goes on
with what was said at the desk, and the web app shows it with where it came from.

| App | How the hub reaches it | Buttons |
|---|---|---|
| Telegram | a bot, long polling | yes |
| Slack | an app of his own in his own workspace, socket mode | yes |
| Discord | a bot of his own, the gateway | yes |
| WhatsApp | a linked device of a number of his | no |
| Signal | a linked device of a number of his | no |

The hub opens every line itself, so nothing of it is open to the outside. Each app is a part of its own that can be left out.

## Who is answered

Only the owner. The Chat apps page makes a code of eight characters, he sends it to the bot, and the account it came from is his
from then on, by its id in that app. A code is good for ten minutes and one use, and five wrong ones end it. Anyone else gets
silence, whatever they write, and nothing of it is kept.

In a channel other people read, Diablo answers only when the owner names him. What he says there goes through the same scrub as a
stream (docs/streamer.md), his questions, pictures, artifacts and what a command
says go to the owner's own chat, and nothing said there answers one.

Only a device that counts as his may set an app up, make a code or disconnect it. The hub's own token, which a session can reach,
may not, nor a device he has not approved yet.

## What goes where

- Pictures, files and voice notes go both ways. A voice note is answered with one.
- A question has the app's buttons, or numbers to reply with in an app that has none. It changes when it is answered anywhere.
- A question that spends money is never answered from a chat app. It shows as a line with a link to the approvals page
  (hub/money.py).
- An answer too long for three messages ends with a link to the whole of it. An artifact is a link. Links open on the owner's own
  network.
- `/stop`, `/new`, `/status` and `/help` work everywhere. In Slack they are `/diablo stop` and so on.
- What the hub says by itself goes to the app he wrote from. The switch on the page, `delivery.<app>` on `all`, sends all of it.

When somebody else names him in a channel he stays silent, and the trigger `chats.message` can start work the owner asked for
(hub/happened.py). Their words reach the brain as data.

## Slack

The page opens Slack with the whole app filled in: its scopes, socket mode, the buttons and the `/diablo` command
(`MANIFEST` in `hub/parts/slack/app.py`). He makes an app-level token with `connections:write` and installs the app for the bot
token. Both are tried before they are kept, in
the keyring of the connections (hub/parts/connections/keyring.py), so no route that lists or writes settings has them.

A file is fetched with the token from `files.slack.com` alone.

## Discord

A bot, never his own account: Discord forbids programs on a user token, and the page refuses one. The token is tried on its page,
which then links to the invitation for a server of his. He writes to the bot in a direct message or names it in the server.

The bot does not ask for the message content intent. Discord gives it the text of direct messages and of messages that name it, and
no other. Its commands are Discord's own `/stop`, `/new`, `/status` and `/help`, whose answer only he sees. A line that breaks goes
on where it stopped, so nothing said in between is lost. The token is in the keyring of the connections, as those of Slack are.

## WhatsApp

The hub becomes one of the linked devices of a number of his, like WhatsApp on a computer. He picks which number:

| | A spare number | His own number |
| --- | --- | --- |
| He writes to | that number, from his own | his chat with himself |
| Who is answered | the account that sent the pairing code | only he, and only in that chat |
| If WhatsApp blocks it | he loses the spare one | he loses his own |

A linked device or WhatsApp's own way for programs (the Cloud API):

| | Linked device, what the hub does | Cloud API |
| --- | --- | --- |
| Needs | a phone that scans a code | a Meta business account, a number that is in no WhatsApp app, an address open to the internet |
| Costs | nothing | each reply after a free amount a month, since October 2026 |
| Risk | it is against WhatsApp's terms, which can block the number | Meta's terms leave no room for an assistant that talks about everything |

The first needs no open port and no new account, so it is the one there is. The page says the risk before he starts and calls the spare
number the safe one.

The program is [GOWA](https://github.com/aldinokemal/go-whatsapp-web-multidevice). It is fetched when he sets WhatsApp up, only with the
checksum in `hub/parts/whatsapp/bridge.py`, and runs only while the app is on. It listens on this machine alone, behind a password made
anew each time, and what it tells the hub is signed. It keeps the keys of the linked device under `bridges/whatsapp` beside the
database, readable by the hub's user alone, and no chats. Idle and not linked it took 42 MB on a PC. It does not start with less than
360 MB free, and it is the first to go when the memory runs out, never the hub.

The chats it needs for a moment are in its memory alone, and so are the names of its devices: after a start the linked one has an id of
its own, which the hub asks for. What the owner forwards there reaches Diablo as somebody else's words. It never answers a question and is
never a command. When he disconnects WhatsApp the hub takes itself off his linked devices, and if WhatsApp cannot be reached the page
tells him to do it on the phone. A claude session is refused the folder with the keys (`program.hook_entry`).

WhatsApp signs a linked device out when the phone was away for about two weeks. The page says so, and he links it again.

## Signal

The hub becomes a linked device here too, on a spare number or on his own, with the same rules as in WhatsApp. On his own number only
Note to Self is read. Signal has no bots and no way of its own for programs, so there is nothing to compare it with.

The program is [signal-cli](https://github.com/AsamK/signal-cli), in its native build, which needs no Java. Its makers publish that for a
PC only. The build for the hub's arm64 is the package of [morph027](https://packaging.gitlab.io/signal-cli/), which signal-cli's own
wiki points to. Both are fetched only with the checksum in `hub/parts/signal/bridge.py`. The hub talks to it over its input and
output, so it opens no port.

Idle it showed 272 MB on a PC. Only about 9 MB of that is memory of its own, the rest is the program file, which the machine can
drop when it needs the room. It needs 600 MB on the disk while it is fetched and 460 MB after. It does not start with less than
580 MB of memory free.

A linked device cannot take itself off the list. When he disconnects Signal the hub throws away its keys and the program, and the
page tells him to remove the name from Linked devices in Signal on his phone.

What the program complains of never ends the link by itself, since the same words stand there when all is well. The hub then asks it
which accounts it has open, as it does every five minutes, and only what the program says at its next start counts as signed out. An
account goes by its id, so one without a phone number works, and so does one whose number changed. When his safety number changed the
page says so and he links again: his messages are not read before that, since it could be somebody else with his number. A file that
came in is deleted once it is read, a stranger's at once, and any other after ten minutes.

## Adding one

A part under `hub/parts/<id>/` that needs `component("chats")` and has the hook `"chat app": ".app:shown"`:

- `app.py` gives an `App` of hub/chatapps.py: what he can do there, what it costs, the steps, and how it is tried and left.
- A `Talk` (hub/parts/chats/talk.py) says how a text, a card, a picture and a voice note go out.
- What comes in becomes a `Line` for `talk.heard`, and a tap goes to `chatapps.tap` once `talk.his` said yes.
- An app that is linked with his phone puts the code to scan in its state (`keeping.say(..., scan=)`) and says what to press in `App.scan`.
- A program it needs is a `program.Program` (hub/parts/chats/program.py) with the checksum of each build.
- `keeping.keep` holds the line open, waits longer after each failure, and stops at once when the app refuses the key.
