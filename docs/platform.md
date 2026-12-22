# Platform

The desktop side of Diablo (voice/, presence/, pushup/, room/, pool/, deploy/) runs on Linux with
Hyprland and PipeWire today. Every place it reaches the operating system goes through one of the
seams below. Code that needs a seam asks the platform adapter in voice/platform/ for it, so the
core can run on a box where a seam is missing and modules can say which seams they need.

The adapters are `linux_hyprland` (wraps today's calls), `null` (runs anywhere, supports nothing),
and `macos` and `windows` (stubs on top of null). The voice config key `platform` picks one:
`auto` (the default) takes `linux_hyprland` on Linux with `HYPRLAND_INSTANCE_SIGNATURE` set, and
`null` everywhere else. `voice.platform.current()` returns the picked adapter and
`capabilities()` on it says which seams it implements.

The steps in issue #882 move the callers over one at a time. `voice.platform.act(seam, action, ...)`
runs one action and gives `(False, why)` on a platform without that seam, so its caller never has to
catch `Unsupported`.

## The desk snapshot

`voice.snapshot.take()` hands back a `Desk`: the focused window, the windows, the screens, the
players, the lock and the idle time, all through the seams. A part is read the first time it is
used and kept, so a reader waits only for what it needs and everybody who shares a `Desk` sees the
same moment.

| Part | Seam | Unknown |
|---|---|---|
| `active`, `windows`, `monitors` | `windows.look(part)`, the compositor's own answer, hidden and unmapped windows too | None; nothing focused is `{}` |
| `players` | `media.players()`, by name, those with something loaded | `{}` |
| `statuses` | `media.statuses()`, every player instance | `{}` |
| `locked` | `lock.locked()` | None, never "unlocked" |
| `idle_s` | `idle.idle_s()` | None, which it always is until a platform has a source |

Three readers take their parts from it:

- `commands.desktop_state()`, what a voice line carries to the hub: `active`, `windows`, `statuses`.
- `voice/surroundings.py`, the notes of a turn: `active`, `windows`, `monitors`. The look at the wake
  shares one `Desk` between these notes, `desktop_state()` and the picture.
- `python3 -m voice.quiet probe`, what the hub's goals read over ssh: `active`, `windows`, `monitors`,
  `players`. It asks the first compositor on the box (`instance=0`), since ssh brings no session.

The snapshot reads through `voice.platform.standing()`, which differs from `current()` in one way:
auto on Linux is `linux_hyprland` even while no compositor runs, because the players still answer
and a compositor that comes up later has to be found.

Two readers keep their own way of asking:

- `hub/lockguard.py` decides what a turn may do while the screen is locked. The hub cannot import
  voice/, and its probe is one shell line that needs neither Python nor the checkout on the desk. It
  also counts logind's LockedHint, which `locked` does not, and anything unreadable stays locked.
  The ears run the same line through `lock.secured()` and send the answer with their reports, so the
  hub asks over ssh only when it has no report it may trust.
- `room/room/signals.py` is a program of its own that does not load voice/. Its lock is logind's
  LockedHint, not the compositor's, its players carry the address and title of what they play, and it
  reads each on its own timer.

## Voice commands

`voice/commands.py` decides what a line means and keeps the history that undo walks back. What it does
goes through `input`, `windows`, `mixer`, `media` and `launch`. `voice/desktop.py` is what the Linux
input and clipboard are made of: ydotool for the mouse and keys, and a paste through the clipboard.

The acts on a video or a page (fullscreen, seeking, and play and pause in the focused window) call
`voice/hands.py`, which reads the page and presses keys in one plan. They run only on a platform that
has both `windows` and `input`.

## Sound

`voice/duck.py` and `voice/speakers.py` decide who goes quiet and when; they reach the sound through
`mixer`, `media` and `audio`:

- The duck turns streams down with `mixer.streams()` and `mixer.set_soft()`. `duck.PipeWire` is what the
  Linux mixer is made of. `mixer.set_volume()` is there for volumes an old run left down.
- The hold pauses with `media.playing()` and `media.tell()`, and asks `media.status()` whether a player
  came back. `media.control()` is for what he orders: a pause through it is one the hold never undoes.
- The speaker tap listens with `audio.monitor()` on `audio.default_output()`.
- Chimes, kept clips and the fallback for replies start with `audio.play_file()`.
- The goals hear what plays, and who holds a microphone, with `mixer.nodes()`.

On a platform without a mixer nothing is turned down, and gvoice's own rules (its media.py, which
starts programs itself) are left unloaded. A chime there makes no sound and stops nobody.

