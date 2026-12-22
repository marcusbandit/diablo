# Diablo as the body for any agent

A plan. Nothing in it is built yet. Written 2026-12-22 against `main` at `37e99de7`; every
`file:line` is for that commit. Related issues: #460 (any provider as the brain), #443 (retire the
pool era and opencode), #457 and #458 (the hub clears every action), #449 (owner, fleet and persona
from config).

## Summary

The body is mostly separate already. Every client (the ears, the orb, the app, the watch, Telegram,
the web app) talks to the hub through one stream, `POST /v1/chat` with `stream: true`, and never to
a model. The house tools are one MCP server. Components switch features on and off. The tangle is
inside the hub: the switchboard in hub/brains.py has three backends (`claude`, `opencode`, `api`),
but the body only works in full on one of them. Spoken streaming, the intro line, packs, follow ups
that join a running turn, turns beside a busy one, and the personas talking to each other are all
switched on by `chosen == "claude"`. Any other backend answers once, at the end, in one piece.

The three biggest ties to Claude Code:

1. The session protocol. `ClaudeSession` (hub/brains.py:440) drives `claude -p` in stream-json
   and reads Claude Code's own events: the uuid echo of each line, partial message deltas, control
   requests to switch model, `--fork-session`, compaction and background task events. The body's
   best features are written against those events, not against an interface.
2. The safety rules are Claude Code hooks. The lock guard, guests, streamer mode, the Gmail
   connector ban and the merge, root and privacy rules reach the CLI's own shell and T3 tools only
   as PreToolUse hooks (hub/lockguard.py:413). A brain with a shell of its own and no such hook
   would run past all of them.
3. The rest of the house leans on the CLI too. Every small text job (reply checks, summaries, the
   tutor, meal photos, skill learning, about 15 callers) is a one-shot `claude -p` through
   `threads.Quick` (hub/threads.py:631). Usage limits, sign-in, skills and the history of tool
   calls come from Claude Code's own files and events.

T3 Code is already a component (`t3`) and most of it switches off cleanly. What does not: task
cards, the waiting list and thread settling are built on T3 threads, the handoff note names a T3
model selection for Claude, and nine places skip the `t3` gate.

The proposal, in one paragraph: one small brain interface inside the hub, with an adapter per
brain. A session can be opened or resumed, given a turn, fed one more line, cancelled, switched to
another model and closed. A turn yields neutral events: text, message end, tool call, tool result,
usage, compaction and the end of the turn. Each adapter declares capabilities, and the body asks
for a capability where it now asks for the name `claude`. Every tool a brain runs on its own passes
one policy check on every call: through the PreToolUse hook for Claude, in process for the api
brain, and for an ACP agent only when its shell and file writes run through the hub; a brain that
cannot be checked that way gets the hub's tools and none of its own. Tools reach any brain through
the existing MCP server. Claude's stream-json stays the first adapter and the default. The Agent
Client Protocol (ACP) is the seam for every other agent program. The api brain covers plain
OpenAI-compatible providers. A second, tiny seam, `complete(system, text)`, takes over the
one-shot CLI calls. T3 becomes the first work runner behind an interface the task cards read.

The order of work is thirteen steps, each shipping with the owner's setup unchanged. The first
eight change nothing the owner sees on the `claude` backend.

The owner decides which brains come first, whether ACP is the main seam, what Claude-only features
do on other brains, and the product name. Each has a recommendation at the end. The licence is
decided: Apache-2.0.

## Where the seam goes

```
 ears    orb    app    watch    telegram    web
   \      |      |       |         |        /
   POST /v1/chat  ndjson: brain, say, step, done       already neutral (hub/server.py:120)
                        |
               hub/brains.py _ask                       body logic: routing, packs, intro,
                        |                               follow ups, personas, policy
        +---------------+----------------+
   ClaudeSession     run_opencode      run_api           the seam to free
        |                 |               |
   claude CLI        opencode CLI    agent.py + llm.py
        \_________________|_______________/
                          |
           hub/mcp_server.py, house tools over MCP      already neutral
           t3-<host> MCP servers, T3 Code               optional (component t3)
```

The new interface replaces the three `run_*` paths. Nothing above it changes for a client.

## Ties to Claude Code

Hard: the feature breaks or quietly goes away on another brain. Incidental: a name, a default or a
label that a setting or a rename fixes.

### Sessions and the stream (hub/brains.py)

- hub/brains.py:500-547 hard. `spawn` builds the argv: `-p`, `--input-format stream-json`,
  `--output-format stream-json`, `--include-partial-messages`, `--replay-user-messages`,
  `--permission-mode bypassPermissions`, `--mcp-config`, `--system-prompt-snapshot off`, and
  `--resume`, `--session-id` or `--fork-session`.
- hub/brains.py:587-638 hard. `control`, `switch`, `prime`: a `control_request` with `set_model`
  or `apply_flag_settings` moves a live process to another model or effort.
- hub/brains.py:661-731 hard. `turn` and `feed`: a turn is one `user` line with a uuid; a follow
  up is a second line written into the running turn, counted as read only when the CLI echoes its
  uuid.
- hub/brains.py:733-807 hard. `note_system`, `stray`, `linger`, `drain`: `background_tasks_changed`,
  `compact_boundary`, and turns the CLI runs on its own when a background command ends.
