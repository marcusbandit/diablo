"""The packs of T3 Code. Its own tools keep growing, so its groups are built from the live tool list of its
servers (hub/parts/t3/t3link.py). A tool nobody filed here yet comes in OTHER with its own description."""

from ...part import Pack

OTHER = "t3-other"
ALWAYS = (
    "t3_thread_launch", "t3_thread_send", "t3_thread_read", "t3_thread_list", "t3_thread_search", "t3_thread_organize",
    "t3_thread_interrupt", "t3_pending_request", "t3_project_create", "t3_project_clone",
)
GROUPS = {
    "t3-pulls": (
        "pull_request_read", "pull_request_list", "pull_request_create", "pull_request_update", "pull_request_respond",
        "pull_request_review", "pull_request_merge", "ci_logs", "ci_rerun", "link_pull_request", "link_pull_requests",
        "unlink_pull_request", "unlink_pull_requests", "list_thread_pull_requests", "watch_pull_request",
        "unwatch_pull_request", "write_pull_request_guides", "read_pull_request_guide",
    ),
    "t3-issues": (
        "list_issues", "read_issue", "create_issue", "comment_on_issue", "set_issue_state", "link_issue", "unlink_issue",
        "list_thread_issues",
    ),
    "t3-scheduled": ("schedule_task", "list_scheduled_tasks", "delete_scheduled_task", "run_scheduled_task_now"),
    "t3-threads": (
        "t3_thread_update", "t3_thread_wait", "t3_thread_force_stop", "t3_thread_handoff", "t3_thread_configure",
        "t3_thread_transfer", "t3_thread_send_attachments", "t3_attachment_prepare_upload", "t3_attachment_discard",
        "orchestrator_capabilities",
    ),
    "t3-worktrees": ("t3_queue", "t3_workflow", "t3_workflow_stop", "t3_worktree_list"),
    "t3-projects": ("t3_project_list", "t3_project_read", "t3_project_update", "t3_project_delete"),
    "t3-settings": (
        "t3_environment_read", "t3_environment_links", "t3_environment_link", "t3_environment_unlink",
        "t3_environment_preferences_update", "t3_mcp_servers_read", "t3_mcp_server_update", "t3_theme_read", "t3_theme_set",
    ),
}
WHEN = {
    "t3-pulls": "pull requests, merging, reviews or CI checks",
    "t3-issues": "issues or tickets in a tracker",
    "t3-scheduled": "a coding agent in T3 Code that should work later or again and again, never a reminder for himself",
    "t3-threads": "renaming, moving, handing over, configuring, waiting for or force stopping a thread, or sending it a file",
    "t3-worktrees": "queued messages, workflows or worktrees",
    "t3-projects": "listing, changing or deleting projects",
    "t3-settings": "the settings, theme, linked machines or MCP servers of T3 Code itself",
}
WORK = ("t3-pulls", "t3-scheduled", "t3-threads", "t3-worktrees")
QUESTION = "t3_group"
NONE = "none"
EVENTS = ("[t3 event]", "[wake event]")
OTHER_CHARS = 160
NEW_CHARS = 80
NEW_TOOLS = 12
PACKS = (
    Pack(
        name="t3",
        what="handing code or project work to T3 Code, and following or steering its threads",
        when="the line asks to build, fix, change or review code, an app, a website or a project, names T3 or a pull request, or is about a thread: a piece of work a coding agent does, its state, or a message for it",
        tools=("wake_*", "update_task"),
        text=".charter:pack",
        order=10,
    ),
    Pack(name="t3-pulls", what="pull requests and their checks, through T3", render=".packs:render", order=120),
    Pack(name="t3-issues", what="issues in a project's tracker, through T3", render=".packs:render", order=130),
    Pack(name="t3-scheduled", what="T3 work that runs on a schedule", render=".packs:render", order=140),
    Pack(name="t3-threads", what="moving, configuring, renaming, waiting for or force stopping a T3 thread, and its attachments", render=".packs:render", order=150),
    Pack(name="t3-worktrees", what="a thread's queued messages, T3 workflows and worktrees", render=".packs:render", order=160),
    Pack(name="t3-projects", what="listing, reading, changing or deleting T3 projects", render=".packs:render", order=170),
    Pack(name="t3-settings", what="T3's own settings, theme, linked machines and MCP servers", render=".packs:render", order=180),
    Pack(name=OTHER, what="whatever T3 can do that is not named here", render=".packs:render", order=190),
)


def known(live):
    from . import t3link

    return t3link.known_tools() if live is None else live


def grouped(live):
    """The live T3 tools, {name: description}, by group. With no list, as with every server down, the
    ones known here. A tool that is neither always named nor filed goes to OTHER."""
    known = {tool for tools in GROUPS.values() for tool in tools} | set(ALWAYS)
    groups = {name: [tool for tool in tools if not live or tool in live] for name, tools in GROUPS.items()}
    groups[OTHER] = [tool for tool in live if tool not in known]
    return groups


def ask(on, live=None):
    """What Jev is asked about T3 beside the packs: which part of it. Tools T3 added that nobody filed
    here are one more part of it, named by their own descriptions."""
    if "t3" not in on:
        return {}
    live = known(live)
    new = [f"{tool}: {' '.join(str(live[tool] or '').split())[:NEW_CHARS]}" for tool in grouped(live)[OTHER][:NEW_TOOLS]]
    criteria = {**WHEN, OTHER: "; ".join(new)} if new else WHEN
    return {QUESTION: {"type": "choice", "instructions": "Which part of T3 Code, the coding agent app, the new line names",
                       "criteria": {**criteria, NONE: "none of these, or not about T3 Code at all"}}}


def pick(on, answer, sure, names):
    """The packs Jev's answer to that question adds to the ones picked so far."""
    group = answer.get(QUESTION)
    if "t3" not in on or group not in (*WHEN, OTHER) or not sure(QUESTION):
        return []
    return ["t3", group] if group in WORK and "t3" not in names else [group]


def needed(text, machine, state):
    """T3's rules come with work the router hands over, and with a T3 or a wake event."""
    return ["t3"] if state.get("handoff") or text.lstrip().startswith(EVENTS) else []


def render(name, live=None):
    """One group of T3's own tools as it goes into a turn."""
    live = known(live)
    tools = grouped(live)[name]
    if not tools:
        return f"(Pack {name}: T3 has no such tool right now.)"
    what = next(pack.what for pack in PACKS if pack.name == name)
    lines = [f"(Pack {name}, {what}. On the server of the machine it is about, in one tool search: select:"
             + ",".join(f"mcp__t3-<machine>__{tool}" for tool in tools)]
    if name == OTHER:
        lines += [f"- {tool}: {' '.join(str(live[tool] or '').split())[:OTHER_CHARS]}" for tool in tools]
    return "\n".join(lines) + ")"
