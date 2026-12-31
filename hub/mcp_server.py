import json
import logging
import os
import sys
import time
import uuid

import httpx

from . import db, deliver, devices, gate, lockguard, memory, outside, owner, personas, questions, session, talk, tasks, toolcall
from .config import get_config

logger = logging.getLogger("diablo.mcp")

DB_PATH = os.environ.get("DIABLO_HUB_DB", os.path.expanduser("~/diablo-hub/diablo.db"))
SERVER_INFO = {"name": "diablo", "version": "2.0"}
GATE_S = 180
LOADED_META = {"anthropic/alwaysLoad": True}
TOOLS = owner.fill_all([
    {
        "name": "notify",
        "description": "Send {owner} a message in his app right now, outside the current reply; his phone shows it as a notification. For reports he should see when the reply itself goes elsewhere. It reaches Telegram only when the turn came from Telegram.",
        "inputSchema": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
    },
    {
        "name": "restart_self",
        "description": "Restart the hub, which is your own body, when a change needs it and it is safe. The hub checks first: no turn running anywhere, {owner} neither speaking nor being listened to, no reply or approval waiting for him, no watched T3 thread waiting on an answer. If it is safe the restart follows once this reply is finished and the warm session resumes. If not it lists the reasons and the watched T3 threads that are running, so you can ask them with t3_thread_send whether a quick restart is fine, and try again later. dry_run only checks, so call it first. Wait for the threads' answers before you go on. When it refuses, say nothing to him about it and try again later; when it passes, call it with a reason and end your turn. Only the hub restarts: T3 Code keeps running, your watches and session carry on. After a restart you get a turn to tell {owner} in one line. Never restart twice within a few minutes, never to look busy, and never stop or restart the unit by hand with systemctl.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "reason": {"type": "string", "description": "why, in a few words; {owner} hears it afterwards. Needed unless dry_run"},
                "dry_run": {"type": "boolean", "description": "only check, never schedule"},
            },
            "required": [],
        },
    },
])


TALK = owner.fill_all({
    personas.DIABLO: {
        "name": "talk_to_milim",
        "description": "Talk to Milim, his other assistant, directly, and get her answer back. She answers from her own session and memory, in her own voice; nothing either of you says here is spoken to {owner} or sent to his phone. Use it when he tells you to talk to her or ask her something, when she handled something you need to know more about, or when the two of you should agree on something. Say it plainly, as one message. Her answer comes back as this tool's result; tell {owner} what came of it only when it matters to him. One turn may send her at most three messages.",
        "inputSchema": {
            "type": "object",
            "properties": {"message": {"type": "string", "description": "what you say to Milim"}},
            "required": ["message"],
        },
    },
    personas.MILIM: {
        "name": "talk_to_diablo",
        "description": "Talk to Diablo, his demon butler and your other half, directly, and get his answer back. He answers from his own session and memory, in his own voice; nothing either of you says here is spoken to {owner} or sent to his phone. Use it when he tells you to talk to Diablo or ask him something, when Diablo handled something you need to know more about, or when the two of you should agree on something. Say it plainly, as one message. His answer comes back as this tool's result; tell {owner} what came of it only when it matters to him. One turn may send him at most three messages.",
        "inputSchema": {
            "type": "object",
            "properties": {"message": {"type": "string", "description": "what you say to Diablo"}},
            "required": ["message"],
        },
    },
})
TALK_NAMES = {spec["name"]: who for who, spec in TALK.items()}
TOOLS += TALK.values()


def me():
    return personas.of(session.told("DIABLO_PERSONA"))


def turn_stamp():
    """Which turn of this session is running, so the hub can count the messages one turn sends."""
    path = session.told("DIABLO_TURN_FILE")
    if not path:
        return ""
    try:
        with open(path) as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return path
    return f"{path}:{data.get('ts') if isinstance(data, dict) else ''}"


def talk_to(name, arguments, post=None):
    """A message to the other persona through the hub, which runs her own turn and hands back her answer."""
    caller = me()
    if TALK_NAMES.get(name) != caller:
        return f"{name} is not yours; you are {personas.name(caller)}."
    callee = personas.name(personas.other(caller))
    text = str(arguments.get("message") or arguments.get("text") or "").strip()
    if not text:
        return f"Say what to tell {callee}."
    post = post or httpx.post
    token = str(get_config().get("hub_token") or "")
    body = {"persona": caller, "text": text[:4000], "conv": session.told("DIABLO_CONVERSATION") or "main",
            "turn": turn_stamp(), "guard": guard_conv()}
    try:
        response = post(f"{devices.public_url()}/v1/personas/talk", headers={"X-Diablo-Token": token}, json=body,
                        timeout=talk.TIMEOUT_S + 30)
    except httpx.HTTPError as error:
        return f"Could not reach the hub to talk to {callee}: {error}"
    if response.status_code != 200:
        return f"The hub refused the talk with {callee} ({response.status_code})."
    data = response.json()
    if data.get("refused"):
        return data["refused"]
    if data.get("reply"):
        return f"{callee} answered: {data['reply']}"
    return f"{callee} could not answer: {data.get('error') or 'no reply'}"


