"""Talking over him without his name: he goes quiet, makes sure, and stops or goes on (voice/modules/talkover/talkover.py)."""

from ...need import file

ID = "talkover"
TITLE = "Talking over him"
NEEDS = (file("~/.local/share/diablo/talkover/voice.onnx", "deploy/talkover-install.sh run on this box"),)


def start(ctx):
    """Makes the owner's print when there is none yet, on a thread of its own."""
    from . import voice

    if voice.PRINT.exists():
        return None
    import threading

    thread = threading.Thread(target=voice.enrol_soon, name="talk-over-print", daemon=True)
    thread.start()
    return thread


def stop():
    pass
