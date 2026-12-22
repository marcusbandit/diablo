"""The watch on gvoice, so a name in a dictated sentence never wakes him (voice/modules/dictation/watch.py)."""

from ...need import file

ID = "dictation"
TITLE = "Dictation watch"
NEEDS = (file("gvoice_token_path", "gvoice set up"),)

_running = []


def start(ctx):
    if not _running:
        from .watch import DictationWatch

        _running.append(DictationWatch(ctx.cfg))
    return _running[0]


def stop():
    while _running:
        _running.pop().stop()
