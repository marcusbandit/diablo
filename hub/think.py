"""One structured answer from the claude CLI, for the hub's own small jobs: sorting mail, reading a meal."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

from . import claudeauth, models


def claude_bin():
    for candidate in (os.environ.get("DIABLO_CLAUDE"), str(Path.home() / ".local" / "bin" / "claude"), "/usr/bin/claude"):
        if candidate and os.access(candidate, os.X_OK):
            return candidate
    raise RuntimeError("claude is not installed on this machine")


class SignInNeeded(RuntimeError):
    """Claude's login ran out. What asked waits for the sign-in instead of counting a failed try."""


def ask(system, prompt, schema, model, effort, timeout=180):
    """One structured answer from the logged-in claude CLI. No tools, no MCP, no session kept."""
    argv = [
        claude_bin(), "-p",
        "--model", models.current(model),
        "--effort", effort,
        "--tools", "",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--setting-sources", "",
        "--system-prompt", system,
        "--output-format", "json",
        "--json-schema", json.dumps(schema),
    ]
    env = claudeauth.env()
    env.pop("CLAUDECODE", None)
    env.pop("ANTHROPIC_API_KEY", None)
    with tempfile.TemporaryDirectory(prefix="diablo-think-") as cwd:
        done = subprocess.run(argv, input=prompt, capture_output=True, text=True, timeout=timeout, cwd=cwd, env=env)
    try:
        data = json.loads(done.stdout)
    except ValueError:
        raise RuntimeError(f"claude gave no json: {(done.stderr or done.stdout).strip()[-300:]}")
    if data.get("is_error") or not isinstance(data.get("structured_output"), dict):
        said = str(data.get('result') or data.get('subtype'))
        if claudeauth.is_auth_error(said):
            claudeauth.broken(said)
            raise SignInNeeded(said[:300])
        raise RuntimeError(f"claude failed: {said[:300]}")
    claudeauth.fixed()
    return data["structured_output"]
