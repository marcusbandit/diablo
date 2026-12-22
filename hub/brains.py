import asyncio
import base64
import collections
import contextlib
import datetime
import hashlib
import json
import logging
import os
import re
import shutil
import socket
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import busy as busy_turns
from . import agent, artifacts, autowatch, character, charter, claudeauth, claudeusage, coach, context, cues, db, duereminders, events, footprint, hue, japanese, jev, llm, lockguard, models, modules, onscreen, packs, personas, questions, replycheck, rolling, route, sentences, settings, standby, streamer, t3link, threads, upcoming, usage, voicebook
from . import boot, diagram, followup, intro, learn, showcase, skillbook, tools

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
HUB_ROOT = Path(__file__).resolve().parent.parent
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

    def __setattr__(self, name, value):
        if name == "text" and not isinstance(value, cues.Line):
            value = cues.read(value)
        super().__setattr__(name, value)

    def mark(self, name):
        self.marks.setdefault(name, time.time())


def home():
    chosen = os.environ.get("DIABLO_HOME")
    path = Path(chosen).expanduser() if chosen else HUB_ROOT / "home"
    path.mkdir(parents=True, exist_ok=True)
    return path


SKILLS_SRC = Path(__file__).resolve().parent / "skills"


SKILLS_MANIFEST = ".diablo-skills.json"


