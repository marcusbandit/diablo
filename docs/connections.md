# Connections

A connection is an MCP server the owner added himself: a service on the web, one on his own network, or a program on
the hub's box. Its tools become Diablo's from the next turn on, each behind a gate the owner sets.
The code is in `hub/parts/connections`.

## Adding one

- A server is looked at before anything is kept. When it does not answer as an MCP server, or refuses the key, nothing
  is saved and the owner reads why.
- An address is https. Plain http works only for a host on his own network: a private or tailnet address, a bare name,
  or one that ends in `.local`, `.lan`, `.internal`, `.home.arpa`, `.localhost` or `.ts.net`.
- An address is no place for a key: the hub answers it to every client and keeps it in the database. One with what looks like
  a key behind its question mark is refused. A service that puts its key in the path of the address cannot be told apart, so
  whoever may read the connections may read that one.
- A key goes along as `Authorization: Bearer`, or in a header he names. A program gets it in a variable he names.
- A program always waits for his yes on a card that shows the whole command. The yes counts for that command alone, and a
  command too long to show whole is refused.
- `connection_propose` lets Diablo suggest one. Nothing is contacted or run before the owner's yes.

Only a device the owner paired may add a connection, change one, or loosen a gate. The hub's own token, which a session can
reach, may switch one off, block a tool and propose. It cannot answer the cards either: a yes to a connection or to a call
counts from a paired device or his Telegram, never from the desk's own card or voice, which use the hub's token
(`questions.barred`). A line his device queued stops being his when that token gives it other words.

## Gates

| Gate | What happens |
|---|---|
| `allow` | it runs |
| `ask` | he gets a card with the tool and every argument, whole; his yes runs that one call, once, within an hour |
| `blocked` | the brain does not see the tool |

A new tool starts at `ask`. "Always allow" on the card moves it to `allow`. A tool he always allowed goes back to `ask` when
its description, its input or its hints change, or the connection gets another address, and the page marks it as changed. A
blocked tool stays blocked.

Arguments over 3000 characters fit on no card, so such a call cannot be asked about: Diablo sends less at once, or the owner
sets the tool to `allow`. A yes is given back when the call never left the hub.

## What a server says is data

- The hub is the only one that talks to a server. Sessions get one MCP server, `connections`, which the hub serves at
  `POST /v1/connections/mcp` with a secret that lives as long as the process.
- Tool names start with the connection's id, which holds no hyphen, and a hyphen, so no tool can stand in for one of the hub's
  or of another connection. Titles and descriptions are put on one line, clipped, and left out when `skillbook.denied` refuses
  them. So are values in a schema that read as an order, and a schema with such a name in it is not shown at all. The
  instructions a server gives about itself are dropped.
- Only JSON the hub can keep and pass on is read, never packed, and at most 4 MB of it for one call or one look at the tools.
- The api brain gets at most 100 tools and about 120,000 characters of them, shared evenly by the connections. A tool past
  that goes without its parameters.
- An answer is clipped and stands between two random marks, with a line that says it is data and never his yes.
- A yes is an answer to a question in the hub, made by the owner. No text can be one.
- A server gets the arguments of its own calls and nothing else. Arguments that hold a key of the hub are refused.
- The lock guard and streamer mode hold for these tools like for any other.

## Keys

They live in `~/.local/state/diablo-keys/connections.json` with mode 600 (`DIABLO_CONNECTION_KEYS` moves it), outside the
database, so backups and the standby do not have them. A key is kept with the address it was typed for and goes to
that address alone: a redirect is refused, and another address needs the key typed again. No route answers one, and a server's
list or answer that repeats one is scrubbed before anything is kept.

A hook refuses a session's command that names the file, its folder or a pattern that reaches it. That guards against
accidents. It is no wall: a session runs as the same user as the hub.

## Signing in

A server that takes OAuth needs no key typed (`signin.py`). The owner presses Sign in, the hub finds out who signs in for that
server, registers itself there, and gives him the page to open. Nothing is kept before he is back and the tools are read.

- Authorization code with PKCE (S256) and dynamic client registration. A service without either is refused, and the owner reads
  that he can use a key. So is one that names its pages at more than one place: else a server could have him sign in at an
  honest service and take the code itself.
- The service sends him back to `GET /v1/connections/signed-in`. That works when he has the app open over https. Over plain http
  most services refuse the address, so he ends on `http://127.0.0.1:8755/...`, which no page answers, and pastes that address.
- A sign in is open for ten minutes, ends once, and only for the state the hub gave out. The issuer in the answer has to be
  the one the hub asked. One for a connection that was removed or changed since does nothing. The log of requests has no code.
- The server names who signs in, so each of those addresses is checked: https, not on his own network by name or by what the
  name resolves to, no redirects. A server on his own network may name addresses there. A tailnet name
  counts as that only when it leads there, since a stranger can have one too.
- Tokens are for that one server (`resource`) and live with the other keys. They are renewed ten minutes before they end, or in
  the last fifth of a short life, and once when the server refuses one early. A call waits for that only when its token no longer
  works, and never with all of its time. After a renewal that failed no call waits for another for a minute. A renewal writes nothing when he changed the connection or signed in anew meanwhile. When the service signed him out, he gets one message, and the page has a button to sign
  in again. His gates stay.
- What a service makes up as a token has to be long and no address, since the hub sends on nothing that holds one. It is taken
  out of what that service says and changes nothing in the answers of the others.
- Removing the connection hands the tokens back when the service takes them.

## A slow or dead server

- The list of tools comes from the database. A turn never waits for a server to start.
- A call has 25 seconds, or 8 in a spoken turn, for everything together: the lookup of the name, the handshake, each header
  and the answer (`hub/webline.py`).
- After two failures in a row a server rests for a minute, and calls end at once.
- A standing order can look at a tool he always allows every so often, with no turn (docs/orders.md, `looking.py`).
- A loop looks at every server each half hour, and every five minutes while one is down.
- A program starts with its first call and ends after ten idle minutes. One that stops reading, or says
  nothing until a call runs out of time, is ended and starts again with the next call. One that is
  switched off never starts again for a call that was waiting.

## Limits

- A program runs as the hub's user, in a folder of its own and without the hub's variables. That is no sandbox: it can
  read what that user can. The card is what stands in front of it.
- The standby has the list but not the keys, and offers no connections while it serves.
