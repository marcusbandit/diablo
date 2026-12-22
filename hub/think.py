"""One answer from the claude CLI, for the hub's own jobs: sorting mail, reading a meal, and what a standing order of his asks for."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

from . import claudeauth, models, usage


def claude_bin():
    for candidate in (os.environ.get("DIABLO_CLAUDE"), str(Path.home() / ".local" / "bin" / "claude"), "/usr/bin/claude"):
        if candidate and os.access(candidate, os.X_OK):
            return candidate
    raise RuntimeError("claude is not installed on this machine")


class SignInNeeded(RuntimeError):
    """Claude's login ran out. What asked waits for the sign-in instead of counting a failed try."""


def ask(system, prompt, schema, model, effort, timeout=180):
    """One structured answer from the logged-in claude CLI. No tools, no MCP, no session kept."""
    data = _run(["--system-prompt", system, "--json-schema", json.dumps(schema)], prompt, model, effort, timeout)
    if data.get("is_error") or not isinstance(data.get("structured_output"), dict):
        raise failed(data)
    claudeauth.fixed()
    return data["structured_output"]


def work(system, prompt, model, effort, servers, timeout=900):
    """What the logged-in claude CLI says once it did a piece of work with the tools of these MCP servers, by name. It
    has no other tool: no shell, no file, no web page, none of his connectors. No session is kept."""
    with tempfile.TemporaryDirectory(prefix="diablo-work-") as folder:
        config = Path(folder) / "mcp.json"
        config.write_text(json.dumps({"mcpServers": servers}))
        data = _run(["--system-prompt", system, "--mcp-config", str(config), "--permission-mode", "dontAsk",
                     "--allowedTools", ",".join(f"mcp__{name}" for name in servers)], prompt, model, effort, timeout)
    usage.record_claude({}, data)
    if data.get("is_error") or str(data.get("subtype") or "").startswith("error"):
        raise failed(data)
    claudeauth.fixed()
    return str(data.get("result") or "").strip()


def failed(data):
    said = str(data.get("result") or data.get("subtype"))
    if claudeauth.is_auth_error(said):
        claudeauth.broken(said)
        return SignInNeeded(said[:300])
    return RuntimeError(f"claude failed: {said[:300]}")


def _run(arguments, prompt, model, effort, timeout):
    argv = [
        claude_bin(), "-p",
        "--model", models.current(model),
        "--effort", effort,
        "--tools", "",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--setting-sources", "",
        "--output-format", "json",
        *arguments,
    ]
    env = claudeauth.env()
    env.pop("CLAUDECODE", None)
    env.pop("ANTHROPIC_API_KEY", None)
    with tempfile.TemporaryDirectory(prefix="diablo-think-") as cwd:
        try:
            done = subprocess.run(argv, input=prompt, capture_output=True, text=True, timeout=timeout, cwd=cwd, env=env)
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"claude timed out after {timeout} seconds") from None
    try:
        return json.loads(done.stdout)
    except ValueError:
        raise RuntimeError(f"claude gave no json: {(done.stderr or done.stdout).strip()[-300:]}")
