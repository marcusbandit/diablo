"""Markdown as an app without Markdown shows it. Nothing inside code changes."""

import re

CODE = re.compile(r"(```.*?(?:```|$)|`[^`\n]+`)", re.S)
LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)")
HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*$", re.M)
BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*|__(?=\S)(.+?)(?<=\S)__", re.S)
STRUCK = re.compile(r"~~(?=\S)(.+?)(?<=\S)~~", re.S)


def outside_code(text, change):
    return "".join(piece if at % 2 else change(piece) for at, piece in enumerate(CODE.split(str(text or ""))))


def starred(text):
    """With WhatsApp's own signs: one star for bold, one tilde for struck."""
    def change(piece):
        piece = LINK.sub(lambda m: m[2] if m[1] == m[2] else f"{m[1]}: {m[2]}", piece)
        piece = HEADING.sub(lambda m: "**" + m[1].replace("**", "") + "**", piece)
        return STRUCK.sub(r"~\1~", BOLD.sub(lambda m: f"*{m[1] or m[2]}*", piece))
    return outside_code(text, change)


def bare(text):
    """With no signs at all."""
    def change(piece):
        piece = LINK.sub(lambda m: m[2] if m[1] == m[2] else f"{m[1]}: {m[2]}", piece)
        return STRUCK.sub(r"\1", BOLD.sub(lambda m: m[1] or m[2], HEADING.sub(r"\1", piece)))
    return outside_code(text, change).replace("```\n", "").replace("\n```", "").replace("`", "")
