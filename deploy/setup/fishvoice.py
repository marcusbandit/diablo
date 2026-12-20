"""The Fish Audio half of the voice step, run with the voice venv's python because it needs httpx:
`sample` plays the voice's own clip, `test` speaks a line with the key read from stdin. Prints JSON."""

import io
import json
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import httpx

from hub import fishaudio, speechjoin

TEST_LINE = "At your service, sir. I trust this voice is to your liking."


def play(data):
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "in"
        source.write_bytes(data)
        target = Path(folder) / "out.wav"
        if data[:4] == b"RIFF":
            target = source
        elif not shutil.which("ffmpeg") or subprocess.run(
                ["ffmpeg", "-loglevel", "error", "-y", "-i", str(source), str(target)],
                capture_output=True).returncode:
            return False
        for player in (["pw-play"], ["paplay"], ["aplay", "-q"]):
            if shutil.which(player[0]) and subprocess.run([*player, str(target)], capture_output=True).returncode == 0:
                return True
    return False


def sample():
    try:
        found = httpx.get(f"{fishaudio.BASE}/model/{fishaudio.VOICE}", timeout=15).json()
        url = (found.get("samples") or [{}])[0].get("audio")
        return {"ok": bool(url) and play(httpx.get(url, timeout=30).content)}
    except (httpx.HTTPError, ValueError, AttributeError, IndexError):
        return {"ok": False}


def wav(pcm):
    out = io.BytesIO()
    with wave.open(out, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(speechjoin.RATE)
        handle.writeframes(pcm)
    return out.getvalue()


def test(key):
    result = {"ok": True, "voice": fishaudio.VOICE, "model": fishaudio.MODEL}
    stats = {}
    try:
        pcm, _ = fishaudio.speak(TEST_LINE, key, fishaudio.VOICE, stats=stats)
    except fishaudio.Error as error:
        if error.credits:
            return {**result, "no_credit": True}
        return {"ok": False, "why": str(error.status or type(error).__name__)}
    except (httpx.HTTPError, ValueError) as error:
        return {"ok": False, "why": type(error).__name__}
    play(wav(pcm))
    result["ms"] = round((stats.get("first_audio_s") or 0) * 1000)
    try:
        credit = fishaudio.balance(key)["credit"]
    except (httpx.HTTPError, ValueError, KeyError):
        credit = None
    if credit is not None and credit > 0:
        result["credit"] = f"{credit:.2f}"
    elif fishaudio.free(stats.get("model")) or credit is not None:
        result["no_credit"] = True
    return result


if __name__ == "__main__":
    print(json.dumps(sample() if sys.argv[1:] == ["sample"] else test(sys.stdin.read().strip())))
