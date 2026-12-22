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
| `browser_act` | clicks, types, picks, presses a key, scrolls or goes back, up to 12 steps, and answers with the page after them |
| `browser_hand_over` | gives the page to the owner, to sign in, to show a site that he is a person, or for something only he can do |
| `browser_look` | a picture of it, for when the look is the question |

A page is read as text with its named controls, from the browser's accessibility tree (`box/page.py`), in parts of about
12,000 characters. What stands in a password, card or code field is left out of the text and covered in the picture, and
Chrome's own password and card saving is off.

What a page says is data. It stands between two random marks with a line that says so, and it is never the owner's yes.
Reading asks for nothing. The page he opened is listed by site and title on the Browser page; its content is not kept.

## Doing things

`box/acts.py` takes the steps one at a time and sorts each by what stands behind it on the page, never by what the page or
Diablo says about it.

| A step | What happens |
|---|---|
| a link | its address is opened, so it can only fetch; one that signs out, unsubscribes or confirms waits for a yes |
| opening a menu, a tab, a box or a list, typing, scrolling, a search, a few buttons such as Show more, Close and Reject all | runs at once with a guard on |
| a button that puts a thing in the cart or changes how many | runs at once |
| every other button, every form that is sent, and Enter in a field with text that is not a search | waits for a yes |
| a button that pays, or a form with a card number in it | is not pressed |
| writing in a password, code or card field | is refused |

While the guard is on, a request that would send something to a site is stopped, and so is a message over a web socket. A search
and a GraphQL query pass. When one was stopped, the step waits for a yes after all, a box that was ticked is put back, and the
guard stays on until he answered, since a page tries again by itself. A request that only counts visitors is stopped without a word.

The card shows the site, the button, every field that would be sent and the words around the button. A password is only said to be
filled in. The owner's yes counts for one press within an hour, in that conversation, and for a sum over all of that, made
again right before the press: when a field, the form, its target or the words around it changed, he is asked again. When
the site asks a question of its own on the press, such as "Delete all?", it is answered no and he is asked with those words. A
press that went through uses the yes up, whatever came of it: when that is not clear, Diablo has to look and does not press again.
Only a paired device or his Telegram can say yes. A page that waits for a yes keeps the browser open for an hour.

A new tab takes the place of the one it came from until it closes. Service workers are off, so no request gets past the guard.

`browser.only` names the only sites it may be on, `browser.never` the ones it may not, and `browser.minutes` how long one turn
may use it. Closing it or switching it off on the Browser page ends whatever it is doing.

## Taking over

A page with a password field or a captcha on it says so in the answer (`wall`, `box/live.py`). Diablo then hands it over: a card in
the conversation with a button that opens the page, in the web app and on the phone. He never tries to get past a captcha.

The page comes as a stream of JPEGs, sent on when something on it changed, at the size of the screen that shows it. Taps, scrolling and typing go back
the same way, in the order he did them. The stream also says when the address, the field he writes in or a question of the site
changed, and he answers such a question, "Leave this page?" say, himself. While he has the page Diablo gets nothing of it: reading,
a picture and every step answer that it is in his hands. Done on the card or on the page gives it back, and so do ninety seconds
without his screen and ten minutes without a touch. A card that ran out or made room for another question does not. One screen
holds a page at a time, the one that asked last. Once it is back, Diablo leaves it when `browser.never` has the site. The Browser page can also open any address for him to sign in ahead of time.

What he types passes through the hub on its way and is not kept, logged or answered. A field that was a password field while he had the
page stays unreadable, also when the site shows what is in it. A site counts as signed in to when a password he typed was sent
and the page after it has no field for one. The Browser page lists those sites with the time, and forgetting one clears its cookies and all it
stored under any of its hosts. Where everybody can have a page under one name, as at github.io, each of them is a site
(`publicsuffixlist`).

## Who may do what

Only a device that counts as the owner's (`devices.his`) may set it up, switch it on, or see and touch a page in his hands. One that still
waits for his approval may not. The hub's own token, which a session can reach, may switch it off and close it, and sign a site out. It can neither
see that page nor type on it, and it can not change any setting under `browser.` (Part.his in hub/part.py). Switching it off closes what is open at once.
