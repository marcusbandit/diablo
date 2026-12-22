"""What a skill can touch, read from its own words: the programs it runs, the sites it names, the files and the tools.

It is a summary to decide by, not a fence. What a skill leads to still passes the guards every turn has, and he sees its
whole text beside it.
"""

import re
from urllib.parse import unquote, urlsplit

MOST = 40
SHELL = {"sh", "bash", "zsh", "shell", "console", "fish", "terminal"}
KNOWN = set("""apt apt-get awk aws bash brew bun bunx cargo chmod chown cp crontab curl docker docker-compose dd dash deno env ffmpeg fish find gcloud gh git go
grep java jq ksh kill kubectl launchctl ln magick make mkdir mv nc node npm npx open osascript pacman pandoc perl php pip pip3 pipx playwright pnpm podman powershell pwsh psql python
python3 rclone rm rsync ruby scp sed sftp sh sqlite3 ssh sudo systemctl tar tee terraform tmux touch uv uvx unzip wget xdg-open yarn zip zsh""".split())
WORDS = set("""if then else elif fi for in do done while until case esac function return local export set unset echo printf cd true false test exit
read shift source eval exec trap wait break continue declare readonly let""".split())
FENCE = re.compile(r"^[\s>*+-]*(?:\d+[.)]\s+)?(`{3,}|~{3,})\s*([\w+-]*)")
INLINE = re.compile(r"(?<!`)`([^`\n]{2,200})`(?!`)")
SITE = re.compile(r"\bhttps?://([^\s\"'`<>|/?#\\]+)", re.I)
HERE = re.compile(r"(?<!<)<<-?(?!<)\s*['\"]?(\w+)")
READER = re.compile(r"(?<![^\s|;&(/])(?:(?:ba|z|da|k|fi)?sh|ssh|python3?|perl|ruby|node)(?![^\s|;&)])")
FILES = re.compile(r"(?<![\w/.:~$-])((?:~|\$HOME|\$\{HOME\}|/(?:etc|usr|var|home|Users|opt|root|tmp|mnt|srv|Library))(?:/[\w.@*+-]+)*)")
TOOL = re.compile(r"\bmcp__\w+")
PROGRAM = re.compile(r"^[A-Za-z0-9][\w.+-]{1,30}$")


def programs(text, known=False):
    """The programs a piece of shell starts, only those of KNOWN when it may be no shell at all."""
    out, until = [], None
    lines = [line.strip() for line in re.sub(r"\\\n", " ", text).split("\n")]
    ends = {line: at for at, line in enumerate(lines)}
    for at, line in enumerate(lines):
        if until:
            until = None if line == until else until
            continue
        line = re.sub(r"^(?:\$|>|%)\s+", "", line)
        if line.startswith("#"):
            continue
        here = HERE.search(re.split(r"\s#", line, maxsplit=1)[0])
        if here and ends.get(here[1], -1) > at and not READER.search(line):
            until = here[1]
        for part in re.split(r"\|\|?|&&?|;|\$\(|`|\(", line):
            words = [word for word in part.split() if not re.match(r"^\w+=", word)]
            while words:
                word = words.pop(0).rpartition("/")[2]
                if word in WORDS and word not in ("exec", "then", "do", "else"):
                    break
                if word in WORDS:
                    continue
                if PROGRAM.match(word) and (word in KNOWN or not known):
                    out.append(word)
                if word not in ("sudo", "xargs", "env", "nohup", "time"):
                    break
    return out


def fenced(text):
    """(language, text) of every block between fences. One that is never closed goes to the end."""
    out, fence = [], ""
    for line in text.split("\n"):
        found = FENCE.match(line)
        if fence:
            if found and found[1].startswith(fence) and not found[2]:
                fence = ""
                continue
            if not found or not found[2]:
                out[-1][1].append(line)
                continue
        if found:
            fence = found[1]
            out.append((found[2], []))
    return [(name, "\n".join(held)) for name, held in out]


def sites(text):
    """Where the addresses in a text lead: the host after any name before an @, and letters that only look like others written out."""
    out = []
    for place in SITE.findall(text):
        try:
            host = unquote(urlsplit(f"https://{place}").hostname or "").rstrip(".,;:!)]}*_")
        except ValueError:
            host = place
        if host:
            out.append(ascii(host)[1:-1][:120])
    return out


def of(steps, files, tools, own=()):
    """{"programs", "sites", "files", "tools"}, each without doubles, and in "more" how many did not fit. `own` are the programs it brings along."""
    run = list(own)
    for text in (steps, *(text for path, text in files.items() if path.lower().endswith(".md"))):
        for name, held in fenced(text):
            run += programs(held, known=name.lower() not in SHELL)
        for held in INLINE.findall(text):
            run += programs(held, known=True)
    for path, text in files.items():
        if path.endswith((".sh", ".bash", ".zsh")):
            run += programs(text)
    whole = "\n".join([steps, *files.values()])
    found = {"programs": run, "sites": sites(whole), "files": [path.rstrip(".") for path in FILES.findall(whole)],
             "tools": [*(tool[:80] for tool in tools), *TOOL.findall(whole)]}
    each = {kind: list(dict.fromkeys(all_of)) for kind, all_of in found.items()}
    return {**{kind: all_of[:MOST] for kind, all_of in each.items()}, "more": {kind: len(all_of) - MOST for kind, all_of in each.items() if len(all_of) > MOST}}