def skills_digest():
    digest = hashlib.sha256()
    if SKILLS_SRC.is_dir():
        for path in sorted(SKILLS_SRC.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                digest.update(str(path.relative_to(SKILLS_SRC)).encode() + b"\0")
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
    shipped = sorted(p.name for p in SKILLS_SRC.iterdir() if p.is_dir()) if SKILLS_SRC.is_dir() else []
    digest = skills_digest()
    present = all((target / name).is_dir() for name in shipped)
    if previous.get("digest") == digest and previous.get("names") == shipped and present:
        return shipped
    target.mkdir(parents=True, exist_ok=True)
    for name in previous.get("names") or []:
        if name not in shipped and "/" not in name and name not in ("", ".", "..") and not skillbook.is_learned(target / name):
            shutil.rmtree(target / name, ignore_errors=True)
    for name in shipped:
        destination = target / name
        skillbook.keep_learned(destination)
        shutil.rmtree(destination, ignore_errors=True)
        shutil.copytree(SKILLS_SRC / name, destination, ignore=shutil.ignore_patterns("__pycache__"))
    write_private(manifest, json.dumps({"digest": digest, "names": shipped}))
    return shipped


def drop_opencode_config():
    try:
        (home() / "opencode.json").unlink(missing_ok=True)
    except OSError:
        logger.exception("could not remove the old opencode config")


def ensure_skills():
    drop_opencode_config()
    try:
        return install_skills()
    except Exception:
        logger.exception("could not install the brain skills")
        return None


def backend():
    return settings.brain_backend()


def model_for(name):
    if name == "claude":
        return str(settings.get("brain.claude.model") or "claude-sonnet-5-5")
    return llm.model_of(llm.provider())


def effort():
    return str(settings.get("brain.claude.effort") or "medium")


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


def executable(name):
    for candidate in (shutil.which(name), str(Path.home() / ".local" / "bin" / name), f"/usr/bin/{name}"):
        if candidate and os.access(candidate, os.X_OK):
            return candidate
    return None


def mcp_config(conv, turn_key="main", persona=None, asks=None):
    env = {key: value for key, value in os.environ.items() if key.startswith("DIABLO_")}
    env.update({
        "DIABLO_HUB_DB": os.environ.get("DIABLO_HUB_DB", str(HUB_ROOT / "diablo.db")),
        "DIABLO_CONVERSATION": conv,
        "DIABLO_PERSONA": personas.of(persona),
        "DIABLO_TURN_FILE": str(lockguard.turn_path(conv, turn_key)),
        "DIABLO_GUARD": lockguard.guard_key(conv, turn_key),
        "DIABLO_TURN": asks if asks is not None else "" if turn_key == "main" else turn_key,
        "PYTHONPATH": str(HUB_ROOT),
    })
    servers = {
        "diablo": {
            "type": "stdio",
            "command": sys.executable,
            "args": ["-m", "hub.mcp_server"],
            "env": env,
        }
    }
    servers.update(t3link.mcp_servers())
    return {"mcpServers": servers}


def write_private(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text)
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def host_line():
    role = ", standby" if standby.is_standby() else ""
    return f"[running on {socket.gethostname()}{role}]"


def mail_note(conv, machine, guard):
    """Important mail the owner has not opened and parcels that moved, for a turn he is part of. Never on a locked screen, where someone else
    may hear it, never on the standby, and never in a turn of its own that a mail started. Each mail is named once,
    ever (hub/mailack.py)."""
    if machine or guard.restricted or str(conv).startswith("mail-") or standby.is_standby():
        return "", []
    notes, ids = [], []
    try:
        from . import mailbox

        text, mail_ids = mailbox.note_for_turn()
        if text:
            notes.append(text)
            ids.extend(mail_ids)
    except Exception:
        logger.exception("unread mail note failed")
    try:
        from . import parcels

        text, step_ids = parcels.note_for_turn()
        if text:
            notes.append(text)
            ids.extend(f"p{step_id}" for step_id in step_ids)
    except Exception:
        logger.exception("parcel note failed")
    return "\n".join(notes), ids


def mail_heard(ids, said):
    """After the turn: mail it named counts as heard when it answered, and comes back next turn when it did not."""
    if not ids:
        return
    mail_ids = [i for i in ids if not str(i).startswith("p")]
    step_ids = [int(str(i)[1:]) for i in ids if str(i).startswith("p")]
    try:
        from . import mailbox

        if mail_ids:
            mailbox.heard(mail_ids) if said else mailbox.unheard(mail_ids)
    except Exception:
        logger.exception("could not record the mail the turn named")
    try:
        from . import parcels

        if step_ids:
            parcels.heard(step_ids) if said else parcels.unheard(step_ids)
    except Exception:
        logger.exception("could not record the parcels the turn named")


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
    for name in ("guarded", "picked", "locked", "context", "warmed", "sent", "intro", "first_token", "first_text_token"):
        if name in turn.marks:
            out[f"{name}_ms"] = round((turn.marks[name] - base) * 1000)
    if turn.first_said_at:
        out["said_ms"] = round((turn.first_said_at - base) * 1000)
    return out


def collect_object(turn, name, arguments):
    short = name.rsplit("__", 1)[-1]
    if short == "load_pack":
        turn.packs += packs.named(arguments)
    if tools.refreshes(short):
        turn.modules.append(tools.refreshes(short))
    if short.endswith("emit_object"):
        if not agent.object_problem(arguments):
            try:
                turn.objects.append(agent.keep_object(arguments))
            except (OSError, ValueError):
                logger.exception("could not keep the object")
    elif short.endswith("draw_diagram"):
        try:
            drawn = diagram.page(arguments)
        except Exception:
            logger.exception("could not draw the diagram for the chat")
            drawn = None
        if drawn and not agent.object_problem(drawn):
            turn.drawings.append(agent.clean_object(drawn))
    elif short.endswith("hue_light"):
        turn.modules.append("lights")
        wanted = str((arguments or {}).get("target") or "all").lower().strip()
        turn.touched = "all" if wanted in ("all", "everything", "the room") else hue.TARGETS.get(wanted, "all")
        try:
            lamps = hue.lamp_states()
        except Exception:
            lamps = None
        if lamps:
            turn.objects.append({"kind": "lights", "lamps": lamps})
    elif short.endswith("workspace_todo"):
        ws = str(arguments.get("workspace") or "scratch")
        turn.objects.append({"kind": "todos", "workspace": ws, "todos": db.get_todos(ws)})


def refresh_panels(turn):
    if turn.modules:
        events.publish({"kind": "panel", "modules": list(dict.fromkeys(turn.modules + ["today"]))})


def light_detail(arguments):
    parts = [str(arguments.get("action") or "on"), str(arguments.get("target") or "all")]
    if arguments.get("brightness") not in (None, ""):
        parts.append(f"{arguments['brightness']}%")
    for key in ("color", "temperature"):
        if arguments.get(key):
            parts.append(str(arguments[key]))
    return " ".join(parts)


def step_label(name, arguments):
    short = name.split("__")[-1] if name.startswith("mcp__") else name
    server = name.split("__")[1] if name.startswith("mcp__") and name.count("__") >= 2 else ""
    if short == "hue_light" and isinstance(arguments, dict):
        return f"hue_light: {light_detail(arguments)}"
    detail = ""
    for key in ("title", "command", "query", "description", "url", "pattern", "file_path", "action", "text"):
        value = arguments.get(key) if isinstance(arguments, dict) else None
        if value:
            detail = " ".join(str(value).split())[:90]
            break
    where = f" on {server[3:]}" if server.startswith("t3-") else ""
    return f"{short}{where}: {detail}" if detail else f"{short}{where}"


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
        self.watcher = autowatch.Watcher(conv)
        # Set on a side session that answered but still runs a background command: what it reports goes to the app.
        self.lingers = False
        # Whether the turn going on still takes another line of his: from the CLI taking its message
        # until the first word of its answer is said.
        self.open = False
        self.fed = []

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
        config_path = self.config_path()
        config = mcp_config(self.conv, self.turn_key, self.persona, self.asks)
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
            argv += ["--session-id", self.session_id]
        env = footprint.environment(claudeauth.env())
        env["PATH"] = f"{Path.home() / '.local' / 'bin'}:{env.get('PATH', '/usr/bin:/bin')}"
        env.pop("CLAUDECODE", None)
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

    async def close(self):
        proc, self.proc = self.proc, None
        self.tasks = []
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
        if self.alive():
            self.stopping = True
            self.proc.kill()

    def current(self):
        config = mcp_config(self.conv, self.turn_key, self.persona)
        flags = footprint.arguments(lockguard.guard_key(self.conv, self.turn_key), self.persona)
        signature = hashlib.sha1(json.dumps([config, flags], sort_keys=True).encode()).hexdigest()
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

    async def turn(self, content, model, effort_level, on_step=None, on_say=None, on_text=None):
        await self.warm(model, effort_level)
        warmed = time.time()
        self.used = True
        if not self.side:
            settings.set_setting(session_key("claude", self.key), self.session_id)
        result = Turn(backend="claude", model=model, session_id=self.session_id)
        result.marks["warmed"] = warmed
        mine = str(uuid.uuid4())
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

    async def feed(self, content, line=None):
        """Writes another line of his into the turn going on, or None when none is, or when its answer is
        already being said. The CLI reads it at the next tool result, or as a turn of its own right after
        this one, and _read waits for either before anything is said."""
        if not self.open or self.stopping or not self.alive():
            return None
        fed = Fed(line)
        self.fed.append(fed)
        message = {"type": "user", "uuid": fed.uuid, "message": {"role": "user", "content": content}}
        try:
            self.proc.stdin.write((json.dumps(message) + "\n").encode())
            await self.proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            if not fed.taken.done():
                fed.taken.set_result(False)
        return fed

    def unread(self):
        """Whether a line fed to the turn has not been read by the CLI yet."""
        return any(not fed.acked for fed in self.fed)

    def note_system(self, event):
        """Keeps which background commands the CLI still runs, which it names whenever that changes, and
        forgets what the session held once the CLI compacted it. A T3 thread it launched is watched."""
        self.watcher.note(event)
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
                unprompted(self.conv, self.persona, text)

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
        before or between tool calls is ever spoken.

        A line fed to the turn (feed) keeps it going until the CLI has read that line and answered:
        a message that ends before then is an answer without it, so it is not said and stands only
        when no later one comes.

        on_text gets the words of a typed turn as they come (liveturns.Writer)."""
        acked = mine is None
        texts = []
        splitter = sentences.Splitter()
        partial = False

        muted = []
        held = []
        check = replycheck.Check()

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

        def drop():
            hold(splitter.flush())
            held.clear()

        async def release():
            if self.unread():
                drop()
                return
            hold(splitter.flush())
            self.open = False
            reader = cues.Reader()
            ready = await check.lines(list(held), texts[-1] if texts else "") if held else []
            lines = [line for line in map(reader.line, ready) if line]
            held.clear()
            await say(lines)

        early = False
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
                result.mark("acked")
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
                    if not self.side:
                        settings.set_setting(session_key("claude", self.key), sid)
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
                        if on_text is not None:
                            on_text.add(delta["text"])
                elif step == "content_block_start" and (inner.get("content_block") or {}).get("type") == "tool_use":
                    # Words written before a tool call were said before the work: never spoken.
                    drop()
                    if on_text is not None:
                        on_text.aside()
                elif step == "content_block_start" or step == "content_block_stop":
                    hold(splitter.flush())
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
                        collect_object(result, name, arguments)
                        if on_step:
                            await on_step(label)
            elif kind == "result":
                await release()
                result.cost = float(event.get("total_cost_usd") or 0.0)
                self.spent = usage.record_claude(self.spent, event)
                final = str(event.get("result") or "").strip()
                failed = event.get("is_error") or str(event.get("subtype", "")).startswith("error")
                written = final or (texts[-1].strip() if texts else "")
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


def unprompted(conv, persona, text):
    """Puts the reply of a turn claude ran on its own in the app, as a report from its persona."""
    from . import deliver as delivery

    async def send():
        try:
            await delivery.deliver(await replycheck.whole(text), "report", origin="a turn claude ran on its own",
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
    """No background run starts while the desk is locked, so the spoken turn does the work itself, on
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


async def run_deep(conv, text, images, decision, guard, persona=None, needed=()):
    from . import deliver as delivery

    started = time.time()
    shown = busy_turns.start(conv, DEEP_ORIGIN, persona)
    turn, asking = None, side_key()
    try:
        again = await asyncio.to_thread(lockguard.for_turn, guard.origin)
        if guard.restricted or again.restricted:
            raise RuntimeError("the desk locked before it could start")
        mine = {"persona": personas.of(persona)} if personas.of(persona) != personas.DIABLO else {}
        rules = packs.for_turn(needed)[0]
        turn = await run_side(conv, prefix(DEEP_ORIGIN, [rules] if rules else None) + "\n" + text, images, None, decision, origin=DEEP_ORIGIN, guard=again, key=asking, recap=text, **mine)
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
        asked = asked + modules.people.claim(conv, started, asking) + artifacts.claim(conv, time.time() + 60, asking)
        await delivery.deliver(reply, "report", origin=DEEP_ORIGIN, **({"objects": asked} if asked else {}),
                               meta={"did": did, "pushed": False, "deep": True, "persona": personas.of(persona)})
    except Exception:
        logger.exception("could not deliver the background run for %s", conv)


def side_key():
    return "side-" + uuid.uuid4().hex[:10]


async def run_side(conv, text, images, on_step, decision=None, on_say=None, origin="", message_id=None, persona=None,
                   guard=None, key=None, under=None, recap=None, on_text=None):
    """A request answered at once beside the busy turn: one that has nothing to do with it, or one for the
    other persona. A fork of the persona's own session answers it and is closed after the one turn. It has
    a turn file and a guard of its own, so neither its origin nor its lock ever replaces the busy turn's. Without a guard it takes over the limits of
    the turn it was started from, the one under names (lockguard.guard_key), and that turn's reply carries
    the questions it asks. recap is the line it answers when the caller gave no conversation with it: with
    no session to fork, as after one started over, the rolling conversation goes above the message."""
    asks = None if key else (under or conv).partition("|")[2]
    key = key or side_key()
    if guard is None:
        lockguard.arm_like(lockguard.guard_key(conv, key), under or conv)
    else:
        lockguard.arm(lockguard.guard_key(conv, key), guard)
    own = personas.brain_key(conv, persona)
    busy = _lanes[conv].busy_session() if conv in _lanes and own == conv else None
    busy = busy or _sessions.get(own)
    base = (busy.session_id if busy is not None and busy.used else "") or settings.get(session_key("claude", own)) or ""
    lockguard.note_turn(lockguard.turn_path(conv, key), origin, message_id)
    model, effort_level = (decision.model, decision.effort) if decision else (model_for("claude"), effort())
    lingering = []

    async def answer(fork_from):
        session = new_session(conv, persona, fork_from=fork_from, turn_key=key, **({"asks": asks} if asks is not None else {}))
        _side[conv].add(session)
        try:
            whole = with_conversation(text, recap, persona) if recap is not None and not fork_from else text
            turn = await session.turn(build_content(whole, images), model, effort_level, on_step, on_say, on_text)
            lost = bool(fork_from and turn.error and not turn.steps and "No conversation found" in " ".join(session.stderr) + turn.error)
            if session.tasks and session.alive() and not lost and not session.stopping:
                lingering.append(session)
            return turn, lost
        finally:
            if session not in lingering:
                _side[conv].discard(session)
                await session.close()

    def clean():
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
            logger.warning("the claude session %s forks from is gone, answering in a fresh one", own)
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


async def join_turn(earlier, guard, content, line):
    """Hands a line to the turn still working on the one before it, or to the turn that one joined itself.
    True when that turn's answer covers it, with the line it answers in line.into, "stopped" when he
    stopped it, None when it was over, was already being said, runs under other lock limits or failed,
    and the line then has a turn of its own."""
    while not earlier.over.is_set():
        working = earlier.working()
        session = working.session() if working.session is not None else None
        if session is not None:
            if not followup.same_limits(working.guard, guard):
                return None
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
    if backend() != "claude" or lock(MAIN).locked() or not standby.serving() or not executable("claude"):
        return
    await asyncio.to_thread(t3link.mcp_servers)
    background(asyncio.to_thread(t3link.refresh_tools))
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


async def run_claude(conv, text, images, on_step, decision=None, session=None, on_say=None, persona=None, on_text=None):
    key = personas.brain_key(conv, persona)
    if session is None:
        session = _sessions.get(key)
    if session is None:
        session = new_session(conv, persona)
        _sessions[key] = session
    content = build_content(text, images)
    model, effort_level = (decision.model, decision.effort) if decision else (model_for("claude"), effort())
    result = await session.turn(content, model, effort_level, on_step, on_say, on_text)
    if result.error and not result.steps and "No conversation found" in " ".join(session.stderr) + result.error:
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
        result = await session.turn(content, model, effort_level, on_step, None if said.said else on_say, on_text)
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


DIRECT_FAILURES = ("refused", "did not answer", "no hue", "unknown light", "must be")
SLOTS = {**{name: slot for slot, name in hue.NAMES.items()}, "all": "all"}
STEPS = {"small": 15, "normal": 25, "large": 40}
DIM_FROM_OFF = {"small": 35, "normal": 25, "large": 15}
_lamps_cache = [0.0, None]


def lamps_now(max_age=3.0):
    """Lamp states, cached for a few seconds so one message reads the bridge once."""
    if _lamps_cache[1] is not None and time.time() - _lamps_cache[0] <= max_age:
        return _lamps_cache[1]
    try:
        lamps = hue.lamp_states()
    except Exception:
        lamps = []
    _lamps_cache[:] = [time.time(), lamps]
    return lamps


def jev_answer(text, origin, card="", labels=(), machine=False, extra=None):
    """Jev's read of the line, or None: off, a machine origin, no key, slow or failing."""
    if str(settings.get("jev.enabled") or "on").strip().lower() in ("0", "off", "false", "no"):
        return None
    if machine:
        return None
    return jev.decide(text, card, labels, extra=extra) if extra else jev.decide(text, card, labels)


def run_desktop(conv, text, act):
    """A desktop command jev picked: the ears run it on the desktop, nothing to think about here."""
    did = act["did"]
    context.record(conv, text, did, via="direct")
    line = did[0].upper() + did[1:]
    context.answered(text, f"{line}, sir.", did, "direct")
    return Turn(text=f"{line}, sir.", backend="direct", model="desktop", did=did, act=act)


def _pct(lamp):
    return max(1, min(100, round((lamp.get("bri") or 0) * 100 / 254)))


def _name(slot):
    return "all lights" if slot == "all" else "the " + hue.NAMES.get(slot, slot)


def light_plan(action, slot, lamps, before_event=None):
    """The bridge calls for one direct light action: ([(target, word, options)], what was done), or None."""
    kind = action["action"]
    chosen = [lamp for lamp in lamps if slot == "all" or lamp["id"] == slot]
    if kind in ("lights_on", "lights_off"):
        word = kind.split("_")[1]
        return [(slot, word, {})], f"turned {_name(slot)} {word}"
    if kind in ("dim", "brighten"):
        if not chosen:
            return None
        step = STEPS.get(action.get("amount"), 25) * (-1 if kind == "dim" else 1)
        if kind == "dim":
            lit = [lamp for lamp in chosen if lamp.get("on")]
            if not lit:
                level = DIM_FROM_OFF.get(action.get("amount"), 25)
                return [(lamp["id"], "on", {"brightness": level}) for lamp in chosen], \
                    f"turned {_name(slot)} on dimmed to {level}%"
            chosen = lit
        calls, levels = [], []
        for lamp in chosen:
            start = _pct(lamp) if lamp.get("on") else 0
            level = max(1, min(100, start + step))
            calls.append((lamp["id"], "on", {"brightness": level}))
            levels.append(f"the {lamp['name']} to {level}%")
        return calls, ("dimmed " if kind == "dim" else "brightened ") + ", ".join(levels)
    if kind == "color":
        return [(slot, "on", {"color": action["color"]})], f"made {_name(slot)} {action['color']}"
    if kind in ("warmer", "cooler"):
        big = action.get("amount") == "large"
        kelvin = (2200 if big else 2600) if kind == "warmer" else (6500 if big else 5000)
        return [(slot, "on", {"temperature": kelvin})], f"made {_name(slot)} {kind} ({kelvin} K)"
    if kind == "undo":
        saved = (before_event or {}).get("before") or []
        if not saved:
            return None
        calls = []
        for lamp in saved:
            if lamp.get("on"):
                color = lamp.get("color")
                calls.append((lamp["id"], "on", {"brightness": _pct(lamp),
                                                 "color": None if color in (None, "#f2f1ee") else color}))
            else:
                calls.append((lamp["id"], "off", {}))
        return calls, "put the lights back as they were"
    return None


def run_calls(calls):
    return ", ".join(hue.hue_light(word, target, verify=False, **options) for target, word, options in calls)


def apply_light(action, slot, lamps, before_event=None):
    """Run one direct light action. Returns (result text, what was done) or None for unknown."""
    plan = light_plan(action, slot, lamps, before_event)
    if plan is None:
        return None
    calls, did = plan
    return run_calls(calls), did


COLOR_SLACK = 0.06
BRIGHTNESS_SLACK = 3


def _in_gamut(xy, gamut):
    """The closest point to xy inside the lamp's colour triangle: where the bridge puts a colour it cannot make."""
    try:
        corners = [tuple(map(float, corner)) for corner in gamut][:3]
    except (TypeError, ValueError):
        return xy
    if len(corners) != 3:
        return xy
    (ax, ay), (bx, by), (cx, cy) = corners
    px, py = xy

    def side(x1, y1, x2, y2):
        return (px - x2) * (y1 - y2) - (x1 - x2) * (py - y2)

    signs = (side(ax, ay, bx, by), side(bx, by, cx, cy), side(cx, cy, ax, ay))
    if all(value >= 0 for value in signs) or all(value <= 0 for value in signs):
        return xy

    def nearest(x1, y1, x2, y2):
        dx, dy = x2 - x1, y2 - y1
        length = dx * dx + dy * dy
        t = 0.0 if length == 0 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / length))
        return (x1 + t * dx, y1 + t * dy)

    points = [nearest(ax, ay, bx, by), nearest(bx, by, cx, cy), nearest(cx, cy, ax, ay)]
    return min(points, key=lambda point: (point[0] - px) ** 2 + (point[1] - py) ** 2)


