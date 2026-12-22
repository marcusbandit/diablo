"""Installing skills somebody else wrote, from a link or from a folder he picks.

Nothing is kept before he saw it: a look takes everything in, checks it and shows each skill with its whole text, its files
and what it can touch, and installing keeps exactly what that look held. Only the name, the description and the steps
of a skill are taken over; tools it wants to use unasked, hooks and anything else at its top are not. An installed skill is
a learned one with a marker that says where it came from, so he can switch it off, edit it, forget it and bring it back.
"""

import base64
import binascii
import hashlib
import io
import json
import logging
import re
import secrets
import shutil
import stat
import threading
import time
import unicodedata
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from types import SimpleNamespace
from urllib.parse import unquote, urlsplit

import httpx

from ... import sensitive, skillbook, webline
from ...skillbook import SkillProblem
from . import touches

logger = logging.getLogger(__name__)

FETCH_S = 40
HOPS = 5
LINK_BYTES = 25 * 1024 * 1024
UPLOAD_BYTES = 12 * 1024 * 1024
MEMBERS = 20_000
SKILLS_MOST = 40
FILES_MOST = 60
FILE_BYTES = 128 * 1024
FILES_BYTES = 512 * 1024
HELD_S = 15 * 60
HELD_MOST = 6
LEFT_MOST = 40
TOP_CHARS = 16_000
TEXT = {".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv", ".tsv", ".xml", ".html", ".css", ".svg", ".sql", ".tex", ".ini", ".cfg", ".j2", ".tmpl", ""}
RUN = {".sh", ".bash", ".zsh", ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".rb", ".pl", ".lua", ".go", ".rs", ".swift", ".ps1"}
PART = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_ .@+-]{0,79}$")
SKIPPED = {"node_modules", "__pycache__", "__MACOSX"}
TURNS = re.compile("[\u202a-\u202e\u2066-\u2069\U000e0000-\U000e0fff]")
UNSEEN = re.compile("[\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b\u200e\u200f\u2028\u2029\u2060-\u2065\u206a-\u206f\u2800\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffb\U0001bca0-\U0001bca3\U0001d173-\U0001d17a]")
HOST = re.compile(r"^(?:[A-Za-z0-9._-]+|[0-9A-Fa-f:.]+)$")
SHA = re.compile(r"^(?:.*-g)?[0-9a-f]{4,64}$", re.I)
REF = re.compile(r"^(?!.*\.\.)[A-Za-z0-9_][A-Za-z0-9_.+-]{0,99}$")
READS = re.compile(r"(\$\w+)@(?=[^\s@])|(?<![\w.+\\-])@(?=[^\s@])")
PATH_CHARS = 400
ESCAPED = re.compile(r"\\u([0-9a-fA-F]{4})")
GITHUB = re.compile(r"^/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:/(tree|blob)/([^/]+)(?:/(.+?))?)?/?$")
_lock = threading.Lock()
_held = {}


@dataclass
class Skill:
    """One skill as a look found it. `line` is where the problem stands: {"file", "number", "text"}."""

    name: str
    folder: str
    description: str = ""
    steps: str = ""
    text: str = ""
    tools: list = field(default_factory=list)
    files: dict = field(default_factory=dict)
    left: list = field(default_factory=list)
    problem: SkillProblem = None
    line: dict = None


def refuse(code, text=""):
    raise SkillProblem(text or code, code)


def fetch(url, transport=None):
    """(the address it ended at, what stands there) of a link, over https to public addresses alone."""
    end = SimpleNamespace(end=time.monotonic() + FETCH_S)
    with webline.within(end, public=True), httpx.Client(follow_redirects=False, trust_env=False, transport=transport or webline.Transport()) as client:
        for _ in range(HOPS):
            try:
                where = urlsplit(url)
                where.port
            except ValueError:
                refuse("link")
            if where.scheme != "https" or not HOST.match(where.hostname or "") or where.username or where.password or not url.isascii() or not url.isprintable():
                refuse("link")
            try:
                with client.stream("GET", url, headers={"Accept-Encoding": "identity"}, timeout=httpx.Timeout(20, connect=8)) as reply:
                    if reply.is_redirect and reply.headers.get("location"):
                        url = str(httpx.URL(url).join(reply.headers["location"]))
                        continue
                    if reply.status_code != 200:
                        refuse("no_link" if reply.status_code in (401, 403, 404, 410) else "away")
                    if reply.headers.get("content-encoding", "identity").strip().lower() != "identity":
                        refuse("away")
                    body = b""
                    for chunk in reply.iter_raw():
                        body += chunk
                        if len(body) > LINK_BYTES:
                            refuse("pack_large")
                    return url, body
            except (httpx.HTTPError, httpx.InvalidURL, ValueError) as error:
                if isinstance(error, SkillProblem):
                    raise
                refuse("away")
    refuse("away")


