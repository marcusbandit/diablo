# Chat apps

Diablo answers in the chat apps the owner already has. It is the one conversation he has everywhere: a line in Slack goes on
with what was said at the desk, and the web app shows it with where it came from.

| App | How the hub reaches it | Buttons |
|---|---|---|
| Telegram | a bot, long polling | yes |
| Slack | an app of his own in his own workspace, socket mode | yes |
| Discord | a bot of his own, the gateway | yes |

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

## Adding one

A part under `hub/parts/<id>/` that needs `component("chats")` and has the hook `"chat app": ".app:shown"`:

- `app.py` gives an `App` of hub/chatapps.py: what he can do there, what it costs, the steps, and how it is tried and left.
- A `Talk` (hub/parts/chats/talk.py) says how a text, a card, a picture and a voice note go out.
- What comes in becomes a `Line` for `talk.heard`, and a tap goes to `chatapps.tap` once `talk.his` said yes.
- `keeping.keep` holds the line open, waits longer after each failure, and stops at once when the app refuses the key.