def light_problems(calls, after):
    """What the bridge reports that does not match the calls, one plain phrase per lamp, and the slots to retry."""
    if not after:
        logger.warning("the bridge gave no read-back, the light change stays unchecked")
        return [], []
    by_slot = {lamp["id"]: lamp for lamp in after}
    problems, retry = [], []
    for target, word, options in calls:
        slots = list(by_slot) if target == "all" else [target]
        for slot in slots:
            lamp = by_slot.get(slot)
            name = "the " + hue.NAMES.get(slot, slot)
            if lamp is None:
                problems.append(f"{name} did not report back")
                retry.append((slot, word, options))
                continue
            if not lamp.get("reachable", True):
                problems.append(f"{name} is not reachable")
                retry.append((slot, word, options))
                continue
            want_on = word == "on" or any(options.get(k) is not None for k in ("brightness", "color", "temperature"))
            wrong = None
            if bool(lamp.get("on")) != want_on:
                wrong = f"{name} did not turn {'on' if want_on else 'off'}"
            elif options.get("brightness") is not None and abs(_pct(lamp) - round(float(options["brightness"]))) > BRIGHTNESS_SLACK:
                wrong = f"{name} is at {_pct(lamp)}%, not {round(float(options['brightness']))}%"
            elif options.get("color") and (lamp.get("caps") or {}).get("color") and lamp.get("xy"):
                wanted = hue._resolve_color(options["color"])
                if wanted is not None:
                    wanted = _in_gamut(wanted, lamp.get("gamut"))
                    x, y = lamp["xy"][:2]
                    if ((x - wanted[0]) ** 2 + (y - wanted[1]) ** 2) ** 0.5 > COLOR_SLACK:
                        wrong = f"{name} did not take the colour"
            elif options.get("temperature") is not None and (lamp.get("caps") or {}).get("ct") and lamp.get("ct"):
                low, high = lamp["caps"]["ct"]
                wanted = max(low, min(high, int(options["temperature"])))
                if abs(lamp["ct"] - wanted) > max(150, wanted * 0.08):
                    wrong = f"{name} is at {lamp['ct']} K, not {wanted} K"
            if wrong:
                problems.append(wrong)
                retry.append((slot, word, options))
    return problems, retry


