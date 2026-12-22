"""A page as he reads it: its words in order, and beside each thing he can use its name and a mark to use it by.

Playwright's snapshot gives the page as assistive software sees it. Most of that is empty boxes, so this
keeps the words, the headings, the rows and the controls. What stands in a field for a password, a code or a
card is never in it.
"""

import re
from urllib.parse import urljoin

PART_CHARS = 12000
LINE_CHARS = 600
ADDRESS_CHARS = 300
FOUND_LINES = 60
CONTROLS = {"link", "button", "textbox", "searchbox", "combobox", "listbox", "checkbox", "radio", "switch", "tab", "menuitem", "menuitemcheckbox",
            "menuitemradio", "option", "slider", "spinbutton", "treeitem"}
FIELDS = {"textbox", "searchbox", "combobox", "spinbutton", "slider"}
STATES = ("checked", "selected", "pressed", "expanded", "disabled")
INLINE = {"generic", "text", "emphasis", "strong", "code", "time", "superscript", "subscript", "mark", "deletion", "insertion"}
HIDDEN = "(filled in)"


def words(text):
    return " ".join(str(text or "").split())


def fields(tree):
    """The marks of every field with something in it, to ask which of them hold a secret."""
    found = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("role") in FIELDS and node.get("ref") and (words(node.get("text")) or chosen(node)):
                found.append(node["ref"])
            for child in node.get("children") or []:
                walk(child)

    for node in tree if isinstance(tree, list) else [tree]:
        walk(node)
    return found


def control(node, base, secret):
    """One thing he can use, in a line: [e12] button "Pay" (disabled). A field without a mark cannot be asked whether it holds a
    secret, so it counts as one that does."""
    role, ref = node.get("role"), node.get("ref")
    if role == "generic":
        role = "clickable"
    name = words(node.get("name")) or ("" if role in FIELDS else inner(node))
    said = [f"[{ref}]" if ref else "-", role]
    if name:
        said.append(f'"{name}"')
    if role in FIELDS:
        value = words(node.get("text")) or chosen(node)
        value = HIDDEN if value and (not ref or ref in secret) else value
        if value:
            said.append(f'= "{value}"')
    said += [f"({state})" if node[state] is True else f"({state}: {node[state]})" for state in STATES if node.get(state) not in (None, False)]
    if node.get("url"):
        address = urljoin(base, str(node["url"]))
        if address.startswith(("http://", "https://")):
            said.append(f"-> {address}")
    return " ".join(said)


def chosen(node):
    return ", ".join(words(child.get("name")) for child in node.get("children") or [] if isinstance(child, dict) and child.get("role") == "option" and child.get("selected"))


def inner(node):
    """All words in a node, on one line."""
    if isinstance(node, str):
        return words(node)
    own = words(node.get("name")) if node.get("role") not in INLINE or node.get("name") else ""
    parts = [own or "", words(node.get("text")), *(inner(child) for child in node.get("children") or [])]
    return " ".join(dict.fromkeys(part for part in parts if part))


def usable(node):
    return node.get("ref") and (node.get("role") in CONTROLS or node.get("role") == "generic" and node.get("cursor") == "pointer" and not holds_control(node))


def holds_control(node):
    return any(isinstance(child, dict) and (child.get("role") in CONTROLS or holds_control(child)) for child in node.get("children") or [])


def lines(tree, base="", secret=(), clean=list):
    """The page as lines. `clean` takes out of all of them what may not be read, before anything is cut short."""
    out, plain = [], []

    def flush():
        if plain:
            out.append(" ".join(plain))
            plain.clear()

    def put(line):
        flush()
        out.append(line)

    def walk(node, base):
        if isinstance(node, str):
            if words(node):
                plain.append(words(node))
            return
        role = node.get("role") or "generic"
        children = node.get("children") or []
        if usable(node) or role in FIELDS and (words(node.get("text")) or chosen(node)):
            put(control(node, base, secret))
            if role in ("combobox", "listbox"):
                options = [words(child.get("name")) for child in children if isinstance(child, dict) and child.get("role") == "option"]
                if options:
                    out.append(f"    choices: {', '.join(options)}")
                return
            if words(node.get("name")) or role != "link":
                for child in children:
                    if isinstance(child, dict) and (usable(child) or holds_control(child)):
                        walk(child, base)
            return
        if role == "heading":
            put(f"{'#' * min(int(node.get('level') or 2), 6)} {words(node.get('name')) or inner(node)}")
            for child in children:
                if isinstance(child, dict) and (usable(child) or holds_control(child)):
                    walk(child, base)
            return
        if role == "row" and not holds_control(node):
            cells = [inner(child) for child in children]
            put(" | ".join(cells) or words(node.get("name")))
            return
        if role in ("img", "image"):
            if words(node.get("name")):
                plain.append(f"(picture: {words(node['name'])})")
            return
        if role == "iframe":
            base = str(node.get("baseURI") or node.get("url") or base)
        named = role in ("dialog", "alertdialog", "alert", "navigation", "form", "status", "search", "region") and words(node.get("name"))
        if role not in INLINE:
            flush()
        if named or role in ("dialog", "alertdialog"):
            put(f"-- {role}{f' {named}' if named else ''} --")
        if words(node.get("text")):
            plain.append(words(node["text"]))
        elif not children and words(node.get("name")) and role != "generic":
            plain.append(words(node["name"]))
        for child in children:
            walk(child, base)
        if role not in INLINE:
            flush()

    for node in tree if isinstance(tree, list) else [tree]:
        walk(node, base)
    flush()
    found = [re.sub(rf"( -> \S{{{ADDRESS_CHARS}}})\S+$", r"\1", line) for line in clean(once(out))]
    return [line if len(line) <= LINE_CHARS else f"{line[:LINE_CHARS]}..." for line in found]


def once(out):
    """Without a line that only says again what the one before it said."""
    kept = []
    for line in out:
        if not kept or kept[-1] != line:
            kept.append(line)
    return kept


def parts(found, limit=PART_CHARS):
    """The lines in parts he can read one at a time."""
    out, size = [[]], 0
    for line in found:
        if size + len(line) > limit and out[-1]:
            out.append([])
            size = 0
        out[-1].append(line)
        size += len(line) + 1
    return ["\n".join(part) for part in out]


def finds(found, wanted):
    """The lines that hold every one of these words, each with the line around it that says what it belongs to."""
    asked = [word for word in re.split(r"\s+", str(wanted or "").lower()) if word]
    hits = [at for at, line in enumerate(found) if all(word in line.lower() for word in asked)]
    out, last = [], -1
    for at in hits[:FOUND_LINES]:
        for near in range(max(at - 1, last + 1), min(at + 2, len(found))):
            if near > last + 1 and out:
                out.append("...")
            out.append(found[near])
            last = near
    return "\n".join(out), len(hits)
