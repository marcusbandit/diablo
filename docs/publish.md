# Putting an artifact online

A web page, a document, a drawing or a chart from the artifacts room gets an address anyone can open, after one yes to a card
that shows what goes out. The part is `hub/parts/publish`, its page in the web app is Online.

## Setting it up

The Online page opens Cloudflare with a token form that is filled in already, takes the token and tries it at once. The token
has one permission, Workers Scripts: Edit, for one account. It is kept in the keyring (`hub/parts/connections/keyring.py`), bound to that account, and no
route ever answers it. The account needs a workers.dev address, which Cloudflare gives it the first time Workers and Pages is opened.

Only a device the owner approved may connect a host or put something online from the web app. The hub's own token may not.

## What goes out

`pages.py` makes one HTML file out of the artifact, with the look and the policy the desktop uses too (`hub/parts/artifacts/page.py`). A web page and a drawing go as they are, a document and a chart are drawn by the hub, so nothing
on the page needs a script of the app. The file has the app's colours and nothing of the hub: no token, no address, no name of a file or an id.

It is sent with the policy the page has inside the web app (`web/src/lib/sandbox.ts`): it loads nothing, sends nothing and asks for nothing. It also asks search engines to stay away.

No policy stops a page from sending its own tab to another address. So a web page or a drawing stands in a frame, as in the web app (`frame.py`): the frame may go
nowhere, and the sandbox keeps it from the tab around it. A click on a link opens a tab of its own, and the card names every site the page has an address of. A page
remembers nothing between two visits. A frame of the page's own does not go along, since it would show what the card does not. WebRTC and moving through the tab's
history are taken away from the page's scripts too. Two things stay. A browser may look up a name the page chose before it finds out that it may not go there, as docs/artifacts.md says
of any frame. And no policy stops WebRTC in Chrome, so a script that sets out to can make a frame and take it from there: it could tell somebody that the page was opened and from
which address, and pass on what they type there. It can read nothing else. `web/test/online.py` proves the rest in Chrome and Firefox.

## What the hub looks at first

`scan.py` reads the file in every way it is written.

- A key or a password the hub holds, or an address of the hub, stops it. There is no yes to that. It is looked for in the source, in the text people read, in what a script
  spells out sign by sign and in what is packed in base64. A script that puts a key together from pieces is not found.
- Mail addresses, phone numbers, street addresses, exact locations, ID, card and account numbers, addresses in a home network, user folders,
  the owner's name and photos that carry camera data are named on the card.
- Claude reads the page once for what has no shape, such as a name with an illness beside it. Only text that really stands on the page counts.
  When it cannot look, or the page is over 120,000 characters, the card says so.

The card also says what will not work out there: asking Diablo, loading things from the web, the camera, the microphone and the location.

## The yes

`publish_put` does `PUBLISH` (`hub/gate.py`): it waits for a yes from a paired device, there is no Always, and the yes is for exactly what the card showed. The card
has the title, the address, the version and the text people read. "View full page" opens the file itself, in the sandbox. A new version or another title after the yes asks again.

The web app's own dialog shows the same card, and what it sends back is the mark of that file. The hub refuses any other.

## Where it lives

`hosts.py` says what a host is: `connect`, `address`, `put` and `remove`. Cloudflare (`cloudflare.py`) is the first. Every page is a Worker of its own with one
file and no code, so each has an origin of its own, `https://<title>-<ten signs>.<account>.workers.dev/`. The addresses Cloudflare gives old versions are switched off.

An update keeps the address. Taking one down deletes the Worker, so the address stops at once. When Cloudflare does not say whether it did, the page stays on the list as "maybe online". `publish_pages` lists what is online. A row is written before
the call, and one whose end nobody knows stays on the list as "maybe online", so it can be tried again or taken down.

An artifact that is deleted here stays online until it is taken down, and the Online page says so.

## Trying it for nothing

`web/dev/fakehub.py` has a made up Cloudflare. Any long token connects, except one with "wrong" in it. The tests put their own in the place of `cloudflare.client`.