- hub/brains.py:809-979 hard. `_read`: the session id from `system init` (892), `rate_limit_event`
  (899), `stream_event` text deltas and `message_delta` stop reasons decide which words are spoken
  (903), `assistant` usage gives the context size, `result` gives `total_cost_usd` (952), and the
  CLI's login error is kept out of speech (832).
- hub/brains.py:998 hard. `record_limits` keeps the plan's usage windows from `rate_limit_event`.
- hub/brains.py:1021-1122 hard. `Lanes`, the older session per thread, only for claude.
- hub/brains.py:1244-1307 hard. `run_side`: a turn beside a busy one is a `--fork-session` of the
  persona's session. talk_to_milim and talk_to_diablo use it and refuse on any other backend
  (hub/talk.py:199, 206).
- hub/brains.py:1358 hard. `join_turn` hands a follow up to the running turn through `feed`
  (hub/followup.py:42).
- hub/brains.py:1532-1563 hard. `run_claude` recovers from "No conversation found" on stderr.
- hub/brains.py:2286-2673 hard. `_ask` and its helpers ask `chosen == "claude"` 18 times. The body
  features behind them: the intro line (2286, 2356, 2361), the quick context card and desk
  questions (2288), the beat while he works (2371), packs (2406), turns beside a busy one (2438,
  2440), follow ups that join the running turn (2441, 2542), the persona lock that lets a line to
  the idle persona run beside the other (2490), and the persona's own or rolling session
  (2502-2511). The rest pick the session to run in (2550, 2649), write a log line (2486) and
  describe the brain (2673). Beside them, `laned` (1122), `keep_warm` (1433) and the rolling memory
  marks (2624) test the backend name, and a reply from any other backend gets the whole-text reply
  check instead of the streamed one (2579). `run_opencode` (1587) takes no `on_say`, so nothing is
  spoken until the end.
- hub/threads.py:599-601, hub/rolling.py:148, hub/context.py:407, hub/learn.py:153 hard. The
  backend name `claude` is read as "a warm session already holds this turn" or "a transcript
  exists". That is a capability, not a name.
- hub/brains.py:2076-2083 hard. The handoff note tells the brain to launch T3 work with
  `modelSelection {instanceId: claudeAgent ...}`: tied to Claude and T3 at once.
- hub/brains.py:142-151 incidental. Default models `claude-sonnet-5-5` and a Fireworks model; effort
  in `brain.claude.effort`.

### One-shot calls

- hub/threads.py:624-711 hard. `Quick`: one `claude -p` per call with `--tools ""`,
  `--strict-mcp-config`, `--no-session-persistence`, a spare process kept warm. Callers:
  hub/replycheck.py:164 (every reply that needs a rewrite), hub/rolling.py:336 (the summary),
  hub/learn.py:86-87, hub/parts/workout/plainwords.py:58, hub/parts/practice/practice.py:209, hub/sumup.py:78,
  hub/parts/reminders/reminderfit.py:308, hub/parts/phone/hooknames.py:57, hub/parts/practice/tutor.py:352, hub/threads.py:710-711.
- hub/parts/meals/meals.py:885, hub/parts/food/pizza.py:730 hard. Images go through `Quick` as Anthropic
  image blocks.
- hub/parts/mail/mailbox.py:581-620 hard. Mail triage runs `claude -p --output-format json --json-schema`
  and reads `structured_output`.
- voice/modules/live/live.py:2254-2352 hard. The live session keeps its own warm `claude -p` mind on the desktop
  box: one process open between questions, partial text spoken early, an `interrupt` control
  request when he talks over it (2298), `total_cost_usd` and a `get_usage` control request. voice/reflex.py:686 runs
  `claude -p --model opus` for a hands plan. Both bypass the hub.

### Tools and their names

- hub/packs.py:5-7, 239-245 hard. A pack tells the model to load its tools "in one tool search"
  with `select:mcp__diablo__x,...`: Claude's deferred tools and ToolSearch.
- hub/packs.py:108, 123-125, 225, 240 and hub/charter.py:101, 129, 182 hard. The charter and packs
  spell `mcp__diablo__*`, `mcp__t3-<machine>__*` and the claude.ai Calendar and Drive connectors,
  which exist only inside Claude Code.
- hub/mcp_server.py:29-33, 344 incidental. `_meta {"anthropic/alwaysLoad": true}` keeps quick tools
  out of tool search. Other clients ignore it.
- hub/footprint.py:38-40 hard. `BUILTINS` (Bash, Read, Write, Edit, Skill, ToolSearch, WebSearch,
  WebFetch, TaskStop) and `CONNECTORS_LEFT_OUT`.
- hub/events.py:69-71, hub/busy.py:24-25 incidental. Plain labels for Claude's built-in tools.

### Policy hooks

- hub/lockguard.py:413-445 hard. `hook_settings` is the one place a PreToolUse hook is added: the
  lock guard on every tool, then guests (hub/character.py:285), streamer mode
  (hub/streamer.py:380), the Gmail connector ban (hub/parts/mail/mailtools.py:52) and the rules
  (hub/rules.py:225). The hook reads `tool_name` and `tool_input` on stdin; exit 2 blocks.
