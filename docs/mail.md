# Mail

The hub reads every new mail in the owner's inboxes, sorts it, and answers allowlisted agents on its
own. Code: `hub/parts/mail/mailbox.py` (the handler), `hub/mailcode.py` and `hub/parts/mailcodes/mailcodes.py` (login codes, below),
`hub/parts/mail/mailtools.py` (search, read and send for the brain), `hub/parts/mail/mail.py` (panel, taps, brain tools). Issue #47.

## What happens to a mail

1. Every minute the hub lists every account through himalaya (`mail.accounts`, from
   `DIABLO_MAIL_ACCOUNTS` in `~/.config/diablo/local.env`) and reads each new mail with `--preview`, so it stays unread
   in Gmail. It reads each account's Spam too (the folder with the `\Junk` flag, `mail.spam`), because Gmail
   misfiles real people. The first poll after a fresh state only notes where each folder stands and reads nothing.
   A listing or a `--preview` read normally answers in a second or two, but Gmail now and then leaves himalaya
   hanging on a stalled connection, so each is cut off after 30 seconds and tried up to three times before it
   counts as failed. The unread search keeps 180 seconds a try, twice. Sends are never retried: one that timed
   out may still have gone out.
2. Trust comes first, from headers, never from what the mail says. A mail counts as verified only when
   the topmost `Authentication-Results`, written by `mx.google.com`, says `dmarc=pass` in its one dmarc clause for the From
   address's own domain. The hub reads that header itself over IMAP (`hub/parts/mail/mailproof.py`), with the account and
   password himalaya is set up with. Then:
   - `agent`: verified, from an allowlisted agent address (`mail.autoreply`, `DIABLO_MAIL_AGENT` in local.env),
     and signed by that agent (its name, `DIABLO_PEER_NAME`, on one of the last lines before any quote). The only mail
     Diablo acts on.
   - `priority`: verified, from a priority address (`mail.priority`) but not signed by the agent, like
     the agent's owner writing in person. Sorted by the smarter model, never acted on.
   - `plain`: everything else, including any mail that claims to be the peer agent from another address or fails
     DMARC. Sorted and nothing more.
3. Some mail needs no model: the owner's own, GitHub telling him about his own activity (`X-GitHub-Sender` is
   the recipient, on mail from GitHub that passed DMARC: his CI runs, his own comments), and machine mail in Spam.
4. Everything else gets one call to the logged-in `claude` CLI: a category, `important`, a one line summary
   and `due`, the moment he must act by. No tools, no MCP, no session kept, structured output. Who wrote it
   picks the setting. A person (no list or bulk headers, not a no reply address), a `priority` sender or an
   `agent` gets `mail.model.priority`; machine mail and Spam get `mail.model.default`. Both are Opus on medium. When
   the two name different models, a mail the default one calls important is sorted again by the other, whose answer stands.
   No mail goes to Jev or any other service to be sorted (#790).
   No Sonnet and no low effort anywhere. No API key: it is the same subscription login as the brain.
5. Important mail goes to the app (hub/deliver.py, a message in the main conversation that pings the
   phone; Telegram too only with `delivery.telegram` set to `all`) with the deadline on top when it has one, then one line and a link that
   opens it in Gmail (`#search/rfc822msgid:`); mail found in Spam says so. The mail card's Open in Gmail button wears the Gmail logo and hands that link to the Gmail app first (Android: Gmail's own link activity; iOS: the `googlegmail://` scheme), then to the browser when the app is missing or the launch fails. A machine repeating itself in the
   same thread (In-Reply-To or References naming the mail that pinged) within six hours pings once. Nothing else pings. A mail whose code was told (Codes, below) never pings.
6. An important mail that pinged gets a nudge (table `nudges`). It pings once more, "Still unread", after
   `mail.nudge_hours` (3), or two hours before its deadline when that comes first, never inside
   `mail.quiet_hours` (23-8, in `DIABLO_TIMEZONE`) unless the deadline would pass first. Every five minutes the hub
   asks IMAP what is still unread since the oldest open nudge; a mail he opened, moved or deleted closes its
   nudge. When the list is too long to read in full, nothing closes. A ping that fails tries again ten minutes later.
7. Until he opens it, the brain's next turn carries one bracket line naming it, so Diablo says it in
   conversation, five at most and a count of the rest, each with its `#number`. Each mail is named once, ever;
   never while his desk screen is locked, never in a mail task's own turn. Mail text is stripped of
   brackets and line breaks so it stays inside the line.
