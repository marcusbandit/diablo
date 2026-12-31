import asyncio
import base64
import collections
import contextlib
import datetime
import hashlib
import json
import logging
import re
import shutil
import socket
import time
import uuid
import weakref
from dataclasses import dataclass, field
from pathlib import Path

from . import busy as busy_turns
from . import session as hubsession
from . import (
    agent, character, claudeauth, claudecli, claudeusage, context, cues, db, deliver, doors, duty, events, footprint, jev, llm, lockguard, models, outside,
    packs, parts, personas, questions, replycheck, rolling, route, sandbox, sentences, settings, streamer, talk, threads, turnnotes, usage,
)
from . import begun, finalwords, followup, intro, learn, quick, skillbook, tools
from .claudecli import effort, executable, identity, mcp_config, part_servers, write_private
from .skillbook import home

logger = logging.getLogger(__name__)

BACKENDS = settings.BRAIN_BACKENDS
MAIN = "main"
IDLE_SECONDS = 900
TURN_SECONDS = 900
# The CLI stops a background command itself after 30 minutes, so nothing is waited for much longer.
LINGER_S = 31 * 60
# How long a session beside gets to say what came of its last background command.
REPORT_S = 60
FED_WAIT_S = 30
JOIN_POLL_S = 0.05
READ_LIMIT = 64 * 1024 * 1024
STATE = Path.home() / ".local" / "state" / "diablo"


@dataclass
class Turn:
    text: str = ""
    objects: list = field(default_factory=list)
    steps: list = field(default_factory=list)
    backend: str = ""
    model: str = ""
    session_id: str = ""
    error: str = ""
    cost: float = 0.0
    note: str = ""
    touched: str = ""
    modules: list = field(default_factory=list)
    packs: list = field(default_factory=list)
    did: str = ""
    threads: list = field(default_factory=list)
    tokens: int = 0
    act: dict = None
    timing: dict = None
    first_text: str = ""
    first_text_at: float = 0.0
    said: list = field(default_factory=list)
    first_said_at: float = 0.0
    marks: dict = field(default_factory=dict)
    drawings: list = field(default_factory=list)
    auth: bool = False
    intro: dict = None
    line: object = None
    covered: list = field(default_factory=list)
    folded: object = None
    unreached: str = ""
    acted: bool = False
    brought: str = ""
    writer: str = ""

    def __setattr__(self, name, value):
        if name == "text" and not isinstance(value, cues.Line):
            value = cues.read(value)
        super().__setattr__(name, value)

    def mark(self, name):
        self.marks.setdefault(name, time.time())


SKILLS_MANIFEST = ".diablo-skills.json"


