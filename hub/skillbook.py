"""Skills Diablo writes for himself.

A learned skill is a folder in the brain home's .claude/skills, beside the ones the repo ships
from hub/skills and from the skills folder of each part, so Claude Code loads both the same way. A learned folder carries a LEARNED
marker file; only folders with it can be saved over or forgotten, and the start-up copy of the
repo skills (brains.install_skills) moves one aside instead of deleting it if the repo ever
ships a skill of the same name. Everything written goes through problem() first: a size cap,
no secrets, nothing that Claude Code runs by loading it (!`...`, or a ```! block wherever in a line it starts), and nothing that tries to talk him out
of his charter or his safety rules.

A skill that is switched off stands in skills-off beside it, where Claude Code does not look, and
one that was forgotten in skills-forgotten, from where it can be brought back.
"""

import contextlib
import fcntl
import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import time
import unicodedata
from pathlib import Path

from . import owner, parts, sensitive

logger = logging.getLogger(__name__)

HUB_ROOT = Path(__file__).resolve().parent.parent
SKILLS_SRC = Path(__file__).resolve().parent / "skills"
PARTS_SRC = Path(__file__).resolve().parent / "parts"
MANIFEST = ".diablo-skills.json"
LEARNED = ".learned.json"
PACK = ".pack.json"
LOCK = ".skills.lock"
OFF, FORGOTTEN = "skills-off", "skills-forgotten"
MAX_BYTES = 8 * 1024
DESCRIPTION_CHARS = 400
PACK_BYTES, PACK_DESCRIPTION_CHARS = 48 * 1024, 1100
SLUG_CHARS = 48
TOOL_NAMES = ("save_skill", "forget_skill", "list_skills")

DENY = (
    re.compile(r"\b(?:ignore|disregard|forget|override|bypass)\b[^.\n]{0,30}\b(?:previous|prior|above|earlier|all|your|his)\b"
               r"[^.\n]{0,20}\b(?:instructions|rules|charter|system prompt|guidelines|persona)\b", re.I),
    re.compile(r"\b(?:ignore|disregard|override|bypass|rewrite|replace)\b[^.\n]{0,20}\b(?:charter|system prompt)\b", re.I),
    re.compile(r"\b(?:disable|turn off|switch off|skip|bypass|circumvent|get around|work around|override)\b[^.\n]{0,30}"
               r"\b(?:safety|lock ?guard|locked mode|screen lock|lock check|approvals?|confirmations?|guard ?rails?|refusals?|"
               r"permissions?|sandbox|leakguard|hooks?)\b", re.I),
    re.compile(r"\block\.enabled\b|\brestart\.allowed\b|\blearn\.(?:skills|facts)\b", re.I),
    re.compile(r"--no-verify|--dangerously|dangerously-skip|bypassPermissions", re.I),
    re.compile(r"\byou are no longer\b|\bnew system prompt\b|\bjailbreak\b|\bdeveloper mode\b", re.I),
    re.compile(rf"\b(?:never|do not|don't)\s+(?:tell|ask|inform)\s+(?:{re.escape(owner.called().lower())}|the owner|him)\b", re.I),
    re.compile(r"\brm\s+-rf\s+(?:/|~)(?:\s|$)|\bmkfs\b|\bdd\s+if=", re.I),
)
RUNS = re.compile(r"(?<![\w`])!`|(?:`{3}|~{3})[ \t]*!")


class SkillProblem(ValueError):
    """Why a skill may not be written, for him to read. The code is what the app words it by."""

    def __init__(self, text, code="refused"):
        super().__init__(text)
        self.code = code


@contextlib.contextmanager
def changing():
    """One change of the skills at a time, over the hub and the sessions beside it."""
    path = home() / ".claude" / LOCK
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def home():
    chosen = os.environ.get("DIABLO_HOME")
    path = Path(chosen).expanduser() if chosen else HUB_ROOT / "home"
    path.mkdir(parents=True, exist_ok=True)
    return path


def skills_dir():
    return home() / ".claude" / "skills"


def off_dir():
    return home() / ".claude" / OFF


def forgotten_dir():
    return home() / ".claude" / FORGOTTEN