def tools():
    """The tools this server offers its session, without those of components that are off (hub/components.py)."""
    return [dict(tool.spec(), _meta=LOADED_META) if tool.loaded else tool.spec() for tool in toolcall.offered("session", me())]


def turn_origin():
    """Where the current turn came from, read from this session's own turn file (hub/brains.py writes it
    as each turn starts), so a turn running beside it in another session never changes it."""
    path = session.told("DIABLO_TURN_FILE")
    if path:
        return lockguard.turn_origin(path)
    return str(lockguard.armed(session.told("DIABLO_CONVERSATION") or "main").get("origin") or "")


def guard_conv():
    """The conversation as the lock guard knows this session: a turn beside another has a guard of its own."""
    return session.told("DIABLO_GUARD") or session.told("DIABLO_CONVERSATION") or "main"


def asker():
    """Whose question it is and the turn whose reply carries it."""
    return {"turn": session.told("DIABLO_TURN") or "", "persona": session.told("DIABLO_PERSONA") or ""}


def turn_message():
    """The message the current turn answers, so a fact saved in it can say where it came from."""
    path = session.told("DIABLO_TURN_FILE")
    return lockguard.turn_message(path) if path else None


def write_fact(action, fact_id=None, text=None, tags=(), source=None, reason=None):
    """A change to his memory through the hub, so the apps hear of it at once; straight to the
    database only when the hub is away. A refusal is raised, never written behind the hub's back."""
    token = str(get_config().get("hub_token") or "")
    if action == "save":
        path, body = "/v1/facts", {"text": text, "tags": list(tags), "told": True, "source": source}
    elif action == "forget":
        path, body = f"/v1/facts/{fact_id}/forget", {"reason": reason}
    else:
        path, body = f"/v1/facts/{fact_id}/confirm", {}
    try:
        response = httpx.post(f"{devices.public_url()}{path}", headers={"X-Diablo-Token": token}, json=body, timeout=10)
    except httpx.HTTPError as error:
        logger.info("hub not reachable for the memory write: %s", error)
        return memory.apply(action, fact_id, text=text, tags=tags, source=source, reason=reason)
    if response.status_code == 404:
        return None
    if response.status_code >= 400:
        raise memory.Refused(f"{response.status_code} {response.text[:200]}")
    data = response.json()
    return {"id": data.get("id"), "text": text} if action == "save" else data.get("fact")


def notify(text, kind="report"):
    """Through the hub's POST /v1/notify, so it lands in the app and the phone hears of it at once
    (hub/deliver.py); straight into the main conversation when the hub is away. Both carry the same
    client_id, so a hub that stored it but answered late never leaves two copies."""
    text = str(text or "").strip()[:3900]
    if not text:
        return "nothing to send"
    token = str(get_config().get("hub_token") or "")
    client_id = "notify-" + uuid.uuid4().hex
    try:
        response = httpx.post(f"{devices.public_url()}/v1/notify", headers={"X-Diablo-Token": token},
                              json={"text": text, "kind": kind, "origin": turn_origin(), "client_id": client_id},
                              timeout=20)
        if response.status_code == 200:
            told = response.json()
            if told.get("bundled"):
                return "kept: he is asleep, and it reaches him once he is up"
            also = "Telegram" if told.get("telegram") else told.get("app")
            return f"sent to {also} and the app" if also else "sent to his app"
        logger.info("hub refused the notify (%s): %s", response.status_code, response.text[:200])
    except (httpx.HTTPError, ValueError) as error:
        logger.info("hub not reachable for the notify: %s", error)
    deliver.store(text, kind, client_id=client_id)
    return "saved in his app; the hub did not answer, so his phone gets no ping until he opens it"


class TaskRefused(RuntimeError):
    pass