def checked_lights(calls):
    """Runs the calls, reads the bridge back once the lamps settle, retries what did not take once. (result text, problems left)."""
    result = run_calls(calls)
    if any(word in result for word in DIRECT_FAILURES):
        return result, []
    time.sleep(hue.SETTLE_S)
    problems, retry = light_problems(calls, lamps_now(0))
    if not problems:
        return result, []
    logger.warning("lights did not take (%s), trying once more", "; ".join(problems))
    run_calls(retry)
    time.sleep(hue.SETTLE_S)
    problems, _ = light_problems(retry, lamps_now(0))
    return result, problems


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


async def run_direct(conv, text, decision, recent=None):
    """Do a plain light change without a model; None when it does not fit or did not work."""
    action = dict(decision.direct)
    if recent is not None and not recent.get("device"):
        recent = None
    if action["action"] == "again":
        if not recent or not recent.get("action") or recent["action"].get("action") in ("again", "undo"):
            return None
        action = {**recent["action"]}
        slot = recent.get("device") or "all"
    else:
        slot = SLOTS.get(action["target"]) or (recent.get("device") if recent and action["target"] == "last" else None)
    if not slot:
        return None
    lamps = await asyncio.to_thread(lamps_now, 0)
    plan = light_plan(action, slot, lamps, recent)
    if plan is None:
        return None
    calls, did = plan
    result, problems = await asyncio.to_thread(checked_lights, calls)
    if any(word in result for word in DIRECT_FAILURES):
        logger.warning("direct %s failed (%s), handing the line to claude", action, result)
        return None
    _lamps_cache[0] = 0.0
    keep = action if action["action"] != "undo" else None
    if problems:
        missed = "; ".join(problems)
        targeted = {lamp["id"] for target, _, _ in calls for lamp in lamps if target in ("all", lamp["id"])}
        if len(problems) < len(targeted):
            line = did[0].upper() + did[1:]
            did = f"{did}, except: {missed}"
            reply = f"{line}, except: {missed}, sir."
        else:
            did = f"tried to change the lights, but {missed}"
            reply = f"That did not take, sir: {missed}."
        context.record(conv, text, did, device=slot, before=lamps, action=keep, via="direct")
        context.answered(text, reply, did, "direct")
        return Turn(text=reply, backend=DIRECT_FAILED, model="hue", did=did)
    context.record(conv, text, did, device=slot, before=lamps, action=keep, via="direct")
    line = did[0].upper() + did[1:]
    context.answered(text, f"{line}, sir.", did, "direct")
    return Turn(text=f"{line}, sir.", backend="direct", model="hue", did=did)


