# His shell without the hub's keys

A session of the claude CLI has the shell, and so whatever the hub's own user can reach. Two things keep the hub's keys out
of it (#458).

## The tools run in the hub

A session gets the hub's tools by address, `POST /v1/session/tools`, one MCP server in the hub itself (hub/toolroutes.py).
It has a key of its own for that (hub/session.py): made when its process starts and gone when that ends. The key says which
conversation, turn and persona calls. It opens the tools, those of his connections, and `/v1/gate/check` and
`/v1/session/hook/{rules,outside}`, where the hooks of the session ask what they cannot look up themselves. Every other
route answers 403, so nothing in a session can answer an approval or pair a device.

`brain.tools` set to `beside` goes back to the tools as a process beside the session, with the hub's token and database.

## The shell is shut in

Where bubblewrap works, the session and all it runs sit in a box of their own (hub/sandbox.py). In it the whole machine can be
read and nothing of it changed, but for this:

| can be written | not there at all |
|---|---|
| the hub's `home`, but for its `.claude` | the hub's folder, but for its code, `home`, `files`, the web build and the docs |
| the folders the setting `brain.writes` names, such as `~/Pictures` | `~/.config/diablo` but for the word lists, and `~/.local/state/diablo` but for `guard` |
| a `/tmp`, `/var/tmp` and `~/.cache` of its own, which its sessions share | the private keys of ssh |
| a new `~/.claude` in every session, with the box's settings and skills to read and the transcripts of the hub's sessions to write | the folders a part names with the hook `kept from his shell`, and the usual places for keys |
| | the processes outside, and every socket in `/run` and in his home but the two below |
| | keys in the environment, but for those the claude CLI and `gh` need |

So nothing that later runs outside can be changed from inside: his programs, the start files of his shell, his services, the
skills, memory and settings of other sessions, a program `~/.local/bin` points at, the plugins of a vault, the `.git` of a
repository. So a commit in a repository in one of those folders is made outside, such as in a T3 thread. A folder is only
read as a whole when its vault or repository is a link, when it cannot be looked into, or when it holds more repositories than can
be named; the log says so. The rest of what is in `brain.writes` is data, and nobody should run it unread. That goes for a
script, and for a vault or a repository a session makes there itself or that lies more than four folders deep.

With the token the app's sign-in leaves (hub/claudeauth.py) a session has no login file. Without one it has a copy of the login
`claude auth login` left. The hub brings a renewal to every session that runs, and takes one from inside only when it is a later one and
he has not signed in anew or out since.

Two sockets are doors of the hub's own (hub/shelldoors.py):

- ssh. An agent of the hub has the keys. Its door lists them and signs, and signs a login only for a box that proved which one
  it is, never for the hub's own. ssh has to be 8.9 or later for that.
- tailscale. `tailscale status` and `tailscale ping` answer, and nothing can be changed over it.

What the shell did with the rest it does another way:

- `hub_look` reads the hub's database with one SELECT. It never writes, `devices` and `pair_codes` stay closed, and a
  setting that is a key says only that it is set. For a day after the hub told him a login code, no text has it.
- ssh to the hub's own box is refused, since it leads out. So is anything as root on that box: he gets the command to run
  himself. As root on another box it goes over ssh, after his yes, as before (docs/rules.md).
- `systemctl` answers for the services of the system. Those of his own user it cannot ask; `journalctl --user` still reads them.
- What a command leaves running ends with its session.

A file a session names to the hub, such as a picture to show, is opened only when the session could see it itself, wherever a link
leads. When the rules look into a repository before a commit or a push, git runs in the box too, since the settings of a
repository can name programs.

`brain.sandbox` set to `off` goes back. A session takes up a change of either setting before its next turn. `brain.tools` on
`beside` turns the sandbox off too, since the tools then need the files it hides.

Setting it up is installing one package as root, such as `sudo apt install bubblewrap`, and restarting the hub. `curl` has
to be there too. Without them the shell runs as it did, and the hub says so in its log when it starts.

## What it does not hold

- Another box of his that this one reaches over ssh may reach back. Somebody who steers the brain onto that box and from there
  to the hub's is outside.
- A T3 thread works outside, which is what it is for. Whether a turn may start one is up to the gate (docs/rules.md).
- The login of the claude CLI and of `gh` can be read, since both run in there.
- Without the hub's own token a session can change its copy of the login into one that still looks like his, and the hub
  takes that over. Signing in again puts his own back once that session is over.
- A program `~/.local/bin` points at that is a single file in one of the folders is guarded until something outside puts a new
  file in its place, and again from the next session on.
