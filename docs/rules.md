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

`guards.hook_settings()` is the list of PreToolUse hooks every claude session starts with: the lock
guard first, then guests (hub/character.py), the Gmail connector (hub/guards.py) and hub/rules.py. A new
hook is one more entry there. A session that has a key of its own asks the hub for the last two instead of reading the
database itself (docs/shell.md).
hub/agent.py asks the same `rules.refusal()` before each tool of the API brains.

A Bash call first meets hub/rules.sh, a plain `sh` that looks for a telling word, so `ls` never starts Python. With
one, hub/shellread.py reads the line the way a shell would and says which commands it runs, on which
machine and as whom. `grep sudo notes.txt` is a grep. hub/ghline.py reads a `gh` line the way gh does, so `-R` may stand anywhere, and every verb
that is not known to only look counts as sending text. `$(<notes.md)`, an exported variable and `/dev/stdin` are followed to the file they stand for.

The time limit is the CLI's own: `CLAUDE_CODE_AUTO_BACKGROUND_TIMEOUT_MS` (footprint.environment) hands
a running command to the background, so nothing is guessed and nothing runs twice. The CLI skips one that
starts with `sleep`, so the hook puts a no-op in front of it, and then it is handed over like any other.
A turn beside another keeps its session open until what it left running is done.

Watching and the reply check are in the hub itself, where it reads the session's stream.

## What counts as his yes

hub/approval.py reads it from the hub's database and never from what the model says:

- his own message that the turn answers, when it is an order that names the action, such as "merge 12 in
  lamp" or "restart nginx with sudo". A question, a condition or a no in it makes it no order.
- for a command as root, a yes in plain words of the last hour, in the same conversation (below).
- an ask_user card of the last hour, in the same conversation, whose approval showed the exact action and
  whose yes he picked: a root command with its machine, and the folder when a file in it is named from there,
  a merge by repo and number, a delete by id. A command is compared with the text the card was given, not
  with the shortened one it shows, and the reply carries a shortened one in full under the card.
- for merges, his standing yes for that repo (hub/standing.py).

A yes covers one action once, and each use leaves a file in `~/.local/state/diablo/approvals-used`. With
anything else the call is refused, and the refusal says how to ask. A command that fails after its yes
needs a new one.

### A yes in plain words

Diablo calls ask_user with `question` and `command` (and `machine` when fleet_run will run it) and no options.
The hub keeps the exact command, its machine and the user it runs as, and refuses at once what no yes could
cover: a command that is too long (8000 characters), cannot be followed, names a file by a relative path, runs
nothing as root, or also merges or deletes. His reply then ends with the question as an ordinary sentence, and
carries the whole command as a code block. There is no card, no buttons and no notification for it.

His very next line settles the question. hub/plainyes.py reads it, with no model in between:

- It has to open with a yes. Words about something else leave it a yes: "Yes, and fix the cards too", "yes, so
  that you don't have to ask again, no?".
- A word that could limit it, put it off or withdraw it makes it no yes, such as but, only, if, after, wait,
  tonight, in the morning or not, and so does naming only part of what the command touches or another machine, or asking something back.
- What is left has to be known: the yes again, the words of the question or the command, or a request plainly about
  something else, such as the lights. Any other word is no yes.
- "Sure" or "definitely" counts only when it stands alone or a yes follows, since both open many lines that are no yes.
- Only his own line counts, sent from his apps, his voice or Telegram. The locked desk cannot give it, nor a line said to a locked phone. A line
  he says before the question reached him or was said to its end, after something else was asked or said, as a reply to another message, or to the
  other persona does not count either.

A no or a stop after his yes takes back what has not run yet. A spoken yes to a question the hub sent by itself
counts only once that was said aloud.

The yes covers the whole line as it was asked, so a loop over another list or a pipe from another file needs its own.
When in doubt it is no yes, and a turn that fails ends the question. The question is then over, the turn carries a note with the reason, and Diablo asks again.
The words he adds to a picked yes on a card about a command as root are read the same way. For a merge or a
delete any word that could limit the yes still voids it.

A refusal of a command as root names what stood in the way: the condition he made, the yes that is over an hour old or used
up, the part of the command that differs, the other machine, or the text that was shortened.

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