DIRECT_FAILED = "direct-failed"


_booting = []


async def confirm_boot(conv, origin, said=""):
    """Waits for the desktop to answer on the tailnet, then tells the owner in the app whether it came up."""
    from . import deliver

    try:
        seconds = await asyncio.to_thread(boot.wait_up)
    finally:
        _booting.clear()
    line = boot.outcome_line(seconds)
    context.record(conv, said, "the desktop came up" if seconds is not None else "the desktop did not come up",
                   via="direct")
    try:
        await deliver.deliver(line, kind="report", origin=origin)
    except Exception:
        logger.exception("could not tell the owner how the boot went: %s", line)


BOOT_REPLIES = {
    "up": ("checked the desktop: already up, sent nothing", "Your PC is already up, sir.", "direct"),
    "no_host": ("could not boot the desktop: no host set", "I do not know which machine your PC is, sir. "
                "DIABLO_DESKTOP_HOST is missing on the hub.", DIRECT_FAILED),
    "no_packet": ("could not send the wake packet to the desktop", "I could not send the wake packet to your PC, sir. "
                  "The MAC or wakeonlan is missing on the hub.", DIRECT_FAILED),
    "sent": ("sent the wake packet to the desktop", "Waking your PC, sir. I will say when it answers.", "direct"),
    "waking": ("the desktop is already waking, sent nothing", "Already waking your PC, sir. I will say when it answers.",
               "direct"),
}


