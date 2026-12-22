"""A shell on the other machines of the fleet, and files copied to and from them, over ssh."""

import socket
import subprocess

from ... import fleet, owner, sandbox


def _check(host):
    known = fleet.hosts()
    if host not in known:
        return f"unknown host {host}; fleet is {', '.join(known) or 'empty, set DIABLO_FLEET in local.env'}"
    if host in fleet.LOCAL:
        return "that host runs this very agent, use run_shell instead"
    return None


def fleet_run(host, command, timeout=60):
    reject = _check(host)
    if reject:
        return reject
    try:
        done = subprocess.run(
            ["ssh", "-o", "ConnectTimeout=8", host, command],
            capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return f"timed out after {timeout}s"
    except OSError as error:
        return f"ssh failed: {error}"
    out = (done.stdout + done.stderr).strip()
    note = fleet.notes().get(host)
    if note:
        out += f"\n(note: {note})"
    return f"exit {done.returncode}\n{out[:4000] or '(no output)'}"


def fleet_fetch(host, remote_path, local_path="/tmp/opencode"):
    reject = _check(host)
    if reject:
        return reject
    try:
        done = sandbox.run(
            ["scp", "-o", "ConnectTimeout=8", "-o", "BatchMode=yes", "--", f"{host}:{remote_path}", local_path],
            capture_output=True, text=True, timeout=60,
        )
    except subprocess.TimeoutExpired:
        return "scp timed out after 60s"
    except OSError as error:
        return f"scp failed: {error}"
    if done.returncode != 0:
        return f"scp failed: {done.stderr.strip()[:300]}"
    return f"fetched {host}:{remote_path} to {local_path}"


def fleet_put(host, local_path, remote_path):
    reject = _check(host)
    if reject:
        return reject
    try:
        done = sandbox.run(
            ["scp", "-o", "ConnectTimeout=8", "-o", "BatchMode=yes", "--", local_path, f"{host}:{remote_path}"],
            capture_output=True, text=True, timeout=60,
        )
    except subprocess.TimeoutExpired:
        return "scp timed out after 60s"
    except OSError as error:
        return f"scp failed: {error}"
    if done.returncode != 0:
        return f"scp failed: {done.stderr.strip()[:300]}"
    return f"put {local_path} to {host}:{remote_path}"


TOOLS = owner.fill_all([
    {
        "name": "fleet_run",
        "description": f"Run a shell command on another machine of the fleet over ssh: {', '.join(fleet.others()) or 'none listed'}, the machines DIABLO_FLEET lists. This agent itself runs on {socket.gethostname()}",
        "inputSchema": {
            "type": "object",
            "properties": {
                "host": {"type": "string"},
                "command": {"type": "string"},
                "description": {"type": "string", "description": "what it does, to what, in a few plain words, like Uninstall Blender and Steam"},
                "timeout": {"type": "integer", "default": 60},
            },
            "required": ["host", "command"],
        },
    },
    {
        "name": "fleet_fetch",
        "description": f"Copy a file from a fleet machine to {socket.gethostname()}, the machine this agent runs on",
        "inputSchema": {
            "type": "object",
            "properties": {
                "host": {"type": "string"},
                "remote_path": {"type": "string"},
                "local_path": {"type": "string", "default": "/tmp"},
            },
            "required": ["host", "remote_path"],
        },
    },
    {
        "name": "fleet_put",
        "description": f"Copy a file on {socket.gethostname()}, the machine this agent runs on, to a fleet machine",
        "inputSchema": {
            "type": "object",
            "properties": {
                "host": {"type": "string"},
                "local_path": {"type": "string"},
                "remote_path": {"type": "string"},
            },
            "required": ["host", "local_path", "remote_path"],
        },
    },
])


def run_tool(arguments):
    return fleet_run(arguments.get("host", ""), arguments.get("command", ""), int(arguments.get("timeout", 60)))


def fetch_tool(arguments):
    return fleet_fetch(arguments.get("host", ""), arguments.get("remote_path", ""), arguments.get("local_path", "/tmp"))


def put_tool(arguments):
    return fleet_put(arguments.get("host", ""), arguments.get("local_path", ""), arguments.get("remote_path", ""))