- hub/rules.py:94-97, 225-250 hard. The rules match Claude's tool names: `Bash` for the shell and
  the `mcp__t3-` prefix. `hookSpecificOutput.updatedInput` rewrites a Bash call to run in the
  background (207-210).
- hub/lockguard.py:48, 345-360, hub/character.py:49-52, hub/streamer.py:45, hub/private.py:552-553,
  hub/risky.py:19-20 hard. Safe lists and matchers name Claude's tools (Write, Edit, MultiEdit,
  NotebookEdit, Bash, Read, Grep, Glob).
- hub/footprint.py:47-90 hard. The session's diet is CLI settings and environment: the box's own
  hooks carried over, `claudeMdExcludes`, `deniedMcpServers`, `cleanupPeriodDays`,
  `--setting-sources project`, `--tools`, `CLAUDE_CODE_*` variables.
- What is portable already: the checks themselves. hub/mcp_server.py:1490-1491 and
  hub/agent.py:995-998 call the same `refusal()` functions in process. Only the hook transport and
  the tool names are Claude's.

### Skills, transcripts and history

- hub/brains.py:103-127, hub/skillbook.py:52-60 hard. Skills are folders under
  `<brain home>/.claude/skills`, loaded by Claude Code's `Skill` tool. The save_skill,
  forget_skill and list_skills tools are portable.
- hub/transcripts.py:47-223, hub/history.py:11 hard. The `steps` table (every tool call and result,
  append only) is filled only by parsing Claude Code's JSONL under `~/.claude/projects`, and
  `guard()` writes `cleanupPeriodDays` into the box's `~/.claude/settings.json`.
- hub/learn.py:227-290 hard. Skill learning reads the turn's transcript file by session id.
- hub/charter.py:47-48 incidental. Points the model at Claude Code's rule and skill folders.

### Sign-in, usage, limits and models

- hub/claudeauth.py (whole file), hub/server.py:3420-3462 hard. `claude setup-token` in a pty, the
  OAuth link and token patterns, `CLAUDE_CODE_OAUTH_TOKEN`, the `claude_auth` event and the
  `/v1/claude/*` routes. The app's sign-in screen reads them: app/src/ui/Claude.tsx,
  app/src/engine/engine.ts:1182-1206, app/src/engine/hub.ts:451-462.
- hub/brains.py:1690-1725 hard. While Claude waits for a sign-in, Gemini through OpenRouter answers
  and the reply says "Claude needs signing in again".
- hub/claudeusage.py:26-40, 130-170, hub/dailylimit.py:1-3, hub/usage.py:239-270, 663-713,
  hub/parts/mail/mailbox.py:1044-1051 hard. The plan's five hour and weekly windows, a `get_usage` control
  request, `modelUsage` cost and cache tokens, and a daily share taken from the weekly window.
- hub/parts/selftest/selftest.py:124-136, 253-272 hard. Runs `claude auth status` on every T3 box.
- hub/models.py:14-18 hard in part. `OPUS = "claude-opus-5-6"` and `ENV` with
  `ANTHROPIC_DEFAULT_HAIKU_MODEL` for every claude process.
- hub/route.py:50-59, 79-93 incidental. Tier defaults are `claude-opus-5-6|medium`; the
  `model|effort` pair itself is neutral.
- hub/parts/telegram/bot.py:48-49, 497-509, hub/server.py:3320-3343, hub/settings.py:60-65 incidental.
  `/brain` and `PUT /v1/brain` write `brain.claude.*` keys.
- hub/components.py:140-143, 186 incidental. The `brain` need is `shutil.which(backend)`, labelled
  "Claude Code logged in".
- deploy/setup/steps.py:340-405 hard. The wizard offers claude or api and runs
  `claude auth login` and `claude auth status`.

### Clients

- hub/server.py:120, 1021, 1189 incidental. The stream's first line is `{"brain": "claude"}`;
  voice/ears.py:941 only checks the key is there.
- voice/ears.py:3493 and presence/Settings.qml:105 incidental. Names and labels.
- web/src/views/composer/ModelPill.tsx, packages/hub/src/types.ts:151-154 incidental. `BrainInfo`
  `{backend, model, effort}` is already neutral.
- pool/ and core/ have no Claude ties: pool/brains.py and core/src/brains.rs speak
  OpenAI-compatible `/chat/completions`.

### Evals

- evals/voice/run.py:7-16, 40-45, 201-222 hard. The voice eval subclasses `ClaudeSession`, calls
  `run_claude` and starts fake tools through `--mcp-config` (evals/voice/fake_tools.py:9).
  evals/live and evals/reflex inherit voice/modules/live/live.py and voice/reflex.py.

## Ties to T3 Code

The `t3` component (hub/components.py:200-202) gates `t3_where`, `watch_t3_thread`, the `t3` packs
and the T3 loops. Most T3 code degrades through one choke point, `t3link.environments()`
(hub/parts/t3/t3link.py:43), which is empty while the component is off.

### Transport and sign-in

- hub/parts/t3/t3link.py:26, 70-144 hard. `t3 pair` over ssh mints a pairing code; T3's own OAuth
  (register, pairing-code decision, token with PKCE).