async def run_boot(conv, text, origin=""):
    """Boots the desktop from the hub with no model: nothing sent when it already answers or a wake is pending,
    else the packet and a check. The desk's lock does not apply: a desktop that is up gets nothing sent, and one
    that is off cannot be driven by anyone in the room."""
    state = "waking" if _booting else await asyncio.to_thread(boot.start)
    did, reply, backend = BOOT_REPLIES[state]
    if state == "sent":
        _booting.append(time.time())
        background(confirm_boot(conv, origin, text))
    context.record(conv, text, did, via="direct")
    context.answered(text, reply, did, "direct")
    return Turn(text=reply, backend=backend, model="boot", did=did)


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


WORK_WORDS = {
    "small_change": "a small change to an existing project", "app_update": "an app update",
    "big_work": "bigger work in an existing project", "new_project": "a new project",
    "no_project": "a task with no project",
}


def handoff_note(handoff):
    """Tell claude to orchestrate: brief a T3 thread instead of doing the work."""
    return (
        f"(Orchestrate this, do not do the work yourself. The router reads it as {WORK_WORDS.get(handoff['work'], 'project work')}. "
        f"Call t3_where, then decide where it runs: {charter.where_work_runs()} "
        f"Launch with modelSelection {{instanceId: claudeAgent, model: {handoff['model']}, options: [{{id: effort, value: {handoff['effort']}}}]}} "
        "unless he named a model, then call watch_t3_thread and reply in a line.)"
    )


def pick_tier(conv, text, images, origin, answer=None, recent_light=False, needs_context=False, machine=False,
              pick=None):
    """The router's decision for a claude turn, or None when it is broken. With the router off the picked model
    answers every line; what the router says about plain commands and work for T3 still counts. pick is the
    (model, effort) he chose for this one piece of work, "" for the part that follows the hub: such work is done
    here by that model, with the router on or off."""
    try:
        decision = route.route(text, conv=conv, images=bool(images), jev=answer,
                               recent_light=recent_light, needs_context=needs_context, handoff=not machine)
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
    route.log(decision, conv=conv, origin=origin, text=text[:160])
    return decision


async def ask(conv, text, origin="telegram", images=None, on_step=None, **kwargs):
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


def spoken(origin):
    from . import character

    return character.spoken(origin)


def practice_now():
    """(whether coach mode is on, whether a workout is open), each False when it cannot be read."""
    from .modules import workout

    states = []
    for name, state in (("coach mode", coach.coaching), ("the open workout", workout.training)):
        try:
            states.append(bool(state()))
        except Exception:
            logger.exception("could not read %s", name)
            states.append(False)
    return states


def japanese_note(said):
    """The turn's [japanese coach] note while coach mode is on (hub/coach.py), else its chance
    [japanese] note (hub/japanese.py) over his green words, or "" when they cannot be read."""
    put = None if standby.is_standby() else settings.set_setting
    try:
        if coach.coaching():
            return coach.note(said, put=put)
        return japanese.note(said, put=put, green=coach.green_words())
    except Exception:
        logger.exception("could not read the Japanese level")
        return ""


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
    """Whether a diagram drawn on the screen also goes into the chat: not on Telegram, which
    shows no pages, and not spoken, where the screen has it already."""
    from . import deliver

    return not deliver.from_telegram(origin) and not spoken(origin)


def aloud(origin):
    """A line said out loud at his desk, answered out loud: not a voice note, not typed."""
    return "spoken aloud" in str(origin or "")


def lamps_line(lamps):
    if lamps is None and _lamps_cache[1] is not None and time.time() - _lamps_cache[0] <= 120:
        lamps = _lamps_cache[1]
    return context.room_line(lamps) if lamps else ""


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


