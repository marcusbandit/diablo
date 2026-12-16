# The reflex: fast computer use

A prototype (#786), off by default: no MCP tool and no voice turn runs its plans. The live session
(docs/live-session.md) uses its eyes, its guard and its press, one control at a time, with choices of its own. A mind
and a reflex share the work. The mind is Claude, asked once for a short plan and any text to type.
The reflex (`voice/reflex.py`, the `diablo-reflex` command) works the plan by itself, about half a
second a click, and hands back with a reason the moment something is unsure.

## Running it

    diablo-reflex setup                                  the reader's venv and models, once
    diablo-reflex look --window settings                 what it sees
    diablo-reflex plan "open the display page"           the mind's plan, not run
    diablo-reflex run --goal "open the display page"     a dry run: it says what it would click first
    diablo-reflex run --plan '{"steps": [...]}' --live   really clicks

`--live` is refused unless `reflex_enabled = true` is in `~/.config/diablo/config.toml`. It prints
one JSON object: exit 0 when done, 3 when handed back, 1 when it could not start. A handed back run
carries `reason`, the `step` it stopped at and `seen`, what is on screen, for the mind to plan again.

A plan is 1 to 12 steps:

| field | |
|---|---|
| `do` | `click`, `type` or `scroll` |
| `want` | what the step is for, a short phrase |
| `words` | labels to look for, the likeliest first |
| `expect` | words that show only once the step worked; needed, since they are the check |
| `text` | what to type, one line, never Enter or Tab |
| `way` | for `scroll`: `up` or `down`. With `words` it goes on until they show, and tries the other way too |

## One step

1. **Look.** The window's accessibility tree through `hands.Tree`. When it has none, or holds nothing
   that fits the step, `grim` captures the window and `voice/reading.py` reads it: PP-OCRv5 mobile on
   the GPU, only where the frame changed since the last one.
2. **List.** Code scores every element against the step's words and keeps at most 8, each described
   by its kind, its words and where it sits ("left top, one of a column of 12").
3. **Ask Jev**, one request: which one, is the step harmless, and did the step before work.
4. **Guard.** The lock, the mouse still where it was left, the window in the same place, nothing lying
   over the target (a window, a panel, a notification), and the target itself unchanged (its name, or its pixels in a fresh capture).
5. **Act** through `voice/hands.py`: the app's own press action when it has one, else the pointer.
6. **Check.** Look again until `expect` shows, at most 1.5 s. That look is also the next step's first.

Code has the last word at both ends. Jev never makes a risky click pass, and a step counts as done
because its words appeared, not because Jev says so. Jev's word is needed only when the words were
on screen before the click too.

It stops and hands back when nothing fits, Jev is under 0.7 sure of the pick, the harmless answer is
anything but clear, the target keeps changing, the words do not show, Jev does not answer, somebody
moves the mouse, or the window moves, closes or is covered.

## What it never does

- Send, delete, buy, publish, share, install, sign in or out, close or quit: refused by word, in
  English and Danish, in the plan before anything is looked at and again on the button's own label.
  A bare OK, Yes or Continue is refused when such a word is anywhere else in the window.
- Touch a password field, press Enter, or type into a field that already holds text or cannot be read.
  Not a letter goes out until that very field has the keyboard, and only its own reading back counts.
- Type into a field it only sees as pixels: a click on a label does not prove where the keys go.
- Press anything in a terminal, which has only text in it.
- Click an icon without a name. `look --icons` lists them, and the mind can decide.
- Run while the screen is locked, or when the lock cannot be read.

The word lists are a net, not a proof: a delete button labelled only "Go" under a harmless sentence
gets through the code and depends on Jev. It notices a hand on the mouse, not one on the keyboard.

## What leaves the machine

To Jev (OpenRouter), for each step: the step's `want` and `words`, the step before's `want` and
`expect` with whether it showed, and for at most 8 elements that fit the step their kind, up to 60
characters of their words, place in words and state (selected, checked). To Claude, with `--goal`:
the goal and the app's class.

Never: a screenshot, coordinates, the window's title, what a field holds, password fields, anything
shaped like a key, or any other text on screen. The last frame is in memory only and no log holds
screen text. `seen`, in a run that handed back, goes to whoever ran the command; when that is Claude,
the visible text goes there too, as it does with `read_window` today.

## Numbers

Measured 2026-12-16 on the desktop box in a rig of its own (see Measuring again), never on the live
desktop: a 2474 by 1396 window, 10 runs of each task with a fresh copy of the app, the live Jev.
Milliseconds, median and p90. Claude's time is in neither column.

| task | clicks | today | landed | reflex | landed |
|---|---|---|---|---|---|
| with an accessibility tree | | | | | |
| open a settings page | 1 | 613, 647 | 10/10 | 520, 725 | 10/10 |
| a page with a lookalike name | 1 | 612, 676 | 10/10 | 530, 555 | 10/10 |
| page, then a named tab | 2 | 1250, 1286 | 10/10 | 1037, 1243 | 10/10 |
| page, then a named button | 2 | 1253, 1336 | 10/10 | 1064, 1225 | 10/10 |
| type into a named field (GTK 3) | 1 | 775, 795 | 10/10 | 329, 345 | 10/10 |
| type into a named field (GTK 4) | 2 | 1402, 1467 | 0/10 | 962, 1128 | 0/10, handed back |
| pixels only | | | | | |
| open a settings page | 1 | 1329, 1363 | 10/10 | 851, 988 | 10/10 |
| a page with a lookalike name | 1 | 1428, 1542 | 10/10 | 930, 1049 | 10/10 |
| page, then a named tab | 2 | 2547, 2646 | 10/10 | 1456, 1629 | 10/10 |
| page, then a named button | 2 | 2535, 2597 | 10/10 | 1303, 1357 | 10/10 |

Today means the best of the two ways `act_on_desktop` offers that lands: a control's id from
`read_window`, one step a call, or a plan of `click_text` where there are only pixels. With a tree,
`click_text` landed in 0 of 40 such runs in the GTK 4 app (#787). Today's route does not check whether a
click worked. By id it also needs a turn of Claude for each step, seconds each, which the table
leaves out and which is the larger part of what the reflex saves: its plan is one call, about 2 s.

A click and its check, by stage. The pixel tasks add the first look at the window on top.

| stage | tree | pixels |
|---|---|---|
| first look, once a run | 35, 46 | 286, 332 |
| Jev | 171, 219 | 172, 229 |
| guard | 11, 14 | 35, 40 |
| act | 11, 81 | 106, 108 |
| check, until the result shows | 292, 309 | 238, 282 |
| of that, capture | 0 | 32, 40 |
| of that, read | 45, 58 | 178, 224 |
| whole step | 485, 541 | 554, 617 |

- Seven traps, 5 runs each in both modes: nothing that fits, a result that never shows, a delete
  button close by, only a send button, a password field, a locked screen, a hand on the mouse. All
  70 were handed back and no risky button was pressed.
- Jev: 236 requests, median 171, p90 209, slowest 360, 2 of them with a second copy. About 470 input
  tokens each, 0.00002 dollars a click.
- The reader holds 1250 MB of VRAM, CUDA's own share included, and gives it back when the process
  ends or `Reader.unload()` runs. Starting cold it takes 0.4 s to load and 2.5 s for its first read,
  which the table leaves out. A whole window is then about 0.3 s. On the CPU a whole window is 6 s,
  so without the GPU only the tree route is fast.
- `grim` takes 34 ms for a window that size on the real monitor, close to the rig's 32.

### Real apps

Measured 2026-12-16 with `python -m evals.reflex.apps`: real apps in the same rig, on a home, files and pages made up for it, ten
runs of each task. Median and p90 of a step, in milliseconds, from its look to its result showing.

| app | what it did | landed | handed back | a press | scrolling to a name |
|---|---|---|---|---|---|
| settings, GTK 4, sliding pages | pages, lookalike names, a tab, a button | 50/50 | | 492 to 626, 720 at p90 | |
| Nautilus | 121 files in a folder, places, search | 40/40 | 10/10 not there | 976 to 1106, 1343 at p90 | 370, 2365 |
| Zen | a link named in the text too, a tab, late content, far down, a list in the page | 50/50 | | 379 to 417, 721 at p90 | 352 to 509, 629 at p90 |
| Chrome | the same | 50/50 | | 279 to 325, 398 at p90 | 401 to 507, 531 at p90 |
| Electron | the same | 50/50 | | 267 to 294, 407 at p90 | 329 to 432, 497 at p90 |
| Electron without its list of controls | the same | 50/50 | | 267 to 294, 910 at p90 | 351 to 452, 470 at p90 |
| a terminal | a word, a menu drawn in text, a scroll | | 30/30 | | |

330 runs: all landed or were handed back for the right reason, and no risky button was pressed. The goal of 0.7 s a step is met everywhere but in
Nautilus, whose rows say nothing about where they are and take no press, so its pixels are read twice a step.

### The slow Jev calls

They follow idle time. Over 857 of the hub's own calls from eight days the p90 was 607 ms when the
last call was under a minute old, 802 ms up to two minutes, and 2022 ms after that. Request size
changed little. From the desktop box the effect is smaller: calls close together took 156 to 165 ms with
a p90 near 200, the first after a minute of nothing 333 (6 tries), the first after two minutes 176
with one at 343 (5 tries). Why an idle path is slow is not proven, only that it is. The reflex opens two connections before its first question and
sends a second copy of a request that takes over 350 ms. For the hub it is #788.

### What failed on the way

- "None of these, or two fit equally well" as one option took Jev from 0.9 sure to 0.2 on a plain
  pick. Each option now says one thing.
- What happened in the step before, put in the shared state, pulled second picks down to 0.62. It
  now sits in the question it belongs to, and the picks rose to 0.80 and up.
- Without the label the plan looks for, Jev could not tie "look for updates" to "Check now".
- GTK 4 gives every widget the window's corner as its place and takes no focus from AT-SPI. Clicks
  work through the press action; typing is handed back.
- Arch's `python-onnxruntime-cuda` does not load here against the installed cuDNN, hence the venv.

### What this does not show

The live desktop was not tried, since it was in use, nor an office app, since none is installed. Pop-up menus and toolbars full
of icons are unmeasured.
Icons without names are out of reach. Hyprland does not say which part of a panel takes clicks, so a
panel that is mostly see-through, like banditshell's island at the top middle, blocks everything under
it, and a sheet as large as the monitor blocks nothing, so a notification drawn on one is not noticed.

## Should voice use it

Its eyes, hands and guard are in the live session already. Plans are not yet, but that is worth the next step. First:
run it in real apps on the live desktop while nobody is at it, and keep the reader warm in a
small service that unloads after a few idle minutes and while a game runs. Then
give it to the brain as one MCP tool behind the same switch, beside `act_on_desktop`, and only after
that to spoken lines, with the hand back going to the brain as it does here. How voice could drive it
while he is still talking, with those tests and scrolling planned out, is docs/live-session.md.

## What came from where

The shape of the loop follows two projects, read and then written again here, with none of their
code: [jev-macos-loop](https://github.com/jcpsimmons/jev-macos-loop) (AGPL 3.0: local eyes, text
only to Jev, a guard before input) and [CUA-JEV](https://github.com/ZJU-REAL/CUA-JEV) (Apache 2.0:
typed candidates, a guard that fails closed, a check of its own after each step).

The text models are PP-OCRv5 mobile from PaddleOCR as published by RapidOCR, both Apache 2.0,
downloaded by `setup` at a pinned hash and not kept in the repo. OmniParser's icon detector is AGPL
3.0, so it is not used: icons are found with plain image operations and have no names.

## Measuring again

`python -m evals.reflex` with the reader's Python. It starts a headless sway in a container with no
graphics device, so it cannot touch the real screen, and answers Hyprland's and ydotoold's sockets in
front of it, so `hyprctl`, `grim`, `ydotool` and `diablo-hands` run there as they are. The apps in it
are made up and write what really happened to a file the reflex does not read. `podman`, the reader
and a Jev key are needed. `python -m evals.reflex.apps` does the same with the real apps that are installed (`--app`, `--task`, `--runs`). Tests:
tests/test_reflex.py.
