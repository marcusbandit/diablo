# The iPhone app

`app/` is one Expo codebase for Android, the browser and the iPhone. The iPhone build has the same
screens; what only Android lets an app do is left out.

## What it does not have

| Left out | Why |
|---|---|
| His face over other apps, holding the power button | iOS lets no app draw over another or take the assistant's place |
| Wake by name, the voice page, reading replies aloud | They run in the Android module `app/modules/diablo-assist`. The microphone on the iPhone's keyboard still writes what is said. Talking to him out loud is #1068 |
| Notifications, a reminder on the lock screen too | The Android modules post them. An iPhone gets them only through Apple's push service, which needs the paid account: #1083 |
| Health and location, Google Health | They read Health Connect, which is Android's |
| Trips, calls by name, the bedtime nudge, the hook audit, `phone_command` | iOS shows an app neither other apps' notifications nor what is installed |
| Updating itself | TestFlight does it |

Each native module says `available: false` off Android, and a screen hides what hangs on it. The
pages about these things are not there on an iPhone at all (`ANDROID_PAGES` in `app/app/_layout.tsx`), so a
link cannot open one either. The iPhone app answers the hub's own `diablo://` links too, which on
Android belong to the old app. A new screen that needs an Android module goes on that list.

## In CI

`.github/workflows/iphone.yml` builds the app for the simulator, starts it there, pairs it with
`web/dev/fakehub.py`, opens each main screen, waits for its title and takes a picture (`app/ios-test/`). The pictures are the
run's artifact `iphone-screens`. It runs on a pull request that touches the iPhone's own files and on main
for any change to `app/`. The native build takes a while, so the built app is cached under a
fingerprint of everything native, and a change to the screens only swaps the JavaScript in it.

On a Mac with Xcode, uv and Maestro:

    app/scripts/ios-build.sh
    app/scripts/ios-shots.sh "iPhone 17"

## On a real iPhone

Apple runs an app on a phone only when it is signed by a developer account, which costs 99 USD a year.
Everything after that is ready: the workflow builds, signs and sends the app to TestFlight.

1. Turn on two-factor authentication for the Apple Account that will own it. Install the Apple
   Developer app on the iPhone, sign in, open Account and tap "Enroll Now". Choose Individual, use your legal name, scan an
   ID and pay. Apple can take a day or two to say yes.
2. On developer.apple.com/account open "Membership details" and copy the Team ID.
3. On the same page open Identifiers, press +, choose App IDs, then App. Description Diablo, Bundle
   ID explicit: `com.marcusrosado.diablo.next`. Press Continue, then Register.
4. On appstoreconnect.apple.com open Apps, press +, then New App. Platform iOS, a name that is
   free, the bundle ID from step 3, and any SKU. Press Create.
5. There open "Users and Access", Integrations, App Store Connect API, Team Keys, and generate a key with the
   Admin role. Copy the Issuer ID and the Key ID, and download the .p8 file. It can be downloaded once.
6. Put the four values in the repo's secrets, from the folder with the file:

       gh secret set APPLE_TEAM_ID -R marcusbandit/diablo
       gh secret set APPLE_ISSUER_ID -R marcusbandit/diablo
       gh secret set APPLE_KEY_ID -R marcusbandit/diablo
       gh secret set APPLE_KEY_P8 -R marcusbandit/diablo < AuthKey_XXXXXXXXXX.p8

7. On GitHub open Actions, iphone, Run workflow, tick the box for a real iPhone and press "Run workflow".
8. When the build shows under TestFlight in App Store Connect, make a group under Internal Testing and
   add yourself. Install TestFlight on the iPhone, open the mail from Apple on it and press Install.
9. Put the iPhone on the hub's network; with a hub on Tailscale that means the Tailscale app, signed in. In a
   browser that is paired open Devices, press "Pair a device", and scan the QR code with the iPhone's
   camera. On the page it opens press "open in the Diablo app", then "Pair" in Diablo.

Without the secrets step 7 builds the same app unsigned and stops, which shows that it compiles for a phone.
The app is built unsigned and signed as it is exported, so no device has to be registered with Apple.
A TestFlight build works for 90 days; run step 7 again for a new one. The signing and sending have not been run, since that
needs the account.
