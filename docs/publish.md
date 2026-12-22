# Putting an artifact online

A web page, a document, a drawing or a chart from the artifacts room gets an address anyone can open, after one yes to a card
that shows what goes out. The part is `hub/parts/publish`, its page in the web app is Online.

## Setting it up

The Online page opens Cloudflare with a token form that is filled in already, takes the token and tries it at once. The token
has one permission, Workers Scripts: Edit, for one account. It is kept in the keyring (`hub/parts/connections/keyring.py`), bound to that account, and no
route ever answers it. The account needs a workers.dev address, which Cloudflare gives it the first time Workers and Pages is opened.

Only a device the owner approved may connect a host or put something online from the web app. The hub's own token may not.

## What goes out

`pages.py` makes one HTML file out of the artifact. A web page and a drawing go as they are, a document and a chart are drawn by the hub, so nothing
on the page needs a script of the app. The file has the app's colours and nothing of the hub: no token, no address, no name of a file or an id.

It is sent with the policy the page has inside the web app (`web/src/lib/sandbox.ts`): it loads nothing, sends nothing and asks for nothing. It also asks search engines to stay away.

## What the hub looks at first

`scan.py` reads the file in every way it is written.

- A key or a password the hub holds, or an address of the hub, stops it. There is no yes to that.
- Mail addresses, phone numbers, street addresses, exact locations, ID, card and account numbers, addresses in a home network, user folders,
  the owner's name and photos that carry camera data are named on the card.
- Claude reads the page once for what has no shape, such as a name with an illness beside it. Only text that really stands on the page counts.
  When it cannot look, or the page is over 120,000 characters, the card says so.

The card also says what will not work out there: asking Diablo, loading things from the web, the camera, the microphone and the location.

## The yes

`publish_put` does `PUBLISH` (`hub/gate.py`): it waits for a yes from a paired device, there is no Always, and the yes is for exactly what the card showed. The card
has the title, the address, the version and the text people read. "See the whole page" opens the file itself, in the sandbox. A new version or another title after the yes asks again.

The web app's own dialog shows the same card, and what it sends back is the mark of that file. The hub refuses any other.

## Where it lives

`hosts.py` says what a host is: `connect`, `address`, `put` and `remove`. Cloudflare (`cloudflare.py`) is the first. Every page is a Worker of its own with one
file and no code, so each has an origin of its own, `https://<title>-<ten signs>.<account>.workers.dev/`. The addresses Cloudflare gives old versions are switched off.

An update keeps the address. Taking one down deletes the Worker, so the address stops at once. `publish_pages` lists what is online. A row is written before
the call, and one whose end nobody knows stays on the list as "maybe online", so it can be tried again or taken down.

An artifact that is deleted here stays online until it is taken down, and the Online page says so.

## Trying it for nothing

`web/dev/fakehub.py` has a made up Cloudflare. Any long token connects, except one with "wrong" in it. The tests put their own in the place of `cloudflare.client`.