Replies and the microphone go through PortAudio (`voice/playback.py`, `voice/ears.py`). That runs on every
desktop system, and what rides on it, such as the clock of the mouth, is Diablo's own, so it has no
adapter. `voice/clips.py` tells from the process list that somebody else plays a clip. That is a look at
programs, not at the sound, and it stays there.

## Seeing

- The picture of a turn (`voice/surroundings.py`) is `capture.monitor()`. The pixels a click plan reads
  (`voice/reflex.py`) are `capture.grab()`. Both leave Diablo's own cards out (`voice/clean.py`).
- `accessibility.read()` gives `voice/reflex.py` a window's controls, and so the live mode built on it.
  `accessibility.ask()` has the browsers list theirs for as long as a live session lasts.
- `ocr.read()` finds the words in a picture already taken, `ocr.ocr()` those of a region of the screen.

A capture or a reading that could not be done gives None and the reason, for the caller to say.

`voice/hands.py` is what the Linux `accessibility` and `ocr` are made of: the walk through AT-SPI, the
capture and tesseract. It is also a program, `diablo-hands`, that reads and presses in one plan and whose
errors are its contract (docs/hands.md), so inside it the calls stay direct. `voice/reading.py` reads
pixels with models of its own and needs nothing from the desk.

## Opening things and notes

`launch.start()` goes to an app or starts it by name, `launch.browse()` takes an address to the browser, and
`launch.open()` hands a link or a file to its default app. The skills in `voice/apps.py`, a live session's
clauses, the goals' Spotify and `diablo-act` use them, and `notify.send()` shows a note. The list of apps
in `voice/apps.py` is what the Linux `launch` looks names up in.

`voice/window.py thread` still starts `xdg-open` itself. The hub runs it over ssh on the system Python, with
the session's environment filled in, and the seam's way of starting programs needs the packages of the ears.
The cards in `presence/` open links from QML.

## Between processes

The workers, the panel and the command line hand each other one line at a time: `ipc.listen(path, sink)`
puts every line sent to a path into a queue, and `ipc.reach(path)` is the way there for a writer, which
raises when nobody listens. `voice.platform.ipc()` gives the seam whatever `platform` says, since it needs no
compositor. A listener answers its socket and the named pipe, and a writer that finds no socket takes the
pipe, so the two ends may be of different versions. The pipe goes when nothing writes to it any more.

## Seams

Each row names the capability an adapter reports for it and the files that reach the system for it
themselves. A file that only asks the seam is not listed.

