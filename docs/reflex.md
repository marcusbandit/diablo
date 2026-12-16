# The reflex: fast computer use

A prototype (#786), off by default and connected to nothing: no MCP tool, no voice turn. A mind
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
| `do` | `click` or `type` |
| `want` | what the step is for, a short phrase |
| `words` | labels to look for, the likeliest first |
| `expect` | words that show only once the step worked; needed, since they are the check |
| `text` | what to type, one line, never Enter or Tab |

## One step

1. **Look.** The window's accessibility tree through `hands.Tree`. When it has none, or holds nothing
   that fits the step, `grim` captures the window and `voice/reading.py` reads it: PP-OCRv5 mobile on
   the GPU, only where the frame changed since the last one.
2. **List.** Code scores every element against the step's words and keeps at most 8, each described
   by its kind, its words and where it sits ("left top, one of a column of 12").
3. **Ask Jev**, one request: which one, is the step harmless, and did the step before work.
4. **Guard.** The lock, the mouse still where it was left, the window in the same place, nothing lying
   over the target, and the target itself unchanged (its name, or its pixels in a fresh capture).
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
- Touch a password field, press Enter, or type into a field that already holds text.
- Type into a field it only sees as pixels: a click on a label does not prove where the keys go.
- Click an icon without a name. `look --icons` lists them, and the mind can decide.
- Run while the screen is locked, or when the lock cannot be read.

The word lists are a net, not a proof: a delete button labelled only "Go" under a harmless sentence
gets through the code and depends on Jev.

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

NUMBERS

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
and a Jev key are needed. Tests: tests/test_reflex.py.