- hub/parts/t3/t3link.py:212-326 hard. `mcp_servers()` builds the `t3-<env>` HTTP MCP entries;
  `call_tool` is every hub-side T3 call. Gated through `environments()`.
- hub/brains.py:239, 1435-1436 incidental. The T3 servers join each claude session's MCP config.
- hub/server.py:3368-3465, hub/parts/telegram/bot.py:541-546 incidental. `/v1/t3*` routes and the `/t3` command;
  not gated, empty when off.

### Thread lifecycle

- hub/parts/t3/autowatch.py:20-99 hard. Parses the claude stream for `mcp__t3-<env>__t3_thread_launch` and
  `t3_thread_send` and watches what was launched.
- hub/mcp_server.py:476-514, hub/db.py:71-79, 1824-1885 hard. `watch_t3_thread` and the
  `t3_watches` table.
- hub/parts/t3/watch.py:101-236, hub/parts/t3/t3threads.py:26-264 hard. Polling, `[t3 event]` turns, T3 link
  formats, thread state from `pendingRequestCount`, `activeRunId`, `pendingBackgroundTasks`.
- hub/parts/t3/t3settle.py (whole file) hard. Settling, follow ups, held threads, `t3-finish.json`.
- hub/parts/t3/pulls.py:47-74 hard; 78-181 neutral. Open pull requests come from T3, the GitHub half
  does not.
- hub/parts/t3/newthread.py:74-179, hub/parts/selftest/selftest.py:419-442, hub/parts/desktop/interview.py:386-400 hard. The "new thread"
  voice command, self-test fix threads and interview notes all launch or message T3 threads.

### Task cards and the waiting list

- hub/tasks.py:381-408, 412-610 hard. The sweep treats `source` starting with `t3:` apart;
  `kind_of_project` reads T3's repository identity; `read_ask` reads `t3_pending_request`.
- hub/parts/desktop/waiting.py:171-198, 503-547, 643-657 hard. T3 cards count as requests or held only through
  `t3_watches`; a T3 card cannot be dismissed ("This can only be answered in T3").
- hub/parts/desktop/checkins.py:1392-1500 hard. Answers T3 requests aloud; switched by `checkins.t3`, not by the
  component.
- hub/server.py:1926-1945 hard. A tap on a held card goes straight to `t3settle.answer`.

### Charter, packs, safety, fleet and clients

- hub/charter.py:90-115 incidental, inside `@if t3`. hub/charter.py:46, 125, 129, 213, 230
  incidental, outside it.
- hub/packs.py:22-241 hard. `T3_GROUPS` and live grouping from T3's tool lists; gated.
- hub/rules.py:38-41, hub/risky.py:20-152 hard. The merge and delete rules match T3 tool names and
  `.t3/worktrees` paths.
- hub/fleet.py:49-128, hub/components.py:197-202 hard. The `t3` flag on a box, `work_host`, and the
  `wake` component that needs `t3`.
- voice/window.py:251-292, voice/commands.py:798-800 hard. Open `t3code://` links and focus the T3
  window.
- app/src/asks.ts:96 hard; web/src/views/Tasks.tsx:98-110, presence/Settings.qml:643-645,
  packages/hub/src/types.ts:52-65 incidental.

### Task cards without T3

Already independent: `update_task` and its store (hub/mcp_server.py:448-557, hub/tasks.py `save`,
`listing`, `spoken_listing`, `prune`, the non-T3 sweep), the waiting list's `card` kind, the
`/v1/tasks` routes and every client renderer. T3-specific fields: the card id is the thread id,
`source` is `t3:<thread>`, `machine` is the T3 environment, `links.thread` is a `t3code://` link,
`ask.id` is a T3 request id, `step` comes from T3 item types, and the real state sits outside the
card in `t3_watches` and `t3-finish.json`.

### Missing gates

These run or speak of T3 with the component off: the router's handoff (hub/route.py:890,
hub/brains.py:2322), Jev's `work` question (hub/jev.py:404), `new_thread_turn`
(hub/server.py:1233), `finish_turn` (hub/server.py:1926), the interview's notify
(hub/parts/desktop/interview.py:398), the `/v1/t3*` routes and Telegram `/t3`, the t3-pairing skill install
(hub/brains.py:111), the charter lines outside `@if t3`, and the default of `checkins.t3`.

## Seams that exist, and how far they get

- The backend switch. `brain.backend` (hub/brains.py:25, 137) with `PUT /v1/brain`
  (hub/server.py:3332), the bot and the wizard. It gives a brain that answers. It does not give
  the body: see the gates above.
- The api brain. hub/agent.py:942 `run_agent` and hub/llm.py:16 `resolve_brain`: any
  OpenAI-compatible provider, the house tools in process, all four policy checks in front of every
  tool (hub/agent.py:995-998). Missing: streaming, a session (it rebuilds 20 lines of history per
  turn), the real charter (it has its own prompt), packs, skills, follow ups. #460 covers it.