| Seam | Capability | Today | Files |
|---|---|---|---|
| Audio in | `audio` | the microphone through PortAudio (sounddevice); the speaker monitor with `parec` on `pactl get-default-sink`; recordings to a file with `pw-record` | voice/ears.py, voice/platform/linux_hyprland.py, deploy/setup/system.py |
| Audio out | `audio` | replies through PortAudio (voice/playback.py); chimes, kept clips and fallbacks with `pw-play` (its command line is in voice/chime.py) | voice/playback.py, voice/platform/linux_hyprland.py, presence/shell.qml, pushup/pushup, pushup/pushup_ui.py, deploy/setup/fishvoice.py |
| Mixer and ducking | `mixer` | `pw-dump` for the streams, `pw-cli set-param` for the soft volume, `pactl` for sink inputs, `wpctl` for the default volume | voice/duck.py, voice/quiet.py, voice/platform/linux_hyprland.py, presence/call.py, pushup/pushup, room/room/signals.py, deploy/setup/steps.py |
| Windows and workspaces | `windows` | `hyprctl -j` clients, activewindow, monitors, cursorpos, locked; Quickshell.Hyprland in the orb | voice/window.py, voice/desktop.py, voice/apps.py, voice/hands.py, voice/quiet.py, voice/clean.py, voice/tour.py, voice/liveaudit.py, presence/shell.qml, presence/TextPanel.qml, pushup/pushup, pushup/pushup_ui.py, room/room/signals.py, deploy/desktop.sh |
| Input | `input` | `ydotool` for the mouse and keys, `wtype` for keys and paste chords | voice/desktop.py, voice/hands.py, voice/modules/live/handwatch.py (reads his own mouse and keys), presence/shell.qml, deploy/desktop.sh, deploy/stagehand.sh |
| Screen capture | `capture` | `grim`, cleaned of Diablo's own cards (voice/clean.py, deploy/grim) | voice/clean.py, voice/hands.py, voice/platform/linux_hyprland.py, deploy/grim, pushup/scripts/live.sh |
| OCR | `ocr` | `tesseract` on a grim capture | voice/hands.py |
| Accessibility tree | `accessibility` | AT-SPI through `gi.repository.Atspi`; `busctl` on org.a11y.Status to have browsers list their controls | voice/hands.py, voice/platform/linux_hyprland.py |
| Clipboard | `clipboard` | `wl-copy`, `wl-paste` | voice/desktop.py, voice/apps.py, voice/platform/linux_hyprland.py, deploy/desktop.sh, presence/CardActions.qml |
| Media players | `media` | `playerctl` over MPRIS | voice/quiet.py, voice/speakers.py, voice/liveaudit.py, voice/platform/linux_hyprland.py, room/room/signals.py, pushup/pushup |
| Lock | `lock` | `hyprctl locked`, `loginctl` LockedHint, `hyprlock` to lock | voice/clean.py, voice/hands.py, voice/apps.py, room/room/signals.py, pushup/pushup, hub/lockguard.py in the ears' reports and over ssh |
| Idle | `idle` | no source on the desk yet, so `idle_s` in the desk snapshot is None | voice/snapshot.py |
| Notifications | `notify` | `notify-send`; room asks the session bus itself with `gdbus` | voice/platform/linux_hyprland.py, room/room/daemon.py |
| Launching apps and links | `launch` | `.desktop` entries for the app index, `xdg-open` for links and files, the launcher key for apps | voice/apps.py, voice/hands.py, voice/window.py, voice/platform/linux_hyprland.py, deploy/setup/steps.py, presence/CardActions.qml and the other cards that open a link |
| Overlay | `overlay` | Quickshell (presence/), Gtk4LayerShell (presence/webcard.py, pushup/pushup_ui.py) | presence/, pushup/pushup_ui.py |
| Services | `services` | systemd user units written from deploy/services/table.py and the modules' desk.py by deploy/services/systemd.py, with launchd and Windows as stubs beside it; `systemctl --user` | deploy/services/, deploy/*.service, deploy/*.timer, deploy/*-install.sh, voice/ears.py, voice/apps.py, pushup/install.sh, room/install.sh |
| Terminal | `terminal` | `tmux` for the pool panel, `kitty` and `foot` for windows he opens | pool/panel.py, voice/apps.py, presence/terminal.py, deploy/tmux-start.sh, deploy/stagehand.sh |
| Local IPC | `ipc` | one mailbox per path in ~/.local/state/diablo: a unix socket at `<path>.sock` and the named pipe at the path (voice/platform/mailbox.py) | hub/agent.py over ssh, deploy/oc-fast.sh, deploy/oc-think.sh, deploy/diablos.sh, all four still on the pipe |
| Camera | `camera` | V4L2, one process that owns the webcam | camera/server.py |

The overlay is `presence/`, with a null overlay beside it: `overlay.draws()` says whether anything shows the cards that
voice/presence.py keeps, and `overlay.boxes()` where it draws. The orb's program reads its files and its socket itself.

The voice side's protocols in voice/platform/base.py cover audio, mixer, windows, input, capture,
OCR, accessibility, clipboard, media, lock, idle, notify, launch, IPC and overlay. Services, terminal
and camera get theirs when their step in #882 moves them.

