"""A shell line in its plainest form: commands of ordinary words, one after another or into each other.

No shell can be told in full what a line does without being that shell, and zsh runs a command written in places nobody looks:
in an index, in a number, in a pattern. So this reads only what has no such places. A word is ordinary signs, 'quoted text' or
"quoted text" with no $ or ` in it. A line with anything else, a variable, a loop, a (, a heredoc, is Unplain, and whoever asks
has to take it for one that may do anything."""

import os
import re
from typing import NamedTuple


class Unplain(ValueError):
    """The line has something in it that this does not read."""


class Command(NamedTuple):
    """words as the program gets them, and into, the files it writes. loose: a * or ? the shell still fills in, never at the
    start of a word and never in an option before its =, so it never turns into another option. $(id -u) is read as the
    number it gives. asked: the lines of the $(...) in it, each of which has to be read like a line too: the value of a variable that only
    says which screen or session it is about, or a whole word, which split says (its words may become several)."""

    words: tuple
    into: tuple = ()
    loose: bool = False
    asked: tuple = ()
    split: bool = False


HOME = re.compile(r"\$HOME(?=/|\"|[\s;|]|$)")
RUNTIME = re.compile(r"\$(?:XDG_RUNTIME_DIR\b|\{XDG_RUNTIME_DIR\})")
SCREEN_VALUE = re.compile(r"(?:XDG_RUNTIME_DIR|WAYLAND_DISPLAY|HYPRLAND_INSTANCE_SIGNATURE|DISPLAY)=(\"?)\$\(")
PLACE_HOLDER = "x"
UID = "$(id -u)"
SPACE = re.compile(r"[ \t]+")
COMMENT = re.compile(r"#[^\n]*")
BREAK = re.compile(r"&&|\|\||\||;|\n")
INTO = re.compile(r"(?:&|[12])?>>?[ \t]*([\w./-]+)(?=[\s;|]|$)", re.A)
JOINED = re.compile(r"[12]?>&[12](?=[\s;|]|$)")
BARE = re.compile(r"[\w./:,+@%^~=-]+", re.A)
LOOSE = re.compile(r"[*?]")
SINGLE = re.compile(r"'([^']*)'")
DOUBLE = re.compile(r'"([^"$`\\]*(?:\$(?="))?)"')


def read(text):
    """The commands of a line, in order. Raises Unplain."""
    text = str(text or "")
    if any(not (sign.isprintable() or sign in "\n\t") for sign in text):
        raise Unplain("a sign that cannot be seen")
    home = os.path.expanduser("~")
    commands, words, into, loose, at, asked, split = [], [], [], False, 0, [], False
    while at < len(text):
        found = SPACE.match(text, at)
        if found:
            at = found.end()
            continue
        if not words and not into and text[at] == "#":
            at = COMMENT.match(text, at).end()
            continue
        found = BREAK.match(text, at)
        if found:
            if words or into:
                commands.append(Command(tuple(words), tuple(into), loose, tuple(asked), split))
            words, into, loose, at, asked, split = [], [], False, found.end(), [], False
            continue
        found = JOINED.match(text, at)
        if found:
            at = found.end()
            continue
        found = INTO.match(text, at)
        if found:
            into.append(found.group(1))
            at = found.end()
            continue
        value = SCREEN_VALUE.match(text, at)
        if value or text.startswith("$(", at) and not text.startswith(UID, at):
            inner, at = _inner(text, (value.end() if value else at + 2), bool(value and value[1]))
            asked.append(inner)
            split = split or not value
            words.append((value[0].partition("=")[0] + "=" if value else "") + PLACE_HOLDER)
            continue
        word, open_, at = _word(text, at, home)
        words.append(word)
        loose = loose or open_
    if words or into:
        commands.append(Command(tuple(words), tuple(into), loose, tuple(asked), split))
    return commands


def _inner(text, at, quoted):
    """The line inside a $( that starts before at, and where the word ends after its ). Raises Unplain when it does not close as a word."""
    depth, start, quote = 1, at, ""
    while at < len(text):
        sign = text[at]
        if quote:
            if sign == quote:
                quote = ""
        elif sign in "'\"":
            quote = sign
        elif sign == "(":
            depth += 1
        elif sign == ")":
            depth -= 1
            if not depth:
                break
        elif sign == "`" or sign == "\\":
            raise Unplain(f"a {sign}")
        at += 1
    if depth:
        raise Unplain("a $( that does not close")
    inner, at = text[start:at], at + 1
    if quoted:
        if text[at:at + 1] != '"':
            raise Unplain("a quoted text with something in it")
        at += 1
    if at < len(text) and not text[at].isspace() and text[at] not in ";|&>)":
        raise Unplain("a $( inside a word")
    return inner, at


def _word(text, at, home):
    start, pieces, loose = at, [], False
    while at < len(text) and not text[at].isspace() and text[at] not in ";|&>":
        bare, single, double = BARE.match(text, at), SINGLE.match(text, at), DOUBLE.match(_homely(text, at, home), 0) if text[at] == '"' else None
        if HOME.match(text, at):
            pieces.append(home)
            at += len("$HOME")
        elif RUNTIME.match(text, at):
            pieces.append(f"/run/user/{os.getuid()}")
            at = RUNTIME.match(text, at).end()
        elif text.startswith(UID, at):
            pieces.append(str(os.getuid()))
            at += len(UID)
        elif bare:
            piece = bare[0]
            if at == start:
                if piece.startswith("~"):
                    if piece != "~" and not piece.startswith("~/"):
                        raise Unplain("somebody's home")
                    piece = home + piece[1:]
            pieces.append(piece)
            at = bare.end()
        elif single:
            pieces.append(single[1])
            at = single.end()
        elif text[at] == '"':
            if double is None:
                raise Unplain("a quoted text with something in it")
            pieces.append(double[1])
            at = text.index('"', at + 1) + 1
        elif LOOSE.match(text, at) and at > start and pieces and "".join(pieces) and _settled("".join(pieces)):
            pieces.append(text[at])
            loose, at = True, at + 1
        else:
            raise Unplain(f"a {text[at]}")
    if at == start:
        raise Unplain(f"a {text[at]}")
    return "".join(pieces), loose, at


def _settled(before):
    """Whether a * or ? after this cannot make the word another option: it is no option, or one given its value with =."""
    return not before.startswith("-") or before.startswith("--") and "=" in before


def _homely(text, at, home):
    """The quoted text from here on, with $HOME in its place."""
    end = text.find('"', at + 1)
    quoted = RUNTIME.sub(lambda _: f"/run/user/{os.getuid()}", HOME.sub(lambda _: home, text[at:end + 1])) if end > 0 else text[at:]
    return quoted
