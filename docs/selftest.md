# Self-test

The hub looks over the whole fleet on its own, tells the owner about a new fault once, and starts a
fix thread for any fault with a code cause (hub/parts/selftest/selftest.py, #313). It runs two minutes after each
hub start and then every `selftest.every_min` minutes (45). Never on the standby.

## What one run checks

| check | how | fault |
| --- | --- | --- |
| services | one ssh call a box, `systemctl show` for each unit in `selftest.units` | a loaded unit that is not active, unless it is disabled and merely stopped (retested) |
| logs | the same call, `journalctl` for those units over the last hour | a line logged at `ERROR` or `CRITICAL`, repeated `selftest.repeat` (3) times or more; code cause when the unit is Diablo's own |
| Claude | `claude auth status` on every box in `t3.environments` | logged out, or the login expired |
| disk | `df` of `/` and the home | at `selftest.disk_pct` (90) or more |
| memory | `/proc/meminfo` | under `selftest.mem_pct` (8) available (retested) |
| T3 | `t3link.is_up` on every T3 box that answered ssh | the server does not answer (retested) |
| CI | the newest finished run of each workflow on main | it failed; code cause |
| phone | the newest `last_seen` of a paired phone | older than `selftest.phone_stale_h` (24) |

A box that does not answer ssh is skipped, and its open faults stay open until it answers again.
The boxes are the hub's fleet (hub/fleet.py). The probe is one small bash script a box, three
boxes at a time, so it is light on the Pi and far under any box's memory cap.

`selftest.units` (local.env `DIABLO_SELFTEST_UNITS`) is the units every box is checked for, comma
separated, with `;host=unit,unit` parts replacing the list for one box; `system:` before a unit
reads a system unit (the hub itself) instead of a user unit. A unit a box does not have is
ignored, so one list covers the whole fleet. T3 itself is checked by the T3 row, not as a unit,
since some boxes run it from the desktop app.

## What happens to a fault

Each fault has a stable key (`unit:<host>:<unit>`, `log:<hash of host, unit and the line with its
numbers taken out>`, `claude:<host>`, `ci:<workflow>`, ...). State lives in
`~/.local/state/diablo/selftest.json`: the open faults, the recently cleared ones and the fix
threads.

- A new fault that may pass on its own is looked at again after `selftest.retest_s` (90) and only
  counts when it is still there.
- New faults go to the app in one message (`meta.kind` `selftest`), and the first line of it is
  spoken at the desk when the screen is unlocked, the ears are idle and it is not night
  (`proactive.night`). `selftest.speak` off keeps it to the app.
- Red CI on main is always fixed, not only kept quiet. Every red workflow gets a fix thread, started without
  a message, and the Machines panel lists it until it is green. He hears about it only when that thread fails or ends with a `NEEDS <NAME>:` line, his name in capitals (hub/parts/t3/t3settle.py), or once
  when `selftest.fix_attempts` are spent and CI is still red, and that only while `checkins.github_builds` is on (off by default).
- A fault that clears and comes back within `selftest.quiet_h` (6) is not told again.
- A fault with a code cause gets one self_improvement T3 thread in the diablo project, on the
  first box of `selftest.fix_envs` (local.env `DIABLO_SELFTEST_FIX_ENVS`, else the T3 boxes in order) that has it, in a worktree from origin/main, on `selftest.fix_model` at `selftest.fix_effort` (Opus, high), with a
  watch and a task card. While that thread is queued, working or waiting, no other starts. Once it ended with
  the fault still there, the next one waits `selftest.fix_backoff_h` (6) hours times the attempts so
  far, and after `selftest.fix_attempts` (3) none starts until the fault clears. `selftest.fix` off
  stops fix threads, and so does a hub with no repo of his own code (`DIABLO_OWN_REPO=none`, or neither that nor
  `DIABLO_REPO` in local.env), which also leaves CI unchecked.

## Seeing it

The Machines panel ends with a Self-test list (last run, open faults, Fixing on those with a
thread) and a Run self-test button (`POST /v1/act` module `selftest`, action `run`). The brain has
the `self_test` tool: without arguments it reads the same, with `run: true` it starts a run.
`selftest.enabled` off stops the loop.