def within(path, top):
    return not top or path == top or path.startswith(f"{top}/")


def from_link(link, transport=None):
    """(where it came from, the files by their path) of a page on GitHub, a zip or one SKILL.md."""
    link = str(link or "").strip()
    try:
        where = urlsplit(link if "://" in link else f"https://{link}")
    except ValueError:
        refuse("link")
    link = where._replace(fragment="").geturl()
    host, found = (where.hostname or "").removeprefix("www."), GITHUB.match(unquote(where.path))
    if host == "github.com" and found:
        owner, repo, kind, ref, path = found.groups()
        path = (path or "").strip("/")
        if ref and not REF.match(ref):
            refuse("link")
        if kind == "blob" and path.endswith(".md") and not path.endswith("SKILL.md"):
            return from_link(f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}", transport)
        top = path.rpartition("/")[0] if kind == "blob" else path
        _, body = fetch(f"https://codeload.github.com/{owner}/{repo}/zip/{ref or 'HEAD'}", transport)
        files = unpacked(body, lambda path: within(path.partition("/")[2], top))
        source = f"github.com/{owner}/{repo}{f'@{ref}' if ref and ref != 'HEAD' else ''}{f'/{top}' if top else ''}"
        return source, {name.partition("/")[2]: held for name, held in files.items()}, repo
    _, body = fetch(link, transport)
    source = f"{'https://' if host == 'github.com' else ''}{where.netloc.lower()}{where.path}".rstrip("/") + asked_for(where.query)
    parts = [part for part in PurePosixPath(unquote(where.path)).parts if part != "/"]
    if body.startswith(b"PK\x03\x04"):
        return source, unpacked(body), PurePosixPath(parts[-1]).stem if parts else host
    if body.lstrip()[:3] != b"---" and not where.path.lower().endswith(".md"):
        refuse("no_skill")
    named = parts[-2] if len(parts) > 1 and parts[-1].lower() == "skill.md" else PurePosixPath(parts[-1]).stem if parts else host
    return source, {"SKILL.md": body}, named


def asked_for(query):
    """What stands behind the question mark of a link, since that may choose the file. A long one, or one with a key, by its mark."""
    if not query:
        return ""
    return f"?{query}" if len(query) <= 80 and not sensitive.problem(query) else f"?{hashlib.sha256(query.encode()).hexdigest()[:12]}"


def unpacked(body, wanted=lambda path: True):
    """The files of a zip that stand in a folder with a SKILL.md, by their path. None for one that is not read."""
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as packed:
            members = packed.infolist()
            if len(members) > MEMBERS:
                refuse("pack_large")
            tops = homes(path for path in (placed(each.filename) for each in members) if wanted(path))
            if len(tops) > SKILLS_MOST:
                refuse("many")
            out, room = {}, FILES_BYTES * SKILLS_MOST
            for each in members:
                path = placed(each.filename)
                if not path or each.is_dir() or not wanted(path) or not any(within(path, top) for top in tops):
                    continue
                if each.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    refuse("no_zip")
                if each.file_size > FILE_BYTES or room <= 0 or each.flag_bits & 1 or stat.S_ISLNK(each.external_attr >> 16) or SKIPPED & set(path.split("/")):
                    out[path] = None
                    continue
                with packed.open(each) as handle:
                    held = handle.read(FILE_BYTES + 1)
                room -= len(held)
                out[path] = held if len(held) <= FILE_BYTES else None
            return out
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError, EOFError, ValueError, zlib.error) as error:
        if isinstance(error, SkillProblem):
            raise
        refuse("no_zip")


def placed(path):
    """A path in a pack as it can be kept, or "" for one that leads anywhere else."""
    path = str(path or "").replace("\\", "/")
    parts = path.rstrip("/").split("/")
    return "" if len(path) > PATH_CHARS or path.startswith("/") or any(part in ("", ".", "..") for part in parts) or "\0" in path else "/".join(parts)


