import contextlib
import logging
import pathlib
import shutil
import struct
import subprocess
import tempfile

import httpx

from . import cues, fishaudio, oggopus, personas, pronunciation, saying, settings, speechjoin, usage, visuals, voiced, voices

log = logging.getLogger("diablo.tts")

CARTESIA_BASE = "https://api.cartesia.ai"
GAP_S = 0.35

def _cartesia(text, language="en", origin="voice note", persona=personas.DIABLO):
    """(pcm, words) of one request on Cartesia's streaming endpoint, raw 16 bit at
    speechjoin.RATE with the time of every word."""
    with _cartesia_lines(text, language, origin, persona) as lines:
        return speechjoin.cartesia_events(lines)


@contextlib.contextmanager
def _cartesia_lines(text, language, origin, persona):
    """The lines of one request to Cartesia, counted once they were read."""
    model = settings.get("tts_model") or "sonic-latest"
    speed = float(settings.get("speech_rate") or 1.0) if language.startswith("en") else 1.0
    ok = False
    try:
        with httpx.stream(
            "POST",
            f"{CARTESIA_BASE}/tts/sse",
            headers={"X-API-Key": settings.get("tts_api_key"), "Cartesia-Version": "2026-08-14"},
            json={
                "model_id": model,
                "transcript": text,
                "voice": personas.voice(settings, persona),
                "speed": speed,
                "language": language,
                "output_format": {"container": "raw", "encoding": "pcm_s16le", "sample_rate": speechjoin.RATE},
                "add_timestamps": True,
            },
            timeout=60,
        ) as response:
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as error:
                if usage.refused_for_credits(error):
                    usage.mark_out("cartesia", origin)
                    error.credits = True
                raise
            yield response.iter_lines()
        ok = True
    finally:
        usage.record_speech(model, text, ok=ok, origin=origin)


def _openai(text):
    response = httpx.post(
        "https://api.openai.com/v1/audio/speech",
        headers={"Authorization": f"Bearer {settings.get('tts_api_key')}"},
        json={"model": "tts-1", "input": saying.for_speech(text), "voice": "onyx", "response_format": "wav"},
        timeout=60,
    )
    response.raise_for_status()
    return response.content


def _ffmpeg():
    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _to_opus(wav_bytes):
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as source:
        source.write(wav_bytes)
        source_path = source.name
    target_path = source_path[:-4] + ".ogg"
    try:
        subprocess.run(
            [_ffmpeg(), "-y", "-i", source_path, "-c:a", "libopus", "-b:a", "32k", target_path],
            capture_output=True,
            timeout=60,
            check=True,
        )
        return pathlib.Path(target_path).read_bytes()
    finally:
        pathlib.Path(source_path).unlink(missing_ok=True)
        pathlib.Path(target_path).unlink(missing_ok=True)


def wav_from(audio):
    """A wav of any clip, for whatever needs the samples themselves."""
    return oggopus.to_wav(audio, _ffmpeg())


def _pcm(audio):
    """(fmt chunk, sample bytes) of a wav, the data cut to what arrived and to whole frames, or None."""
    if len(audio) < 12 or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        return None
    fmt, at = None, 12
    while at + 8 <= len(audio):
        kind, size = audio[at:at + 4], struct.unpack("<I", audio[at + 4:at + 8])[0]
        body = at + 8
        if kind == b"fmt ":
            fmt = audio[body:body + size]
        elif kind == b"data":
            if fmt is None:
                return None
            data = audio[body:body + min(size, len(audio) - body)]
            block = struct.unpack("<H", fmt[12:14])[0] if len(fmt) >= 14 else 2
            return fmt, data[:len(data) - len(data) % max(block, 1)]
        at = body + size + (size & 1)
    return None


def _wav(fmt, data):
    head = b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(data))
    return b"RIFF" + struct.pack("<I", 4 + len(head) + len(data)) + b"WAVE" + head + data


def whole_wav(audio):
    """A wav with its real sizes. Cartesia streams one with placeholder sizes (0xFFFFFFFF) that
    Android's player refuses; the fmt chunk and every byte after the data header are kept."""
    found = _pcm(audio)
    return _wav(*found) if found else audio


def _wav_of(pcm, rate=speechjoin.RATE):
    fmt = struct.pack("<HHIIHH", 1, 1, rate, rate * 2, 2, 16)
    return _wav(fmt, pcm)


def _fish_speed(persona):
    return fishaudio.speed({"fish.speed": personas.fish_speed(settings, persona)}.get)


