# The watch app

Diablo on a Wear OS watch, in `watch/`: a small native app in Kotlin and Compose for Wear OS
(Material 3), its own Gradle project beside the Expo app. It installs on the watch under the
phone app's id, `com.marcusrosado.diablo.next`, as Wear OS expects of a watch companion.

## What it does

Home is his face, filling the round screen: the same layered drawings as the desktop orb
(`assets/faces`: horns, eyes and mouths, copied into the app's assets at build time), with the
orb's logic ported to `FaceRig.kt` (boil frames, blinks, glances, the resting mouth that follows a
sideways glance) and drawn by `DiabloFace.kt`. A ring round the edge of the screen takes the colour
of what he is doing, the same colours as the phone's floating face.

- Talk: tap his face. He listens (blue ring that swells with your voice, wide eyes), thinks (an
  orange arc runs round the ring), then answers out loud from the watch speaker with his mouth
  moving to the loudness of his voice. The clip goes to `POST /v1/stt` (`X-Stt-For: watch`), the
  words to `POST /v1/chat` in the main conversation, the reply plays through `POST /v1/speech`.
  Listening ends on its own after a short quiet, or with another tap. A tap while he speaks hushes
  him. The reply sits under his face, three lines at most; a tap on it opens the whole reply, with
  the answers to a question in it.
- The menu: long press, a swipe up or a turn of the crown. Type, what waits on him, messages,
  reminders and settings. Back from anywhere returns to his face.
- Waiting on you: pending questions (`GET /v1/questions`) and waiting task cards (`GET /v1/tasks`),
  a count pill under his face, with their options as buttons.
- Battery: every animation runs on its own slow clock (boil every 250 ms, blinks, glances, the
  mouth every tenth of a second while he speaks) and only while it is needed. After 20 seconds at
  rest, 45 with a reply on screen, he falls asleep and the screen stops redrawing. Dimmed (ambient)
  the app stays on screen with his sleeping face in grey, still, and no ring.
- Tile: one big talk button, and how many things wait on him. Complication: his face, or the
  count, on any watch face; a tap starts talking.

Lines from the watch carry `source: phone` and `client: watch`, so they stay in the main
conversation and the hub's origin record names the watch app (hub/origin.py), and the brain is
told the answer lands on a small screen. A spoken line also says whether the watch was locked when he said it, and
a locked one may do only what the locked desk may (docs/api.md, Where a line came from).

## Reaching the hub

The hubs sit on the tailnet. The watch has no Tailscale of its own; its traffic reaches the tailnet
through the phone's Bluetooth proxy, which the phone's VPN carries. `watch/.../Net.kt` keeps the
Bluetooth network requested while the app is on screen and tries, for every call, the route that
worked last, then the phone, then whatever else is up (Wi-Fi), over each hub in order: the Pi, then
the standby. Settings says which route is in use. On plain http a hub proves on each connection that it knows this
watch's token before anything goes to it, whichever network that is (`HubProof.kt` in `app/modules/diablo-wire`,
docs/api.md, The hub proves itself).

The hub addresses are baked in at build time from `DIABLO_HUB_URL` and `DIABLO_STANDBY_URL`, the
environment first and then `~/.config/diablo/local.env`, the same way the phone app does it. No
address lives in the repo. A pairing link that names a hub puts that hub first.

## Pairing and onboarding

The watch pairs with no typing. Connect (first launch, the Connect pill under his face while
unpaired, Settings) starts on its own and says each step on his face:

1. Looking for your phone: the watch asks the phone app over the Wearable Data Layer
   (`PhoneBridge.kt`): it finds a node with the `diablo_phone_pair` capability and sends a request
   on `/diablo/pair`. The phone app (`app/modules/diablo-phone`, `WatchPairService`), paired
   already, mints a code with `POST /v1/pair/code` on its own token and answers with the
   `diablo://pair` link.
2. Connecting through your phone: the watch redeems the code with `POST /v1/pair` and gets a
   device token of its own, like every app. The phone hands over a long secret beside
   the link when the hub makes one, and the watch pairs with that at the hub that proves it knows it.
3. When no phone app answers (out of reach, an older phone build, not paired), the watch asks the
   hub instead: `POST /v1/pair/ask` puts an approval to the owner on the phone, the web app and the
   desktop (Telegram does not get it), and the watch shows the four digit number that approval names. One tap on Pair it
   and the watch, polling `GET /v1/pair/ask/{id}`, gets the link and pairs, with the hubs it was
   built with. All of this goes only over the phone's Bluetooth, a VPN on the watch, or https; on Wi-Fi alone
   the watch says it cannot reach the hub. The watch goes by the route here, and the hub proves itself
   from the first call with the new token. docs/api.md has both endpoints.
4. Connected, or a plain line saying what failed, with Retry.

The Data Layer only connects apps signed with the same key, so the watch is signed with the phone
app's key: `DIABLO_WATCH_KEYSTORE` in local.env (alias and passwords in `DIABLO_WATCH_KEY_ALIAS`,
`DIABLO_WATCH_KEYSTORE_PASSWORD` and `DIABLO_WATCH_KEY_PASSWORD`, a debug key's by default). Without
it the build falls back to this box's debug key and only the approval path works.

A `diablo://pair?host=..&code=..` link still pairs, which is how the emulator is paired against the
fake hub. The device token lives in the app's private preferences (backup off). Unpair in Settings
revokes the device on the hub.

First launch shows four pages on his face: hello, connect, the microphone, ready. Every page can be
skipped; back steps back a page. Settings has Show the intro, which opens it with a close pill.

## Building and checking

```bash
cd watch
scripts/create-avd.sh          # diablo_watch: Wear OS 6, small round (384 px, 320 dpi), rotary input
scripts/emulator.sh            # headless, capped; reuses an emulator that is already up
scripts/build.sh debug         # Gradle in a capped scope, swap forbidden
scripts/build.sh release       # minified, signed with DIABLO_WATCH_KEYSTORE, else this box's debug key
scripts/run.sh release         # install and launch on the emulator, or on the watch when no emulator is attached
scripts/shot.sh name           # PNG straight from the device into captures/
./gradlew :wear:testDebugUnitTest
```

`scripts/device.sh` picks the device: `$DIABLO_WATCH_SERIAL`, else the emulator, else a watch
attached over wireless debugging. For the fake hub, start `phone/scripts/fake-hub.sh start --port
8799` and open its pairing link on the emulator:

```bash
adb shell am start -a android.intent.action.VIEW -d 'diablo://pair?host=http%3A%2F%2F10.0.2.2%3A8799&code=XXXXXXXX'
```

Bump `versionCode` and `versionName` in `watch/wear/build.gradle.kts` for every build installed on
the watch. The in-app updater does not deliver watch builds yet.
