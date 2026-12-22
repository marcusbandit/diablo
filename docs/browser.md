# His own browser

Diablo has a browser of his own: an ordinary Chrome or Chromium on one of the owner's machines, driven by Playwright. It
has its own profile and logins, never the owner's. The hub's side is `hub/parts/browser`, the service on the other
machine is `hub/parts/browser/box`.

## Setting it up

The Browser page of the web app picks the machine and has one button. The hub copies `box/` there over ssh and runs its
`install.sh`, which

- checks for Chrome or Chromium, bubblewrap, Python 3 and a systemd user session, and names what is missing,
- puts the service in `~/.local/share/diablo-browser` with a virtual environment of its own,
- writes a key to `~/.local/state/diablo-browser/key` and starts the socket unit on the machine's tailnet address, port 8763.

The hub keeps the key in its keyring (`hub/parts/connections/keyring.py`), bound to that address. The default machine is the
standby's. After an update of the hub the service is sent again when its files changed, once the machine is up.

## When it runs

systemd holds the port and starts the service on the first request. Ten minutes after the last one
(`DIABLO_BROWSER_IDLE_S`) it closes the browser and ends. The unit is capped at 1 GB of memory with no swap. A machine that is off is
said to be off; the hub never wakes it.

Every conversation has one page, three at most in all; the oldest closes first. A page no conversation has, such as a window an
advertisement opens, is closed, and so is one that hangs. Cookies that last only until a browser
closes are kept beside the profile, so a login survives the service ending.

## What it can reach

The browser runs in bubblewrap with no network and none of the machine's files, only the system's programs and its profile.
Its one way out is a unix socket to a proxy in the service (`box/outside.py`), which

- looks a name up once and connects to the address it looked at,
- refuses every address that is not public, the networks the machine is in, the public address of the home as Tailscale knows it, addresses that hold a private one inside, and
  names that end in `.local`, `.lan`, `.internal`, `.home.arpa`, `.localhost` or `.ts.net`,
- refuses mail ports and names without a dot, and never lets the machine complete a name to one at home,
- gives a plain request that leads nowhere no answer, whatever the reason, so a page cannot tell a machine at home from a name that does not exist.

So neither Diablo nor a page he reads reaches the hub, the home network or the tailnet. An address he opens is checked for
keys of the hub first and refused when it holds one.

## Reading

| Tool | What it does |
|---|---|
| `browser_open` | opens an address and answers with the page |
| `browser_read` | another part of the page, or the lines around a word |
| `browser_look` | a picture of it, for when the look is the question |

A page is read as text with its named controls, from the browser's accessibility tree (`box/page.py`), in parts of about
12,000 characters. What stands in a password, card or code field is left out of the text and covered in the picture, and
Chrome's own password and card saving is off.

What a page says is data. It stands between two random marks with a line that says so, and it is never the owner's yes.
Reading asks for nothing. The page he opened is listed by site and title on the Browser page; its content is not kept.

## Who may do what

Only a device the owner paired may set it up or switch it on. The hub's own token, which a session can reach, may switch it
off and close it. It can also not change any setting under `browser.` (Part.his in hub/part.py). Switching it off closes what is open at once.
