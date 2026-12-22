# Artifacts

An artifact is something Diablo makes that the owner keeps: a web page with something to click, a
document, a drawing, a chart, a table, a file of code, a picture or a video. It has an id, a title, a kind and versions, opens
beside the chat in the web app and can be changed for as long as it lives. A quick answer to look at once
stays an `emit_object` card in the reply.

## Kinds

| Kind | Content |
|---|---|
| `html` | one whole page, its css and scripts inside, at most 1 MB like every kind |
| `markdown` | a document |
| `svg` | one `<svg>` element |
| `chart` | JSON: `type` (`line`, `area`, `bar`, `pie`), `labels`, `series` of `{name, values}` with a number or null for each label, and an optional `unit` |
| `table` | CSV with a header row |
| `code` | one file, with its language in `lang` |
| `image` | JSON: `media`, `type`, `size`, `width`, `height`, `model`, `prompt`, `photo` when it came from a photo of his and `person` when a person was seen in that |
| `video` | the same, with `seconds`, and `poster`, the file of a small still for the lists |

The last two are made by the pictures part (docs/pictures.md) and never written by the brain's artifact tools. Their bytes are in
`artifact_media` under the hash of what they are, so two versions with the same picture hold it once, and
`GET /v1/files/{media}` serves them.

## Nothing is lost

They live in the hub's database (`artifacts`, `artifact_versions`), not in the file store, so the 90 day
cleanup of uploads never touches them.

- Every change to the content is a new version. Triggers in the database refuse to change or delete a version,
  and refuse to delete an artifact, so no code path can.
- Restoring an old version adds it again as the newest.
- Deleting only marks the artifact. It leaves the list and can be brought back whole.
- An update names the version it was made from. When a newer one was saved meanwhile it is refused with a 409, or
  with words that start with `refused` for the brain, and nothing changes.

The standby mirrors them with the rest of the database. While it serves it takes writes too. When the primary is back it
sends every artifact it changed to `POST /v1/artifacts/take`, each with all its versions, before anything else is handed
over. The primary skips a version it already has. When both boxes saved a version under the same number, the standby's goes in
under the next one, so both stay, and the replies that name it are renumbered. Title, pin and delete mark each keep their
newest change. The standby takes a fresh copy only after the primary took every one; until then it stays draining.

## The sandbox

An `html` artifact runs its scripts in a frame that cannot reach the hub, the token, the app around it or the network
(web/src/lib/sandbox.ts). Three layers hold it:

- The frame has an opaque origin: `sandbox="allow-scripts allow-forms"` and never `allow-same-origin`. It cannot read the
  app's storage or page, open a window, show a dialog, download or move the tab.
- The page's own policy stands in front of everything the page brings. Nothing loads and nothing is sent; pictures and
  fonts work as data in the page.
- The app's policy in web/index.html, `frame-src 'none'`, stops the frame from going to another address. A page's own
  policy does not cover that.

Some things get past all of that, and each has its own answer:

- Firefox reads ahead in a page's source and fetches a `srcset` before the policy holds. So in any browser but Chrome a
  script writes the page into the frame once the policy is there. An error then comes without its line.
- A `<link>` connects early or prerenders whatever a policy says, a `<meta>` turns name lookups on, and a frame inside the
  page would bring back what was taken away. None of them can exist in the page: its source is rewritten, and a script that
  starts before the page's own does the same for whatever its scripts make. WebRTC, which no policy covers, is gone too.
- A middle click, or a click with ctrl or shift, opens a link in a new tab from any sandbox. The browser never gets
  those clicks on a link; anywhere else they are the page's own. A closed shadow root would hide a link from that, so
  every one is open.
- Firefox lets a frame go back in the tab's history, which is taken away. A frame can also take the keyboard while the
  owner types in the app: in Firefox at any time, in Chrome once he has clicked in it. The app takes the keyboard back,
  and hides a page that keeps at it until he goes to it (`keepFocus`), so a page gets a few letters at most. With the
  pointer resting over the page and no typing going on, the app cannot tell a click from a page that helps itself, and
  it lets that be.

What the script takes away is a net, not a wall: a browser may come with a new way out. What a page could send through a
hole in it is what the page itself holds, since the first three layers keep everything else out of its reach.