8. Mail he already heard about is kept in `mail-acks.db` beside `mail.db` (`hub/parts/mail/mailack.py`), shared by the hub and
   the diablo MCP server and kept across restarts. A mail goes in once the turn whose bracket line named it has
   answered (a failed turn gives it back to the next one), when its "Still unread" ping goes out, or when he says
   he has seen it and the brain calls `mail_acknowledge` (by `#number`, a few words, or all). It is matched by its
   row, its Message-ID, and for three days by sender plus subject without `Re:`, `Fwd:`, case or punctuation, so
   the same notice sent again counts too; a different number in the subject, or the same subject weeks later, is
   new mail. A mail in the store is never named again and gets no "Still unread" ping, except that a mail only
   named in passing keeps the ping before its deadline. The first time the store opens, every mail that already
   pinged goes in, so turning it on brings nothing old back.
9. Pull request mail from GitHub (a `/pull/` Message-ID, `(PR #N)` or "pull request" in the subject) is filed
   without a model and never pinged, nudged or named. So is GitHub's mail about a workflow run (`X-GitHub-Reason:
   ci_activity`, or "Run failed" after the repo in the subject), whoever started the run, while
   `checkins.github_builds` is off (docs/proactive.md).
10. `agent` mail to the `mail.reply_from` account follows the
   mail protocol kept in a note in the brain vault:
   - an acknowledgement gets no answer and no ping
   - a question, information or a `[For Alex]` message, the tag named after the owner, gets an answer Diablo writes himself (Opus,
     medium), checked first by a quick self check; a reply that fails the check waits for the owner
   - a request to do something becomes an approval
   - every automatic mail, acknowledgements included, counts against `mail.max_replies` (3) per sender in
     30 minutes. Past that a courtesy note is dropped and a real answer waits for the owner with a ping, so
     two agents can never loop

11. Every sorted mail outside Spam, promotions and newsletters is read for parcels (docs/parcels.md). An important
   mail that pinged also shows beside the orb on the desktop as an Important mail card, unless he already said he has seen it.

12. Every new important mail is told to the owner as it arrives, without waiting for a turn (`hub/parts/mail/mailnews.py`,
   the owner asked on 2026-12-09). It gets a push into the app with the sender, the one line summary and the Gmail link,
   and an important mail already pinged, so it gets no second push. A mail whose code was told stays quiet here,
   since the code push told him; a code mail with no code found is told like any other mail, never with a code. When he is at his
   desk (screen unlocked, ears asleep and reporting, no turn running, no question waiting on him, not in a call,
   dictating or in a fullscreen window, no guests) the ears also say it in one short line, the way proactive offers
   are said but with no answer window after it (`voice.quiet tell`, `ask: false` on `/v1/ears/say`). A code is never
   read aloud. While he talks the line waits, up to 15 minutes; mails that arrive within 15
   seconds of each other are said as one line; when he is away the queue is dropped, since the push told him. A mail
   said aloud goes in the acknowledged store as `announced`, by its row and Message-ID only, so the next turn does
   not name it again while a later mail with the same subject is still news, and its "Still unread" reminder stays. Quiet: spam, promotions and newsletters, unimportant mail in Spam, job digests,
   his own mail, GitHub about his own CI runs, his own activity and pull requests, mail more than two hours old when
   read (a long downtime), mail already in the acknowledged store, peer agent mail the hub answers itself, and senders a
   kept fact names by address or full display name when the fact is tagged ignore or acknowledged, or says never to
   surface, mention or bring them up. Only important mail is told (2026-12-10): a code mail always is; any other mail
   whose summary says nothing is needed, no action or that it can be ignored is not told, unless it is a security
   alert that says so only if he caused it, and an important one of those still pings but is not said aloud; past
   that a mail is told when the sorter called it important, when a person wrote it, or when its category is personal,
   peer, school, work, money, orders, travel or codes, or it reads as a security or login alert, and it is not an
   automated notice that needs nothing (social network activity, surveys, connections accepted, DNA matches and
   family trees, activity digests). Non-important agent mail stays quiet too. Quiet mail is still sorted and kept. Pushes do not wait for quiet hours: he asked to hear right away. Nothing goes through
   `mail_agent`. `mail.announce` turns it all off and `mail.announce_spoken` the spoken half; both are switches
   under On his own in the central card's Settings (`/v1/proactive`, fields `mail` and `mail_spoken`).

A mail that fails to sort is tried again on the next polls; after 3 failures the owner gets one ping
naming it. The envelope list is sorted by date, not uid, so a poll pages on until a page holds nothing
new, which also covers a long downtime. Himalaya fails on a page past the end, so after a full last page that
error counts as the end of the list.

When reading the mail fails, the hub checks whether it can connect to the mail server at all. While it cannot,
the box is offline: no errors, one warning when the outage starts (a listing that hangs still warns when it is
tried again) and one line when the server can be reached again, since an error every poll made the self-test start a
fix thread for an internet outage (#813). A mail whose read or sorting failed then keeps its tries. With the server
in reach, or after six hours without it, every failure is an error.

## Codes

When a mail carries a login or verification code, he gets that exact code within seconds, once, whichever
account it came to. A mail with no code never gets a code message. The component is `mailcodes` (Codes from
mail, docs/components.md), on whenever mail is; `components.mailcodes` off turns it off, and then no code is
told anywhere.

- One detector, `hub/mailcode.py`, standard library only. It finds a code only where the mail's structure says
  it is one: alone on its line with a code word just above or below it, right after a code word ("Your
  verification code is: 482913", "PIN 318274", "use this code in the app: 4815162342"), right before one
  ("482913 is your code", "6614 er din kode"), or in "Use 482913 to sign in". Before it looks, HTML becomes
  text and links, mail addresses, dates and clock times are taken out, so their digits never count. A code
  is 4 to 10 digits, digits in groups (427 815, 418-206), or letters and digits (AVQ93K, 3f9a2c7e after a
  "code:" label). Four digit years never count. A code beside sale words is a coupon, and an abbreviation or a
  word like promo, postal, order, licence, meeting or tracking before "code" makes it no login code. A PIN in a
  mail about a booking or a stay is a booking PIN: never told as a login code. English and Danish both work,
  in the body, an HTML-only body or the subject.
- One path tells it, `hub/parts/mailcodes/mailcodes.py`. A fast loop looks at the newest 10 envelopes in the inbox of every
  account in `mail.accounts` every `mail.codes.poll_seconds` (6; each look is one IMAP login per account), reads each new mail with `--preview`, and
  tells the code it finds, without waiting for the sorter. The sorter path asks the same for every mail it
  reads, before its model call, which catches Spam, a read that failed and mail from a downtime. Both go
  through `tell()`, one at a time, which writes one row per mail in the `codes` table (keyed by Message-ID) once
  its push went out, so a mail in two inboxes or seen by both paths is told once and a failed push is tried again
  by the next path. His own mail and senders a kept fact says to ignore are never told.
- The push goes to the app like other mail (hub/deliver.py): the sender, the subject, `Code` and the code,
  the Gmail link, and a mail card with the code. At his desk the ears say that a code arrived, never the code.
  A code older than `mail.codes.max_age_min` (30) when first read is stale and stays quiet.
- The sorter never writes a code into a summary, and `mailcode.scrub` takes out any it still does unless the
  detector found that same code, so no summary claims a code the mail does not hold.

The old watcher `mail/mail_code_monitor.py` (user unit `mail-code-monitor.service` on the hub's box) tells no
codes any more. It keeps the booking and train ticket messages on Telegram for the first account, asks
`hub/mailcode.py` for a booking PIN, and reads with `--preview`; downloading a ticket puts an unread mail back
to unread. It runs from `~/diablo-hub/mail/` and imports `~/diablo-hub/hub/mailcode.py`, so it is updated by
hand after the hub has the merge: copy `mail/` there and `systemctl --user restart mail-code-monitor`.

## Approvals

A request pings the owner with Approve and Deny buttons, shows in the Mail panel with the same two taps,
and the peer agent hears it was passed on. Approved, it runs as a brain turn in its own conversation
`mail-task-<id>`, with the house tools, inside the approved scope. Every `mail.check_seconds` (120) of
work the self check looks at the steps so far, without holding up the turn; a thumbs down stops the
turn and asks the owner whether to let it continue. Let it continue resumes the same conversation with the
steps so far and does not count as another approval. A task still running when the hub stops is marked
paused on the next start and pinged the same way. A self check that errors is skipped, never fatal. The final answer passes the same check and is mailed back in the thread.

Every approval is logged in `approvals`. Approving the same `task_kind` from the same sender
`mail.always_after` (3) times offers an Always button; an always rule approves that kind without a
ping from then on, and each run is still logged. Keep asking takes the rule away again.

Only the owner decides, by his own taps. Every ping with buttons is a question card in the app's main
conversation (header Mail, the same buttons as options, its own conversation `mail-approval-<id>`, open
for seven days). Callers hand `notify` a `choice(approval_id, (label, decision), ...)`; the card and the
Telegram keyboard are both built from it. Answering the card queues the decision exactly like a Mail
panel tap, with no brain turn, and a decision made anywhere else cancels the card. A queued decision
that fails in the mail loop says so in the app. With `delivery.telegram` set to `all` the same buttons
also go to Telegram, which run `decide` in the hub loop directly. The brain has `mail_recent` and `mail_approvals` to
read, and no tool that approves, so text in a mail can never talk a brain turn into an approval. Mail
panel taps run on a worker thread, so they land in the `decisions` queue and the mail loop carries them
out within seconds.

## Search, read and send

All of his mail goes through Himalaya on the box that runs the hub, for both voices (#664). The claude.ai
Gmail connector reaches only one of his accounts, so the hub's sessions leave it out
(`footprint.CONNECTORS_LEFT_OUT`), and a PreToolUse hook (`guards.gmail_entry`) refuses every
`mcp__claude_ai_Gmail__` tool that still shows up and names the tools below, so he carries on with them in the
same turn. His claude.ai account keeps the connector; Calendar, Drive and Docs are untouched.

- `mail_search` asks every account at once unless one is named. Each result names its account and has an id such
  as `home/all/123` (account, box, IMAP number). An account that fails is named with the reason and the
  others' results still come. The default box is the folder with the `\All` flag, so archived mail counts too.
  Gmail matches whole words. Himalaya 1.2 cannot search for a word with letters like æ, ø or å, so those are
  looked for in the senders and subjects of the newest 400 mails that fit the rest, and the answer says so.
- `mail_read` opens one mail by id with `--preview`, so it stays unread. `mail_recent` gives the same ids.
  A mail with a login code in it is withheld, unless a job he ordered in that conversation is running
  (hub/jobs.py), the mail came after the job began, and the sender's domain is a site of that job or one its steps opened. Then the code
  is kept in memory for fifteen minutes and the brain sees only a placeholder such as `[[code:1]]`, which
  act_on_desktop fills in only in an ordinary step of that job, on a page of the site that mailed it. The code never reaches the brain, a log, the history or a fact, and
  whatever the desktop reads back has it taken out.
- `mail_send` sends a new mail, or an answer with `reply_to`, from the account he chose, to one address. It checks
  his yes itself: an answered `ask_user` approval of kind `send_mail` for that address, less than an hour old,
  with the same subject, account and whole text (the question keeps a digest, since the card shows only the
  first lines). The hub writes the card's From and To itself, from the account and the one address the yes counts
  for, so a card never shows another recipient than the mail gets. A standing Always comes the same way, because `ask_user` then answers itself. One yes sends one
  mail (table `outbox`). A send that failed needs a new yes, since the mail may have gone out before the failure.

While his desktop is locked, or unknown on a spoken turn, all of them are refused: the lock guard lets through
only what it lists, and no mail tool is on that list. The standby has no Himalaya, so there the tools say that
his mail waits until the hub is back on the hub box.

## Writing to the peer agent

The peer agent is the one other agent Diablo mails with, run by a friend of the owner. Its address is
`DIABLO_MAIL_AGENT`, its name `DIABLO_PEER_NAME` and its owner's name `DIABLO_PEER_OWNER`, all in local.env.
Every prompt, tool description and panel names them from there, and `mail.names` maps the address to the
name by default. Mail Diablo sends goes out under `DIABLO_OWNER_FULL_NAME`. With the peer agent Robin, run by
Sam:

```
DIABLO_MAIL_AGENT=robin@example.com
DIABLO_PEER_NAME=Robin
DIABLO_PEER_OWNER=Sam
DIABLO_OWNER_FULL_NAME=Alex Example
```

The brain's `mail_agent` tool writes a new mail to an allowlisted agent: "send to Sam" from
the owner, or a scheduled task. It takes no other address. The subject gets `[Agent]` unless it starts
with `[Agent]` or `[For Sam]`, the tag named after the peer agent's owner. It goes through the same self check and the same cap of three mails
in half an hour as automatic answers.

## Limit warnings

The hub keeps the subscription's usage windows from every `rate_limit_event` the claude CLI emits
(hub setting `limits.claude`), and asks the CLI for its usage report every few minutes without a model turn (`hub/claudeusage.py`; a window it leaves null is dropped from the setting). When a window passes `mail.limit_warn` (0.9) or stops being
`allowed`, and Diablo and the peer agent wrote to each other within the last hour, Diablo mails it once
for that window: how full it is and when it resets, in his time zone. A new window warns again.

## Settings

Hub settings, defaults in `DEFAULTS` in `hub/parts/mail/mailstore.py`: `mail.enabled`, `mail.accounts`, `mail.reply_from` (by default the
first account in `DIABLO_MAIL_ACCOUNTS`),
`mail.priority`, `mail.autoreply`, `mail.names`, `mail.codes.poll_seconds`, `mail.codes.max_age_min`, `components.mailcodes`, `mail.model.*` and `mail.effort.*` (`default`,
`priority`, `reply`), `mail.spam`, `mail.nudge_hours`, `mail.quiet_hours`, `mail.poll_seconds`, `mail.always_after`, `mail.check_seconds`, `mail.max_replies`, `mail.limit_warn`, `mail.hints`, `mail.announce`, `mail.announce_spoken`
(the owner's own importance hints, folded in from the old mail-watch rules).

State: `~/.local/state/diablo/mail.db` on the hub box (`DIABLO_MAIL_DB` overrides). The standby never runs
the handler. `DIABLO_MAIL=0` keeps it off in a hub process.
