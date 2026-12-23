"""Talking over him without his name: he goes quiet, makes sure, and stops or goes on (voice/modules/talkover/talkover.py)."""

from ...need import file

ID = "talkover"
TITLE = "Talking over him"
NEEDS = (file("~/.local/share/diablo/talkover/voice.onnx", "deploy/talkover-install.sh run on this box"),)


def start(ctx):
    """Makes the owner's prints when there are none yet, then learns how he says "stop" and "no" from the lines he says to
    him, those kept since the last time first, on a thread of its own and only while the switch is on. With it off no
    voice model stays in memory."""
    import threading

    from . import takes, voice

    def run():
        if voice.missing():
            voice.enrol_soon()
        takes.follow(ctx.settings)
        if not takes.following():
            voice.rest()

    thread = threading.Thread(target=run, name="talk-over-print", daemon=True)
    thread.start()
    return thread


def stop():
    from . import takes

    takes.leave()