def skills_digest(folders):
    digest = hashlib.sha256()
    for name, folder in sorted(folders.items()):
        for path in sorted(folder.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                digest.update(str(Path(name) / path.relative_to(folder)).encode() + b"\0")
                digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()


def install_skills():
    claude_dir = home() / ".claude"
    target = claude_dir / "skills"
    manifest = claude_dir / SKILLS_MANIFEST
    try:
        previous = json.loads(manifest.read_text())
    except (OSError, ValueError):
        previous = {}
    ships = skillbook.shipped()
    folders = {name: folder for name, (folder, part) in ships.items() if not part or parts.running(part)}
    shipped = sorted(folders)
    resting = [name for name in ships if name not in folders]
    awake = [name for name in resting if (target / name).is_dir() and not skillbook.is_learned(target / name)]
    names = sorted(shipped + [name for name in resting if (skillbook.off_dir() / name).is_dir()])
    digest = skills_digest(folders)
    present = all(skillbook.place(name).is_dir() for name in shipped)
    if previous.get("digest") == digest and previous.get("names") == names and present and not awake:
        return shipped
    target.mkdir(parents=True, exist_ok=True)
    for name in [*(previous.get("names") or []), *awake]:
        if name in shipped or "/" in name or name in ("", ".", ".."):
            continue
        folder = skillbook.skills_dir() / name if name in ships else skillbook.place(name)
        if not skillbook.is_learned(folder):
            shutil.rmtree(folder, ignore_errors=True)
    fresh = claude_dir / "skills-new"
    for name in shipped:
        skillbook.keep_learned(skillbook.place(name))
        shutil.rmtree(fresh, ignore_errors=True)
        shutil.copytree(folders[name], fresh, ignore=shutil.ignore_patterns("__pycache__"))
        skillbook.move(fresh, skillbook.place(name))
    write_private(manifest, json.dumps({"digest": digest, "names": names}))
    return shipped


def drop_opencode_config():
    try:
        (home() / "opencode.json").unlink(missing_ok=True)
    except OSError:
        logger.exception("could not remove the old opencode config")


def ensure_skills():
    drop_opencode_config()
    try:
        with skillbook.changing():
            return install_skills()
    except Exception:
        logger.exception("could not install the brain skills")
        return None


def backend():
    return settings.brain_backend()


def model_for(name):
    if name == "claude":
        return claudecli.model()
    return llm.model_of(llm.provider())


SCHEDULED_ORIGIN = "scheduled task"
SCHEDULED_KEY = "brain.scheduled"


def scheduled_brain():
    """(model, effort) for a task he scheduled, from "model|effort" in brain.scheduled. None when it follows the chat."""
    model, _, level = str(settings.get(SCHEDULED_KEY) or "").partition("|")
    return (model.strip(), level.strip() or effort()) if model.strip() else None


def turn_backend(origin, pick=None):
    """What runs a turn: the picked one, except that scheduled work with a model of its own, or work with a model
    in pick (pick_tier), runs on Claude Code."""
    own = pick and pick[0] or origin == SCHEDULED_ORIGIN and scheduled_brain()
    return "claude" if own and executable("claude") else backend()


def spoken_model():
    """The model a line said aloud runs on, for priming a waiting session; empty when that is the picked one."""
    try:
        found = route.spoken_brain() if route.enabled() else None
    except Exception:
        return ""
    return found[0] if found else ""


def session_key(name, conv):
    return f"brain.session.{name}.{conv}"


def leftover_key(conv):
    """The setting that holds the id of a session in which a line stands that does not count (LEFTOVER). It outlasts the hub."""
    return f"brain.leftover.{conv}"


def forget(conv):
    for persona in personas.PERSONAS:
        for name in BACKENDS:
            settings.set_setting(session_key(name, personas.brain_key(conv, persona)), "")


SPLIT_KEY = "brain.personas_split"


def split_brains():
    """Once, the first time this hub runs with a brain per persona: Diablo's stored session still
    holds Milim's turns as his own, so it is let go with the rolling summary folded from both, and
    his next turn starts fresh with his own rolling window. Her session starts fresh anyway. True when it did that now."""
    if settings.get(SPLIT_KEY):
        return False
    for name in BACKENDS:
        settings.set_setting(session_key(name, MAIN), "")
    settings.set_setting(rolling.summary_key(personas.DIABLO), "")
    settings.set_setting(SPLIT_KEY, str(int(time.time())))
    logger.info("a brain per persona: the shared main session is let go, both start fresh")
    return True


LIGHT_KEY = "brain.light_sessions"


def light_sessions():
    """Once, the first time this hub runs with a small session start (hub/footprint.py): a stored
    main session began with every rule file of the box and would send them again on each resume, so
    it is let go. The next turn starts fresh with the rolling conversation in full. True when it
    did that now."""
    if settings.get(LIGHT_KEY):
        return False
    for persona in personas.PERSONAS:
        settings.set_setting(session_key("claude", personas.brain_key(MAIN, persona)), "")
    settings.set_setting(LIGHT_KEY, str(int(time.time())))
    return True


def new_session(conv, persona=None, **kwargs):
    """A ClaudeSession for a persona's brain; Diablo's is built the way it always was."""
    if personas.of(persona) != personas.DIABLO:
        kwargs["persona"] = personas.of(persona)
    return ClaudeSession(conv, **kwargs)


def host_line():
    role = ", standby" if duty.is_standby() else ""
    return f"[running on {socket.gethostname()}{role}]"


def prefix(origin, notes=None):
    stamp = datetime.datetime.now().strftime("%a %d %b %H:%M")
    head = f"[{origin}, {stamp}]\n{host_line()}"
    if notes:
        head += "\n" + "\n".join(notes)
    return head


def usage_log(turn, conv, origin, started, decision=None, extra=None, arrived=None):
    # The split a client can show: how long Jev took, and the whole turn on the hub.
    jev_ms = (decision.jev or {}).get("ms") if decision is not None and decision.jev else None
    turn.timing = {"brain_ms": round((time.time() - started) * 1000), "jev_ms": jev_ms,
                   "backend": turn.backend, "model": turn.model, "tools": len(turn.steps),
                   "tier": decision.tier if decision is not None else None}
    if decision is not None and decision.effort:
        turn.timing["effort"] = decision.effort
    if turn.first_text_at:
        turn.timing["first_text_ms"] = round((turn.first_text_at - started) * 1000)
    if turn.first_said_at:
        turn.timing["first_say_ms"] = round((turn.first_said_at - started) * 1000)
    turn.timing.update(stage_times(turn, started, arrived))
    if turn.intro:
        turn.timing.update(turn.intro)
    try:
        STATE.mkdir(parents=True, exist_ok=True)
        row = {
            "ts": time.time(), "conv": conv, "origin": origin, "backend": turn.backend,
            "model": turn.model, "seconds": round(time.time() - started, 1),
            "cost": turn.cost, "error": turn.error[:200], "tools": len(turn.steps),
        }
        if turn.tokens:
            row["ctx"] = turn.tokens
        if turn.writer:
            row["writer"] = turn.writer
        if extra:
            row.update(extra)
        if decision is not None:
            row["route"] = {"id": decision.id, "subject": decision.subject, "tier": decision.tier, "applied": decision.applied}
        with open(STATE / "usage.jsonl", "a") as handle:
            handle.write(json.dumps(row) + "\n")
    except OSError:
        pass


def stage_times(turn, started, arrived=None):
    """The hub's own stages of a turn in ms from the moment the request arrived: when the brain
    started on it, the thread pick, the line written to the model, its first token of any kind
    (thinking counts) and its first written word, and the first sentence handed on to be said."""
    base = arrived or started
    out = {"hub_start_ms": round((started - base) * 1000)}
    for name in ("asked", "guarded", "picked", "noted", "locked", "context", "warmed", "sent", "intro", "first_token", "first_text_token", "drafted", "writing", "settled"):
        if name in turn.marks:
            out[f"{name}_ms"] = round((turn.marks[name] - base) * 1000)
    if turn.first_said_at:
        out["said_ms"] = round((turn.first_said_at - base) * 1000)
    return out


def answers(event):
    """(id of the call, text) for each tool that answered in this event of the CLI."""
    content = (event.get("message") or {}).get("content")
    for block in content if isinstance(content, list) else []:
        if isinstance(block, dict) and block.get("type") == "tool_result":
            said = block.get("content")
            if isinstance(said, list):
                said = "".join(str(each.get("text") or "") for each in said if isinstance(each, dict))
            yield block.get("tool_use_id"), "" if block.get("is_error") else str(said or "")


def collect_object(turn, name, arguments):
    short = tools.plain(name)
    if short == "load_pack":
        turn.packs += packs.named(arguments)
    if tools.refreshes(short):
        turn.modules.append(tools.refreshes(short))
    if short == "emit_object":
        if not agent.object_problem(arguments):
            try:
                turn.objects.append(agent.keep_object(arguments))
            except (OSError, ValueError):
                logger.exception("could not keep the object")
    elif short == "workspace_todo":
        ws = str(arguments.get("workspace") or "scratch")
        turn.objects.append({"kind": "todos", "workspace": ws, "todos": db.get_todos(ws)})
    else:
        collect_shown(turn, short, arguments)


def collect_shown(turn, tool, arguments):
    """What a part shows in the chat for a call of its tool: a card, or a drawing for a client that shows them."""
    try:
        turn.touched = parts.ask(f"touched {tool}", arguments) or turn.touched
        card = parts.ask(f"card {tool}", arguments)
        drawn = parts.ask(f"drawing {tool}", arguments)
    except Exception:
        logger.exception("could not show what %s did in the chat", tool)
        return
    if card:
        turn.objects.append(card)
    if drawn and not agent.object_problem(drawn):
        turn.drawings.append(agent.clean_object(drawn))


def shown_in_turn(conv, since, turn):
    """What the tools of the turn showed him, such as photos and artifacts, each handed to one turn only."""
    return [shown for hook in parts.hooks("shown in turn") for shown in hook(conv, since, turn)]


def refresh_panels(turn):
    if turn.modules:
        events.publish({"kind": "panel", "modules": list(dict.fromkeys(turn.modules + ["today"]))})


def step_label(name, arguments):
    short = name.split("__")[-1] if name.startswith("mcp__") else name
    server = name.split("__")[1] if name.startswith("mcp__") and name.count("__") >= 2 else ""
    detail = parts.ask(f"step {short}", arguments) or ""
    for key in () if detail else ("title", "command", "query", "description", "url", "pattern", "file_path", "action", "text"):
        value = arguments.get(key) if isinstance(arguments, dict) else None
        if value:
            detail = " ".join(str(value).split())[:90]
            break
    where = f" on {server[3:]}" if server.startswith("t3-") else ""
    return f"{short}{where}: {detail}" if detail else f"{short}{where}"


def says_early():
    return str(settings.get("voice.say_early") or "on").strip().lower() not in ("0", "off", "false", "no")


class Fed:
    """One more line of his written into a claude turn that was already running. taken resolves to True
    when that turn's answer covers it, "stopped" when he stopped the turn, else False."""

    def __init__(self, line):
        self.uuid = str(uuid.uuid4())
        self.line = line
        self.acked = False
        self.covered = False
        self.taken = asyncio.get_running_loop().create_future()


class ClaudeSession:
    extra_args = ()

    def __init__(self, conv, lane=False, fork_from=None, turn_key="main", persona=None, asks=None):
        self.conv = conv
        self.persona = personas.of(persona)
        # Where this brain's session id is stored: the conversation for Diablo, conv.milim for her.
        self.key = personas.brain_key(conv, self.persona)
        self.turn_key = turn_key
        # The turn whose reply carries a question this one asks, when that is not its own.
        self.asks = asks
        self.laned = lane
        # A side session runs beside a busy one: resumed from it with --fork-session, so it
        # knows the conversation, and never stored as the conversation's session.
        self.side = fork_from is not None
        self.fork_from = fork_from
        self.lane = None
        self.used = False
        self.tokens = 0
        self.seen = {}
        self.compacted = False
        self.said = ""
        self.needed = []
        self.tasks = []
        self.proc = None
        self.signature = None
        self.hub_key = ""
        self.session_id = ""
        self.last_used = time.monotonic()
        self.stderr = collections.deque(maxlen=40)
        self.reader = None
        self.busy = False
        self.stopping = False
        self.model = ""
        self.effort_level = ""
        self.spent = {}
        self.stray_texts = []
        self.watchers = [watcher(conv) for watcher in parts.hooks("session watcher")]
        # Set on a side session that answered but still runs a background command: what it reports goes to the app.
        self.lingers = False
        # Whether the turn going on still takes another line of his: from the CLI taking its message
        # until the first word of its answer is said.
        self.open = False
        self.fed = []
        self.shut = None
        self.mine = ""
        self.taken = False
        self.withdrawn = False
        self.ahead = self.explains = False
        # Who writes the final message of the turn going on, and what the turn was asked.
        self.writing = None
        self.asked = []
        # The last final message somebody else wrote, which the session never saw, and the one before that turn.
        self.sent = self.sent_before = ""

    def alive(self):
        return self.proc is not None and self.proc.returncode is None

    async def _drain_stderr(self):
        try:
            while self.proc and self.proc.stderr:
                line = await self.proc.stderr.readline()
                if not line:
                    return
                self.stderr.append(line.decode(errors="replace").rstrip())
        except Exception:
            return

    def config_path(self):
        return STATE / (f"mcp-{self.key}.json" if self.turn_key == "main" else f"mcp-{self.key}-{self.turn_key}.json")

    async def spawn(self, model, effort_level, resume, fork=False):
        binary = executable("claude")
        if not binary:
            raise RuntimeError("claude is not installed on this machine")
        await self.left()
        self.shut = await asyncio.to_thread(sandbox.begin)
        if self.shut:
            weakref.finalize(self, sandbox.finish, self.shut).atexit = False
        config_path = self.config_path()
        hubsession.end(self.hub_key)
        self.hub_key = hubsession.start(identity(self.conv, self.turn_key, self.persona, self.asks)) if hubsession.in_hub() else ""
        config = mcp_config(self.conv, self.turn_key, self.persona, self.asks, key=self.hub_key)
        write_private(config_path, json.dumps(config))
        argv = [
            binary, "-p",
            "--input-format", "stream-json",
            "--output-format", "stream-json",
            "--verbose",
            "--include-partial-messages",
            "--replay-user-messages",
            "--model", models.current(model),
            "--effort", effort_level,
            "--permission-mode", "bypassPermissions",
            "--allow-dangerously-skip-permissions",
            "--mcp-config", str(config_path),
            *footprint.arguments(lockguard.guard_key(self.conv, self.turn_key), self.persona),
            # Claude otherwise records a conversation's first prompt and sends that on every resume, so
            # a session older than a change to the charter would never hear of it.
            "--system-prompt-snapshot", "off",
            *self.extra_args,
        ]
        if resume:
            argv += ["--resume", resume] + (["--fork-session"] if fork else [])
            self.session_id = resume
        else:
            self.session_id = str(uuid.uuid4())
            self.sent = self.sent_before = ""
            argv += ["--session-id", self.session_id]
        env = footprint.environment(claudeauth.env())
        env["PATH"] = f"{Path.home() / '.local' / 'bin'}:{env.get('PATH', '/usr/bin:/bin')}"
        env.pop("CLAUDECODE", None)
        env.update(hubsession.environment(self.hub_key))
        if self.shut:
            argv, env = await asyncio.to_thread(sandbox.shut_in, argv, env, config_path, kept=self.shut)
        self.stderr.clear()
        self.spent = {}
        self.stray_texts = []
        self.proc = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(home()),
            env=env,
            limit=READ_LIMIT,
            start_new_session=True,
        )
        self.reader = asyncio.create_task(self._drain_stderr())
        self.model, self.effort_level = model, effort_level
        logger.info("claude session %s up for %s (%s, %s, %s)", self.session_id, self.key, model, effort_level, "resumed" if resume else "fresh")

    async def left(self):
        """Takes away what its CLI kept, once that is over."""
        kept, self.shut = self.shut, None
        if kept:
            await asyncio.to_thread(sandbox.finish, kept)

    async def close(self):
        kept, self.shut = self.shut, None
        try:
            await self.end()
        finally:
            if kept:
                await asyncio.to_thread(sandbox.finish, kept)

    async def end(self):
        proc, self.proc = self.proc, None
        self.tasks = []
        hubsession.end(self.hub_key)
        if proc is None or proc.returncode is not None:
            return
        try:
            proc.stdin.close()
        except Exception:
            pass
        try:
            await asyncio.wait_for(proc.wait(), timeout=5)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()

    async def fresh(self):
        """Ends the session for a new one on the next turn, which gets the rolling conversation in
        full: how a long session is split for cost without losing anything recent."""
        await self.close()
        if not self.side:
            settings.set_setting(session_key("claude", self.key), "")
        self.used = False
        self.tokens = 0
        self.seen.clear()

    def kill(self):
        if self.writing is not None:
            self.writing.stop()
        if self.alive():
            self.stopping = True
            hubsession.end(self.hub_key)
            self.proc.kill()

    def current(self):
        config = mcp_config(self.conv, self.turn_key, self.persona, key="")
        flags = footprint.arguments(lockguard.guard_key(self.conv, self.turn_key), self.persona)
        if self.shut:
            sandbox.login(self.shut)
        signature = hashlib.sha1(json.dumps([config, flags, sandbox.on()], sort_keys=True).encode()).hexdigest()
        return self.alive() and self.signature == signature, signature

    async def control(self, request):
        """One control request to the idle process; returns the response body."""
        request_id = uuid.uuid4().hex[:12]
        self.proc.stdin.write((json.dumps({"type": "control_request", "request_id": request_id, "request": request}) + "\n").encode())
        await self.proc.stdin.drain()

        async def answer():
            while True:
                line = await self.proc.stdout.readline()
                if not line:
                    raise ConnectionResetError("claude exited during a control request")
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                response = event.get("response") or {}
                if event.get("type") != "control_response":
                    self.stray(event)
                    continue
                if response.get("request_id") == request_id:
                    if response.get("subtype") != "success":
                        raise RuntimeError(str(response.get("error") or response)[:200])
                    return response.get("response") or {}

        return await asyncio.wait_for(answer(), timeout=20)

    async def switch(self, model, effort_level):
        """Move the live process to another model or effort without a respawn."""
        model = models.current(model)
        if model != self.model:
            await self.control({"subtype": "set_model", "model": model})
            self.model = model
        if effort_level != self.effort_level:
            await self.control({"subtype": "apply_flag_settings", "settings": {"effortLevel": effort_level}})
            self.effort_level = effort_level

    async def prime(self, model):
        """Switches the idle process to model and straight back. A fresh claude CLI takes most of a
        second over its first switch to another model and a few ms over every one after (0.7 s and
        3 ms, measured 2026-11-23), so a spare primed for the spoken model pays that while it waits,
        not while the owner does. It is left on its own model."""
        if not model or model == self.model or not self.alive() or self.busy:
            return False
        keep = self.model
        try:
            await self.control({"subtype": "set_model", "model": model})
            await self.control({"subtype": "set_model", "model": keep})
        except Exception as error:
            logger.warning("could not prime %s for %s (%s), closing it", self.conv, model, error)
            self.kill()
            return False
        return True

    async def warm(self, model, effort_level, switch=True):
        fresh, signature = self.current()
        if fresh:
            if switch and (model, effort_level) != (self.model, self.effort_level):
                try:
                    await self.switch(model, effort_level)
                except Exception as error:
                    logger.warning("could not switch %s to %s/%s in place (%s), respawning", self.conv, model, effort_level, error)
                else:
                    return False
            else:
                return False
        if self.side:
            stored = self.fork_from
        else:
            stored = (self.session_id if self.used else None) if self.laned else settings.get(session_key("claude", self.key))
        await self.close()
        await self.spawn(model, effort_level, stored or None, fork=self.side and bool(stored))
        self.signature = signature
        return True

    async def turn(self, content, model, effort_level, on_step=None, on_say=None, on_text=None, writes=True):
        """writes: whether the reply is a final message to him, which reply.model writes from what this session ends on."""
        await self.warm(model, effort_level)
        warmed = time.time()
        self.used = True
        self.keep_id()
        result = Turn(backend="claude", model=model, session_id=self.session_id)
        result.marks["warmed"] = warmed
        mine = self.mine = str(uuid.uuid4())
        self.taken = False
        self.explains = self.unexplained()
        if self.explains:
            content = after_leftover(LEFTOVER, content)
        self.asked = [content]
        self.sent_before, self.sent = self.sent, ""
        if self.sent_before:
            content = after_leftover(SENT.format(text=self.sent_before), content)
        self.writing = finalwords.Writing(self.persona) if writes and finalwords.writes_after(model) else None
        message = {"type": "user", "uuid": mine, "message": {"role": "user", "content": content}}
        self.busy = True
        self.stopping = False
        self.compacted = False
        self.open, self.fed = False, []
        self.last_used = time.monotonic()
        broke = False
        try:
            self.proc.stdin.write((json.dumps(message) + "\n").encode())
            await self.proc.stdin.drain()
            result.mark("sent")
            await asyncio.wait_for(self._read(result, on_step, on_say, mine, on_text), timeout=TURN_SECONDS)
            if self.writing is not None and result.text and not result.error:
                if not self.writing.begun:
                    result.text = await finalwords.whole(self.persona, self.was_asked(), result.text, self.writing)
                if self.writing.text:
                    result.writer, self.sent = self.writing.model, str(result.text)
                result.cost += self.writing.cost
        except asyncio.TimeoutError:
            broke = not self.stopping
            self.kill()
            result.error = f"the turn ran past {TURN_SECONDS // 60} minutes and was stopped"
        except (BrokenPipeError, ConnectionResetError):
            result.error = "the claude process was gone"
        except BaseException:
            broke = not self.stopping
            self.kill()
            raise
        finally:
            self.busy = self.open = False
            self.last_used = time.monotonic()
            if self.writing is not None:
                background(self.writing.close())
            for fed in self.fed:
                if not fed.taken.done():
                    fed.taken.set_result("stopped" if self.stopping and not broke else fed.covered)
        if self.unread() and self.alive():
            # The CLI would still run that line by itself, and it gets a turn of its own now.
            self.proc.kill()
            await self.proc.wait()
        if self.stopping and not broke:
            result.error = "stopped"
            return result
        result.covered = [fed.line for fed in self.fed if fed.covered]
        if result.error and not self.alive():
            tail = " | ".join(list(self.stderr)[-3:])
            if tail:
                result.error += f" ({tail[:300]})"
        return result

    async def interrupt(self):
        """Tells the CLI to end the turn going on. It does so within a tenth of a second, also while a tool runs."""
        self.proc.stdin.write((json.dumps({"type": "control_request", "request_id": uuid.uuid4().hex[:12], "request": {"subtype": "interrupt"}}) + "\n").encode())
        await self.proc.stdin.drain()

    async def take_back(self, running, patience):
        """Ends the turn and takes its line out of the session, so the next one never meets it (measured with the CLI 2.1.353:
        the message and all that came after it are gone, also after a resume). running is the task of the turn. (the tokens its last
        call read, whether the session is as it was)."""
        self.withdrawn = True
        if self.writing is not None:
            self.writing.stop()
        try:
            if self.busy and self.taken:
                await self.interrupt()
            await asyncio.wait({running}, timeout=patience)
            if not running.done():
                self.kill()
                await asyncio.wait({running}, timeout=patience)
            turn = running.result() if running.done() and not running.cancelled() else Turn()
            if not self.taken:
                return turn.tokens or self.tokens, True
            if self.alive():
                gone = await self.control({"subtype": "rewind_conversation", "target_message_uuid": self.mine})
                if gone.get("rewound"):
                    self.explain(self.explains)
                    return turn.tokens or self.tokens, True
        except Exception as error:
            logger.warning("%s: could not take a line back (%s)", self.key, error)
            self.kill()
            turn = Turn()
        finally:
            self.withdrawn = self.ahead = False
            self.sent = self.sent_before
        self.forget()
        return turn.tokens or self.tokens, False

    def forget(self):
        """The line stays in the session, so the next one says what it was."""
        self.explain(True)

    def explain(self, needed):
        """Whether the next message to this session has to say that a line in it does not count."""
        settings.set_setting(leftover_key(self.key), self.session_id if needed else "")

    def unexplained(self):
        """Whether such a line stands in this session, or in the one it was forked from."""
        where = settings.get(leftover_key(self.key))
        return bool(where) and where in (self.session_id, self.fork_from)

    def begins_ahead(self):
        """The next message is of a line he may not be done with (hub/headstart.py)."""
        self.mine, self.taken, self.ahead = "", False, True

    def is_his(self):
        """It was his line after all, so it counts."""
        self.ahead = False
        if self.taken:
            self.explain(False)

    def took(self):
        """The CLI has the message. One begun ahead counts for nothing until it is his, so a hub that stops now finds that
        written down; any other has told the session what had to be explained."""
        self.taken = True
        if self.side:
            return
        if self.ahead:
            self.explain(True)
        elif self.explains:
            self.explain(False)

    def keep_id(self):
        """The conversation goes on in this session. Written only when it is another one than before."""
        key = session_key("claude", self.key)
        if not self.side and settings.get(key) != self.session_id:
            settings.set_setting(key, self.session_id)

    async def feed(self, content, line=None):
        """Writes another line of his into the turn going on, or None when none is, or when its answer is
        already being said. The CLI reads it at the next tool result, or as a turn of its own right after
        this one, and _read waits for either before anything is said."""
        if not self.open or self.stopping or not self.alive():
            return None
        fed = Fed(line)
        self.fed.append(fed)
        self.asked.append(content)
        message = {"type": "user", "uuid": fed.uuid, "message": {"role": "user", "content": content}}
        try:
            self.proc.stdin.write((json.dumps(message) + "\n").encode())
            await self.proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            if not fed.taken.done():
                fed.taken.set_result(False)
        return fed

    def was_asked(self):
        return "\n\n".join(map(finalwords.words, self.asked))

    def unread(self):
        """Whether a line fed to the turn has not been read by the CLI yet."""
        return any(not fed.acked for fed in self.fed)

    def note_system(self, event):
        """Keeps which background commands the CLI still runs, which it names whenever that changes, and
        forgets what the session held once the CLI compacted it. The parts that
        follow a session see every event."""
        for watcher in self.watchers:
            watcher.note(event)
        if event.get("type") != "system":
            return
        if event.get("subtype") == "background_tasks_changed":
            self.tasks = [str(task.get("task_id")) for task in event.get("tasks") or []]
        elif event.get("subtype") == "compact_boundary":
            self.seen.clear()
            self.compacted = True

    def stray(self, event):
        """An event from a turn the CLI ran on its own, not for a line the hub sent: a background
        task or agent finishing wakes the model between turns. Its reply goes to the app as a
        report and never counts as the answer to the next line he says."""
        kind = event.get("type")
        self.note_system(event)
        if kind == "system" and event.get("subtype") == "init":
            return
        if kind == "assistant" and not event.get("parent_tool_use_id"):
            for block in (event.get("message") or {}).get("content") or []:
                if block.get("type") == "text" and block.get("text", "").strip():
                    self.stray_texts.append(block["text"].strip())
        elif kind == "result":
            self.spent = usage.record_claude(self.spent, event)
            text = str(event.get("result") or "").strip() or (self.stray_texts[-1] if self.stray_texts else "")
            self.stray_texts = []
            failed = event.get("is_error") or str(event.get("subtype", "")).startswith("error")
            logger.warning("%s: claude ran a turn of its own between turns (%s): %r", self.key,
                           "failed" if failed else "kept apart", text[:160])
            if text and not failed and (self.lingers or not self.side):
                unprompted(self.conv, self.persona, text, self.model)

    async def linger(self):
        """Keeps a session that answered beside another turn until the commands it left in the background
        are done and it has said what came of them. Closing it would stop them."""
        self.lingers = True
        until = time.monotonic() + LINGER_S
        quiet = None
        while self.alive() and time.monotonic() < until:
            try:
                line = await asyncio.wait_for(self.proc.stdout.readline(), timeout=1.0)
            except asyncio.TimeoutError:
                quiet = None if self.tasks else quiet or time.monotonic()
                if quiet is not None and time.monotonic() - quiet > REPORT_S:
                    return
                continue
            if not line:
                return
            quiet = None
            try:
                event = json.loads(line)
            except ValueError:
                continue
            self.stray(event)
            if event.get("type") == "result" and not self.tasks:
                return

    async def drain(self, budget=1.0):
        """Reads what an idle process wrote since its last turn, so a turn it ran on its own
        reaches the app now rather than when he next speaks. It stops after budget seconds, so a
        long unprompted reply never holds the conversation's lock; the rest waits for the next drain."""
        until = time.monotonic() + budget
        while self.alive() and not self.busy and time.monotonic() < until:
            try:
                line = await asyncio.wait_for(self.proc.stdout.readline(), timeout=0.05)
            except asyncio.TimeoutError:
                return
            if not line:
                return
            try:
                self.stray(json.loads(line))
            except ValueError:
                continue

    async def _read(self, result, on_step, on_say=None, mine=None, on_text=None):
        """Reads the turn for the user message whose uuid is mine. The CLI echoes each message it
        takes from stdin (--replay-user-messages); everything before that echo belongs to a turn
        it ran on its own and is kept apart, so a late result is never read as this turn's.

        Only the final message is said: the sentences of a message are held until it ends, said
        when it ends the turn, and dropped when a tool call follows them, so nothing written
        before or between tool calls is spoken. A message that is plainly the answer (sentences.plainly_answer)
        is said from there on as it is written.

        A line fed to the turn (feed) keeps it going until the CLI has read that line and answered:
        a message that ends before then is an answer without it, so it is not said and stands only
        when no later one comes.

        on_text gets the words of a typed turn as they come (liveturns.Writer).

        With self.writing the message that ends the turn is a draft: nobody hears or sees it, and what is said and shown is
        the message written from it, sentence by sentence."""
        acked = mine is None
        texts = []
        splitter = sentences.Splitter()
        partial = False

        muted = []
        held = []
        check = replycheck.Check()
        writing = self.writing
        wrote = ""
        drafted = []
        if writing is not None and on_text is not None:
            on_text = finalwords.Draft(on_text)

        async def say(lines):
            for line in lines:
                if muted or claudeauth.CLI_LOGIN_ERROR.match(line):
                    # The CLI's own login error is never read out, nor the advice after it; Gemini answers.
                    muted.append(line)
                    continue
                result.said.append(line)
                result.first_said_at = result.first_said_at or time.time()
                if on_say:
                    await on_say(line)

        def hold(lines):
            held.extend(line for line in lines if line)

        reader = None
        whole = not says_early()

        def drop():
            nonlocal reader, whole
            hold(splitter.flush())
            held.clear()
            drafted.clear()
            reader, whole = None, not says_early()

        async def stream():
            """Says what is written so far once the message is plainly the answer, and every sentence after that as it ends."""
            nonlocal reader, whole
            if whole or not held or self.unread() or writing is not None and not writing.begun:
                return
            if reader is None and writing is None and not sentences.plainly_answer(held, splitter.rest()):
                return
            if reader is None and replycheck.foreign(" ".join(held)):
                whole = True
                return
            reader = reader or cues.Reader()
            self.open = False
            ready = [replycheck.undash(line) for line in held]
            held.clear()
            await say([line for line in map(reader.line, ready) if line])

        def drafting():
            """A piece of a draft came. One after a message that was written already is of another message, which counts instead."""
            nonlocal writing, wrote
            if writing is None:
                return
            if writing.begun:
                background(writing.close())
                writing = self.writing = finalwords.Writing(self.persona)
                wrote = ""
            writing.prepare()

        async def piece(text):
            if on_text is not None:
                on_text.target.add(text)
            hold(splitter.feed(text))
            if on_say:
                await stream()

        async def write(draft):
            """Has the final message written from the draft. When that fails the draft is the message."""
            nonlocal wrote, whole
            result.mark("drafted")
            # Words that were said cannot be taken back, so what has to be checked as a whole is not said before it is.
            whole = whole or bool(finalwords.KEPT.search(draft)) or replycheck.foreign(draft) is not None
            spoken = list(held)
            held.clear()
            try:
                written = await writing.write(self.was_asked(), draft, piece)
                if finalwords.lost(draft, written):
                    raise RuntimeError("a link or code of the draft was missing")
                wrote = written
                hold(splitter.flush())
            except Exception as error:
                splitter.flush()
                held.clear()
                writing.text = ""
                if self.stopping or self.withdrawn:
                    return
                logger.warning("%s: the final message was not written, the draft goes out: %s", self.key, str(error) or type(error).__name__)
                if not result.said:
                    hold(spoken)
                if on_text is not None and not writing.first_at:
                    on_text.play()
            finally:
                if writing.first_at:
                    result.marks.setdefault("writing", writing.first_at)

        async def release(final="", failed=False):
            nonlocal reader
            if self.unread():
                drop()
                return
            hold(splitter.flush())
            self.open = False
            draft = "".join(drafted).strip() or final or (texts[-1].strip() if texts else "")
            if writing is not None and not writing.begun and draft and not failed and not claudeauth.CLI_LOGIN_ERROR.match(draft):
                await write(draft)
            if reader is not None:
                await stream()
                return
            reader = cues.Reader()
            ready = await check.lines(list(held), wrote or (texts[-1] if texts else "")) if held else []
            lines = [line for line in map(reader.line, ready) if line]
            held.clear()
            await say(lines)

        early = False
        emitted = {}
        self.open = acked

        while True:
            if early and self.unread():
                try:
                    line = await asyncio.wait_for(self.proc.stdout.readline(), FED_WAIT_S)
                except asyncio.TimeoutError:
                    logger.warning("%s: claude never read the line fed to its turn", self.key)
                    if on_text is not None:
                        on_text.stands()
                    return
            else:
                line = await self.proc.stdout.readline()
            if not line:
                await self.proc.wait()
                if early:
                    if on_text is not None:
                        on_text.stands()
                    return
                result.error = result.error or f"claude exited with code {self.proc.returncode}"
                return
            try:
                event = json.loads(line)
            except ValueError:
                continue
            kind = event.get("type")
            self.note_system(event)
            if not acked and kind == "user" and event.get("uuid") == mine:
                acked = self.open = True
                self.took()
                result.mark("acked")
                if self.withdrawn:
                    await self.interrupt()
                continue
            if kind == "user" and any(fed.uuid == event.get("uuid") for fed in self.fed):
                for fed in self.fed:
                    fed.acked = fed.acked or fed.uuid == event.get("uuid")
                continue
            if kind == "system" and event.get("subtype") == "init":
                sid = event.get("session_id")
                if sid:
                    self.session_id = sid
                    result.session_id = sid
                    self.keep_id()
            elif kind == "rate_limit_event":
                record_limits(event.get("rate_limit_info") or {})
            elif not acked and not (kind == "result" and event.get("is_error") and not self.stray_texts):
                self.stray(event)
            elif kind == "stream_event":
                if event.get("parent_tool_use_id"):
                    continue
                partial = True
                inner = event.get("event") or {}
                step = inner.get("type")
                if step == "content_block_delta":
                    delta = inner.get("delta") or {}
                    result.mark("first_token")
                    if delta.get("type") == "text_delta" and delta.get("text"):
                        result.mark("first_text_token")
                        hold(splitter.feed(delta["text"]))
                        drafting()
                        drafted.append(delta["text"])
                        if on_text is not None:
                            on_text.add(delta["text"])
                        if on_say:
                            await stream()
                elif step == "content_block_start" and (inner.get("content_block") or {}).get("type") == "tool_use":
                    # Words written before a tool call were said before the work: never spoken.
                    drop()
                    if on_text is not None:
                        on_text.aside()
                elif step == "content_block_start" or step == "content_block_stop":
                    hold(splitter.flush())
                    if drafted:
                        drafted.append("\n\n")
                    if on_text is not None:
                        on_text.block()
                elif step == "message_delta" and ((inner.get("delta") or {}).get("stop_reason") or "tool_use") != "tool_use":
                    # The message ends the turn: its words are the answer, said now.
                    await release()
            elif kind == "assistant":
                if event.get("parent_tool_use_id"):
                    continue
                used = (event.get("message") or {}).get("usage") or {}
                seen = sum(int(used.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
                if seen:
                    self.tokens = seen
                    result.tokens = seen
                for block in (event.get("message") or {}).get("content") or []:
                    if block.get("type") == "text" and block.get("text", "").strip():
                        texts.append(block["text"])
                        if not result.first_text:
                            result.first_text, result.first_text_at = block["text"].strip(), time.time()
                        if partial:
                            hold(splitter.flush())
                        else:
                            # A CLI without partial messages hands over whole blocks.
                            hold(sentences.split(block["text"]))
                    elif block.get("type") == "tool_use":
                        drop()
                        name = block.get("name", "tool")
                        arguments = block.get("input") or {}
                        label = step_label(name, arguments)
                        result.steps.append(label)
                        if tools.plain(name) == "emit_object":
                            emitted[block.get("id")] = arguments
                        else:
                            collect_object(result, name, arguments)
                        if on_step:
                            await on_step(label)
            elif kind == "user":
                for use, said in answers(event):
                    arguments = emitted.pop(use, None)
                    if arguments is not None and said == agent.put_up(arguments):
                        collect_object(result, "emit_object", arguments)
            elif kind == "result":
                final = str(event.get("result") or "").strip()
                failed = event.get("is_error") or str(event.get("subtype", "")).startswith("error")
                await release(final, failed)
                result.cost = float(event.get("total_cost_usd") or 0.0)
                self.spent = usage.record_claude(self.spent, event)
                written = wrote or final or (texts[-1].strip() if texts else "")
                if self.stopping and writing is not None and writing.begun and not wrote:
                    # He stopped it while the message was written: what he saw of that is kept, never the draft.
                    written = ""
                if early and (failed or not written):
                    if on_text is not None:
                        on_text.stands()
                    return
                if self.unread() and not failed:
                    written = await check.text(written)
                    result.text, early = written or result.text, bool(written or result.text)
                    texts.clear()
                    if on_text is not None:
                        on_text.answered()
                    continue
                if failed:
                    result.error = final or str(event.get("subtype") or "error")
                    if event.get("errors"):
                        result.error += f": {str(event['errors'])[:300]}"
                result.text = await check.text(written)
                for fed in self.fed:
                    fed.covered = fed.acked and bool(written) and not result.error
                if result.error and claudeauth.is_auth_error(result.error) and not result.steps:
                    result.text = ""
                    result.first_text, result.first_text_at = "", 0.0
                    result.auth = True
                    claudeauth.broken(result.error)
                elif not result.error:
                    claudeauth.fixed()
                return


def unprompted(conv, persona, text, model=""):
    """Puts the reply of a turn claude ran on its own in the app, as a report from its persona."""
    async def send():
        try:
            message = await finalwords.whole(persona, "", text) if finalwords.writes_after(model) else text
            await deliver.deliver(await replycheck.whole(message), "report", origin="a turn claude ran on its own",
                                   meta={"pushed": False, "unprompted": True, "persona": personas.of(persona)})
        except Exception:
            logger.exception("could not deliver an unprompted reply for %s", conv)

    try:
        background(send())
    except RuntimeError:
        logger.warning("no loop to deliver an unprompted reply for %s", conv)


def record_limits(info):
    """Keep the subscription's latest usage windows from the claude CLI, for the mail handler's limit warnings."""
    with claudeusage.LOCK:
        try:
            stored = json.loads(settings.get("limits.claude") or "{}")
        except ValueError:
            stored = {}
        windows = dict(stored.get("windows") or {})
        for name, window in (info.get("unifiedWindows") or {}).items():
            if isinstance(window, dict):
                windows[name] = claudeusage.with_percent(window, windows.get(name))
        named = info.get("rateLimitType")
        if named and named not in (info.get("unifiedWindows") or {}):
            before = windows.get(named) or {}
            merged = {key: value for key, value in before.items() if key != "percent"}
            merged.update({key: info[key] for key in ("status", "resetsAt", "utilization") if info.get(key) is not None})
            windows[named] = claudeusage.with_percent(merged, before)
        try:
            settings.set_setting("limits.claude", json.dumps({**stored, "windows": windows, "at": time.time()}))
        except Exception:
            logger.exception("could not store the usage limits")


class Lanes:
    """The claude sessions of one conversation, one per thread lane.

    The turn's main thread is its lane. A turn in the lane of the warm session goes
    on in it while its context stays under threads.session_tokens; anything else
    takes the spare, a process spawned ahead with a fresh session, and is seeded
    with the retrieved context instead of the whole history. The lane it left is
    kept warm only up to threads.keep_recent, then closed: seeding is cheaper than
    carrying a long transcript, and every process costs the hub about 340 MB.
    """

    def __init__(self, conv):
        self.conv = conv
        self.active = None
        self.recent = collections.OrderedDict()
        self.spare = None
        self.filling = None
        self.spawning = asyncio.Lock()

    def all(self):
        return [s for s in [self.active, *self.recent.values(), self.spare] if s is not None]

    def busy_session(self):
        return next((s for s in self.all() if s.busy), None)

    async def fill(self, model, effort_level):
        async with self.spawning:
            if self.spare is not None and self.spare.alive():
                return False
            session = ClaudeSession(self.conv, lane=True)
            await session.warm(model, effort_level, switch=False)
            await session.prime(spoken_model())
            self.spare = session
            return True

    def fill_soon(self):
        if self.filling is None or self.filling.done():
            self.filling = asyncio.get_running_loop().create_task(self._fill())

    async def _fill(self):
        try:
            await self.fill(model_for("claude"), effort())
        except Exception:
            logger.exception("could not spawn the spare claude session")

    def _park(self, session, lane):
        if session is None:
            return
        keep = int(threads._num("threads.keep_recent", 0))
        if session.lane == lane or keep <= 0 or not session.alive():
            asyncio.get_running_loop().create_task(session.close())
            return
        self.recent[session.lane] = session
        while len(self.recent) > keep:
            _, old = self.recent.popitem(last=False)
            asyncio.get_running_loop().create_task(old.close())

    def current(self):
        """The warm session for a turn that belongs to no thread, like a watcher's: whatever lane is open."""
        if self.active is not None and self.active.alive():
            return self.active
        return self.choose("unfiled", float("inf"))[0]

    def choose(self, lane, cap):
        """(session, seeded) for a turn in this lane."""
        current = self.active
        if current is not None and current.lane == lane and current.alive() and current.tokens < cap:
            return current, False
        parked = self.recent.pop(lane, None)
        if parked is not None:
            if parked.alive() and parked.tokens < cap:
                self._park(current, lane)
                self.active = parked
                return parked, False
            asyncio.get_running_loop().create_task(parked.close())
        session = self.spare if self.spare is not None and self.spare.alive() and not self.spare.used else ClaudeSession(self.conv, lane=True)
        self.spare = None
        session.lane = lane
        self._park(current, lane)
        self.active = session
        return session, True

    async def close(self):
        for session in self.all():
            await session.close()
        self.active, self.spare = None, None
        self.recent.clear()


_lanes = {}


def lanes_for(conv):
    if conv not in _lanes:
        _lanes[conv] = Lanes(conv)
    return _lanes[conv]


def laned(conv):
    """The old split of the main conversation into one claude session per thread, kept behind
    memory.rolling off; the rolling conversation keeps one session (hub/rolling.py)."""
    return conv == MAIN and threads.enabled() and backend() == "claude" and not rolling.enabled()


async def conv_session(conv, persona=None):
    """A persona's one claude session in the conversation, Diablo's by default; past
    memory.session_tokens it starts over fresh."""
    key = personas.brain_key(conv, persona)
    session = _sessions.get(key)
    if session is None:
        session = _sessions[key] = new_session(conv, persona)
    if rolling.full(session):
        logger.info("%s: claude session at %d tokens, starting a fresh one with the rolling conversation", conv, session.tokens)
        await session.fresh()
    return session


_sessions = {}
_side = collections.defaultdict(set)
# The requests a conversation's Claude is working on right now, oldest first: what Jev
# weighs a new spoken line against, to queue it behind them or run it beside them.
running_said = collections.defaultdict(list)
last_needed = collections.defaultdict(list)
_locks = collections.defaultdict(asyncio.Lock)
in_front = collections.defaultdict(list)
_running = {}
inflight = collections.Counter()


def lock(conv):
    return _locks[conv]


def busy(conv):
    return lock(conv).locked()


def any_busy():
    return any(held.locked() for held in list(_locks.values()))


def give_back_handover(conv, note):
    key = f"handover.{conv}"
    newer = settings.get(key)
    settings.set_setting(key, f"{note}\n{newer}" if newer else note)


def handed_over(conv):
    """Whether a note waits for the next turn of this conversation."""
    key = f"handover.{conv}"
    return bool(settings.get(key))


def take_handover(conv):
    key = f"handover.{conv}"
    note = settings.get(key)
    if note:
        settings.set_setting(key, "")
    return note or None


DEEP_ORIGIN = "background run for a line he said aloud at his desk; nothing is spoken, the outcome is read in the app"
DEEP_NOTE = ("(He asked aloud for the big brain. A background run on it already does that work and reports in the app "
             "when done. Answer in one short spoken line: say it is being worked on, add anything quick you can, "
             "and do not do the heavy work yourself.)")


def keep_in_front(decision):
    """No background run starts for a line from a locked screen, so the spoken turn does the work itself, on
    the brain it would have had without one."""
    decision.background = ()
    brain, thinks = route.spoken_pick(decision)
    if brain:
        decision.model, decision.effort = brain
        decision.think = thinks


def launch_deep(conv, text, images, decision, guard, persona=None, needed=()):
    """Heavy work asked for aloud goes to its own run on the asked-for model; the spoken turn stays quick.
    Only an unrestricted turn may start one, and the lock is read again just before it starts."""
    model, effort_level = decision.background
    picked = route.Decision(subject=decision.subject, tier=decision.tier, reason="asked aloud for the big brain",
                            path=list(decision.path), explicit=True)
    picked.model, picked.effort = model, effort_level
    logger.info("%s: %r goes to a background run on %s %s", conv, text[:80], model, effort_level)
    return background(run_deep(conv, text, images, picked, guard, persona, needed))


async def persona_turn(conv, caller, callee, text, under=None):
    """What one persona answers the other (hub/talk.py), from a fork of her own session: (text, error)."""
    if backend() != "claude":
        return "", f"{personas.name(callee)} can only be asked on the claude brain"
    origin, notes = talk.bracket(caller, callee)
    turn = await run_side(conv, prefix(origin, notes) + "\n" + text, None, None, origin=origin, persona=callee, under=under or conv, recap=text,
                          writes=False)
    return turn.text or "", turn.error or ""


async def run_deep(conv, text, images, decision, guard, persona=None, needed=()):
    started = time.time()
    shown = busy_turns.start(conv, DEEP_ORIGIN, persona)
    turn, asking = None, side_key()
    try:
        again = await asyncio.to_thread(lockguard.for_turn, guard.origin)
        if guard.restricted or again.restricted:
            raise RuntimeError("the screen locked before it could start")
        mine = {"persona": personas.of(persona)} if personas.of(persona) != personas.DIABLO else {}
        rules = packs.for_turn(needed)[0]
        turn = await run_side(conv, prefix(DEEP_ORIGIN, [rules] if rules else None) + "\n" + text, images, None, decision, origin=DEEP_ORIGIN, guard=again, key=asking, recap=text, order=text, **mine)
        reply = turn.text.strip() or (f"The background run failed: {turn.error[:300]}" if turn.error else agent.FALLBACK)
        did = turn.did or did_for(turn)
    except Exception as error:
        logger.exception("background run for %s failed", conv)
        reply, did = f"The background run failed: {str(error)[:300]}", ""
    finally:
        busy_turns.end(shown)
    if turn is not None:
        turn.did = did
        try:
            record_turn(conv, text, turn)
            usage_log(turn, conv, DEEP_ORIGIN, started, decision)
        except Exception:
            logger.exception("could not record the background run for %s", conv)
    try:
        asked = questions.claim(conv, time.time() + 60, asking)
        reply = questions.put(reply, asked)
        asked = asked + shown_in_turn(conv, time.time() + 60, asking)
        await deliver.deliver(reply, "report", origin=DEEP_ORIGIN, **({"objects": asked} if asked else {}),
                               meta={"did": did, "pushed": False, "deep": True, "persona": personas.of(persona)})
    except Exception:
        logger.exception("could not deliver the background run for %s", conv)


def side_key():
    return "side-" + uuid.uuid4().hex[:10]


async def run_side(conv, text, images, on_step, decision=None, on_say=None, origin="", message_id=None, persona=None,
                   guard=None, key=None, under=None, recap=None, on_text=None, order="", untrusted=(), out_of=None, writes=True):
    """A request answered at once beside the busy turn: one that has nothing to do with it, or one for the
    other persona. A fork of the persona's own session answers it and is closed after the one turn. It has
    a turn file and a guard of its own, so neither its origin nor its lock ever replaces the busy turn's. Without a guard it takes over the limits of
    the turn it was started from, the one under names (lockguard.guard_key), and that turn's reply carries
    the questions it asks. recap is the line it answers when the caller gave no conversation with it: with
    no session to fork, as after one started over, the rolling conversation goes above the message. out_of is the
    conversation whose session it is a fork of, when that is another one than its own. writes as in ClaudeSession.turn."""
    asks = None if key else (under or conv).partition("|")[2]
    key = key or side_key()
    if guard is None:
        lockguard.arm_like(lockguard.guard_key(conv, key), under or conv)
    else:
        lockguard.arm(lockguard.guard_key(conv, key), guard)
    own = personas.brain_key(conv, persona)
    trunk = out_of or conv
    root = personas.brain_key(trunk, persona)
    busy = _lanes[trunk].busy_session() if trunk in _lanes and root == trunk else None
    busy = busy or _sessions.get(root)
    base = (busy.session_id if busy is not None and busy.used else "") or settings.get(session_key("claude", root)) or ""
    own_guard = lockguard.guard_key(conv, key)
    lockguard.note_turn(lockguard.turn_path(conv, key), origin, message_id, order, key if asks is None else asks, personas.of(persona))
    outside.begin(own_guard, after=out_of)
    outside.begin(own_guard, *untrusted, after=under or conv)
    model, effort_level = (decision.model, decision.effort) if decision else (model_for("claude"), effort())
    lingering = []

    async def answer(fork_from):
        session = new_session(conv, persona, fork_from=fork_from, turn_key=key, **({"asks": asks} if asks is not None else {}))
        session.sent = busy.sent if fork_from and busy is not None else ""
        _side[conv].add(session)
        try:
            whole = with_conversation(text, recap, persona) if recap is not None and not fork_from else text
            turn = await session.turn(build_content(whole, images), model, effort_level, on_step, on_say, on_text, **({} if writes else {"writes": False}))
            lost = bool(fork_from and turn.error and not turn.steps and "No conversation found" in " ".join(session.stderr) + turn.error)
            if session.tasks and session.alive() and not lost and not session.stopping:
                lingering.append(session)
            return turn, lost
        finally:
            if session not in lingering:
                _side[conv].discard(session)
                await session.close()

    def clean():
        outside.end(own_guard, under or conv)
        lockguard.turn_path(conv, key).unlink(missing_ok=True)
        lockguard.state_path(lockguard.guard_key(conv, key)).unlink(missing_ok=True)
        (STATE / f"mcp-{own}-{key}.json").unlink(missing_ok=True)

    async def after(session):
        try:
            await session.linger()
        except Exception:
            logger.exception("a turn beside lost the command it left running")
        finally:
            _side[conv].discard(session)
            await session.close()
            clean()

    try:
        turn, lost = await answer(base)
        if lost:
            logger.warning("the claude session %s forks from is gone, answering in a fresh one", root)
            turn, _ = await answer("")
        return turn
    finally:
        if lingering:
            background(after(lingering[0]))
        else:
            clean()


@contextlib.asynccontextmanager
async def in_turn(conv, persona, his):
    """Holds a turn's place in its conversation; True when it runs beside the one going on. Lines to one
    persona are answered in order. One of his lines to the persona who is not busy never waits for the
    other's turn."""
    persona = personas.of(persona)
    own = lock(f"{personas.brain_key(conv, persona)}#{persona}") if his else contextlib.nullcontext()
    async with own:
        if his and any(other != persona for other in in_front[conv]):
            yield True
            return
        in_front[conv].append(persona)
        try:
            async with lock(conv):
                yield False
        finally:
            in_front[conv].remove(persona)


def parallel_ok():
    return str(settings.get("voice.parallel") or "1").strip().lower() not in ("0", "off", "false", "no")


# Words that point back at something: a line with one waits for what is running. Jev alone
# let "move that program to workspace 3" and "reply to the one from Sam" run beside the
# request they need (measured 2026-11-11, 10 pairs).
POINTS_BACK = re.compile(
    r"\b(it|its|that|those|them|they|there|then|also|too|the one|the other|this one|the result|the same|"
    r"the program|the app|the music one|the window|afterwards|after that)\b|^\W*(and|but|so)\b", re.I)


def runs_beside(answer, said=""):
    """Jev's call on a line said while Claude is busy: True to run it at once beside the busy
    turn, False to queue it. A line that points back always queues, and so does one Jev is
    unsure of: waiting is never wrong, only slower."""
    if POINTS_BACK.search(str(said or "")):
        return False
    if not answer or answer.get("after") != "separate":
        return False
    return answer.get("after_confidence", 0) >= float(settings.get("voice.parallel_threshold") or 0.7)


def running_session(conv, persona, key=None):
    """The claude session a turn runs in right now: the side one with this key, else the persona's own."""
    if key is not None:
        return next((side for side in _side.get(conv, ()) if side.turn_key == key), None)
    return _sessions.get(personas.brain_key(conv, persona))


async def join_turn(earlier, guard, content, line, brought=()):
    """Hands a line to the turn still working on the one before it, or to the turn that one joined itself.
    True when that turn's answer covers it, with the line it answers in line.into, "stopped" when he
    stopped it, None when it was over, was already being said, runs under other lock limits or failed,
    and the line then has a turn of its own. brought: what the line holds from outside, which that turn then has read."""
    while not earlier.over.is_set():
        working = earlier.working()
        session = working.session() if working.session is not None else None
        if session is not None:
            if not followup.same_limits(working.guard, guard):
                return None
            outside.mark(lockguard.guard_key(session.conv, session.turn_key), *brought)
            fed = await session.feed(content, line)
            if fed is not None:
                logger.info("%s: %r goes into the turn on %r", line.conv, line.said[:80], working.said[:80])
                line.into = working
                try:
                    joined = await fed.taken
                finally:
                    line.started = fed.acked
                    if not fed.covered:
                        line.into = None
                return joined or None
        try:
            await asyncio.wait_for(earlier.over.wait(), JOIN_POLL_S)
        except asyncio.TimeoutError:
            continue
    return None


def brains_of(conv):
    """Every persona's session in a conversation that exists, Diablo's first."""
    return [_sessions[key] for key in (personas.brain_key(conv, p) for p in personas.PERSONAS) if key in _sessions]


async def stop(conv, persona=None):
    """Stops what runs in a conversation, or only what one persona is doing there. True when something was."""
    persona = personas.valid(persona)
    sides = [side for side in _side.get(conv, ()) if persona in (None, side.persona)]
    for side in sides:
        side.kill()
    if persona is not None and in_front.get(conv) and in_front[conv][0] != persona:
        return bool(sides)
    session = next((s for s in brains_of(conv) if s.busy), None)
    if conv in _lanes and _lanes[conv].busy_session() is not None:
        session = _lanes[conv].busy_session()
    task = _running.get(conv)
    if session and session.busy:
        session.kill()
        return True
    if task and not task.done():
        task.cancel()
        return True
    return bool(sides)


async def reset(conv):
    for persona in personas.PERSONAS:
        session = _sessions.pop(personas.brain_key(conv, persona), None)
        if session:
            await session.close()
    if conv in _lanes:
        await _lanes.pop(conv).close()
    forget(conv)


async def close_all():
    for conv in list(_sessions):
        session = _sessions.pop(conv)
        await session.close()
    for conv in list(_lanes):
        await _lanes.pop(conv).close()


async def keep_warm():
    """Keep the main session spawned and current so a message never pays the cold start."""
    if backend() != "claude" or lock(MAIN).locked() or not duty.serving() or not executable("claude"):
        return
    for hook in parts.hooks("servers looked at"):
        await asyncio.to_thread(hook)
    await asyncio.to_thread(part_servers)
    for hook in parts.hooks("keep warm"):
        background(asyncio.to_thread(hook))
    if laned(MAIN):
        lanes = lanes_for(MAIN)
        async with lock(MAIN):
            try:
                for session in [lanes.active, lanes.spare]:
                    if session is not None and session.alive():
                        await session.drain()
                        await session.warm(session.model or model_for("claude"), session.effort_level or effort(), switch=False)
                if await lanes.fill(model_for("claude"), effort()):
                    logger.info("spare claude session warmed")
            except Exception:
                logger.exception("could not warm the claude lanes")
        return
    for persona in warm_personas():
        key = personas.brain_key(MAIN, persona)
        session = _sessions.get(key)
        if session is None:
            session = _sessions[key] = new_session(MAIN, persona)
        async with lock(MAIN):
            try:
                await session.drain()
                if rolling.enabled() and rolling.rolls_over(session, time.monotonic() - session.last_used):
                    logger.info("%s: claude session at %d tokens, starting a fresh one while he is away", key, session.tokens)
                    await session.fresh()
                if await session.warm(model_for("claude"), effort(), switch=False):
                    await session.prime(spoken_model())
                    logger.info("main claude session of %s warmed", persona)
            except Exception:
                logger.exception("could not warm the main claude session of %s", persona)


def up():
    """Whether his next line finds a brain that is there: Diablo's main session where one is kept, else any time."""
    if backend() != "claude" or laned(MAIN) or not executable("claude"):
        return True
    session = _sessions.get(personas.brain_key(MAIN, personas.DIABLO))
    return session is not None and session.alive()


def wake():
    """His line is on its way: a main session that is gone comes up now, beside everything else. True when one had to."""
    if backend() != "claude" or laned(MAIN) or _waking["on"] or lock(MAIN).locked() or not duty.serving() or \
            all(session is not None and session.alive() for session in (_sessions.get(personas.brain_key(MAIN, each)) for each in warm_personas())):
        return False
    if not events.on_loop(_wake):
        return False
    _waking["on"] = True
    return True


_waking = {"on": False}


async def _wake():
    try:
        await keep_warm()
    finally:
        _waking["on"] = False


def warm_personas():
    """Whose main session is kept spawned: Diablo's always, Milim's unless milim.keep_warm is off.
    Each warm process costs the hub about 340 MB."""
    keep = str(settings.get("milim.keep_warm") or "1").strip().lower() not in ("0", "off", "false", "no")
    return [personas.DIABLO, personas.MILIM] if keep else [personas.DIABLO]


def left_alone(session, limit=IDLE_SECONDS):
    return not session.busy and time.monotonic() - session.last_used > limit


async def finished(session):
    """Whether nothing is left for a session to do: no turn came while its last output was read, and what
    it left running is done, or took too long."""
    await session.drain()
    return left_alone(session) and (not session.tasks or left_alone(session, LINGER_S))


async def reap_idle():
    while True:
        await keep_warm()
        await asyncio.sleep(60)
        warm = {personas.brain_key(MAIN, p) for p in warm_personas()}
        for key, session in list(_sessions.items()):
            if key not in warm and left_alone(session) and session.alive() and await finished(session):
                logger.info("closing idle claude session for %s", key)
                await session.close()
        for lanes in list(_lanes.values()):
            for lane, session in list(lanes.recent.items()):
                if left_alone(session) and await finished(session) and lanes.recent.get(lane) is session:
                    lanes.recent.pop(lane, None)
                    await session.close()
        learn.tick(busy=any_busy())


async def restart_all():
    for session in list(_sessions.values()) + [s for lanes in _lanes.values() for s in lanes.all()]:
        if not session.busy:
            await session.close()


def build_content(text, images):
    if not images:
        return text
    blocks = []
    for data, media_type in images:
        blocks.append({
            "type": "image",
            "source": {"type": "base64", "media_type": media_type, "data": base64.b64encode(data).decode()},
        })
    blocks.append({"type": "text", "text": text})
    return blocks


def with_conversation(text, skip=None, persona=None):
    """A message for a session that holds nothing, with the rolling conversation in full above it."""
    try:
        whole = rolling.block(skip=skip, persona=personas.of(persona)) if rolling.enabled() else None
    except Exception:
        logger.exception("could not build the rolling conversation")
        whole = None
    return f"{whole}\n{text}" if whole else text


LEFTOVER = ("(The line before this one was caught before he had finished it, and he never heard an answer to it. It does not count: "
            "do not answer it or go back to it.)\n")


ALREADY_HEARD = ('(He already heard this much of the answer to this line, and hears no more of it: "{said}" Begin with those very words '
                 "and write on from there. What you write is only for the chat.)")


# The session holds what it ended its last turn on, and he may point at the words he got instead.
SENT = "[your last message as he got it, worded anew from what you ended on]\n{text}\n[end of that message]\n"


def after_leftover(note, content):
    return note + content if isinstance(content, str) else [{"type": "text", "text": note}, *content]


async def run_claude(conv, text, images, on_step, decision=None, session=None, on_say=None, persona=None, on_text=None, writes=True):
    key = personas.brain_key(conv, persona)
    if session is None:
        session = _sessions.get(key)
    if session is None:
        session = new_session(conv, persona)
        _sessions[key] = session
    content = build_content(text, images)
    more = {} if writes else {"writes": False}
    model, effort_level = (decision.model, decision.effort) if decision else (model_for("claude"), effort())
    result = await session.turn(content, model, effort_level, on_step, on_say, on_text, **more)
    if result.error and not getattr(session, "withdrawn", False) and not result.steps and "No conversation found" in " ".join(session.stderr) + result.error:
        logger.warning("stored claude session for %s is gone, starting fresh", key)
        settings.set_setting(session_key("claude", key), "")
        session.used = False
        held = bool(session.seen)
        rules, again = packs.for_turn([name for name in session.needed if ("pack", name) in session.seen])
        session.seen.clear()
        await session.close()
        if held and rolling.enabled():
            # The bracket left out what the lost session held, so the new one gets the conversation in full.
            text = with_conversation(text, session.said, persona)
        if held:
            content = build_content(f"{rules}\n{text}" if rules else text, images)
        said = result
        result = await session.turn(content, model, effort_level, on_step, None if said.said else on_say, on_text, **more)
        if said.first_text:
            result.first_text, result.first_text_at = said.first_text, said.first_text_at
        if said.said:
            result.said = said.said + result.said
            result.first_said_at = said.first_said_at
        result.packs += [name for _, name in again]
    return result


async def run_picked(conv, text, origin, **mine):
    """A turn on the provider and model he picked for the api brain."""
    if llm.provider() == llm.DEFAULT_PROVIDER:
        return await run_api(conv, text, origin, **mine)
    try:
        brain = llm.chosen()
    except llm.LLMError as error:
        return Turn(backend="api", model=model_for("api"), error=str(error)[:300])
    return await run_api(conv, text, origin, brain=brain, label=brain[2], **mine)


async def run_api(conv, text, origin, brain=None, label="", persona=None, turn_key="main"):
    """One turn on the api brain: the one given, else the default provider."""
    result = Turn(backend="api", model=label or model_for("api"))
    ctx = {"origin": origin, "host_line": host_line(), "chat": None if conv in (MAIN,) else conv, "conv": conv,
           "guard_conv": lockguard.guard_key(conv, turn_key), "turn": None if turn_key == "main" else turn_key,
           "persona": personas.of(persona)}
    try:
        reply, objects = await asyncio.to_thread(agent.run_agent, text, {}, brain, ctx)
    except Exception as error:
        result.error = str(error)[:300]
        return result
    result.text = reply
    result.objects = objects
    result.unreached, result.acted = ctx.get("unreached", ""), bool(ctx.get("acted"))
    return result


def fallback_name():
    """Who answers when a claude turn fails, as "provider|model": brain.fallback, where "api" is the default
    provider with its own model and off is nobody. Empty for nobody, and for a provider with no key."""
    name = str(settings.get("brain.fallback") or "api").strip()
    if name.lower() in BACKENDS:
        name = f"{llm.DEFAULT_PROVIDER}|{llm.model_of(llm.DEFAULT_PROVIDER)}" if settings.get("llm_api_key") else ""
    return name if _brain(name) else ""


def signed_out_nobody():
    """Whether he said nobody answers while Claude waits for a sign-in."""
    return str(settings.get("brain.fallback.gemini")).strip().lower() in ("off", "0", "false", "no")


def signed_out_name():
    """Who answers while Claude waits for a sign-in, as "provider|model": the one set for it, or when that has no key
    the same as for any other failure. Empty for nobody."""
    if signed_out_nobody():
        return ""
    name = str(settings.get("brain.fallback.gemini") or "").strip()
    return name if _brain(name) else fallback_name()


def _brain(name):
    """base, key and model of a "provider|model", or None when it is off, unknown or has no key."""
    if not name.partition("|")[2]:
        return None
    try:
        return llm.resolve_brain(name)
    except llm.LLMError:
        return None


def fallback_allowed():
    return bool(fallback_name())


def fallback_brain():
    """The brain for fallback_name(), None for the default provider as it is set up."""
    name = fallback_name()
    plain = f"{llm.DEFAULT_PROVIDER}|{llm.model_of(llm.DEFAULT_PROVIDER)}"
    return None if name in ("", plain) else _brain(name)


SIGN_IN_ALONE = "Claude needs signing in again from the app, sir."
SIGN_IN_NOTE = SIGN_IN_ALONE + " Gemini is answering for now."


def sign_in_note(model=""):
    return SIGN_IN_NOTE if not model or "gemini" in model else SIGN_IN_NOTE.replace("Gemini", model.rsplit("/", 1)[-1])


async def run_fallback(conv, text, origin, failed, **mine):
    """Claude could not answer. A spent login goes to the model set for that, Gemini unless he picked another, and
    says so once in a while; any other failure goes to the api brain set in brain.fallback. None when no fallback is
    set up."""
    if failed.auth:
        if signed_out_nobody():
            return Turn(backend="claude", model=failed.model, text=SIGN_IN_ALONE)
        brain = _brain(str(settings.get("brain.fallback.gemini") or "").strip())
        if brain is not None:
            turn = await run_api(conv, text, origin, brain=brain, label=brain[2], **mine)
            if turn.text and turn.text != agent.FALLBACK:
                if claudeauth.should_tell():
                    turn.text = sign_in_note(brain[2]) + "\n\n" + turn.text
                return turn
            logger.warning("%s could not answer either (%s)", brain[2], turn.error)
        if not fallback_allowed():
            return Turn(backend="claude", model=failed.model, text=SIGN_IN_ALONE)
    if not fallback_allowed():
        return None
    other = fallback_brain()
    turn = await run_api(conv, text, origin, **({"brain": other, "label": other[2]} if other else {}), **mine)
    if failed.auth and turn.text and claudeauth.should_tell():
        turn.text = SIGN_IN_NOTE + "\n\n" + turn.text
    return turn


def jev_answer(text, origin, card="", labels=(), machine=False, extra=None):
    """Jev's read of the line, or None: off, a machine origin, no key, slow or failing."""
    if machine or not jev.enabled():
        return None
    return jev.decide(text, card, labels, extra=extra) if extra else jev.decide(text, card, labels)


def run_desktop(conv, text, act):
    """A desktop command jev picked: the ears run it on the desktop, nothing to think about here."""
    did = act["did"]
    context.record(conv, text, did, via="direct")
    line = did[0].upper() + did[1:]
    context.answered(text, f"{line}, sir.", did, "direct")
    return Turn(text=f"{line}, sir.", backend="direct", model="desktop", did=did, act=act)


def pick_event(conv, text, events, labels, answer):
    """The event the line is about and whether jev asked for more context.

    Jev decides from the card (the events and their ages). Only when jev is
    off, unreachable or unsure does the time rule in context.last_device pick.
    """
    if answer and answer.get("refers_to") == "earlier" and answer.get("refers_to_confidence", 0) >= 0.3:
        return None, True
    if answer and answer.get("refers_to_confidence", 0) >= 0.6:
        choice = answer.get("refers_to")
        if choice in labels:
            return events[labels.index(choice)], False
        if choice == "none":
            return None, False
    return context.last_device(conv, text), False


CONTEXT_NOTE = ("(He refers to something from earlier that is not in the last few events. Look it up with "
                "thread_history and search the brain before answering; ask him only if it is still unclear.)")


DIRECT_FAILED = "direct-failed"


async def run_quick(found, conv, text, decision, event, origin):
    """Carries out a plain order (hub/quick.py) as the whole turn, or None when the brain should have the line."""
    done = await found.run(text, decision.direct, event)
    if done is None:
        return None
    if done.after:
        background(done.after(conv, origin, text))
    context.record(conv, text, done.did, device=done.device, before=done.before, action=done.action, via="direct")
    context.answered(text, done.reply, done.did, "direct")
    return Turn(text=done.reply, backend="direct" if done.ok else DIRECT_FAILED, model=done.model, did=done.did,
                modules=list(done.refreshes))


def did_for(turn):
    """What the turn did, in a line: kept in the reply's meta for the next turn's recap."""
    parts = []
    if turn.error and not turn.text:
        parts.append(f"failed: {turn.error[:120]}")
    if turn.steps:
        shown = turn.steps[:6]
        more = f" and {len(turn.steps) - len(shown)} more" if len(turn.steps) > len(shown) else ""
        parts.append("used " + "; ".join(shown) + more)
    if turn.note:
        parts.append(f"answered by the {turn.backend or 'api'} brain after a failure")
    return ". ".join(parts)


def record_turn(conv, said, turn):
    """Leave the brain turn in the short memory: what he asked and what happened."""
    did = turn.did or ("answered: " + turn.text[:90] if turn.text else "")
    context.record(conv, said, did, device=turn.touched or None, via=turn.backend or "claude")


def recap_for(said):
    try:
        if rolling.enabled():
            return rolling.block(skip=said)
        return context.recap(skip=said)
    except Exception:
        logger.exception("could not build the recap")
        return None


def handoff_note(handoff):
    """What the brain is told when the router hands the line over: brief a thread instead of doing the work."""
    return "\n".join(hook(handoff) for hook in parts.hooks("handoff"))


def pick_tier(conv, text, images, origin, answer=None, event=None, needs_context=False, machine=False,
              pick=None, tentative=False):
    """The router's decision for a claude turn, or None when it is broken. With the router off the picked model
    answers every line; what the router says about plain commands and work for T3 still counts. pick is the
    (model, effort) he chose for this one piece of work, "" for the part that follows the hub: such work is done
    here by that model, with the router on or off. tentative: he may not be done with the line yet, so it is not logged."""
    try:
        decision = route.route(text, conv=conv, images=bool(images), jev=answer,
                               event=event, needs_context=needs_context, handoff=not machine)
        if machine and route.rank(decision.tier) < route.rank("voice"):
            decision.tier = "voice"
            decision.model, decision.effort = route.model_effort("voice")
        spoken = aloud(origin) and not machine
        if spoken and decision.explicit and not decision.handoff and route.spoken_brain(decision):
            decision.background = (decision.model, decision.effort)
        brain, thinks = route.spoken_pick(decision) if spoken else (None, None)
        if brain:
            decision.think = thinks
            decision.adjusted.append(f"spoken aloud: {decision.model} {decision.effort} -> {brain[0]} {brain[1]}"
                                     + (" with the asked-for brain in the background" if decision.background else ""))
            decision.model, decision.effort = brain
        decision.applied = route.enabled()
        own = scheduled_brain() if origin == SCHEDULED_ORIGIN else None
        if pick or not decision.applied:
            decision.background = ()
            own = own or (None if decision.applied else (model_for("claude"), effort()))
        if pick:
            if not decision.applied:
                decision.handoff = decision.direct = None
            model, level = own or (decision.model, decision.effort)
            own = (pick[0] or model, pick[1] or level)
        if own:
            decision.adjusted.append(f"picked by him: {decision.model} {decision.effort} -> {own[0]} {own[1]}")
            decision.model, decision.effort = own
    except Exception:
        logger.exception("router failed, the turn runs on the default model")
        return None
    if tentative:
        return decision
    route.log(decision, conv=conv, origin=origin, text=text[:160])
    return decision


async def ask(conv, text, origin="telegram", images=None, on_step=None, **kwargs):
    await begun.make_way(conv)
    inflight[conv] += 1
    learn.heard(conv, text, kwargs.get("machine", False))
    shown = busy_turns.start(conv, origin, kwargs.get("persona"))

    async def stepped(label):
        busy_turns.step(shown, label)
        if on_step:
            await on_step(label)

    gate = kwargs.get("intro_gate")
    line = None
    his = kwargs.pop("his_line", None)
    if his:
        line = kwargs["line"] = followup.begin(conv, text, kwargs.get("persona"), kwargs.get("message_id"), place=origin,
                                               line=his if isinstance(his, followup.Line) else None)
    typed = kwargs.get("typed")
    try:
        turn = await _ask(conv, text, origin, images, stepped, **kwargs)
        turn.line = line
        return turn
    except BaseException:
        if line is not None:
            line.stored(None)
        raise
    finally:
        start = begun.CURRENT.get()
        if start is not None:
            start.over.set()
        if line is not None:
            followup.end(line)
        if typed is not None:
            typed.session = None
            typed.over.set()
        if gate is not None:
            gate.cancel()
        busy_turns.end(shown)
        inflight[conv] -= 1
        if inflight[conv] <= 0:
            del inflight[conv]


NOT_HIS = ("approved mail task", SCHEDULED_ORIGIN)


def his_turn(origin):
    """Whether he wrote or said the line himself, not a mail or a scheduled task run for him."""
    return str(origin or "").strip().lower() not in NOT_HIS


def spoken(origin):
    return doors.spoken(origin)


def wants_beat(text):
    """Whether a spoken line is an order an acknowledgement fits: it asks for something done, and
    it is not a question."""
    try:
        found = route.features(text)
    except Exception:
        return False
    return bool(found.get("actions")) and not found.get("question")


def intro_first(gate, on_say):
    """on_say for a turn with an intro: the first line of the answer drops an intro still unsaid,
    so the intro never plays after the answer has begun, and a line that only repeats the intro's
    answer is not said again."""

    async def said(line):
        if gate.repeats(line):
            # The intro already answered with these words; the chat keeps them, the voice says them once.
            return
        gate.answer_first()
        await on_say(line)

    return said


def shows_drawings(origin):
    """Whether a diagram drawn on the screen also goes into the chat: not in a chat app, which
    shows no pages, and not spoken, where the screen has it already."""
    return not doors.chat_app(origin) and not spoken(origin)


def aloud(origin):
    """A line said out loud at his desk, answered out loud: not a voice note, not typed."""
    return "spoken aloud" in str(origin or "")


def room_line(room):
    """How the room is, as this turn read it, or as it was read just before."""
    return room if room is not None else parts.ask("room now", False) or ""


async def file_soon(picked, message_id):
    """For a turn the brain never ran, like a direct light change: file it once its reply is stored too."""
    try:
        if picked.attach and message_id is not None:
            await asyncio.sleep(2)
            threads.attach_message(message_id, picked, pair=True)
    except Exception:
        logger.exception("could not file a direct turn under its thread")


def background(coro):
    task = asyncio.get_running_loop().create_task(coro)
    _background.add(task)
    task.add_done_callback(_background.discard)
    return task


_background = set()


class Unjoined(Exception):
    """The reply a typed line was to be added to did not take it in. started: it had read the line before it
    broke off. alone: that reply never can take it."""

    def __init__(self, started=False, alone=False):
        super().__init__("not added to that reply")
        self.started = started
        self.alone = alone


@dataclass
class Read:
    """A line as the hub read it before a turn began: the last events and their labels, how the room is, what the desktop
    can be asked for, and Jev's answer."""

    events: list = field(default_factory=list)
    labels: list = field(default_factory=list)
    room: str = None
    asked: dict = None
    answer: dict = None


async def read_line(conv, text, origin, opened, persona, *, desktop=None, images=None, machine=False, quiet=False, going=(), gate=None, message_id=None):
    """Jev's one call on a line, with every question the turn has for him. going: what is being worked on or not said yet, so he is
    asked whether the line has to wait for it. quiet: the line runs no quick path, and he is not asked."""
    events = context.recent(conv)
    lit = any(e.get("device") and e["age"] <= context.related_s() for e in events)
    roomish = lit or route.features(text)["home"] > 0
    room = (await asyncio.to_thread(parts.ask, "room now", True) or "") if roomish else None
    card, labels = context.card(events, room)
    asked = parts.ask("desk questions", desktop) if desktop and not images else None
    if asked and spoken(origin):
        card = (card + "\n\n" if card else "") + (parts.ask("desk note", desktop) or "")
    queue_check = jev.after_question(list(going)) if going and spoken(origin) and parallel_ok() else None
    if queue_check:
        asked = {**(asked or {}), **queue_check}
    wanted = {**(asked or {}), **(packs.questions() if packs.enabled() else {}), **threads.questions(opened)}
    if gate is not None:
        wanted.update(intro.questions())
        told = await asyncio.to_thread(intro.told_before, persona, gate.asked, message_id)
        card = "\n\n".join(each for each in (card, told) if each)
    answer = None if quiet else await asyncio.to_thread(jev_answer, text, origin, card, labels, machine, wanted or None)
    return Read(events, labels, room, asked, answer)


@dataclass
class Known:
    """How things stand as a turn begins: the lines that come before every other note, the notes and the news of the parts, and
    whose words the notices he got lately hold."""

    before: list
    noted: list
    news: object
    told_him: list


async def how_things_stand(conv, said, origin, persona, guard, machine=False, tentative=False):
    guest_line = character.guest_line(origin)
    noted, news, told_him = await asyncio.gather(
        asyncio.to_thread(turnnotes.gather, turnnotes.Asked(
            conv=conv, text=said, persona=persona, machine=machine, his=not machine and his_turn(origin), aloud=spoken(origin),
            guest=bool(guest_line), tentative=tentative)),
        asyncio.to_thread(turnnotes.news, conv, machine, guard),
        asyncio.to_thread(outside.told_him, conv))
    before = [streamer.line(lockguard.kind_of(origin)), guest_line, guard.line]
    return Known([each for each in before if each], noted, news, told_him)


async def packs_for(text, machine, noted, answer, handoff=False):
    needed = await asyncio.to_thread(packs.forced, text, machine, noted=[note.about for note in noted if note.about], handoff=handoff)
    return list(needed) + packs.picked(answer)


def with_heard(notes, persona, skip=()):
    """The notes with what he heard of the last answer, for a spoken line."""
    heard_before = followup.heard_note(persona, skip=list(skip))
    return list(notes or []) + ([heard_before] if heard_before else [])


@dataclass
class Bracket:
    """What the model is sent for a line, and what of it the session holds from then on."""

    message: str
    notes: list
    rules: str = ""
    in_full: list = field(default_factory=list)
    given: list = field(default_factory=list)
    remembered: object = None


async def bracket(conv, said, text, origin, persona, session, *, picked=None, room=None, needed=(), notes=None, handover=None, seeded=False,
                  beside=False, gate=None, chosen="claude"):
    """The line with everything it is answered from. picked: its threads, None when it was not filed."""
    in_full, given = [], []
    if rolling.enabled():
        try:
            seen = session.seen if session is not None else {}
            recent, recent_ids, in_full, given = rolling.for_turn(skip=said, seen=seen, persona=persona)
            beyond = threads.assemble(picked, said=said, room=room_line(room), recent_ids=recent_ids,
                                      persona=persona, seen=seen, given=given) if picked is not None else None
            retrieved = "\n".join(x for x in (recent, beyond) if x) or None
        except Exception:
            logger.exception("could not build the rolling conversation")
            retrieved = None
    elif picked is not None:
        retrieved = threads.assemble(picked, said=said, room=room_line(room),
                                     held=None if seeded or session is None or persona != personas.DIABLO else picked.lane,
                                     persona=persona)
    else:
        retrieved = recap_for(said)
    remembered = facts_note(conv, chosen, said, session, seeded, beside, persona)
    kept = [remembered.text] if remembered is not None and remembered.text else []
    rules, keys = packs.for_turn(needed, session.seen if session is not None else {})
    notes = ([handover] if handover else []) + ([retrieved] if retrieved else []) + kept + ([rules] if rules else []) + list(notes or [])
    if gate is not None:
        await gate.settle()
        told = gate.note()
        if told:
            notes.append(told)
    return Bracket(prefix(origin, notes or None) + "\n" + text, notes or None, rules, in_full, given + keys, remembered)


async def _ask(conv, text, origin="telegram", images=None, on_step=None, notes=None, machine=False, message_id=None,
               thread_hint=None, desktop=None, on_say=None, on_brain=None, arrived=None, persona=None, intro_gate=None,
               answers=None, shown_origin="", line=None, unsaid=None, on_cover=None, continues=None, on_text=None,
               typed=None, joins=None, pick=None, needs=(), order=None, untrusted="", writes=True):
    """shown_origin: the origin as the brain reads it, when it says more than the one the rules read
    (hub/origin.py, bracket). answers: the line answers a question (an ask_user pick, or an
    answerwindow.Asked for a line heard in the window the ears reopen after a question asked aloud).
    Such a line runs no quick path: Jev is not asked, and no desktop act, light change or boot fires
    on it, unless a name opens it. line: the spoken line this turn answers (hub/followup.py). unsaid:
    [(his line, the reply)] for the answers the ears have not said yet, [] when there are none and None
    from a client that cannot drop one; on_cover(client_ids) tells it this turn's answer takes their place.
    continues: the message id of the line he talked straight on from. While that one is worked on or its answer is
    unsaid this is the rest of it, and of no other line: no quick path, and never a turn beside it.
    typed: the followup.Line of a typed turn, which is never registered there, so no spoken line finds it.
    pick: the (model, effort) set for this work (pick_tier).
    needs: packs the line needs because of where he wrote it, such as beside an open artifact. "Make it blue" there is
    no light command, so it runs no quick path either.
    order: what the turn is asked to do in his own word, when that is not its whole text, and untrusted: where text of
    somebody else in it comes from (hub/outside.py).
    writes: False when the reply goes to somebody else than him, so it stays as the model of the turn wrote it.
    joins: that of the reply he wants this typed one added to. The line has no turn of its own then: Unjoined
    is raised when that reply does not take it."""
    if joins is not None and (typed is None or backend() != "claude"):
        raise Unjoined(alone=True)
    started = time.time()
    start = begun.CURRENT.get()
    if start is not None and not start.fits(conv, text):
        await start.release()
        start = None
    earlier = joins if joins is not None else followup.earlier(line) if line is not None else None
    went_from, went_unsaid = followup.goes_on(line, continues, unsaid)
    carries_on = went_from is not None or bool(went_unsaid)
    if carries_on:
        earlier = went_from
        unsaid = unsaid if unsaid is None else went_unsaid
    quiet = carries_on or joins is not None or bool(needs) or bool(answers) and getattr(answers, "quiet", True)
    if line is not None and (unsaid or followup.others(line)):
        # The ears say no quick line while another answer is on its way, so none is written: noted as
        # said, it would be missing from the answer.
        intro_gate = None
    if intro_gate is not None:
        intro_gate.start()
        if on_say is not None:
            on_say = intro_first(intro_gate, on_say)
    persona = personas.of(persona)
    # Milim's brain is her own: her session, charter and history (hub/personas.py). Diablo's
    # calls stay exactly as they were, so only hers carry the persona.
    mine = {"persona": persona} if persona != personas.DIABLO else {}
    pre = {}
    order = order if order is not None else "" if machine else text
    looking = asyncio.create_task(asyncio.to_thread(lockguard.for_turn, origin))
    chosen = "claude" if start is not None and start.running else turn_backend(origin, pick)
    said = text
    decision = None
    event = None
    room = None
    asked = None
    tour = None
    threaded = conv == MAIN and threads.enabled() and not machine and message_id is not None
    opened = None
    if threaded:
        looked = start is not None and start.opened is not None and not thread_hint
        opened = await (start.opened if looked else asyncio.to_thread(threads.open_pick, text, skip=said, hint=thread_hint))
    answer = None
    reads_intro = intro_gate is not None and not quiet and not machine
    if intro_gate is not None and not (reads_intro and chosen == "claude"):
        intro_gate.ask()
    if chosen == "claude":
        read = await start.heard() if start is not None else None
        if read is None:
            going = running_said[conv] + [each for each in [earlier.said if earlier is not None else ""] if each not in running_said[conv]]
            going += [his["text"] for his, _ in unsaid or () if his]
            read = await read_line(conv, text, origin, opened, persona, desktop=desktop if not machine and not quiet else None, images=images, machine=machine,
                                   quiet=quiet, going=going if (busy(conv) or earlier is not None or unsaid) and not quiet else (),
                                   gate=intro_gate if reads_intro else None, message_id=message_id)
        room, asked, answer = read.room, read.asked, read.answer
        pre["asked"] = time.time()
        if reads_intro:
            intro_gate.heard(answer)
        event, needs_context = pick_event(conv, text, read.events, read.labels, answer)
        decision = pick_tier(conv, text, images, origin, answer,
                             event=event, needs_context=needs_context,
                             machine=machine, **({"pick": pick} if pick else {}))
        if needs and not pick and decision is not None and route.rank(decision.tier) < route.rank("standard"):
            decision.tier = "standard"
            decision.model, decision.effort = route.model_effort("standard")
        if needs_context:
            notes = [CONTEXT_NOTE] + list(notes or [])
        tour = None if machine else parts.ask("tour", conv, text)
        if tour:
            notes = [tour] + list(notes or [])
            asked = None
        if decision is not None and decision.handoff and not tour:
            notes = [handoff_note(decision.handoff)] + list(notes or [])
        if quiet and decision is not None and decision.direct:
            logger.info("%s: %r answers a question, no %s", conv, text[:80], decision.direct.get("kind"))
            decision.direct = None
    picked = threads.close_pick(opened, answer) if opened is not None else None
    begun_on = start is not None and start.holding
    asked = None if begun_on else asked
    order = None if tour or begun_on else quick.of(decision)

    async def ordered():
        turn = await run_quick(order, conv, text, decision, event, origin)
        if turn is not None:
            if picked is not None:
                background(file_soon(picked, message_id))
            refresh_panels(turn)
            usage_log(turn, conv, origin, started, decision, arrived=arrived)
        return turn

    if order is not None and order.first:
        turn = await ordered()
        if turn is not None:
            return turn
        order = None
    act = parts.ask("desk command", answer, text, desktop) if asked else None
    if act is not None and act.get("action") == "again" and event and event.get("device"):
        # "A bit more" right after a light change means the lights, not the last desktop act.
        act = None
    if act is not None and (await looking).restricted:
        # A locked desktop: a voice in the room drives nothing on it.
        act = None
    if act is not None:
        turn = run_desktop(conv, text, act)
        if picked is not None:
            background(file_soon(picked, message_id))
        usage_log(turn, conv, origin, started, decision, arrived=arrived)
        return turn
    if order is not None:
        turn = await ordered()
        if turn is not None:
            return turn
    if intro_gate is not None and chosen == "claude" and (await looking).restricted:
        # A locked desk refuses most tools: an intro naming the work would promise what the turn
        # will not do, so the beat stands in as before.
        intro_gate.cancel()
        intro_gate = None
    if intro_gate is not None and chosen == "claude":
        # The full brain has the turn: the intro line goes out the moment Jev has read his, and the
        # cached beat plays only when it is not in time.
        intro_gate.beat = wants_beat(text) and not quiet
        try:
            await intro_gate.open()
        except Exception:
            logger.exception("the intro could not start")
    elif intro_gate is not None:
        intro_gate.cancel()
    if chosen == "claude" and on_brain is not None and intro_gate is None and not (start is not None and start.told_brain):
        # No plain command and no direct answer: the full brain has the turn, and the ears can
        # say a beat while he works, but only for an order: "At once." answering a question or a
        # "nah, it's fine" reads as a non sequitur.
        try:
            await on_brain(beat=wants_beat(text) and not quiet)
        except Exception:
            logger.exception("the brain hook failed")
    guard = await looking
    pre["guarded"] = time.time()
    ahead = start is not None and start.claims(persona)
    if ahead:
        earlier = unsaid = None
        carries_on = False
    elif start is not None:
        await start.release()
        if start.said:
            on_say = None
            notes = list(notes or []) + [ALREADY_HEARD.format(said=" ".join(start.said))]
    if ahead and start.known is not None:
        known = start.known
        background(asyncio.to_thread(turnnotes.gather, turnnotes.Asked(
            conv=conv, text=said, persona=persona, his=True, aloud=spoken(origin), guest=bool(character.guest_line(origin)))))
    else:
        known = await how_things_stand(conv, said, origin, persona, guard, machine)
    noted, news, told_him = known.noted, known.news, known.told_him
    notes = known.before + list(notes or []) + [note.text for note in noted]
    needed = []
    if chosen == "claude" and packs.enabled():
        needed = await packs_for(text, machine, noted, answer, handoff=bool(decision is not None and decision.handoff and not tour))
        needed = list(dict.fromkeys(needed + [name for name in needs if name in packs.index()]))
        own = personas.brain_key(conv, persona)
        if quiet:
            needed = list(dict.fromkeys(needed + last_needed[own]))
        last_needed[own] = needed
    if decision is not None and decision.background:
        if guard.restricted:
            logger.info("%s: no background run for %r while the screen is locked", conv, said[:80])
            keep_in_front(decision)
        else:
            launch_deep(conv, text, images, decision, guard, persona, needed)
            notes = [DEEP_NOTE] + list(notes or [])
    pre["noted"] = time.time()
    if news.text:
        notes = list(notes or []) + [news.text]
    brought = [each for each in (untrusted, *news.sources, *(note.brought for note in noted), *told_him) if each]
    if picked is not None:
        pre["picked"] = started + picked.ms / 1000 if picked.ms else time.time()
    if picked is not None and picked.attach:
        threads.attach_message(message_id, picked)
    handover = take_handover(conv)
    filed = picked is not None and picked.source not in ("off", "error")
    extra = {"pick": picked.row()} if picked is not None else {}
    if needed:
        extra["packs"] = list(dict.fromkeys(needed))
    extra = extra or None
    asking = None
    remembered = None
    in_full, given = [], []
    just_written = []
    if not ahead:
        await begun.make_way(conv)
    apart = not ahead and chosen == "claude" and spoken(origin) and parallel_ok() and runs_beside(answer, said)
    beside = apart and (busy(conv) or earlier is not None) or \
        carries_on and earlier is None and not ahead and busy(conv) and chosen == "claude" and spoken(origin) and parallel_ok()
    if earlier is not None and chosen == "claude" and not beside:
        rules = packs.for_turn(needed)[0]
        known = facts_note(conv, chosen, said, None, False, True, persona)
        told = ([rules] if rules else []) + ([handover] if handover else []) + ([known.text] if known is not None and known.text else [])
        told += list(notes or []) + [followup.join_note(earlier, carries_on) if joins is None else followup.join_note_typed(earlier)]
        mine_too = line if joins is None else typed
        mine_too.threads = list(picked.attach) if filed else []
        try:
            joined = await join_turn(earlier, guard, build_content(prefix(shown_origin or origin, told) + "\n" + text, images), mine_too, **({"brought": brought} if brought else {}))
        except BaseException:
            news.heard(False)
            if handover:
                give_back_handover(conv, handover)
            raise
        into = mine_too.into or (earlier.working() if joins is not None else None)
        if joins is not None and (joined is None or joined == "stopped" and not mine_too.started):
            news.heard(False)
            if handover:
                give_back_handover(conv, handover)
            raise Unjoined(started=mine_too.started, alone=earlier.guard is not None and not followup.same_limits(earlier.guard, guard))
        if joined:
            news.heard(joined is True)
            if handover and joined is not True:
                give_back_handover(conv, handover)
            turn = Turn(backend="claude", model=decision.model if decision is not None else "",
                        error="" if joined is True else "stopped", folded=into)
            usage_log(turn, conv, origin, started, decision, extra, arrived=arrived)
            return turn
        if mine_too.started:
            notes = list(notes or []) + [followup.STARTED]
        if unsaid and time.time() - (arrived or started) >= followup.COVER_WITHIN_S:
            # The wait on that turn was long enough for the ears to say these.
            unsaid = []
        if unsaid is not None and followup.same_limits(earlier.guard, guard):
            # Its answer was written a moment ago: the ears have this line, so they have not said it.
            written = await earlier.reply()
            meta = (db.get_message(written) or {}).get("meta") or {} if written else {}
            just_written = followup.unsaid_rows([meta.get("client_id")], persona, meta.get("section"),
                                                meta.get("client_id") if carries_on else None)
            unsaid = [pair for pair in unsaid if pair[1]["id"] != written] + just_written
    if unsaid and apart:
        notes = list(notes or []) + [followup.waiting_note(unsaid)]
    elif unsaid and on_cover is not None and (time.time() - (arrived or started) < followup.COVER_WITHIN_S or just_written):
        await on_cover([reply["meta"]["client_id"] for _, reply in unsaid])
        for question_id in [each for _, reply in unsaid for each in followup.questions_in(reply)]:
            questions.cancel(question_id=question_id)
        notes = list(notes or []) + [followup.unsaid_note(unsaid, carries_on)]
    else:
        unsaid = None
    working = followup.working_on(line) if beside and line is not None else []
    if working:
        notes = list(notes or []) + [followup.beside_note(working)]
    if chosen == "claude" and not ahead and busy(conv) and spoken(origin):
        logger.info("%s: %r %s", conv, said[:80], "runs beside the busy turn" if beside else "queues behind the busy turn")
    if not ahead:
        await begun.make_way(conv)
    running_said[conv].append(said)
    try:
        async with (contextlib.nullcontext(True) if beside else start.place() if ahead else in_turn(conv, persona, chosen == "claude" and not machine)) as beside:
            pre["locked"] = time.time()
            if beside:
                asking = side_key()
            else:
                lockguard.note_turn(lockguard.turn_path(conv), origin, message_id, order, persona=persona)
                outside.begin(conv, *brought)
                asking = questions.turns[conv] = uuid.uuid4().hex
                lockguard.arm(conv, guard, **({"start": start.id} if ahead else {}))
            session, seeded = None, False
            made = await start.message() if ahead else None
            ahead = made is not None
            if line is not None:
                notes = with_heard(notes, persona, skip=[reply["id"] for _, reply in unsaid or ()])
            if ahead:
                session = start.session
            elif chosen == "claude" and mine and not beside:
                session = await conv_session(conv, persona)
            elif chosen == "claude" and laned(conv) and not beside:
                if filed:
                    cap = threads._num("threads.session_tokens", 80000)
                    session, seeded = lanes_for(conv).choose(picked.lane or "unfiled", cap)
                    extra.update(lane=picked.lane, seeded=seeded)
                else:
                    session = lanes_for(conv).current()
            elif chosen == "claude" and not beside:
                session = await conv_session(conv) if rolling.enabled() else _sessions.get(personas.brain_key(conv, persona))
            if made is None:
                made = await bracket(conv, said, text, shown_origin or origin, persona, session, picked=picked if filed else None, room=room, needed=needed,
                                     notes=notes, handover=handover, seeded=seeded, beside=beside, gate=intro_gate, chosen=chosen)
            message, notes, rules, in_full, given, remembered = made.message, made.notes, made.rules, made.in_full, made.given, made.remembered
            pre["context"] = time.time()
            answered = line if line is not None else typed
            if answered is not None and chosen == "claude":
                answered.guard = guard
                answered.session = lambda: (None if beside else session) or running_session(conv, persona, asking if beside else None)
            if notes:
                text = "\n".join([note for note in notes if note != rules] + [text])
            if answered is not None and answered.stopped:
                # He stopped it before there was a brain to stop.
                turn = Turn(backend=chosen, error="stopped")
            elif beside:
                turn = await run_side(conv, message, images, on_step, decision, origin=origin, message_id=message_id,
                                      guard=guard, key=asking, order=order, untrusted=brought, **({"on_say": on_say} if on_say else {}), **({} if writes else {"writes": False}),
                                      **({"on_text": on_text} if on_text is not None else {}), **mine)
            elif chosen == "claude":
                if session is not None:
                    session.said = said
                    session.needed = needed
                turn = await start.answer(on_step, on_text) if ahead else await run_claude(conv, message, images, on_step, decision,
                                        **({"session": session} if session and (laned(conv) or mine) else {}),
                                        **({"on_say": on_say} if on_say else {}), **({} if writes else {"writes": False}),
                                        **({"on_text": on_text} if on_text is not None else {}), **mine)
            else:
                turn = await run_picked(conv, text, shown_origin or origin, **mine)
            fallback = None
            if turn.error and not turn.text and chosen != "api" and turn.error != "stopped":
                if beside:
                    lockguard.arm(lockguard.guard_key(conv, asking), guard)
                try:
                    fallback = await run_fallback(conv, text, shown_origin or origin, turn, **mine,
                                                  **({"turn_key": asking} if beside else {}))
                finally:
                    if beside:
                        lockguard.state_path(lockguard.guard_key(conv, asking)).unlink(missing_ok=True)
            if fallback is not None:
                logger.warning("%s failed for %s (%s), %s answered instead", chosen, conv, turn.error, fallback.model or "the api brain")
                failed, turn = turn, fallback
                turn.first_text, turn.first_text_at = failed.first_text, failed.first_text_at
                turn.said, turn.first_said_at = failed.said, failed.first_said_at
                turn.drawings = list(failed.drawings) + list(turn.drawings)
                turn.acted = turn.acted or bool(failed.steps)
                turn.marks = {**failed.marks, **turn.marks}
                turn.note = f"{chosen} failed ({failed.error[:160]}), {turn.model or 'the api brain'} answered instead"
            if turn.backend != "claude" and turn.text:
                turn.text = await replycheck.whole(turn.text)
    except BaseException:
        news.heard(False)
        if handover:
            give_back_handover(conv, handover)
        raise
    finally:
        try:
            running_said[conv].remove(said)
        except ValueError:
            pass
        if asking is not None and questions.turns.get(conv) == asking:
            questions.turns.pop(conv, None)
        if laned(conv):
            try:
                lanes_for(conv).fill_soon()
            except RuntimeError:
                pass
    news.heard(bool(turn.text) and not turn.error)
    if handover and turn.error and not turn.text:
        give_back_handover(conv, handover)
    turn.did = turn.did or did_for(turn)
    if turn.drawings and shows_drawings(origin):
        turn.objects = list(turn.objects) + list(turn.drawings)
    try:
        asked = questions.claim(conv, started, asking)
        turn.objects = list(turn.objects) + asked
        if turn.text and not turn.error:
            turn.text = questions.put(turn.text, asked)
    except Exception:
        logger.exception("could not claim the questions of the turn")
    try:
        turn.objects = list(turn.objects) + shown_in_turn(conv, started, asking)
    except Exception:
        logger.exception("could not claim what the turn showed")
    if filed:
        turn.threads = list(picked.attach)
        threads.touched(picked.attach)
        for each in turn.covered:
            turn.threads += [thread for thread in each.threads if thread not in turn.threads]
    if turn.error != "stopped":
        record_turn(conv, said, turn)
        for each in [said] + [each.said for each in turn.covered]:
            context.answered(each, turn.text, turn.did, turn.backend)
    if session is not None and not beside and turn.backend == "claude" and turn.text and not session.compacted:
        rolling.mark(session.seen, message_id, said)
        for each in turn.covered:
            rolling.mark(session.seen, each.message_id, each.said)
        rolling.carried(session.seen, in_full, given + [("pack", name) for name in turn.packs])
    rolling.fold_soon()
    if remembered is not None and not beside and turn.text:
        learn.facts_seen(remembered, turn.session_id)
    learn.after_turn(conv, said, turn, machine, started=started)
    refresh_panels(turn)
    if intro_gate is not None:
        if intro_gate.said_epoch:
            turn.marks.setdefault("intro", intro_gate.said_epoch)
        turn.intro = intro_gate.timing()
    if ahead:
        turn.marks["settled"], started, arrived = start.settled_at, start.arrived, start.arrived
        pre = {**pre, **start.marks}
    for name, at in pre.items():
        turn.marks.setdefault(name, at)
    usage_log(turn, conv, origin, started, decision, extra, arrived=arrived)
    return turn


def upcoming_session(conv, chosen, session, persona=None):
    """The claude session id the turn is about to run in, empty for a fresh one."""
    if session is not None:
        return session.session_id if session.used else ""
    key = personas.brain_key(conv, persona)
    if chosen != "claude":
        return ""
    current = _sessions.get(key)
    if current is not None and current.used and current.session_id:
        return current.session_id
    return settings.get(session_key(chosen, key)) or ""


def facts_note(conv, chosen, said, session, seeded, beside, persona=None):
    """The kept facts for the turn's bracket, the ones the persona reads; a warm session only gets
    the ones it has not seen."""
    if chosen == "api":
        return None
    if beside:
        return learn.facts_for_turn("", said, "", fresh=True, persona=personas.of(persona))
    lane = session.lane if session is not None and session.lane else "-"
    return learn.facts_for_turn(f"{personas.brain_key(conv, persona)}:{lane}", said, upcoming_session(conv, chosen, session, persona),
                                fresh=seeded, persona=personas.of(persona))


def describe():
    chosen = backend()
    lines = [f"brain: {chosen} ({model_for(chosen)}{', effort ' + effort() if chosen == 'claude' else ''})"]
    if chosen == "claude":
        lines.append(f"router: {'on' if route.enabled() else 'off, every line runs on the model above'}, ceiling {route._setting_tier('route.max_tier', 'chat')}")
    lines.append(f"claude: {'installed' if executable('claude') else 'not installed'}")
    lines.append(f"fallback: {fallback_name().partition('|')[2] or 'off'}")
    return "\n".join(lines)