The hub reaches the desk in one way, hub/deskshell.py: a shell line run there, or a file copied there,
over ssh or straight through bash on a hub that is that box. `deskbox.run` builds a command in the
checkout on it, and the lock guard its probe. Nothing else in the hub calls ssh for the desk; a test
(tests/test_desk_calls.py) holds the list of files that reach other machines themselves.

## Adapter rules

- An adapter wraps what the code already does. It calls the existing function in voice/ where
  there is one, and the same command line where there is not. It adds no new behaviour.
- Reads return an empty answer (None, an empty list or dict) when the seam cannot answer. Where a
  read has a yes or no answer, None means unknown: a lock state nobody could read is not
  "unlocked".
- Actions return `(ok, why)`, the shape the voice skills already use, and raise `Unsupported`
  on an adapter without the seam.
- `capabilities()` lists exactly the seams the adapter implements, never the ones it stubs, `overlay` only
  where presence/ can draw. `report()` is the same as `{capability: true or false}`, what the ears send the hub
  with their reports. The hub turns its desk tools off by it, one by one (docs/components.md, On and off).
  linux_hyprland leaves `idle` to the null seam and does not report it.

## Desk modules

The hub's components (docs/components.md) are the model. A desk module can be switched off, and it says what it
is in one light file: a file or a folder of `voice/modules/` for a part of the ears, or `desk.py` in a folder at the top of the
checkout. The registry (`voice/modules/__init__.py`) finds them by looking, so adding the file adds the module and
deleting the folder takes it out. What only that module uses lies in its folder:

- `ID`: short name, used in config and in reports.
- `TITLE`: shown in `diablo setup components` and the app.
- `NEEDS`: what it needs, built from the shapes in `voice/need.py`: `program(...)` for a program on this
  box, `config(...)` for a config.toml key, `env(...)` for local.env, `file(...)` for a path or the one a
  config.toml key names, `module(...)` for another module, `check(...)` for a function, and
  `capability("windows")`, met when the platform adapter reports that seam.
- `UNITS`: the services it brings, each a `Service` that deploy/services writes its unit from, or only the name of one
  the folder installs itself. `diablo setup` offers them only while the module is not switched off.
- `LINE`: `file:function` in voice/ that takes a spoken line for itself and answers None to the rest, as the workout
  card does.
- `start(ctx)` and `stop()`: begin and end its loops; both safe to call twice. `ctx.cfg` is the voice config.

A module leaves out what it does not use.

On and off live under `[modules]` in `~/.config/diablo/config.toml`:

    [modules]
    pushup = false
    room = true

A module is on when it is not switched off and every need is met. The ears read that once, when they start. What a
module stands for is loaded when it starts or is first used, so one that is off is not imported and starts no thread.

| Module | Needs | Off |
|---|---|---|
| `live` | windows, input, `hands` | no speech control, no open microphone; the words that start it are a request like any other |
| `hands` | windows, input | `diablo-hands` refuses, whatever the needs say; it reads the switch on every call |
| `dictation` | gvoice's token | nobody watches gvoice, so a name in a dictated sentence can wake him |
| `nearmiss` | nothing | no clip is kept and none is offered for judging; those already kept stay until it is on again |
| `talkover` | `deploy/talkover-install.sh` run on this box | he stops only when he hears his name (docs/ears.md, Talking over him) |
| `presence` | windows, Quickshell | the null overlay: no card is kept for anybody to draw |
| `pushup` | its command installed | the workout card takes no spoken line |
| `room` | windows, its command installed | setup does not offer it |
| `people`, `camera`, `vision`, `accent` | their install script run here | setup does not offer it |

Switching a module off never stops a service that already runs. `diablo setup components` names it, with the command
that does. After deleting a folder that brings `Service` rows, delete its files in deploy/ too.

Streamer mode's watch on OBS (`voice/onair.py`) and the look the goals take (`voice/quiet.py probe`) are not modules:
the first keeps private things off a stream, and the second carries whether he is on a call or dictating.

`python3 -m voice.modules` prints the list with what each still needs (`--json` for programs), and
`diablo setup components` shows it below the hub's on a box with the desktop role.

The hub hears the desk's capabilities (hub/deskcan.py), not its modules.