- opencode. hub/brains.py:1566-1668 proves a second CLI can take the same MCP servers (translated
  to opencode.json) and the charter as AGENTS.md. Missing: spoken streaming, feed, fork, hooks.
  opencode speaks ACP now (`opencode acp`), so this path can go once ACP lands (#443).
- The MCP server. hub/mcp_server.py is plain JSON-RPC over stdio; per-turn context comes in
  environment variables (`DIABLO_CONVERSATION`, `DIABLO_GUARD`, `DIABLO_TURN_FILE`). Any MCP client
  can use it as it is. ACP requires every agent to accept stdio MCP servers, so this is the tool
  seam for every brain on the list.
- Components. `brain` is a component already (hub/components.py:186); `t3` gates T3's tools, packs
  and loops.
- The policy functions. `lockguard.refusal` (hub/lockguard.py:394), `character.refusal`
  (hub/character.py:259), `streamer.refusal` (hub/streamer.py:210) and `rules.refusal`
  (hub/rules.py:85) all take a tool name, a conversation and the arguments and return a reason or
  None. They are composed in three slightly different ways today (the hooks, mcp_server.py:1490,
  agent.py:995). That is most of the permission callback an ACP client needs.
- The task card store. `source` and `links` are generic; `update_task` cards need no T3.
- The client stream. `/v1/chat` already hides the brain from every client.
- core/, the rust brain for the terminal, with its own sessions on OpenAI-compatible providers and
  a local model (docs/local-brain.md). It shows the session json format can be shared across
  brains, but it is not the hub's brain.

## The brain interface

### Calls

| Call | What it does | Claude adapter today |
|---|---|---|
| `open(conv, persona, key, resume, fork_from)` | start, resume or fork a session; returns its id | `spawn` with `--session-id`, `--resume`, `--fork-session` |
| `prompt(session, content, model, effort)` | run one turn, yield events | one `user` line with a uuid, read to `result` |
| `feed(session, content)` | add one more line to the running turn | a second `user` line, acked by its echo |
| `cancel(session)` | stop the turn | kill the process |
| `set_model(session, model, effort)` | switch in place | `control_request` `set_model`, `apply_flag_settings` |
| `close(session)` | end it, keep the id for later | close stdin |

### Events

| Event | Carries | Claude source | ACP source |
|---|---|---|---|
| `started` | session id | `system init` | `session/new` result |
| `text` | delta | `stream_event` `text_delta` | `agent_message_chunk` |
| `message_end` | whether a tool call follows | `message_delta` stop reason | next `tool_call`, or the prompt result |
| `tool_call` | id, name, kind, arguments | `tool_use` block | `tool_call` |
| `tool_result` | id, ok, short output | `tool_result` block | `tool_call_update` with a final status |
| `fed` | which fed line was read | echo of its uuid | none in v1 |
| `compacted` | | `compact_boundary` | `compaction_update` |
| `background` | running task ids | `background_tasks_changed` | none |
| `unprompted` | text of a turn nobody asked for | a `result` before the echo | none |
| `usage` | context tokens, window size, cost, limit windows | assistant usage, `total_cost_usd`, `rate_limit_event` | `usage_update` |
| `ended` | stop reason, final text, error, needs sign-in | `result` | `session/prompt` result `stopReason` |

The body keeps everything it does with these: which words are spoken, the sentence splitter, the
reply check, the follow up bookkeeping, the steps shown on the orb and in the app.

### Capabilities

Each adapter declares what it can do: `stream`, `feed`, `fork`, `resume`, `set_model`, `images`,
`background`, `gated_tools` (its own tools pass the hub's check before they run), `skills_dir`,
`transcript`. The body asks for a capability where it now asks for the name `claude`. Without one,
it does what non-Claude brains get today:

- no `feed`: a follow up waits and gets a turn of its own after the running one
- no `fork`: a turn beside a busy one, and talk between personas, start a fresh session with the
  rolling window, which `run_side` already does when a fork is lost (hub/brains.py:1272)
- no `stream`: the whole reply is said at the end
- no `set_model`: the router's pick applies from the next spawn

### Tools

The hub's MCP server stays the one place tools live. The adapter passes the server definition that
`mcp_config()` builds (hub/brains.py:220) in its brain's shape: `--mcp-config` for Claude,
`mcpServers` in `session/new` for ACP, opencode.json, Pi's mcp.json. The charter and packs name
tools by their bare name (`show_on_screen`), and the adapter says how its brain spells them
(`mcp__diablo__show_on_screen` for Claude), so Claude's charter stays byte for byte the same and
its prompt cache holds. Deferred loading and `anthropic/alwaysLoad` stay Claude's; for every other
brain a pack lists the exact tools it needs, which it already does.

### Questions and approvals

- `ask_user` and `cancel_question` stay hub tools. Any brain that calls MCP tools can ask him.
- Every tool the brain runs on its own (a shell, file edits, web) passes one function,
  `policy.check(tool, kind, arguments, guard, cwd)`, before it runs. It returns allow, refuse with
  a reason, or allow with rewritten input: the rules put a no-op in front of a `sleep` so the CLI
  can move it to the background (hub/rules.py:203-210). Claude's PreToolUse hook runs it on every
  call (matcher `*`) and applies a rewrite; the api brain runs it in process on every call. A check
  that needs his yes becomes an ask_user card, the way hub/approval.py works now.
- ACP's `session/request_permission` is not the same gate. An agent asks only about the calls its
  own policy flags, and an answer of allow for the session or allow always (Hermes offers both)
  skips every later ask. So the ACP adapter only ever answers allow once or reject once. An ACP
  agent counts as `gated_tools` only when every tool of its own either runs through the hub (it
  hands `terminal/*` and `fs/*` to the client, so the hub runs the command or the write itself) or
  is shown in tests to ask before every call; any other tool it has is switched off in its config.
  A rewrite cannot be sent back over ACP, so such a call is refused with the reason instead.
- Tool kinds replace Claude's names in the rules: shell, edit, read, web, work. Claude maps `Bash`
  to shell; ACP tool calls carry a `kind` (`execute`, `edit`, `read` and so on); Pi's shell is
  `bash`.
- A brain whose own tools cannot pass the check on every call gets none: it runs with the hub's MCP
  tools and no shell, file or web tools of its own. This keeps #457 true whatever the brain.

### The small brain

`complete(system, text, images=None, schema=None, model=None, effort=None) -> text`, one function
the 15 `Quick` callers, mail triage and the meal and pizza photo reads go through. The `claude`
implementation is today's `Quick`. The `api` implementation is `llm.chat` on `brain.small`
(provider and model).

Reflex's planner runs on the desktop box and the hub on the hub box, so it reaches `complete()`
over a new route, `POST /v1/complete` with the hub token: system, text, images and schema in, text
out, nothing stored. The existing `/v1/chat/completions` (hub/server.py:2816) will not do: it is a
full chat turn that drops the system message, stores the line in his history and runs the brain.

The live session's mind (voice/modules/live/live.py:2254) does not fit a call that returns text once. It keeps
one process open between questions, speaks from partial text and stops an answer when he talks over
it. It stays on Claude until there is a streaming small-brain route with cancel (step 13).

### Usage, sign-in and history

- Usage: the `usage` event feeds one store. Claude keeps its plan windows; ACP gives context size
  and cost (`usage_update`); the api brain gives provider usage. The app's Claude sign-in screen
  and plan windows show only while the `claude` adapter is active.
- Sign-in: the `brain` component asks its adapter. Claude: logged in. ACP: the command exists and
  `initialize` and `authenticate` pass. api: a key and one real reply.
- History: the hub writes `steps` from `tool_call` and `tool_result` events as they stream, for
  every brain, under a call key that is unique across sessions (step 8). transcripts.py stays as
  Claude's archive. Nothing is removed: steps are added beside
  the transcripts, never instead (AGENTS.md, Nothing said is ever lost).
- Skills: a `load_skill` tool on the MCP server reads a skill by name, for brains without a skills
  folder. Claude keeps its folder.

### T3 as one work runner

Handing work off becomes an interface with T3 as its first implementation:

| Call | T3 today |
|---|---|
| `where()` | `t3_where`, `t3_project_list` |
| `launch(project, brief, model)` | `t3_thread_launch` plus `watch_t3_thread` |
| `read(work)` returns state, step, pull requests, pending question | `t3_thread_read`, `t3_pending_request` |
| `answer(work, request, pick)` and `send(work, text)` | `t3_pending_request respond`, `t3_thread_send` |
| `settle(work)` | `t3_thread_organize settle` |

Task cards keep `source: "<runner>:<id>"`; `t3:` stays the T3 prefix, so no stored card changes.
The sweep, the waiting list and check-ins ask the card's runner instead of t3settle. The handoff
note asks the runner how to pick a model, so `claudeAgent` leaves brains.py. With no runner on,
the router sends no handoff, the brain does the work itself, and `update_task` cards carry it. A
second runner, an ACP agent in a git worktree on a fleet box with pulls.py's GitHub half for pull
requests, comes only when someone without T3 needs it.

## How each brain plugs in

| Brain | Route | Stream | Feed | Fork | Model switch | Hub tools | Permission seam |
|---|---|---|---|---|---|---|---|
| Claude Code | native stream-json, today | yes | yes | yes | yes | `--mcp-config` | PreToolUse hook |
| Claude Code | ACP via claude-agent-acp | yes | no | not checked | config option | `mcpServers` | `request_permission`, allow once only |
| Hermes Agent | `hermes acp` | yes | no | not checked | not checked | `mcpServers`, fixed per session | `request_permission`, allow once only |
| Gemini CLI, Codex, opencode, Copilot CLI | ACP | yes | no | not checked | config option | `mcpServers` | `request_permission`, allow once only |
| Pi | `pi --mode rpc`, or pi-acp | yes | yes, `steer` and `follow_up` | yes, `fork` | yes | its own mcp.json; pi-acp drops them | not checked |
| Any OpenAI-compatible API | hub/agent.py, streamed in #460 | to build | no | no | per call | in process | in process |

"No" under Feed for ACP means the fetched version 1 method list has no call that adds a line to a
running prompt. Fork for ACP is not checked: the fetched list has no `session/fork`, but the
unstable methods were not read. An ACP agent's own tools count as gated only on the terms under
"Questions and approvals".

## Order of work

Each step ships alone, keeps the `claude` backend working as it does today, and comes with tests.
Sizes: S is a day or less, M a few days, L a week or more.

1. Close the T3 gates (S). The nine places under "Missing gates" follow the `t3` component. With T3
   on, nothing changes.
2. Split the Claude parser from the body (M). `ClaudeSession._read` becomes a stream-json parser
   that yields the events above and a consumer in brains.py that turns events into a `Turn` and
   spoken lines. Replay tests: recorded streams, with invented content, give the same `Turn`, the
   same spoken lines and the same fed acks as today.
3. Capabilities instead of names (S). The 18 `chosen == "claude"` checks in `_ask` and its
   helpers, `laned` (hub/brains.py:1122), `keep_warm` (1433), the rolling marks (2624), the
   whole-text reply check (2579), and the name checks in threads.py, rolling.py, context.py,
   learn.py and talk.py ask the adapter. Claude says yes to all, opencode and api to none: the same
   behavior.
4. One policy check (M). `policy.check` composes the lock guard, guests, streamer, the Gmail ban and
   the rules, with tool kinds, and returns allow, refuse or a rewritten input. The hooks,
   mcp_server.py and agent.py call it. Claude's kind map is today's names, so every refusal and the
   `sleep` rewrite stay the same; the rules log keeps its format.
5. One small-brain call (M). `complete()` in front of `Quick`, mail triage and the photo reads;
   `brain.small` defaults to `claude`. Reflex's planner gets `POST /v1/complete`, off by default.
   The live mind stays as it is.
6. Bare tool names in the charter and packs (S). The Claude adapter spells them as today; a test
   holds Claude's charter byte for byte against main so the cache holds.
7. Usage and sign-in per adapter (M). One usage store fed by `usage` events; the `brain` component
   asks the adapter; the app's Claude screens show only for `claude`.
8. Steps from events (M). The hub records tool calls as they stream, for every brain, beside the
   transcript import. The `steps` table is unique on (call, kind) across every session
   (hub/history.py:114-123, `INSERT OR IGNORE` at 244-252), and ACP agents and many
   OpenAI-compatible models reuse ids like `call_0` from one session to the next, so a step from an
   event is stored under `<adapter>:<session>:<call id>`. Claude's tool use ids are unique already,
   so the Claude adapter writes them bare and the transcript import finds them taken. No schema
   change.
9. The ACP adapter (L). `brain.backend = "acp"` with `brain.acp.command`, using the Apache-2.0
   Python SDK (`agent-client-protocol`) or a small client in the style of mcp_server.py. Events
   mapped; `request_permission` answered from `policy.check` with allow once or reject once only;
   the agent's own tools switched off unless they run through the hub (`terminal/*`, `fs/*`);
   `mcpServers` from `mcp_config()`; stored ids through `session/load` or `session/resume`, both
   optional, so without `loadSession` or `sessionCapabilities.resume` a turn starts fresh with the
   rolling window; the model through config options. Tested against a fake ACP agent in CI; on a
   spare box against claude-agent-acp and `hermes acp`, with `evals.voice` scored for each beside
   the native Claude score.
10. The api brain on the same events (L, #460). Streamed chat completions, the real charter, packs,
    skills through `load_skill`, and `brain.fallback` as an ordered list of adapters.
11. T3 as a work runner (M). t3link, watch, t3settle and the T3 parts of tasks.py move behind
    `runners.t3` with no change in behavior; the handoff note asks the runner.
12. Setup and docs (S). `diablo setup brain` offers claude, an ACP agent from a short list, or an
    API, and checks each with one real reply. docs/components.md, AGENTS.md "The hub brain" and
    docs/setup.md follow. The opencode backend goes (#443), since `opencode acp` covers it.
13. Later, only if needed: a streaming small-brain route with cancel for the live mind, a native Pi
    adapter on its RPC mode for feed and fork, a second work runner, and Diablo as an ACP agent so
    an editor can talk to him.

## Open questions for the owner

1. Which brains first? Recommendation: keep native Claude as the default, build the ACP client
   next and prove it on claude-agent-acp (same model, so the voice eval compares like with like)
   and then Hermes Agent (MIT, takes MCP servers per session, asks permission over ACP, has its own
   provider list). The streamed api brain (#460) third, for plain providers and local models. Pi
   after that, on its RPC mode, because pi-acp does not pass MCP servers on.
2. Is ACP the main seam? Recommendation: yes for agent programs, since 58 agents are listed and the
   spec has MCP pass-through and a permission request built in. Keep a native adapter only where
   ACP loses something the body needs: for Claude that is feed, live model switching and the plan
   windows, and fork until ACP's fork is checked.
3. What happens to Claude-only features on other brains? Recommendation: they become capabilities
   with the fallbacks above. A follow up waits instead of joining; a turn beside starts fresh with
   the rolling window; the plan windows and the Claude sign-in screen show only on Claude; the
   claude.ai Calendar and Drive connectors become components with their own MCP servers or stay
   Claude-only; skills load through `load_skill`.
4. May a brain whose own tools are not checked on every call keep them? Recommendation: no. It gets
   the hub's tools only, and an ACP agent qualifies only when its shell and file writes run through
   the hub. Coding work goes to a work runner anyway, and this keeps #457 and #458 true.
5. What is T3's role? Recommendation: T3 stays the owner's runner and the only one for now. The
   runner interface lands with T3 behind it; a second runner waits for a user without T3.
6. Licence. Decided on 2026-12-22: Apache-2.0, for the patent grant and the match with ACP and
   claude-agent-acp. LICENSE and NOTICE are in the root.
7. Naming. Diablo is the persona, the product and the repo. Recommendation: keep the repo name for
   now, make the persona's name config under #449, and pick a neutral product name before
   announcing it as a body for any agent. Settings keys such as `brain.claude.model` keep their
   names, so nothing stored has to move.
8. One brain per persona? Recommendation: later. Both personas share the backend first; a
   `brain.backend.<persona>` key can come once two adapters work.

## Research

Fetched from public docs on 2026-12-22.

- ACP is JSON-RPC 2.0 over stdio, the client (the hub) starting the agent as a subprocess; protocol
  version `1`. https://agentclientprotocol.com/protocol/overview,
  https://agentclientprotocol.com/protocol/transports,
  https://agentclientprotocol.com/protocol/initialization
- Prompt turns, `session/update` kinds (`agent_message_chunk`, `tool_call`, `tool_call_update`,
  `usage_update`, `compaction_update` and more), and stop reasons (`end_turn`, `max_tokens`,
  `max_turn_requests`, `refusal`, `cancelled`). `usage_update` carries context used, window size
  and an optional cost. https://agentclientprotocol.com/protocol/prompt-turn
- MCP servers go in `mcpServers` on `session/new` and `session/load`; stdio is required of every
  agent, http and sse only when advertised. `session/load` replays history and needs
  `loadSession`; `session/resume` does not replay.
  https://agentclientprotocol.com/protocol/session-setup
- There is no `session/set_model`; the model is a config option set with
  `session/set_config_option`. https://agentclientprotocol.com/protocol/session-config-options
- The spec and SDKs are Apache-2.0; the Python SDK is `agent-client-protocol`, imported as `acp`.
  https://github.com/agentclientprotocol/agent-client-protocol,
  https://github.com/agentclientprotocol/python-sdk
- 58 agents are listed, among them Gemini CLI (`gemini --acp`), opencode (`opencode acp`), Copilot
  CLI, Hermes (`hermes acp`) and Pi through pi-acp. https://agentclientprotocol.com/overview/agents
- Claude Code speaks ACP only through claude-agent-acp (Apache-2.0, built on the Claude Agent SDK),
  which handles permission requests, client MCP servers and `session/load`.
  https://github.com/zed-industries/claude-agent-acp. Codex through codex-acp:
  https://github.com/agentclientprotocol/codex-acp
- Hermes Agent: MIT; `hermes acp`; MCP servers from the client attach per session with their
  schemas fixed for that conversation; permission options allow once, for the session, always, or
  deny, with a timeout that denies. Headless `--format stream-json` emits `system init` with a
  session id, `text`, `tool_use`, `tool_result` and `result`, close to Claude's shape. Any
  OpenAI-compatible endpoint as a provider. A gateway for Telegram and other chats.
  https://github.com/NousResearch/hermes-agent,
  https://hermesagent.com/docs/user-guide/features/acp,
  https://hermesagent.com/docs/reference/cli-commands,
  https://hermesagent.com/docs/integrations/providers
- Pi: MIT, now published as `@earendil-works/pi-coding-agent`. `--mode rpc` takes `prompt`,
  `steer`, `follow_up`, `abort`, `fork`, `set_model`, `compact`; MCP is built in (`pi mcp add`).
  https://github.com/badlogic/pi-mono/tree/main/packages/coding-agent,
  https://raw.githubusercontent.com/badlogic/pi-mono/main/packages/coding-agent/docs/cli.md,
  https://raw.githubusercontent.com/badlogic/pi-mono/main/packages/coding-agent/docs/rpc.md
- pi-acp (MIT) runs `pi --mode rpc`, supports load and resume and reports usage, but stores ACP's
  MCP servers without passing them to pi and does not hand `fs/*` or `terminal/*` to the client.
  https://github.com/svkozak/pi-acp
- Claude Code headless: stream-json, `--include-partial-messages`, `--resume`, `--mcp-config`;
  `--bare` skips hooks from `--settings`, so the hub must not use it while policy lives in hooks.
  https://code.claude.com/docs/en/headless,
  https://code.claude.com/docs/en/agent-sdk/agent-loop
- Chat completions streaming carries tool calls as `delta.tool_calls` fragments and usage on the
  last chunk with `stream_options.include_usage`; OpenAI now recommends its Responses API for new
  models. https://developers.openai.com/api/reference/resources/chat/subresources/completions/streaming-events,
  https://developers.openai.com/api/docs/guides/function-calling

Not verified:

- whether any ACP agent other than Pi's native RPC can take a line into a running prompt; the v1
  method list has no such call, and the v2 preview was not read
- whether ACP's unstable methods include `session/fork`, and whether claude-agent-acp supports it
- whether any ACP agent asks permission before every call, which decides whether its own tools may
  stay on
- whether Hermes can switch model in a live ACP session, and which of its tools ask permission
- whether Pi has a way to gate its own tools before they run (its extension events may allow it)
- which ACP agents hand `terminal/*` and `fs/*` to the client
- the language Hermes is written in, and the current Hermes and Pi release numbers
- the PyPI name of the Claude Agent SDK for Python