def save_task(task_id, fields):
    """Writes a task through the hub, so the apps hear of it at once; straight to the database
    only when the hub is away. A refusal is raised, never written behind the hub's back."""
    token = str(get_config().get("hub_token") or "")
    try:
        response = httpx.post(f"{devices.public_url()}/v1/tasks", headers={"X-Diablo-Token": token},
                              json=dict(fields, id=task_id), timeout=10)
    except httpx.HTTPError as error:
        logger.info("hub not reachable for the task write: %s", error)
        return tasks.save(task_id, fields)
    if 400 <= response.status_code < 500:
        raise TaskRefused(f"the hub refused the task card ({response.status_code}): {response.text[:200]}")
    try:
        if response.status_code == 200:
            return response.json()["task"]
    except (ValueError, KeyError):
        pass
    logger.info("hub failed the task write (%s), writing it here", response.status_code)
    return tasks.save(task_id, fields)


def ask_through_hub(name, arguments, conv, post=None):
    """ask_user and cancel_question go through the hub, so the apps hear of the question at once; straight to
    the database only when the hub cannot be reached at all, never after it may have stored the question."""
    post = post or httpx.post
    token = str(get_config().get("hub_token") or "")
    if name == "ask_user":
        url, body = f"{devices.public_url()}/v1/questions", dict(arguments, conv=conv, origin=turn_origin(), guard=guard_conv(), **asker())
    else:
        url, body = f"{devices.public_url()}/v1/questions/cancel", {"conv": conv, "id": arguments.get("id"), "persona": me()}
    try:
        response = post(url, headers={"X-Diablo-Token": token}, json=body, timeout=10)
    except (httpx.ConnectError, httpx.ConnectTimeout) as error:
        logger.info("hub not reachable for %s: %s", name, error)
        return questions.call(name, arguments, conv, guard=guard_conv())
    except httpx.HTTPError as error:
        logger.info("hub did not confirm %s: %s", name, error)
        return (f"the hub did not confirm it ({type(error).__name__}); it may have the question already. "
                "Do not ask again this turn; end it with one short line.")
    if response.status_code == 400 and name == "ask_user":
        try:
            return f"not asked: {response.json().get('detail')}"
        except ValueError:
            return "not asked: the hub refused it"
    if response.status_code != 200:
        logger.info("hub refused %s (%s)", name, response.status_code)
        return f"not done: the hub answered {response.status_code}"
    found = (response.json() or {}).get("question")
    if name == "ask_user":
        return questions.tool_text(found)
    return f"question {found['id']} withdrawn" if found else "no pending question to withdraw"


def hub_question(card, conv, ttl_s=None, post=None):
    """Asks a question the hub built itself, like a purchase's approval card, through the hub so the apps
    hear of it at once. The stored question, or None when it may not have been asked."""
    post = post or httpx.post
    token = str(get_config().get("hub_token") or "")
    body = dict(card, conv=conv, origin=turn_origin(), ttl_s=ttl_s, guard=guard_conv(), **asker())
    try:
        response = post(f"{devices.public_url()}/v1/questions", headers={"X-Diablo-Token": token}, json=body, timeout=10)
    except (httpx.ConnectError, httpx.ConnectTimeout) as error:
        logger.info("hub not reachable for a question: %s", error)
        try:
            return questions.ask(conv, card, ttl_s=ttl_s, origin=turn_origin(), written=True, **outside.noted(card, guard_conv()))
        except ValueError:
            return None
    except httpx.HTTPError as error:
        logger.info("hub did not confirm a question: %s", error)
        return None
    if response.status_code != 200:
        logger.info("hub refused a question (%s)", response.status_code)
        return None
    try:
        return (response.json() or {}).get("question")
    except ValueError:
        return None


def restart_text(verdict):
    lines = []
    if verdict.get("restarting"):
        lines.append("Restart scheduled. It happens once this reply is finished and nothing else is going on; the session resumes and you get a turn afterwards.")
    elif verdict.get("safe"):
        lines.append("Safe to restart now (dry run, nothing scheduled).")
    else:
        lines.append("Not restarting. Reasons: " + "; ".join(verdict.get("reasons") or ["unknown"]) + ". Try again later.")
    running = [t for t in verdict.get("threads") or [] if t.get("status") == "running"]
    if running:
        lines.append("Watched T3 threads running, ask them before a restart: " + "; ".join(
            f"{t['title']} ({t['thread_id']} on {t['environment']})" for t in running))
    return "\n".join(lines)