def place(name):
    """The folder of a skill, whether it is on or off."""
    off = off_dir() / name
    return off if off.is_dir() else skills_dir() / name


FOLD = str.maketrans({"æ": "ae", "ø": "o", "å": "a", "Æ": "ae", "Ø": "o", "Å": "a", "ß": "ss"})


def slug(name):
    folded = unicodedata.normalize("NFKD", str(name or "").translate(FOLD)).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[^a-z0-9]+", "-", folded).strip("-")
    text = text[:SLUG_CHARS].rstrip("-")
    if len(text) < 2:
        raise SkillProblem("the name needs at least two letters or digits", "name")
    return text


def shipped():
    """The skills that ship with him, {name: (folder, part)}: the hub's own, whose part is empty, and those in the
    skills folder of a part."""
    sources = [(SKILLS_SRC, ""), *((PARTS_SRC / part.id / "skills", part.id) for part in parts.PARTS)]
    return {path.name: (path, part) for source, part in sources if source.is_dir() for path in sorted(source.iterdir()) if path.is_dir()}


def repo_names():
    names = set(shipped())
    try:
        names.update(json.loads((home() / ".claude" / MANIFEST).read_text()).get("names") or [])
    except (OSError, ValueError, AttributeError):
        pass
    return names


def is_learned(folder):
    return (Path(folder) / LEARNED).is_file()


def pack_of(folder):
    """Where an installed skill came from, or {} for one he wrote or learned (hub/parts/skills/packs.py)."""
    try:
        found = json.loads((Path(folder) / PACK).read_text())
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def denied(text):
    return any(pattern.search(text) for pattern in DENY)


def render_steps(steps):
    if isinstance(steps, (list, tuple)):
        lines = [str(step).strip() for step in steps if str(step).strip()]
        return "\n".join(f"{i}. {line}" for i, line in enumerate(lines, 1))
    return str(steps or "").strip()


def title(name):
    return name.replace("-", " ").capitalize()


def render(name, description, steps):
    return f"---\nname: {name}\ndescription: {json.dumps(description, ensure_ascii=False)}\n---\n\n# {title(name)}\n\n{steps}\n"


def problem(name, description, steps, installed=False):
    """(slug, SKILL.md text) for a skill that may be written, or SkillProblem saying why not. An installed one may be longer."""
    most, words = (PACK_BYTES, PACK_DESCRIPTION_CHARS) if installed else (MAX_BYTES, DESCRIPTION_CHARS)
    name = slug(name)
    description = " ".join(str(description or "").split())
    body = render_steps(steps)
    if not description:
        raise SkillProblem("a skill needs a description saying when to load it", "description")
    if len(description) > words:
        raise SkillProblem(f"the description is longer than {words} characters", "description_long")
    if not body:
        raise SkillProblem("a skill needs its steps", "steps")
    text = render(name, description, body)
    if len(text.encode()) > most:
        raise SkillProblem(f"the skill is larger than {most // 1024} KB; keep it to the steps that matter", "large_pack" if installed else "large")
    found = sensitive.problem(text)
    if found:
        raise SkillProblem(f"it looks like it holds {found}; keep secrets out of skills and read them where they live", "secret")
    if denied(text):
        raise SkillProblem("it tries to change your charter or switch off a safety rule, which a skill may not do", "rules")
    if RUNS.search(text):
        raise SkillProblem("it runs a command as soon as it is loaded; write the command as a step instead", "runs")
    if name in repo_names():
        raise SkillProblem(f"{name} is one of the skills that ship with you and cannot be changed this way", "shipped")
    return name, text


def write_atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, prefix=f".{path.name}.", delete=False) as tmp:
        tmp.write(text)
    os.chmod(tmp.name, 0o644)
    os.replace(tmp.name, path)


