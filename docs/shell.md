# His shell without the hub's keys

A session of the claude CLI has the shell, and so whatever the hub's own user can reach. Two things keep the hub's keys out
of it (#458).

## The tools run in the hub

A session gets the hub's tools by address, `POST /v1/session/tools`, one MCP server in the hub itself (hub/toolroutes.py).
It has a key of its own for that (hub/session.py): made when it starts, gone when a turn beside another ends or the hub
restarts. The key says which conversation, turn and persona calls. It opens three routes: the tools, `/v1/gate/check` and
`/v1/session/hook/{rules,outside}`, where the hooks of the session ask what they cannot look up themselves. Every other
route answers 403, so nothing in a session can answer an approval or pair a device.

`brain.tools` set to `beside` goes back to the tools as a process beside the session, with the hub's token and database.

## The shell is shut in

Where bubblewrap works, the session and all it runs sit in a box of their own (hub/sandbox.py). In it:

| gone | still there |
|---|---|
| the hub's `config.toml`, `diablo.db` and their old copies | the hub's `home`, `files` and web build |
| what is in `~/.config/diablo`, but for the word lists | everything else in his home |
| the folders a part names with the hook `kept from his shell` | the internet, `git`, `gh` |
| the private keys of ssh | ssh itself: an agent of the hub signs |
| the processes outside, and the user's service manager | the journal |
| keys in the environment | those the claude CLI and `gh` need |

The hub's code can be read and not changed. The shell of the api brain is shut in the same way.

What the shell did with those it does another way:

- `hub_look` reads the hub's database with one SELECT. It never writes, `devices` and `pair_codes` stay closed, and a
  setting that is a key says only that it is set.
- ssh to the hub's own box is refused, since it leads out. So is anything as root on that box: he gets the command to run
  himself. As root on another box it goes over ssh, after his yes, as before (docs/rules.md).

`brain.sandbox` set to `off` goes back. A session takes up a change of either setting before its next turn. `brain.tools` on
`beside` turns the sandbox off too, since the tools then need the files it hides.

Setting it up is installing one package as root, such as `sudo apt install bubblewrap`, and restarting the hub. `curl` has
to be there too. Without them the shell runs as it did, and the hub says so in its log when it starts.

## What it does not hold

Another box of his that this one reaches over ssh may reach back. Somebody who steers the brain onto that box and from there
to the hub's is outside. The rules read ssh to this box and nothing further.