def _fish(text, language="en", origin="voice note", persona=personas.DIABLO, sent=None):
    """(pcm, words) of one request to Fish Audio, raw 16 bit at speechjoin.RATE. sent, a list, gets what
    Fish was sent."""
    get = settings.get
    name = fishaudio.model(get)
    ok, stats = False, {}
    try:
        said = fishaudio.speak(text, fishaudio.key(get, keyring=False), personas.fish_voice(settings, persona),
                               language, _fish_speed(persona) if language.startswith("en") else 1.0,
                               fishaudio.latency(get), name, stats=stats,
                               volume=fishaudio.volume(get))
        ok = True
        if sent is not None:
            sent.append(voiced.row(stats.get("text") or text, "fish", stats.get("model") or name))
        return said
    except fishaudio.Error as error:
        if error.credits:
            usage.mark_out("fish", origin)
        raise
    finally:
        usage.record_fish(stats.get("model") or name, stats.get("text") or text, ok=ok, origin=origin)


def _fish_whole(text, language, origin, persona=personas.DIABLO, sent=None):
    """The whole reply in one Fish request: S3 Pro reads English and Japanese mixed, so nothing is
    cut into runs or joined (hub/pronunciation.py `whole`). Only here do its expression cues go along."""
    said = pronunciation.acted(text, language, persona) if cues.on(settings.get) else pronunciation.whole(text, language)
    log.info("fish says the line in one request: %d chars", len(said))
    pcm, _ = _fish(said, language, origin, persona, sent)
    return _wav_of(pcm)


def _fish_sound(text, language, origin, persona, sent):
    """The line from Fish as it is made, already Opus, so the Pi has nothing to squeeze."""
    get = settings.get
    name = fishaudio.model(get)
    said = pronunciation.acted(text, language, persona) if cues.on(get) else pronunciation.whole(text, language)
    ok, stats, reader = False, {}, oggopus.Reader()
    try:
        for piece in fishaudio.stream(said, fishaudio.key(get, keyring=False), personas.fish_voice(settings, persona), language,
                                      _fish_speed(persona) if language.startswith("en") else 1.0, fishaudio.latency(get), name,
                                      stats=stats, volume=fishaudio.volume(get)):
            packets = reader.feed(piece)
            if packets and not ok:
                ok = True
                sent.append(voiced.row(stats.get("text") or said, "fish", stats.get("model") or name))
            if packets:
                yield {"codec": "opus", "rate": oggopus.RATE, "skip": reader.preskip or 0}, packets
    except (fishaudio.Error, httpx.HTTPError) as error:
        ok = False
        if getattr(error, "credits", False):
            usage.mark_out("fish", origin)
        raise
    finally:
        usage.record_fish(stats.get("model") or name, stats.get("text") or said, ok=ok, origin=origin)


def _cartesia_sound(text, language, origin, persona, sent):
    """The line from Cartesia as it is made, or whole when a word in another language has to be set into it."""
    runs = [(code, run) for code, run in pronunciation.spoken(text, language) if run.strip()]
    if len(runs) > 1 or runs and runs[0][0] != language:
        yield from _small(iter([_pcm(_runs(text, language, origin, persona, "cartesia", sent))[1]]), speechjoin.RATE)
        return
    said = runs[0][1] if runs else saying.for_speech(text)
    with _cartesia_lines(said, language, origin, persona) as lines:
        yield from _small(speechjoin.cartesia_sounds(lines), speechjoin.RATE)
    sent.append(voiced.row(said, "cartesia", settings.get("tts_model") or "sonic-latest"))


def _small(pcm, rate):
    """Raw sound as Opus while it comes, or as it is on a box without ffmpeg."""
    try:
        ffmpeg = _ffmpeg()
    except Exception:
        log.warning("no ffmpeg here, so speech goes out uncompressed")
        for piece in pcm:
            yield {"codec": "pcm", "rate": rate, "skip": 0}, [piece]
        return
    for skip, packets in oggopus.encode(pcm, rate, ffmpeg):
        yield {"codec": "opus", "rate": oggopus.RATE, "skip": skip}, packets


def sound_of(wav):
    """A finished wav the way stream() hands out a line."""
    fmt, pcm = _pcm(wav)
    channels, rate = struct.unpack("<HI", fmt[2:8])
    if channels != 1:
        raise ValueError("only one channel can be streamed")
    yield from _small(iter([pcm]), rate)


def stream(text, language="en", origin="voice note", persona=None, sent=None):
    """speak() as it is made: ({"codec", "rate", "skip"}, [packets]) again and again, the first as soon as a voice
    has a sound. The voices of tts.order hand the line on until then; after that it stays where it began."""
    text, persona, names = _to_say(text, persona)
    sent, last = [] if sent is None else sent, None
    for name in names:
        if name in usage.OUT_TRACKED and usage.is_out(name):
            last = RuntimeError(f"{name} is out of credits")
            continue
        begun = False
        try:
            if name == "openai":
                found = sound_of(_openai(str(text)))
            else:
                found = (_fish_sound if name == "fish" else _cartesia_sound)(text, language, origin, persona, sent)
            for piece in found:
                begun = True
                yield piece
            if not begun:
                raise ValueError("no sound came")
            if name == "openai":
                sent.append(voiced.row(saying.for_speech(str(text)), "openai", "tts-1"))
            return
        except (httpx.HTTPError, fishaudio.Error, ValueError, OSError) as error:
            if begun:
                raise
            log.warning("%s could not say the line (%s), trying the next voice", name,
                        getattr(error, "status", None) or type(error).__name__)
            last = error
    raise RuntimeError(f"no voice could say the line: {last}") from last


