"""Talking over him without his name: he goes quiet, makes sure, and stops or goes on (voice/modules/talkover/talkover.py)."""

from ...need import file

ID = "talkover"
TITLE = "Talking over him"
NEEDS = tuple(file(f"~/.local/share/diablo/talkover/{model}.onnx", "deploy/talkover-install.sh run on this box") for model in ("voice", "words"))


def start(ctx):
    """Makes the owner's prints when there are none yet, then learns how he says "stop" and "no" from the recordings kept
    since the last time, on a thread of its own. From here on every new recording is learned from as it is kept."""
    import threading

    from ... import recordings
    from . import takes, voice

    def run():
        if voice.missing():
            voice.enrol_soon()
        takes.catch_up_soon()

    if takes.heard not in recordings.TOLD:
        recordings.TOLD.append(takes.heard)
    thread = threading.Thread(target=run, name="talk-over-print", daemon=True)
    thread.start()
    return thread


def stop():
    from ... import recordings
    from . import takes

    if takes.heard in recordings.TOLD:
        recordings.TOLD.remove(takes.heard)