async def _ask(conv, text, origin="telegram", images=None, on_step=None, notes=None, machine=False, message_id=None,
               thread_hint=None, desktop=None, on_say=None, on_brain=None, arrived=None, persona=None, intro_gate=None,
               answers=None, shown_origin="", line=None, unsaid=None, on_cover=None, continues=None, on_text=None,
               typed=None, joins=None, pick=None, needs=()):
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
    joins: that of the reply he wants this typed one added to. The line has no turn of its own then: Unjoined
    is raised when that reply does not take it."""
    if joins is not None and (typed is None or backend() != "claude"):
        raise Unjoined(alone=True)
    started = time.time()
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
    looking = asyncio.create_task(asyncio.to_thread(lockguard.for_turn, origin))
    chosen = turn_backend(origin, pick)
    said = text
    decision = None
    event = None
    lamps = None
    asked = None
    tour = None
    threaded = conv == MAIN and threads.enabled() and not machine and message_id is not None
    opened = threads.open_pick(text, skip=said, hint=thread_hint) if threaded else None
    answer = None
    reads_intro = intro_gate is not None and not quiet and not machine
    if intro_gate is not None and not (reads_intro and chosen == "claude"):
        intro_gate.ask()
    if chosen == "claude":
        events = context.recent(conv)
        lit = any(e.get("device") and e["age"] <= context.related_s() for e in events)
        roomish = lit or route.features(text)["home"] > 0
        lamps = await asyncio.to_thread(lamps_now) if roomish else None
        card, labels = context.card(events, lamps)
        asked = jev.desktop_questions(desktop) if desktop and not images and not machine and not quiet else None
        if asked and spoken(origin):
            card = (card + "\n\n" if card else "") + jev.desktop_note(desktop)
        ahead = running_said[conv] + [each for each in [earlier.said if earlier is not None else ""] if each not in running_said[conv]]
        ahead += [his["text"] for his, _ in unsaid or () if his]
        queue_check = jev.after_question(ahead) if (busy(conv) or earlier is not None or unsaid) and spoken(origin) \
            and parallel_ok() and not quiet else None
        if queue_check:
            asked = {**(asked or {}), **queue_check}
        wanted = {**(asked or {}), **(packs.questions() if packs.enabled() else {}), **threads.questions(opened)}
        if reads_intro:
            wanted.update(intro.questions())
            told = await asyncio.to_thread(intro.told_before, persona, intro_gate.asked, message_id)
            card = "\n\n".join(each for each in (card, told) if each)
        answer = None if quiet else await asyncio.to_thread(jev_answer, text, origin, card, labels, machine, wanted or None)
        if reads_intro:
            intro_gate.heard(answer)
        event, needs_context = pick_event(conv, text, events, labels, answer)
        decision = pick_tier(conv, text, images, origin, answer,
                             recent_light=bool(event and event.get("device")), needs_context=needs_context,
                             machine=machine, **({"pick": pick} if pick else {}))
        if needs and not pick and decision is not None and route.rank(decision.tier) < route.rank("standard"):
            decision.tier = "standard"
            decision.model, decision.effort = route.model_effort("standard")
        if needs_context:
            notes = [CONTEXT_NOTE] + list(notes or [])
        tour = None if machine else showcase.note(conv, text)
        if tour:
            notes = [tour] + list(notes or [])
            asked = None
        if decision is not None and decision.handoff and not tour:
            notes = [handoff_note(decision.handoff)] + list(notes or [])
        if quiet and decision is not None and decision.direct:
            logger.info("%s: %r answers a question, no %s", conv, text[:80], decision.direct.get("kind"))
            decision.direct = None
    picked = threads.close_pick(opened, answer) if opened is not None else None
    if decision is not None and decision.direct and decision.direct.get("kind") == "boot" and not tour:
        turn = await run_boot(conv, text, origin)
        if picked is not None:
            background(file_soon(picked, message_id))
        usage_log(turn, conv, origin, started, decision, arrived=arrived)
        return turn
    act = route.desktop_action(answer, text, desktop) if asked else None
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
    if decision is not None and decision.direct and decision.direct.get("kind") == "hue" and not tour:
        turn = await run_direct(conv, text, decision, event)
        if turn is not None:
            if decision.direct.get("kind") == "hue":
                turn.modules.append("lights")
            if picked is not None:
                background(file_soon(picked, message_id))
            refresh_panels(turn)
            usage_log(turn, conv, origin, started, decision, arrived=arrived)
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
    if chosen == "claude" and on_brain is not None and intro_gate is None:
        # No plain command and no direct answer: the full brain has the turn, and the ears can
        # say a beat while he works, but only for an order: "At once." answering a question or a
        # "nah, it's fine" reads as a non sequitur.
        try:
            await on_brain(beat=wants_beat(text) and not quiet)
        except Exception:
            logger.exception("the brain hook failed")
    guard = await looking
    pre["guarded"] = time.time()
    if guard.line:
        notes = [guard.line] + list(notes or [])
    screen_line = await asyncio.to_thread(onscreen.note)
    if screen_line:
        notes = list(notes or []) + [screen_line]
    guest_line = character.guest_line(origin)
    if guest_line:
        notes = [guest_line] + list(notes or [])
    live_line = streamer.line(lockguard.kind_of(origin))
    if live_line:
        notes = [live_line] + list(notes or [])
    his_own = not machine and not guest_line and japanese.his_turn(origin)
    due_line = await asyncio.to_thread(duereminders.open_note) if his_own else ""
    if due_line:
        notes = list(notes or []) + [due_line]
    plan_line = await asyncio.to_thread(upcoming.note) if his_own else ""
    if plan_line:
        notes = list(notes or []) + [plan_line]
    vibes = voicebook.vibes_line(persona) if spoken(origin) and not machine else ""
    if vibes:
        notes = list(notes or []) + [vibes]
    nihongo = "" if machine or not japanese.his_turn(origin) else await asyncio.to_thread(japanese_note, said)
    if nihongo:
        notes = list(notes or []) + [nihongo]
    needed = []
    if chosen == "claude" and packs.enabled():
        needed = packs.forced(text, nihongo, *await asyncio.to_thread(practice_now),
                              bool(decision is not None and decision.handoff and not tour), machine) + packs.picked(answer)
        needed = list(dict.fromkeys(needed + [name for name in needs if name in packs.index()]))
        own = personas.brain_key(conv, persona)
        if quiet:
            needed = list(dict.fromkeys(needed + last_needed[own]))
        last_needed[own] = needed
    if decision is not None and decision.background:
        if guard.restricted:
            logger.info("%s: no background run for %r while the desk is locked", conv, said[:80])
            keep_in_front(decision)
        else:
            launch_deep(conv, text, images, decision, guard, persona, needed)
            notes = [DEEP_NOTE] + list(notes or [])
    waiting_mail, mail_ids = await asyncio.to_thread(mail_note, conv, machine, guard)
    if waiting_mail:
        notes = list(notes or []) + [waiting_mail]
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
    just_written = []
    apart = chosen == "claude" and spoken(origin) and parallel_ok() and runs_beside(answer, said)
    beside = apart and (busy(conv) or earlier is not None) or \
        carries_on and earlier is None and busy(conv) and chosen == "claude" and spoken(origin) and parallel_ok()
    if earlier is not None and chosen == "claude" and not beside:
        rules = packs.for_turn(needed)[0]
        known = facts_note(conv, chosen, said, None, False, True, persona)
        told = ([rules] if rules else []) + ([handover] if handover else []) + ([known.text] if known is not None and known.text else [])
        told += list(notes or []) + [followup.join_note(earlier, carries_on) if joins is None else followup.join_note_typed(earlier)]
        mine_too = line if joins is None else typed
        mine_too.threads = list(picked.attach) if filed else []
        try:
            joined = await join_turn(earlier, guard, build_content(prefix(shown_origin or origin, told) + "\n" + text, images), mine_too)
        except BaseException:
            mail_heard(mail_ids, False)
            if handover:
                give_back_handover(conv, handover)
            raise
        into = mine_too.into or (earlier.working() if joins is not None else None)
        if joins is not None and (joined is None or joined == "stopped" and not mine_too.started):
            mail_heard(mail_ids, False)
            if handover:
                give_back_handover(conv, handover)
            raise Unjoined(started=mine_too.started, alone=earlier.guard is not None and not followup.same_limits(earlier.guard, guard))
        if joined:
            mail_heard(mail_ids, joined is True)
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
    if chosen == "claude" and busy(conv) and spoken(origin):
        logger.info("%s: %r %s", conv, said[:80], "runs beside the busy turn" if beside else "queues behind the busy turn")
    running_said[conv].append(said)
    try:
        async with (contextlib.nullcontext(True) if beside else in_turn(conv, persona, chosen == "claude" and not machine)) as beside:
            pre["locked"] = time.time()
            if beside:
                asking = side_key()
            else:
                lockguard.arm(conv, guard)
                lockguard.note_turn(lockguard.turn_path(conv), origin, message_id)
                asking = questions.turns[conv] = uuid.uuid4().hex
            session, seeded, in_full, given = None, False, [], []
            heard_before = followup.heard_note(persona, skip=[reply["id"] for _, reply in unsaid or ()]) if line is not None else None
            if heard_before:
                notes = list(notes or []) + [heard_before]
            if chosen == "claude" and mine and not beside:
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
            if rolling.enabled():
                try:
                    seen = session.seen if session is not None else {}
                    recent, recent_ids, in_full, given = rolling.for_turn(skip=said, seen=seen, persona=persona)
                    beyond = threads.assemble(picked, said=said, lamps_line=lamps_line(lamps), recent_ids=recent_ids,
                                              persona=persona, seen=seen, given=given) if filed else None
                    retrieved = "\n".join(x for x in (recent, beyond) if x) or None
                except Exception:
                    logger.exception("could not build the rolling conversation")
                    retrieved = None
            elif filed:
                retrieved = threads.assemble(picked, said=said, lamps_line=lamps_line(lamps),
                                             held=None if seeded or session is None or mine else picked.lane,
                                             persona=persona)
            else:
                retrieved = recap_for(said)
            remembered = facts_note(conv, chosen, said, session, seeded, beside, persona)
            kept = [remembered.text] if remembered is not None and remembered.text else []
            rules, keys = packs.for_turn(needed, session.seen if session is not None else {})
            given = given + keys
            notes = ([rules] if rules else []) + list(notes or [])
            notes = ([handover] if handover else []) + ([retrieved] if retrieved else []) + kept + list(notes or []) or None
            if intro_gate is not None:
                await intro_gate.settle()
                told = intro_gate.note()
                if told:
                    notes = list(notes or []) + [told]
            message = prefix(shown_origin or origin, notes) + "\n" + text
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
                                      guard=guard, key=asking, **({"on_say": on_say} if on_say else {}),
                                      **({"on_text": on_text} if on_text is not None else {}), **mine)
            elif chosen == "claude":
                if session is not None:
                    session.said = said
                    session.needed = needed
                turn = await run_claude(conv, message, images, on_step, decision,
                                        **({"session": session} if session and (laned(conv) or mine) else {}),
                                        **({"on_say": on_say} if on_say else {}),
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
        mail_heard(mail_ids, False)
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
    mail_heard(mail_ids, bool(turn.text) and not turn.error)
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
        turn.objects = list(turn.objects) + modules.people.claim(conv, started, asking)
    except Exception:
        logger.exception("could not claim the photos the turn showed")
    try:
        turn.objects = list(turn.objects) + artifacts.claim(conv, started, asking)
    except Exception:
        logger.exception("could not claim the artifacts of the turn")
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