One hole is known, and no policy or script closes it. A browser opens a connection to an address before it finds out
that the page may not go there: Chrome when a page sends its own frame away, both when a link is pressed. Nothing is
asked over it, but the page chooses the host name, and a name can carry a few hundred letters of what the page holds,
such as what was typed into it. Sending the frame away ends the page; a link can do it at every press. So a page can
tell a stranger what it knows, a little at a time, and an artifact is no place to type a password. It can also read the
address the app is served from, but not the part after the `#`.

The page gets a `localStorage` that forgets when it closes. Its `meta` and `link` elements are there under another name,
and it finds them under their own. It tells the app about errors, about clicked links and about Escape. The app reads
all of it as a stranger's words: an error is only quoted, and a link opens only after the owner saw its address. A
browser without Trusted Types shows a page with its scripts off.

A drawing, and an `html` block in a chat, get the same frame with no scripts at all, and their links lead nowhere. A
script that never ends can freeze the tab in a browser that runs the frame in the app's own process, so a page starts
only when its artifact is opened.

`web/test/sandbox.py` runs hostile pages in Chrome and in Firefox and listens at the socket for anything that gets out. Every
way out it tries has to work in a frame without the sandbox, or the test fails. CI runs it. None of this needs https.

## In the web app

`web/src/views/artifacts/` holds the viewer. `lib/openArtifact.ts` says which artifact is open and at which version, so
a card in a reply, a list or the palette opens one the same way. It stands beside the chat, over it on a narrow window,
and alone in a window of its own at `#/artifact/<id>`, or `#/artifact/<id>/<version>` for an old one, with the section
its lines go to behind that (`#/artifact/<id>/newest/<section>`). A reply that comes in with a new artifact opens it
once, and never over one he opened himself. A viewer on the newest version follows new ones, and one on an old version
stays there.

The Artifacts room at `#/artifacts` lists them all, pinned ones first and then by when the newest version came. Its
search, kind and deleted filter are in the address (`#/artifacts?q=&kind=&deleted=1`), so going back finds the same
list. Where no conversation is beside it, the viewer shows Diablo's answer itself.

## On the desktop

A reply on the desktop carries only which artifact it made, so its bubble has a row with the kind, the title and the
version. A click on the row opens the artifact in the central card, always at its newest version. The web view
(`presence/webcard.py`, docs/presence.md) asks the hub for `GET /v1/artifacts/{id}/page`, which answers with one page that
stands by itself (`page.py`): a web page with its scripts, a document, drawing, chart, table or code laid out in the cards'
colours, a picture or a video as data in the page. It has the same policy as in the web app, and `tame.py` takes away the same
things from a page's scripts as it does online. The web view refuses to go to another address, and a link he clicks opens in
his browser. When the hub says an artifact changed (the `artifact` event), the open one is fetched again. When there is
nothing to draw, the card says why: still loading, the hub cannot be reached, it was deleted, it failed, it is empty,
or the web view is not running.

## The brain's side

The tools are `artifact_create`, `artifact_update`, `artifact_read`, `artifact_find`, `artifact_show` and
`artifact_change` (hub/parts/artifacts). They load with the `artifacts` pack. A call from a Claude session goes through
`POST /v1/artifacts/tool`, so the hub makes the change and tells the apps; with the hub away it goes straight
to the database.

An artifact a turn made, changed or showed goes with its reply as an `artifact` block (docs/api.md, Block kinds). Its
`title`, `version` and `facts` are the fields the older build card has, so an app that knows nothing about artifacts still
draws a card.

A line he writes in the viewer goes to the chat with `artifact` on it (docs/api.md, Chat). The brain gets the artifact's id,
version and content, the part he marked and the error the page threw. All of that is quoted to it as data, because a page can
say what it likes in an error.
On a desk that is locked or live to viewers the brain gets none of it. When he has a line answered again or edits it, the
brain starts from the version he was looking at, not from what the withdrawn answer made.

On a turn from the locked desk only `artifact_create` runs. In streamer mode the reading tools are refused at the desk.

The part is the `artifacts` component; `components.artifacts` off takes its tools away and keeps everything stored.
