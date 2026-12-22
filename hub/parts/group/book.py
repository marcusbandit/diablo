"""The lines of the room as an assistant reads them."""

import datetime

LINE_MOST, WHOLE_MOST = 1500, 12000


def set_in(text):
    return "\n    ".join(text.splitlines())


def one(line, dated=False):
    """A line with who wrote it. What stands under its first row is set in, so no text can pass for a line of somebody else."""
    text = str(line["text"] or "").strip()
    text = text if len(text) <= LINE_MOST else text[:LINE_MOST].rstrip() + "…"
    stamp = datetime.datetime.fromtimestamp(line["at"]).strftime("[%d %b %H:%M] ") if dated else ""
    return f"{stamp}{line['name']}: {set_in(text)}"


def written(found, dated=False):
    """These lines as one text, the oldest left out when it grows too long."""
    kept, size = [], 0
    for line in reversed([each for each in found if each["text"]]):
        said = one(line, dated)
        size += len(said)
        if kept and size > WHOLE_MOST:
            break
        kept.append(said)
    return "\n".join(reversed(kept))