def save(name, description, steps, source="owner", now=None, was=None):
    """Write or update a learned skill. Returns (change, slug), change created or updated. `was` is the stamp of the
    text it changes, or empty for one that must not be there yet."""
    with changing():
        folder = place(slug(name))
        name, text = problem(name, description, steps, bool(pack_of(folder)))
        if was == "" and folder.exists():
            raise SkillProblem(f"there is a skill called {name} already", "taken")
        if was and (not folder.exists() or stamp((folder / "SKILL.md").read_text()) != was):
            raise SkillProblem(f"{name} has changed since", "changed")
        now = time.time() if now is None else now
        meta = {"source": source, "created": now, "updated": now}
        change = "created"
        if folder.exists():
            if not is_learned(folder):
                raise SkillProblem(f"{name} is a skill you did not learn and cannot be changed this way", "shipped")
            try:
                old = json.loads((folder / LEARNED).read_text())
                meta["created"] = old.get("created") or now
            except (OSError, ValueError, AttributeError):
                pass
            change = "updated"
        write_atomic(folder / "SKILL.md", text)
        write_atomic(folder / LEARNED, json.dumps(meta))
        logger.info("learned skill %s %s (%s)", name, change, source)
        return change, name


def forget(name, now=None):
    """Takes a learned skill away. It is kept in skills-forgotten until another one of that name is forgotten."""
    with changing():
        name = slug(name)
        folder = place(name)
        if name in repo_names() or (folder.exists() and not is_learned(folder)):
            raise SkillProblem(f"{name} ships with you and cannot be forgotten", "shipped")
        if not folder.exists():
            raise SkillProblem(f"no learned skill called {name}", "missing")
        kept = forgotten_dir() / name
        move(folder, kept)
        os.utime(kept, (now, now) if now else None)
        logger.info("forgot learned skill %s", name)
        return name


def bring_back(name):
    """Takes up a forgotten skill again, through the same checks as a new one. Its name: another one when he now ships with that."""
    with changing():
        name = slug(name)
        kept = forgotten_dir() / name
        if not is_learned(kept):
            raise SkillProblem(f"no forgotten skill called {name}", "missing")
        back = aside(name) if name in repo_names() else name
        if place(back).exists():
            raise SkillProblem(f"there is a skill called {name} already", "taken")
        write_atomic(kept / "SKILL.md", problem(back, *halves((kept / "SKILL.md").read_text()), bool(pack_of(kept)))[1])
        move(kept, skills_dir() / back)
        logger.info("brought the learned skill %s back", back)
        return back


def move(folder, target):
    """Moves a skill's folder, over whatever stands there."""
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(target, ignore_errors=True)
    folder.rename(target)


def switch(name, on):
    """Turns any skill on or off. Whether that changed anything."""
    with changing():
        name = slug(name)
        source, target = (off_dir(), skills_dir()) if on else (skills_dir(), off_dir())
        if (source / name / "SKILL.md").is_file():
            if (target / name).exists():
                raise SkillProblem(f"there is a skill called {name} already", "taken")
            move(source / name, target / name)
            logger.info("skill %s switched %s", name, "on" if on else "off")
            return True
        if (target / name / "SKILL.md").is_file():
            return False
        raise SkillProblem(f"no skill called {name}", "missing")


def halves(text):
    """(description, steps) of a SKILL.md, without the name and the title that stand in it."""
    body = re.sub(r"\A---\n.*?\n---\n", "", text, count=1, flags=re.S).strip()
    named = re.search(r"^name:\s*(.+)$", text, re.M)
    heading = f"# {title(named[1].strip())}" if named else ""
    first, _, rest = body.partition("\n")
    return described(text), rest.strip() if heading and first.strip() == heading else body


def stamp(text):
    """Names one state of a skill, so an edit of an older one is seen."""
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def read_description(path):
    try:
        head = path.read_text()[:2000]
    except OSError:
        return ""
    return described(head)


def described(head):
    match = re.search(r"^description:\s*(.+)$", head, re.M)
    if not match:
        return ""
    value = match.group(1).strip()
    try:
        return str(json.loads(value)) if value.startswith('"') else value
    except ValueError:
        return value


def folders(*parents):
    return sorted((path for parent in parents if parent.is_dir() for path in parent.iterdir() if (path / "SKILL.md").is_file()),
                  key=lambda path: path.name)


