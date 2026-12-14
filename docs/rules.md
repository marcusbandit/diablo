# Rules that hold by themselves

The charter tells Diablo and Milim how to behave. Six rules are too important to rest on a model
remembering them, so the hub holds them in code, for both voices, in fresh and resumed sessions.
They bind the hub's own sessions. T3 threads run elsewhere and own their pull requests.

| Rule | What it does | When it breaks |
| --- | --- | --- |
| root | refuses sudo, doas, pkexec, su, run0, `systemd-run` without `--user`, `machinectl shell` and ssh as root, also inside ssh, `sh -c`, a heredoc or a script's `-c` | refuses |
| merge, delete | refuses merging a pull request (gh, the GitHub API, T3, the automerge label) and deleting a T3 project, thread or worktree | refuses |
| private | refuses his name, addresses, phone and company numbers and secrets in a commit, a push, an issue or a pull request | refuses |
| watch | watches every thread after t3_thread_launch and t3_thread_send | logs, goes on |
| background | moves a command still running after 30 seconds to the background | logs, goes on |
| reply | replaces em and en dashes, rewrites a reply that is not English, Danish or Japanese | logs, goes on |

## Where each one sits

`lockguard.hook_settings()` is the list of PreToolUse hooks every claude session starts with: the lock
guard first, then guests (hub/character.py), the Gmail connector (hub/mailtools.py) and hub/rules.py. A new
hook is one more entry there.
hub/agent.py asks the same `rules.refusal()` before each tool of the API brains. OpenCode's own tools
have no hook, as with the lock; what it launches in T3 is watched and its replies are checked.

A Bash call first meets hub/rules.sh, a plain `sh` that looks for a telling word, so `ls` never starts Python. With
one, hub/shellread.py reads the line the way a shell would and says which commands it runs, on which
machine and as whom. `grep sudo notes.txt` is a grep.

The time limit is the CLI's own: `CLAUDE_CODE_AUTO_BACKGROUND_TIMEOUT_MS` (footprint.environment) hands
a running command to the background, so nothing is guessed and nothing runs twice. The CLI skips one that
starts with `sleep`, so the hook puts a no-op in front of it, and then it is handed over like any other.
A turn beside another keeps its session open until what it left running is done.

Watching and the reply check are in the hub itself, where it reads the session's stream.

## What counts as his yes

hub/approval.py reads it from the hub's database and never from what the model says:

- his own message that the turn answers, when it is an order that names the action, such as "merge 12 in
  lamp" or "restart nginx with sudo". A question, a condition or a no in it makes it no order.
- an ask_user card of the last hour, in the same conversation, whose approval showed the exact action and
  whose yes he picked. The card shows a root command in full, with its machine and the folder when a file in it is named from there,
  a merge by repo and number, a delete by id.
- for merges, his standing yes for that repo (hub/standing.py).

A yes covers one action once, and each use leaves a file in `~/.local/state/diablo/approvals-used`. With
anything else the call is refused, and the refusal says how to ask. A command that fails after its yes
needs a new one.

## Private details

hub/private.py gathers them when it needs them, from local.env, config.toml, the settings, the facts and
the name git commits with. What the hub cannot find, such as a company number kept elsewhere, goes in
`DIABLO_PRIVATE` or `DIABLO_PRIVATE_FILE` (deploy/local.env.example). None is written in this repo.

Checked are the command, the files it hands to gh, what a commit adds and the commits a push would send.
The check comes before the line runs, so text that only running it would tell, such as the output of a
script, is refused with a word on writing it to a file first. Who wrote a commit, and his GitHub handle,
are public and pass. His yes does not open this one.

## The log

`~/.local/state/diablo/rules.jsonl` has one line for each time a rule fired: the rule, the outcome, the tool
and a kind or a name such as `lamp#12`. It never holds a command, a text or a detail.