def homes(paths):
    """The folders that hold a SKILL.md, "" for the top."""
    return sorted({path.rpartition("/")[0] for path in paths if path.rpartition("/")[2] == "SKILL.md" and not SKIPPED & set(path.split("/"))})


def from_upload(files):
    """The files he picked, each {"path", "data"} with the data in base64 or None for one too large to send, or a single zip."""
    out = {}
    for each in files[:MEMBERS]:
        try:
            data = None if each["data"] is None else base64.b64decode(each["data"], validate=True)
        except (binascii.Error, ValueError):
            refuse("no_skill")
        out[placed(each["path"])] = data if data is None or len(data) <= FILE_BYTES or len(files) == 1 else None
    out.pop("", None)
    if len(out) == 1:
        path, data = next(iter(out.items()))
        if data is None:
            refuse("pack_large")
        if data.startswith(b"PK\x03\x04"):
            return unpacked(data), PurePosixPath(path).stem
        if path.lower().endswith(".md"):
            return {"SKILL.md": data}, PurePosixPath(path).stem
    return out, next(iter(out), "").partition("/")[0]


def frontmatter(text):
    """(what stands at the top of a SKILL.md, by its key, and the rest). Values are texts, or lists of them."""
    found = re.match(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", text, re.S)
    if not found:
        return {}, text
    if len(found[1]) > TOP_CHARS:
        refuse("top_long")
    out, key, folded = {}, None, False
    for line in found[1].split("\n"):
        named = re.match(r"^([A-Za-z][\w-]*):(?:[ \t]+(.*))?$", line)
        if named:
            key, value = named[1].lower(), (named[2] or "").strip()
            folded = bool(re.match(r"^[|>][+-]?\d?$", value))
            out[key] = "" if folded else value
        elif key and (line.startswith((" ", "\t")) or not line.strip() or line.startswith("- ")):
            item = re.match(r"^\s*-\s+(.*)$", line) if not folded else None
            if item and (isinstance(out[key], list) or not out[key]):
                out[key] = [*(out[key] or []), bare(item[1])]
            elif isinstance(out[key], str):
                out[key] = f"{out[key]} {line.strip()}".strip()
        elif line.strip() and not line.lstrip().startswith("#"):
            key = None
    return {key: value if isinstance(value, list) else bare(value) for key, value in out.items()}, text[found.end():]


def bare(value):
    value = value.strip()
    if len(value) > 1 and value[0] == value[-1] == '"':
        try:
            value = str(json.loads(value))
        except ValueError:
            return value[1:-1]
        return clean(value)
    if len(value) > 1 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    return re.split(r"\s#", value, maxsplit=1)[0].rstrip()


def listed(value):
    """The parts of a list on one line, split at commas and spaces outside of brackets."""
    out, part, deep = [], "", 0
    for char in value:
        deep = max(0, deep + (char == "(") - (char == ")"))
        if not deep and (char == "," or char.isspace()):
            out.append(part)
            part = ""
        else:
            part += char
    return [each for each in (*out, part) if each]


def readable(data):
    """A file as text with nothing in it that cannot be seen. Raises SkillProblem for one that hides something, ValueError for one that is no text."""
    return clean(data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n"))


def clean(text):
    if TURNS.search(text):
        refuse("hidden")
    text = UNSEEN.sub("", text)
    if any(unicodedata.category(char) in ("Cc", "Cs") and char not in "\n\t\f" for char in text):
        raise ValueError("no text")
    return text


def seen(text):
    """A text without any sign that only shapes others. Some scripts need two of those, so they stay in what is kept, and the rules read this."""
    return "".join(char for char in text if unicodedata.category(char) != "Cf")


def failing(texts, description=""):
    """The first lines that no skill may have, as {"file", "number", "text"}. Words that only break a rule once they are
    joined in the description are shown by where that starts."""
    for path, text in texts.items():
        lines = text.split("\n")
        for number, line in enumerate(lines, 1):
            if TURNS.search(line) or TURNS.search(ESCAPED.sub(lambda found: chr(int(found[1], 16)), line).encode("utf-16", "surrogatepass").decode("utf-16", "replace")):
                return {"file": path, "number": number, "text": ascii(line.strip())[1:-1][:300]}
        whole = seen(text)
        for pattern in (*skillbook.DENY, *([skillbook.RUNS] if path == "SKILL.md" else [])):
            if found := pattern.search(whole):
                first, last = whole.count("\n", 0, found.start()), whole.count("\n", 0, found.end())
                return {"file": path, "number": first + 1, "text": "\n".join(whole.split("\n")[first:last + 1]).strip()[:300]}
        for number, line in enumerate(lines if path == "SKILL.md" else [], 1):
            if sensitive.problem(line):
                return {"file": path, "number": number, "text": line.strip()[:300]}
    if not skillbook.denied(description) and not skillbook.RUNS.search(description) and not sensitive.problem(description):
        return None
    return next(({"file": "SKILL.md", "number": number, "text": line.strip()[:300]} for number, line in enumerate(texts.get("SKILL.md", "").split("\n"), 1)
                 if line.startswith("description:")), None)


def skill_of(top, files, named):
    """One skill out of the folder it stands in, checked."""
    raw = files.pop("SKILL.md")
    found = Skill(name=(top.rpartition("/")[2] or named)[:80], folder=top)
    try:
        text = readable(raw or b"")
        about, body = frontmatter(text)
        found.name = str(about.get("name") or found.name)[:80]
        found.description = " ".join(str(about.get("description") or "").split())
        asked = about.get("allowed-tools") or about.get("tools") or []
        found.tools = asked if isinstance(asked, list) else listed(asked)
        first, _, rest = body.strip().partition("\n")
        found.steps = READS.sub(r"\1\\@", rest.strip() if first.startswith("# ") and slugged(first[2:]) == slugged(found.name) else body.strip())
        room = FILES_BYTES
        for path, data in sorted(files.items()):
            end = PurePosixPath(path).suffix.lower()
            try:
                kept = readable(data) if data is not None and end in TEXT | RUN and all(map(PART.match, path.split("/"))) and path.count("/") < 6 else None
            except ValueError as error:
                if isinstance(error, SkillProblem):
                    found.line = failing({path: data.decode("utf-8", "replace")})
                    raise
                kept = None
            if kept is None or len(found.files) >= FILES_MOST or len(data) > room or sensitive.problem(kept):
                found.left.append(path)
                continue
            room -= len(data)
            found.files[path] = kept
        skillbook.problem(found.name, seen(found.description), seen(found.steps), installed=True)
        found.name, found.text = skillbook.problem(found.name, found.description, found.steps, installed=True)
        if any(skillbook.denied(seen(text)) for text in found.files.values()):
            refuse("rules")
    except SkillProblem as problem:
        found.problem = problem
        found.line = found.line or (failing({"SKILL.md": (raw or b"").decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n"), **found.files}, seen(found.description)) if problem.code in ("rules", "runs", "secret", "hidden") else None)
    except ValueError:
        found.problem = SkillProblem("it is no text", "no_skill")
    return found


def slugged(text):
    try:
        return skillbook.slug(text)
    except SkillProblem:
        return ""


def skills_in(files, named):
    """Every skill in these files. A folder with a SKILL.md is one, without the skills that stand inside it."""
    tops = homes(files)
    if not tops:
        refuse("no_skill")
    if len(tops) > SKILLS_MOST:
        refuse("many")
    out, taken = [], set()
    for top in tops:
        inner = [other for other in tops if other != top and within(other, top)]
        mine = {path[len(top) + 1 if top else 0:]: held for path, held in files.items() if within(path, top) and not any(within(path, other) for other in inner)}
        found = skill_of(top, fitting(mine), named)
        if found.problem is None and found.name in taken:
            found.problem = SkillProblem("two of them have the same name", "twice")
        taken.add(found.name)
        out.append(found)
    return out


def fitting(files):
    """The files of one skill. A hidden folder or one no skill needs is only named, and so is a file that stands inside another."""
    out = {}
    for path, held in files.items():
        parts = path.split("/")
        end = next((at for at, part in enumerate(parts, 1) if part.startswith(".") or part in SKIPPED), None)
        inside = any("/".join(parts[:at]) in files for at in range(1, len(parts)))
        out["/".join(parts[:end])] = None if end or inside else held
    return out


def owner_of(source):
    """Whose skills these are: a whole repo on GitHub, whichever folder or branch of it he gave, or else the very same link. Any
    other page of GitHub starts with https:// here, so the file of a stranger there never counts as the repo.
    A single commit is one of its own, since GitHub shows those of a stranger's copy under the same address."""
    if not source.startswith("github.com/"):
        return source
    repo, _, ref = "/".join(source.split("/")[:3]).partition("@")
    return f"{repo}@{ref}" if SHA.match(ref) else repo


def now_there(name):
    try:
        return (skillbook.place(name) / "SKILL.md").read_text()
    except OSError:
        return ""


def standing(skill, source):
    """What is there under its name now: "" for nothing, "update", or "edited" when he changed it since. Raises SkillProblem when it is another one."""
    folder = skillbook.place(skill.name)
    if not folder.exists():
        return ""
    came = skillbook.pack_of(folder)
    if not came or not source or owner_of(str(came.get("source"))) != owner_of(source):
        refuse("taken")
    try:
        return "update" if skillbook.stamp((folder / "SKILL.md").read_text()) == came.get("stamp") else "edited"
    except OSError:
        return "edited"


def shown(skill, source):
    """A skill as he sees it before his yes."""
    problem, there = skill.problem, ""
    if problem is None:
        try:
            there = standing(skill, source)
        except SkillProblem as taken:
            problem = taken
    return {"name": skill.name, "description": skill.description, "steps": skill.steps, "there": there, "problem": problem.code if problem else "", "line": skill.line,
            "files": [{"path": path, "text": text, "runs": PurePosixPath(path).suffix.lower() in RUN} for path, text in skill.files.items()],
            "left_out": skill.left[:LEFT_MOST], "left_more": max(0, len(skill.left) - LEFT_MOST),
            "touches": touches.of("", {}, []) if skill.problem else touches.of(skill.steps, skill.files, skill.tools, [path for path in skill.files if PurePosixPath(path).suffix.lower() in RUN])}


def look(source, files, named):
    """Checks what was taken in and holds it for his yes: {"id", "from", "skills"}."""
    found = skills_in(files, named)
    now, held_id = time.monotonic(), secrets.token_urlsafe(18)
    with _lock:
        for old in [each for each, held in _held.items() if held[0] < now]:
            del _held[old]
        while len(_held) >= HELD_MOST:
            del _held[next(iter(_held))]
        _held[held_id] = (now + HELD_S, source, {skill.name: (skill, now_there(skill.name)) for skill in found if skill.problem is None})
    return {"id": held_id, "from": source, "skills": [shown(skill, source) for skill in found]}


def install(held_id, names):
    """Keeps these skills just as the look held them, all or none, and only over what stood there then. Their names."""
    names = list(dict.fromkeys(names))
    with _lock:
        until, source, found = _held.get(held_id, (0, "", {}))
    if until < time.monotonic() or not names or not set(names) <= set(found):
        refuse("late")
    stage = skillbook.home() / ".claude" / f".skills-new-{secrets.token_hex(6)}"
    try:
        with skillbook.changing():
            for name in names:
                skill, was = found[name]
                skillbook.problem(name, skill.description, skill.steps, installed=True)
                standing(skill, source)
                if now_there(name) != was:
                    refuse("late")
            for name in names:
                written(stage / "new" / name, found[name][0], source)
            swapped(stage, names)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    logger.info("installed the skills %s", ", ".join(names))
    with _lock:
        _held.pop(held_id, None)
    return names


def swapped(stage, names):
    """Puts the new folders in the place of the old ones. When one cannot be moved, everything stands as before."""
    done = []
    try:
        for name in names:
            target, old = skillbook.place(name), stage / "old" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            old.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                target.rename(old)
            done.append((target, old))
            (stage / "new" / name).rename(target)
    except BaseException:
        for target, old in done:
            shutil.rmtree(target, ignore_errors=True)
            if old.exists():
                old.rename(target)
        raise


def written(folder, skill, source):
    now = time.time()
    for path, text in {**skill.files, "SKILL.md": skill.text}.items():
        skillbook.write_atomic(folder / path, text)
    skillbook.write_atomic(folder / skillbook.LEARNED, json.dumps({"source": "pack", "created": now, "updated": now}))
    skillbook.write_atomic(folder / skillbook.PACK, json.dumps({"source": source, "at": now, "stamp": skillbook.stamp(skill.text), "files": sorted(skill.files)}))
