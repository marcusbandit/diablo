# App map

Every screen in Diablo's app (phone and browser, one Expo codebase in `app/`) and what it is for.
A new feature gets a place here in the same PR that builds it. Adding a room is one line. The
map describes the app; it never blocks an idea, and when it gets crowded we sort it on purpose.

The approved pictures live in `docs/app/design/`. Plan and history: #91.

## The three jobs

The app exists to do three things, in this order.

1. **Needs you**: questions, approvals and decisions Diablo is waiting on.
2. **Talk**: one conversation with him.
3. **Work**: what he is doing now and what he finished.

Everything else is a room.

## Screens

| Screen | For | Reached from |
|---|---|---|
| Den | Home. His mood block with the live line, the first asks answered in place, then a panel per room at a glance: Reminders (the soonest large with a live countdown, two more under it), Groceries (how many to buy, the first three), Work (what waits on you first, then what runs, and how many finished) and Next trip (the nearest flight as a small boarding pass, only when there is one). Each panel opens its page. Two columns from 640 dp. Then the rooms without a panel, Settings, his last word as his own bubble, and the input. | App start, back from anywhere |
| Work | Every task card: waiting, running, and finished lately with Put away. | The den's Work panel |
| Talk | The conversation in bubbles: his slate with Markdown, steps and blocks, yours light, an ask in an orange outline. While he works a bubble at the end says what he is doing right now, and it goes when he is done. "Got it, after this step." under a line sent meanwhile. Send sits right of the field; Enter on a phone makes a new line. The plus left of it attaches photos and files, up to 8 of 20 MB, shown above the field until sent and in your bubble after. Words and files not sent yet wait in their conversation. | Typing in the input, his last word on the den |
| Needs you | Every open ask, answered in place; a Done tab for history. | The den headline |
| One ask | A question with its options lettered A, B, C and his pick marked, several picks with Send, his own words where they count. An approval shows what its yes does first (the hub's fields and the first lines of what will be sent), and Always under the options where the hub offers it. A waiting task's question answers through Talk. | Needs you, an ask's question, a chip of an ask that needs more than a tap |
| Said always | Every standing approval the hub keeps (what he said Always to), since when and how often it was used, each with Revoke. | Needs you's Done tab |
| Memory | What he knows, searched on the hub, by how sure he is: mentioned once, learned, confirmed, and what he let go folded at the end. Share sends it all as Markdown. | Tapping his face on any mood block |
| One memory | His words for it, how he came to hold it, the lines it came from (each opens that line in Talk), and change, forget with a reason, that's right, or bring it back. | Memory |
| Settings | The installed version and Check for updates, Wake by name with what his ears are doing and Turn on or off, Health data (connected and when it last reported, Connect or Manage), and Claude's sign-in; hubs, devices and notifications to come. | Settings at the bottom of the den |
| Update | A newer build of the app, offered quietly above the rooms: its version with Update and Later. Update downloads it from the hub with a progress bar and hands it to Android's installer; the first time, Android's "install unknown apps" yes comes first, opened in its own page and picked up on return. Later puts it away until the next launch. Only a build newer by version, and by the version code Android reads from the APK, signed with the same key, is ever installed. | The den, Settings |
| Onboarding | First launch: what he does for you, then pairing. Every step has Later. | First launch, Settings |
| Health | Health Connect, read only: today's eaten beside burned and steps as he will see them, the question he can ask, then Health Connect's own page with its labels (Allow all, then Allow), checked on return. Missing Health Connect opens the Play Store; a no opens Health Connect's page for the app. Later leaves it. Once allowed, the app sends today's totals to the hub on open and every half hour, for `health_status`. | Once by itself, on a launch after the assistant's; Settings, Health data |
| Assistant setup | His ears, his names with the screen off, the assistant role, drawing over apps: each shown, opened in Android's own page, checked on return. | Once, the first time the hub knows the phone; the den's "Hold power for Diablo" line |
| Over any app | Holding power: his face floats over the app in front as a bubble at the side of the screen, the way Android's chat bubbles do, and listens first; that screen goes to the hub with the first line. Tap his face to talk (tap again while he listens to send what he heard), the T beside him to type. His reply shows in a card beside him and aloud in his own voice from the hub; the halo moves with your voice and with his. The card folds away once read and he stays. A reply that asks something keeps its card, and he listens for the answer once he has said it. Drag him anywhere and he settles at the nearer side; dragged, an X rises at the bottom centre, and let go over it he goes, quiet. Pulled back out first, he stays. A tap on the app reaches the app. Without drawing over apps he sits at the bottom of the screen instead and goes a beat after a command is answered. Pictures: `docs/app/design/assist.html`. | Holding power, the corner swipe |

## Rooms

A room exists once it is used. Each one is a page with his mood block on top, holding the room's
name, and the one number that matters as the biggest thing on it.

| Room | For | Hub module |
|---|---|---|
| Workout | Sets today, logging sets and reps of one exercise (recent, defaults, search over the full list), today's sessions. | `workout` |
| Groceries | Items to buy as the big number, adding with the field at the bottom, ticking in the shop and clearing the ticked rows, often bought chips from his own history, and what is at home marked used up or thrown away. | `groceries` |
| Lights | The lamps and their colours. | `lights` |
| Mail | Mail he sorted and what he wants to send. | `mail` |
| Reminders | How many are set as the big number, each reminder with a live countdown, how it repeats, and Cancel. | `reminders` |

Waiting for a place once built: hand work to Diablo (#82), the fleet room (#84), widget, share
target and quick tile (#86).

## The mood block

The block on top of every screen holds his face and one big line. It is calm slate while he works
and turns orange only when something needs you, so its colour always means attention. The change
spreads out from his face like ink. What he is doing shows in his face and a thin sweeping line
under the block, in the orb's state colours: blue listening, orange thinking, green speaking,
pink trouble.

## What the block follows

- **The live line**: the small line on the block says what he is doing right now and for how long
  ("Checking mail · 40 s"), from the hub's `busy` words and the `turn` steps; his state when idle.
- **His face and the line**: trouble when the hub stopped knowing this device; thinking while the
  hub runs any turn, from any client (the `busy` and `turn` events) or a line of his is on its way;
  speaking for a moment after a reply lands; listening while he types; resting otherwise.
- **The fill**: orange while a question waits (one he can answer here, so not the old web chat's)
  or a task is `waiting` on him.
- **The headline**: what needs you, or the link when that is the news: unpaired and refused always,
  offline only when nothing needs you.

## How it reaches the hub

`app/src/engine/` is the app's link to Diablo and knows nothing about the screen. Screens draw
from its store at once, offline too; the network only adds.

- The first hub that answers health, in order: any hub a pairing link named, the Pi, then the
  standby. Addresses come from the box's `~/.config/diablo/local.env` at build time, or the page's
  own origin in the browser.
- A round runs on start, on every return to the front, after a dropped event stream and once a
  minute; the event stream does the rest. Away from the front there is no stream and no round.
- Every line goes into the outbox on disk first, then leaves in the order he wrote it, with a
  client id the hub never runs twice. No answer, 409, 429 and 503 wait; 401 and 403 mean
  unpaired; anything else marks that line failed and the next one goes.
- The phone keeps the store in SQLite and the token in the keystore; the browser keeps both in
  its own storage (`platform.ts`, `platform.web.ts`).
- `diablo-next://pair?host=..&code=..` pairs. A link naming a hub the app does not know waits
  for a yes.

## Postures

- **Phone**: one screen at a time; the den scrolls and the input stays at the bottom.
- **Unfolded** (close to square): look left, talk right. The left shows whatever is open (the den,
  a room, Needs you, memory), the right is always Talk, and he can point at what is on the left.
  The split sits on the hinge.
- **Book fold**: the same as unfolded, nothing on the seam.
- **Tabletop fold**: the conversation above the hinge, the asks and the input below it. Waits for
  the fold sensor (#91 step 6); until then a tabletop fold shows the unfolded split.
- **Browser**: the unfolded layout, wider.

Back always steps back: something open closes first, a page returns to the one it came from, and
only the den with nothing open leaves the app.