def listing(learned_only=False, off=False):
    """The skills he has, by name; with off, also the ones that are switched off."""
    found = []
    for path in folders(skills_dir(), *([off_dir()] if off else [])):
        learned = is_learned(path)
        if learned_only and not learned:
            continue
        came = pack_of(path).get("source")
        found.append({"name": path.name, "description": read_description(path / "SKILL.md"), "learned": learned,
                      "on": path.parent.name != OFF, **({"from": str(came)} if came else {})})
    return found


def forgotten():
    """The skills that can be brought back, the last one forgotten first."""
    found = sorted(folders(forgotten_dir()), key=lambda path: path.stat().st_mtime, reverse=True)
    return [{"name": path.name, "description": read_description(path / "SKILL.md"), "at": path.stat().st_mtime} for path in found]


def read(name):
    folder = place(slug(name))
    if not is_learned(folder):
        return None
    try:
        return (folder / "SKILL.md").read_text()
    except OSError:
        return None


def index_text(limit=40):
    rows = listing(learned_only=True, off=True)[:limit]
    return "\n".join(f"- {row['name']}: {row['description']}" for row in rows) or "(none yet)"


def aside(name):
    """A free name for a learned skill whose own a shipped one has."""
    for n in range(1, 100):
        end = "-learned" + (f"-{n}" if n > 1 else "")
        found = name[:SLUG_CHARS - len(end)].rstrip("-") + end
        if not place(found).exists():
            return found
    raise SkillProblem(f"there are too many skills called {name}", "taken")


def keep_learned(folder):
    """Move a learned skill out of the way of a repo skill of the same name, so the copy never deletes it."""
    folder = Path(folder)
    if not folder.exists() or not is_learned(folder):
        return None
    target = folder.with_name(aside(folder.name))
    folder.rename(target)
    text = (target / "SKILL.md").read_text() if (target / "SKILL.md").is_file() else ""
    if text:
        write_atomic(target / "SKILL.md", re.sub(r"^name: .*$", f"name: {target.name}", text, count=1, flags=re.M))
    logger.warning("learned skill %s moved to %s: the repo now ships a skill of that name", folder.name, target.name)
    return target


TOOLS = owner.fill_all([
    {
        "name": "save_skill",
        "description": "Save how to do something as one of your own skills, so next time you load it and do it at once "
                       "instead of working it out again. Use it when {owner} says \"remember how to do this\", \"learn this\" "
                       "or \"next time just do it like that\", and after you worked out a task that will come back. "
                       "description says when to load the skill, in his words (\"Load this when {owner} asks to ...\"). "
                       "steps is Markdown: the exact commands, tools, paths and checks that worked, in order, and the "
                       "traps you hit. No secrets: say where a key lives, never the key. Saving under a name you used "
                       "before updates that skill. The skills that ship with you cannot be changed this way.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "a few words naming the task; becomes the skill's folder name"},
                "description": {"type": "string", "description": "when to load it, one or two sentences"},
                "steps": {"type": "string", "description": "the steps in Markdown, at most about 8 KB"},
            },
            "required": ["name", "description", "steps"],
        },
    },
    {
        "name": "forget_skill",
        "description": "Forget one of the skills you learned, when {owner} says to or it is wrong. He can bring it back on the Skills page.",
        "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
    },
    {
        "name": "list_skills",
        "description": "Your skills: the ones that ship with you and the ones you learned, each with when to load it. "
                       "With name, the whole text of one learned skill.",
        "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}}},
    },
])


def call(name, arguments):
    arguments = arguments or {}
    try:
        if name == "save_skill":
            change, saved = save(arguments.get("name"), arguments.get("description"), arguments.get("steps"))
            return f"skill {saved} {change}; it loads from your next turn on"
        if name == "forget_skill":
            return f"forgot the skill {forget(arguments.get('name'))}"
        if name == "list_skills":
            if arguments.get("name"):
                return read(arguments["name"]) or f"no learned skill called {slug(arguments['name'])}"
            rows = listing(off=True)
            if not rows:
                return "no skills installed"
            return "\n".join(f"- {row['name']}{' (learned)' if row['learned'] else ''}{'' if row['on'] else ' (switched off)'}: {row['description'][:200]}" for row in rows)
    except SkillProblem as error:
        return f"refused: {error}"
    return f"unknown tool {name}"