def _runs(text, language, origin, persona=personas.DIABLO, provider="cartesia", sent=None):
    """Listed words and Japanese readings in their own language (hub/pronunciation.py), set into
    the line said whole in the reply language (hub/speechjoin.py), by Cartesia. Fish takes the
    whole line in one request instead (_fish_whole)."""
    if provider == "fish":
        return _fish_whole(text, language, origin, persona, sent)
    runs = [(code, run) for code, run in pronunciation.spoken(text, language) if run.strip()]
    if not runs:
        runs = [(language, saying.for_speech(text))]
    if len(runs) > 1 or runs[0][0] != language:
        log.info("speech in %d runs: %s", len(runs),
                 "; ".join(f"{code}: {run.strip()!r}" if code != language else f"{code}: {len(run.strip())} chars"
                           for code, run in runs))

    def fetch(words, code):
        try:
            return _cartesia(words, code, origin, persona)
        except (httpx.HTTPStatusError, ValueError) as error:
            status = getattr(getattr(error, "response", None), "status_code", None)
            if code == language or (status is not None and status not in (400, 422)):
                raise
            raise speechjoin.Refused(f"{code}: {status or error}") from error

    voice = ["cartesia", settings.get("tts_model") or "sonic-latest", personas.voice(settings, persona),
             settings.get("speech_rate") or 1.0]
    pcm, _ = speechjoin.speak(runs, language, fetch, voice=voice, cache=speechjoin.clips())
    if sent is not None:
        sent.append(voiced.row("".join(run for _, run in runs), "cartesia", settings.get("tts_model") or "sonic-latest"))
    return _wav_of(pcm)


def around(before, sound, after, *said):
    """A line with a recording in its middle, a wav of one go: before and after in the voice of speak(), which gets said. The
    recording is left out when it does not go at their rate."""
    found, parts, fmt = _pcm(sound), [], None
    for text in (before, None, after):
        if text is None:
            parts.append(found)
        elif str(text).strip():
            parts.append(_pcm(speak(text, *said)))
            fmt = parts[-1] and parts[-1][0][:16]
    if fmt is None or None in parts[:1] + parts[2:]:
        raise RuntimeError("no voice could say the line")
    still = bytes(int(speechjoin.RATE * GAP_S) * 2)
    return _wav(fmt, still.join(part[1] for part in parts if part and part[0][:16] == fmt))


def available():
    """True when the hub has a cloud voice set up to speak with."""
    return bool(voices.order(settings.get, local=False, keyring=False))


def _to_say(text, persona):
    """(the text as it may be said, whose voice, the voices to try) of a line, or RuntimeError."""
    if visuals.images_in(text):
        text = cues.Line(visuals.unspoken(text), visuals.unspoken(cues.expressive(text)))
    if not saying.calm(text).strip():
        raise RuntimeError("nothing to say")
    names = voices.order(settings.get, local=False, keyring=False)
    if not names:
        raise RuntimeError("no tts provider configured")
    return text, personas.valid(persona) or personas.current(), names


def speak(text, voice_note=False, language="en", origin="voice note", persona=None, sent=None):
    """The text in a persona's voice; with none named, in the voice of whoever answered last.
    The cloud voices in tts.order are tried in turn (hub/voices.py); one out of credits is skipped,
    one that fails hands the line to the next. A reply with expression cues (cues.Line) keeps them on
    Fish alone. sent, a list, gets what the voice that spoke was sent (hub/voiced.py)."""
    text, persona, names = _to_say(text, persona)
    audio, last = None, None
    for name in names:
        if name in usage.OUT_TRACKED and usage.is_out(name):
            last = RuntimeError(f"{name} is out of credits")
            continue
        try:
            if name == "openai":
                audio = _openai(str(text))
                if sent is not None:
                    sent.append(voiced.row(saying.for_speech(str(text)), "openai", "tts-1"))
            else:
                audio = _runs(text, language, origin, persona, name, sent)
            break
        except (httpx.HTTPError, fishaudio.Error, ValueError, OSError) as error:
            log.warning("%s could not say the line (%s), trying the next voice", name,
                        getattr(error, "status", None) or type(error).__name__)
            last = error
    if audio is None:
        raise RuntimeError(f"no voice could say the line: {last}") from last
    if voice_note:
        return _to_opus(audio)
    return audio
