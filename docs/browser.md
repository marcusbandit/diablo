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
| `browser_fill_login` | signs in with a login the owner saved, after his yes to that site |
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
| every other button, and every form that is sent | waits for a yes |
| a button that pays, or a form with a card number in it | is not pressed |
| writing in a password, code or card field | is refused |

While the guard is on, a request that would send something to a site is stopped. A search and a GraphQL query pass. When one
was stopped, the step waits for a yes after all, and a box that was ticked is put back.

The card shows the site, the button, every field that would be sent and the words around the button. A password is only said to be
filled in. The owner's yes counts for one press within an hour, in that conversation, and for a sum over all of that, made
again right before the press: when a field, the form, its target or the words around it changed, he is asked again. When
the site asks a question of its own on the press, such as "Delete all?", it is answered no and he is asked with those words.
Only a paired device or his Telegram can say yes. A page that waits for a yes keeps the browser open for an hour.

A new tab takes the place of the one it came from until it closes. Service workers are off, so no request gets past the guard.

`browser.only` names the only sites it may be on, `browser.never` the ones it may not, and `browser.minutes` how long one turn
may use it. Closing it or switching it off on the Browser page ends whatever it is doing.

## Taking over

A page with a password field or a captcha on it says so in the answer (`wall`, `box/live.py`). Diablo then hands it over: a card in
the conversation with a button that opens the page, in the web app and on the phone. He never tries to get past a captcha.

The page comes as a stream of JPEGs, sent on when something on it changed, at the size of the screen that shows it. Taps, scrolling and typing go back
the same way. A question of the site itself, such as "Leave this page?", is shown to the owner to answer. While he has the page
Diablo gets nothing of it: reading, a picture and every step answer that it is in his hands. Done on the card or on the page gives it back, and so does
ninety seconds without him. The Browser page can also open any address for him to sign in ahead of time.

What he types passes through the hub on its way and is not kept, logged or answered. The browser remembers the site and when, once
the password field is gone. The Browser page lists those sites, and forgetting one clears its cookies and all it stored.

## Logins and cards he saves

The owner can save logins, the seed of a code from an authenticator, and cards on the Browser page, one at a time or logins as the CSV file of a password
manager. The hub hands them on to the browser's machine and keeps nothing. They stand there in `vault.json`, readable by his user
alone and not encrypted, and never come back: the hub is told the site and the first two letters of the name, or the last four digits of a card.
The browser itself runs in a sandbox that cannot see that file.

`browser_fill_login` needs a yes through the gate, and his Always holds for one site. The browser's machine then types
(`box/vault.py`), with these rules:

- The page and the frame that holds the field are both on the site the login was saved for or under it, over https, and so is the address the form is
  sent to. This is checked for every value, on the field it is about to go into.
- A password goes in once. A site that asks again did not take it, and Diablo says so.
- A code is worked out on that machine at the moment it is needed.
- Everything that leaves for the hub is searched for the values first, and each is replaced. A picture covers every place that shows one.
- The security code of a card is not saved. He types it himself.

## Who may do what

Only a device that counts as the owner's (`devices.his`) may set it up, switch it on, see and touch a page in his hands, or save and remove
logins and cards. One that still waits for his approval may not. The hub's own token, which a session can reach, may switch it off and close it, and sign a
site out. It can neither see that page nor type on it, and it can not change any setting under `browser.` (Part.his in hub/part.py). Switching it off closes what
is open at once.
