"""What a skill can touch, read from its own words: the programs it runs, the sites it names, the files and the tools.

It is a summary to decide by, not a fence. What a skill leads to still passes the guards every turn has, and he sees its
whole text beside it.
"""

import re

MOST = 40
SHELL = {"sh", "bash", "zsh", "shell", "console", "fish", "terminal"}
KNOWN = set("""apt apt-get awk aws brew bun bunx cargo chmod chown cp crontab curl docker docker-compose dd deno ffmpeg find gcloud gh git go
grep jq kill kubectl launchctl ln magick make mkdir mv nc node npm npx open osascript pacman pandoc pip pip3 pipx playwright pnpm podman psql python
python3 rclone rm rsync ruby scp sed sftp sqlite3 ssh sudo systemctl tar tee terraform tmux touch uv uvx unzip wget xdg-open yarn zip""".split())
WORDS = set("""if then else elif fi for in do done while until case esac function return local export set unset echo printf cd true false test exit
read shift source eval exec trap wait break continue declare readonly let""".split())
FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*([\w+-]*)[^\n]*\n(.*?)^[ \t]*\1", re.M | re.S)
INLINE = re.compile(r"(?<!`)`([^`\n]{2,200})`(?!`)")
SITE = re.compile(r"\bhttps?://([A-Za-z0-9.-]+\.[A-Za-z]{2,}|localhost|\d+(?:\.\d+){3})", re.I)
FILES = re.compile(r"(?<![\w/.:~$-])((?:~|\$HOME|\$\{HOME\}|/(?:etc|usr|var|home|Users|opt|root|tmp|mnt|srv|Library))(?:/[\w.@*+-]+)*)")
TOOL = re.compile(r"\bmcp__\w+")
PROGRAM = re.compile(r"^[A-Za-z0-9][\w.+-]{1,30}$")


def programs(text, known=False):
    """The programs a piece of shell starts, only those of KNOWN when it may be no shell at all."""
    out, until = [], None
    for line in re.sub(r"\\\n", " ", text).split("\n"):
        line = line.strip()
        if until:
            until = None if line == until else until
            continue
        here = re.search(r"<<-?\s*['\"]?(\w+)", line)
        until = here[1] if here else None
        line = re.sub(r"^(?:\$|>|%)\s+", "", line)
        if line.startswith("#"):
            continue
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


def of(steps, files, tools, own=()):
    """{"programs", "sites", "files", "tools"}, each without doubles. `own` are the programs it brings along."""
    run = list(own)
    for _, name, held in FENCE.findall(steps):
        run += programs(held, known=name.lower() not in SHELL)
    for held in INLINE.findall(steps):
        run += programs(held, known=True)
    for path, text in files.items():
        if path.endswith((".sh", ".bash", ".zsh")):
            run += programs(text)
    whole = "\n".join([steps, *files.values()])
    found = {"programs": run, "sites": [site.lower() for site in SITE.findall(whole)], "files": [path.rstrip(".") for path in FILES.findall(whole)],
             "tools": [*(tool[:80] for tool in tools), *TOOL.findall(whole)]}
    return {kind: list(dict.fromkeys(each))[:MOST] for kind, each in found.items()}
