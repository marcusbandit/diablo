# The app for Mac, Windows and Linux

`desktop/` is a window around the hub's web app (`web/`, served at `/app`). It adds what a browser tab
cannot do: an icon and a tray, a shortcut that brings it up from anywhere, start at login,
notifications that open the right place, and updates. It has no screens of its own except the one that
asks for the hub.

Get it from the newest `desktop-app-v*` release. The steps for each system are in the release and in
`desktop/RELEASE.md`.

## What it does

- **First start.** It asks for the hub. Hubs on the tailnet are listed when the `tailscale` program is
  there to ask; an address or a pairing link can be typed or pasted. Then the web app's own pairing page
  opens, with the code filled in when a pairing link was used.
- **The hub is away.** The window says so and goes on by itself when the hub answers again.
- **Closing the window** hides it. It stays connected so notifications arrive. Quit is in the tray.
- **The shortcut** is Ctrl+Shift+D, on a Mac Control+Shift+D. It hides the window when it is in front. GNOME on
  Wayland gives a shortcut only to an installed program, so there it needs a `diablo-desktop.desktop` for the AppImage in
  `~/.local/share/applications`.
- **Settings, App, This computer** in the web app has start at login, the shortcut, the version and the hub.
- **Links** to anything but the hub open in the normal browser.
- **Updates.** It looks at this repo's releases at the start and every six hours. On Windows and Linux it
  downloads the new version and installs it on a restart. macOS lets only signed apps replace
  themselves, so on a Mac it opens the release page.

What it keeps is one file, `diablo.json` in the app's own folder: the hub's address, the shortcut and
where the window was. The pairing token stays in the browser part's storage, as in a browser. Leaving a hub
clears everything the browser part kept of it.

## What the page may do

The page comes from the hub, so it gets as little of the computer as it can work with. The rules are in
`desktop/src/guard.ts` and are tested in `desktop/test/guard.test.ts` and in the packaged app.

- The page runs in Electron's sandbox, with no Node and no Electron in it.
- `window.diabloDesktop` has six calls: `read`, `change` (start at login and the shortcut), `show`,
  `update`, `leave` and `watch`. None of them takes a path, an address or a command. `change` refuses a shortcut
  with less than two keys held down, F1 to F24 aside, since Control+V and its like belong to every other program.
- Each call is checked in the main process: it has to come from the main window's top frame, from the
  paired hub's origin, under `/app/`. The screen that asks for the hub has three calls of its own, which
  the hub's page cannot reach. It is served from an address of its own, `diablo-app://`, so no page can read
  files.
- Of the browser's permissions it gets notifications, sound from the microphone, copying to the clipboard
  and full screen. The camera, the location, USB, Bluetooth and the rest are refused.
- The window never leaves the hub's origin. `http`, `https`, `mailto` and `tel` links go to the system; every other kind is
  dropped.
- A hub on plain http, which is what a tailnet address is, counts as a safe origin for the paired hub
  only. Without that the browser part refuses the microphone and notifications. It is read at the
  start of the app, so pairing with such a hub restarts the app once.
- The packaged app has Electron's Node switches turned off and loads its code only from its own
  checked archive (`electronFuses` in `desktop/electron-builder.yml`).

## Electron or Tauri

The same small window was built with both on GitHub's Mac (Apple chip) and Windows runners, on 2026-12-22, and
pointed at the same page. Memory is resident, counted over all of the app's processes.

| | Electron 44 | Tauri 2 |
|---|---|---|
| Installer, Windows | 106 MB | 1.6 MB |
| Installer, Mac | 111 MB | 2 MB |
| Memory, Windows | 323 MB, 98 private | 301 to 323 MB, 96 to 103 private |
| Memory, Mac | 416 MB | 178 to 217 MB |
| Build on the runner | about a minute | 3.5 to 4.5 minutes |
| Microphone on a hub at `http://` | works | missing: the page is not a safe origin and no setting makes it one |
| The page's notifications | shown, and a click comes back to the page | not shown; the notification plugin has no clicks on a computer |
| Browser engine | the Chrome the web app is tested in | Safari's on a Mac, Edge's on Windows |

It is Electron. The download is much larger and a Mac pays about 200 MB more memory, but a hub is
reached over plain http on a tailnet, and there Tauri has neither the microphone nor notifications. On
Windows both use the same memory.

## Signing

Nothing is signed, so both systems warn on the first start. `desktop/RELEASE.md` has the clicks.

| | Price | What it changes |
|---|---|---|
| Apple Developer Program | 99 USD a year | No warning on a Mac, and it can update itself there. The same account puts the iPhone app on a phone |
| Azure Artifact Signing | about 10 USD a month | Windows shows who made it. For people it is open in the USA and Canada only; for companies also in the EU and the UK |
| A code signing certificate | about 150 to 500 USD a year | The same, for anyone |

SmartScreen on Windows goes by how many people have run a file, so a new signed version can still warn for a
while. With an Apple account, `identity` and `notarize` in `desktop/electron-builder.yml` and the
certificate as `CSC_LINK` and `CSC_KEY_PASSWORD` in the repo's secrets are what is left to set.

## Working on it

    cd desktop
    bun install
    bun run typecheck && bun run test
    bun run build && bun run start

`bun run pack` makes the installers for the system it runs on. `bun run smoke <the app's program>` starts
the packaged app against `web/dev/fakehub.py` and uses it: it chooses the hub, pairs, tries what the
page may and may not do, gets a notification, clicks it, and leaves pictures in `desktop/captures/`. It needs
`web/dist` and uv.

`.github/workflows/desktop.yml` does this on a Mac, a Windows and a Linux runner when `desktop/` changes. A
change to a file of web/ or design/ that its build reads only runs the short check.
To publish, raise `version` in `desktop/package.json`; the merge makes the release
`desktop-app-vX.Y.Z` with the installers attached. A push that leaves the version alone builds nothing.
