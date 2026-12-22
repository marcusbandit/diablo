"""What a claude session of the hub starts with, and what it leaves out.

Everything a session starts with is sent again with every message, so this is where it is kept
small (#597). Left alone, the CLI adds this box's coding rules and CLAUDE.md files (they load as
project files too, since the brain home sits under the home folder), its own coding prompt, tools
for writing code, every skill on the box and the names of every tool of every server. A session
of the hub gets the charter as its whole system prompt, the tools he uses, and the skills of the
brain home.

    the rule files     left out by claudeMdExcludes, for both ways they load; the few that
                       apply to him stand in the charter in short form
    the CLI's memory   off: he has his facts, the vault and his skills
    the user settings  not read, except their hooks, which guard every session on the box and
                       are carried over (session_settings)
    built-in tools     BUILTINS
    T3 tools           every one of every server, the ones T3 adds later too: he wants its whole
                       reach, so nothing here may deny one
    connectors         all but CONNECTORS_LEFT_OUT. Gmail is one: his mail goes through Himalaya
                       (hub/parts/mail/mailtools.py); hub/guards.py refuses the connector by hook if it shows up.
                       A part that does the work of one itself has it left out too (hub/connectors.py)
    skill list         names and descriptions within SKILL_LIST_CHARS; over that the CLI keeps
                       every name and drops descriptions, so it cannot grow with each learned one
    shell output       clipped to BASH_CHARS; the CLI keeps the rest in a file and says where.
                       Results of other tools keep the CLI's own limit, since on a locked desk
                       he could not open the file
    long commands      one still running after FOREGROUND_S goes on in the background, moved there
                       by the CLI itself, so nothing runs twice; he gets a turn when it ends

`python -m hub.footprint` starts a fresh session on this box the way the hub does, sends it one
word and prints the tokens it cost.
"""

import json
import os
from pathlib import Path

from . import charter, claudeauth, claudecli, connectors, db, guards, lockguard, personas, skillbook, transcripts
from .mcp_server import DB_PATH

BUILTINS = ("Bash", "Read", "Write", "Edit", "Skill", "ToolSearch", "WebSearch", "WebFetch", "TaskStop")
RULE_FILES = ("**/CLAUDE.md", "**/CLAUDE.local.md", "**/.claude/rules/**")
CONNECTORS_LEFT_OUT = connectors.NEVER
SKILL_LIST_CHARS = 3500
BASH_CHARS = 12000
FOREGROUND_S = 30


def box_hooks():
    """The hooks in this box's own claude settings, which a session of the hub keeps."""
    folder = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    try:
        hooks = json.loads((folder / "settings.json").read_text()).get("hooks")
    except (OSError, ValueError, AttributeError):
        return {}
    return {event: entries for event, entries in hooks.items() if isinstance(entries, list)} if isinstance(hooks, dict) else {}


def session_settings(guard):
    """The --settings json: the lock guard's hooks first, then the box's own, and what not to load."""
    settings = json.loads(guards.hook_settings(guard))
    hooks = settings.setdefault("hooks", {})
    for event, entries in box_hooks().items():
        hooks[event] = hooks.get(event, []) + entries
    settings.update({
        "claudeMdExcludes": list(RULE_FILES),
        "deniedMcpServers": [{"serverName": name} for name in connectors.left_out()],
        "attribution": {"commit": "", "pr": ""},
        # Claude Code deletes transcripts older than this at startup; the hub keeps every one (#864).
        "cleanupPeriodDays": transcripts.KEEP_DAYS,
    })
    return json.dumps(settings)


def arguments(guard, persona=None):
    """The CLI flags that decide what a session starts with."""
    return [
        "--setting-sources", "project",
        "--settings", session_settings(guard),
        "--tools", ",".join(BUILTINS),
        "--system-prompt", charter.charter(persona),
    ]


def environment(env):
    return {
        **env,
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
        "CLAUDE_CODE_DISABLE_BUNDLED_SKILLS": "1",
        "SLASH_COMMAND_TOOL_CHAR_BUDGET": str(SKILL_LIST_CHARS),
        "BASH_MAX_OUTPUT_LENGTH": str(BASH_CHARS),
        "CLAUDE_CODE_AUTO_BACKGROUND_TIMEOUT_MS": str(FOREGROUND_S * 1000),
    }


def measure(persona=None, prompt="Reply with the single word ok."):
    """The result event of one fresh session with this box's own MCP servers, not stored anywhere."""
    import subprocess

    config = claudecli.mcp_config("footprint", persona=persona)
    path = lockguard.STATE / "mcp-footprint.json"
    claudecli.write_private(path, json.dumps(config))
    env = environment(claudeauth.env())
    env.pop("CLAUDECODE", None)
    try:
        done = subprocess.run(
            [claudecli.executable("claude"), "-p", "--output-format", "json", "--no-session-persistence",
             "--model", claudecli.model(), "--effort", claudecli.effort(),
             "--permission-mode", "bypassPermissions", "--allow-dangerously-skip-permissions",
             "--mcp-config", str(path), *arguments("footprint", persona)],
            input=prompt, cwd=str(skillbook.home()), env=env, capture_output=True, text=True, timeout=180)
    finally:
        path.unlink(missing_ok=True)
    if not done.stdout.strip():
        raise RuntimeError(f"claude exited with code {done.returncode}: {done.stderr.strip()[-500:] or 'no output'}")
    result = json.loads(done.stdout)
    return result[-1] if isinstance(result, list) else result


def tokens(result):
    used = result.get("usage") or {}
    return sum(int(used.get(key) or 0) for key in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))


def main():
    db.init(DB_PATH)
    for persona in personas.PERSONAS:
        print(f"{persona}: {tokens(measure(persona)):,} tokens in a fresh session")


if __name__ == "__main__":
    main()