def restart(arguments):
    token = str(get_config().get("hub_token") or "")
    body = {
        "reason": str(arguments.get("reason") or ""),
        "conv": session.told("DIABLO_CONVERSATION") or "main",
        "dry_run": bool(arguments.get("dry_run")),
    }
    try:
        response = httpx.post(f"{devices.public_url()}/v1/restart", headers={"X-Diablo-Token": token}, json=body, timeout=20)
    except httpx.HTTPError as error:
        return f"could not reach the hub to ask: {error}. Not restarting."
    if response.status_code != 200:
        return f"the hub refused the restart check ({response.status_code}). Not restarting."
    return restart_text(response.json())


def notify_tool(arguments):
    return notify(arguments.get("text"))


def run_in_hub(name, arguments, post=None):
    """A call that needs his yes runs in the hub, which asks him, keeps the yes and spends it."""
    post = post or httpx.post
    body = {"tool": name, "arguments": arguments, "conv": session.told("DIABLO_CONVERSATION") or "main", "guard": guard_conv(),
            "message": turn_message(), "workspace": session.told("DIABLO_WORKSPACE") or "", **asker()}
    try:
        response = post(f"{devices.public_url()}/v1/gate/run", headers={"X-Diablo-Token": str(get_config().get("hub_token") or "")}, json=body,
                        timeout=GATE_S)
    except (httpx.ConnectError, httpx.ConnectTimeout) as error:
        return f"not run: the hub cannot be reached to ask him ({error})"
    except httpx.HTTPError as error:
        return f"the hub did not say how it went ({type(error).__name__}). It may have been done all the same, so do not repeat it before you looked."
    if response.status_code != 200:
        raise RuntimeError(f"the hub answered {response.status_code}")
    data = response.json()
    if data.get("failed"):
        raise RuntimeError(data.get("text"))
    return data.get("text")


def check_in_hub(name, arguments, post=None):
    """Whether a change may run in a turn that read text from outside, as the hub says."""
    post = post or httpx.post
    body = {"tool": name, "arguments": arguments, "conv": session.told("DIABLO_CONVERSATION") or "main", "guard": guard_conv(), **asker()}
    try:
        response = post(f"{devices.public_url()}/v1/gate/check", headers={"X-Diablo-Token": str(get_config().get("hub_token") or "")}, json=body, timeout=GATE_S)
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError) as error:
        return gate.Verdict(False, said=f"not run: the hub could not say whether this may run ({type(error).__name__})")
    return gate.Verdict(data["run"] is True, said=str(data.get("said") or ""), his=data.get("his") is True)


def caller():
    """This session's turn, and its ways to the hub it runs beside."""
    conv, guard = session.told("DIABLO_CONVERSATION") or "main", guard_conv()
    return toolcall.Call(brain="session", conv=conv, guard=guard, persona=session.told("DIABLO_PERSONA"), message=turn_message(),
                         workspace=session.told("DIABLO_WORKSPACE") or "", spoken=bool(lockguard.armed(guard).get("spoken")),
                         ask=ask_through_hub, ask_card=lambda card, ttl_s: hub_question(card, conv, ttl_s),
                         save_task=save_task, write_fact=write_fact, hub=run_in_hub, check=check_in_hub)


def call(name, arguments):
    return toolcall.held(name, guard_conv(), arguments, "mcp") or toolcall.run(name, arguments, caller())


def handle(request):
    method = request.get("method")
    params = request.get("params") or {}
    if method == "initialize":
        return {
            "protocolVersion": params.get("protocolVersion") or "2025-06-18",
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
        }
    if method == "tools/list":
        return {"tools": tools()}
    if method == "tools/call":
        name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        started = time.monotonic()
        try:
            text = str(call(name, arguments))
            failed = False
        except Exception as error:
            logger.exception("tool %s failed", name)
            text = f"tool error: {error}"
            failed = True
        logger.info("%s %.1fs, %d characters", name, time.monotonic() - started, len(text))
        return {"content": [{"type": "text", "text": text}], "isError": failed}
    if method == "ping":
        return {}
    raise LookupError(method)


def serve(stdin=sys.stdin, stdout=sys.stdout):
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except ValueError:
            continue
        if "id" not in request:
            continue
        try:
            reply = {"jsonrpc": "2.0", "id": request["id"], "result": handle(request)}
        except LookupError:
            reply = {"jsonrpc": "2.0", "id": request["id"], "error": {"code": -32601, "message": f"no method {request.get('method')}"}}
        stdout.write(json.dumps(reply) + "\n")
        stdout.flush()


def main():
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    db.init(DB_PATH)
    serve()


if __name__ == "__main__":
    from hub import mcp_server

    mcp_server.main()
