# The watch app

Diablo on a Wear OS watch, in `watch/`: a small native app in Kotlin and Compose for Wear OS
(Material 3), its own Gradle project beside the Expo app. It installs on the watch under the
phone app's id, `com.marcusrosado.diablo.next`, as Wear OS expects of a watch companion.

## What it does

- Talk: the round button on the home screen, the tile and the complication open the talk screen
  and start listening. The clip goes to `POST /v1/stt` (`X-Stt-For: watch`, so a
  `transcription.watch.backends` order applies when set), the words go to `POST /v1/chat` in the
  main conversation, and the reply shows on screen and plays from the watch speaker through
  `POST /v1/speech`. Listening ends on its own after a short quiet (the phone assistant's
  `Endpoint`), or with the send button. Type instead opens the watch's own keyboard, handwriting or
  dictation.
- Messages: the newest lines of the main conversation, newest first; a tap opens the whole line.
- Waiting on you: pending questions (`GET /v1/questions`) and waiting task cards
  (`GET /v1/tasks`), with their options as buttons. A question is answered with
  `POST /v1/questions/{id}/answer`, a task card's ask with a line to Diablo, the way the phone app
  answers it. A question inside a reply is answered right on the talk screen.
- Reminders: `GET /v1/reminders`, soonest first.
- Tile: one big talk button, and how many things wait on him. Complication: his face, or the
  count, on any watch face; a tap starts talking.

Lines from the watch carry `source: phone` and `client: watch`, so they stay in the main
conversation and the hub's origin record names the watch app (hub/origin.py), and the brain is
told the answer lands on a small screen.

## Reaching the hub

The hubs sit on the tailnet. The watch has no Tailscale of its own; its traffic reaches the tailnet
through the phone's Bluetooth proxy, which the phone's VPN carries. `watch/.../Net.kt` keeps the
Bluetooth network requested while the app is on screen and tries, for every call, the route that
worked last, then the phone, then whatever else is up (Wi-Fi), over each hub in order: the Pi, then
the standby. Settings says which route is in use.

The hub addresses are baked in at build time from `DIABLO_HUB_URL` and `DIABLO_STANDBY_URL`, the
environment first and then `~/.config/diablo/local.env`, the same way the phone app does it. No
address lives in the repo. A pairing link that names a hub puts that hub first.

## Pairing and onboarding

The same pairing as every app: a one-time code from Diablo (ask him, the phone app, or `/pair` on
Telegram), typed or spoken into the watch, sent to `POST /v1/pair`. The device token lives in the
app's private preferences (backup off). A `diablo://pair?host=..&code=..` link pairs too, which is
how the emulator is paired against the fake hub. Unpair in Settings revokes the device on the hub.

First launch shows four pages: what he does on the wrist, pairing, the microphone, ready. Every
page can be skipped; back steps back a page. A skipped pairing leaves a Not paired button on the
home screen. Settings has Show the intro, which opens it with a close button.

## Building and checking

```bash
cd watch
scripts/create-avd.sh          # diablo_watch: Wear OS 6, small round (384 px, 320 dpi), rotary input
scripts/emulator.sh            # headless, capped; reuses an emulator that is already up
scripts/build.sh debug         # Gradle in a capped scope, swap forbidden
scripts/build.sh release       # minified, signed with this box's debug key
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
