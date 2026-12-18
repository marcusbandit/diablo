"""Working the computer by voice: while it goes on, his desk shows one small input field and nothing else.

The ears say here when he starts and stops telling Diablo or Milim to do things on the computer, and write the
words he is saying into ~/.local/state/diablo/control.json for the orb's program (presence/Field.qml, desk.js).
The mode comes by itself: with the first words of a line that gives the desktop an order (looks()), or when
something was done on the desktop for him (touch()), and lasts LINGER_S after the last of those. Speech control
and a live session hold it for as long as they are on (hold()).

The words stay on this computer: they come from the local live transcription and go to a local file."""

import fcntl
import json
import os
import re
import threading
import time
from pathlib import Path

from hub import personas

STATE_DIR = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "diablo"
FILE = STATE_DIR / "control.json"
EARS = STATE_DIR / "ears.json"
LINGER_S = 25.0
SPEAKING_S = 10.0
PLAIN_CHARS = 90
MAX_CHARS = 2000
GONE = 8
AWAKE = ("listening", "thinking", "speaking")

_lock = threading.Lock()

_LEAD = re.compile(
    r"^(?:[\s,.!?]|(?:hey|hi|ok|okay|so|and|then|now|next|please|just|um+|uh+|right|alright|yes|yeah|great|good|also|"
    r"can you|could you|would you|will you|can we|let's|lets|i want you to|i need you to|i'd like you to|go ahead and|try to|"
    r"diablo|milim|og|så|nu|kan du|vil du|lige)\b)+", re.I)
_ORDER = re.compile(
    r"(?:open(?! (?:question|to|minded|ended|source))\b|close(?! (?:to|by|enough|call)\b)\b|"
    r"(?:double|right|middle|left)?[ -]?click\b|press\b|tap (?:on |the )|hit (?:the |enter|escape|tab|space|return|save|ok)|"
    r"scroll\b|go (?:to (?!bed\b|sleep\b|work\b|school\b|hell\b)|back\b|forward\b|up\b|down\b|there\b|here\b|into\b)|"
    r"switch (?:to|back|over|tabs?|windows?|workspaces?)\b|type (?!of\b)\S|select\b|highlight\b|paste\b|undo\b|redo\b|"
    r"minimi[sz]e\b|maximi[sz]e\b|full ?screen\b|focus (?:on )?(?:the|that|this|my)\b|drag\b|"
    r"(?:move|resize) (?:it|this|that|the) ?(?:window|tab)?\b.*\b(?:left|right|workspace|monitor|screen|window|bigger|smaller)\b|"
    r"(?:refresh|reload)\b|zoom (?:in|out)\b|(?:new|next|previous) (?:tab|window|workspace|page)\b|"
    r"åbn\b|luk\b|klik\b|tryk\b|gå (?:til|tilbage|ned|op)\b|rul\b|skift (?:til|fane|vindue)\b|markér\b)", re.I)
_ORDER_JA = re.compile("(?:開いて|開けて|閉じて|クリックして|押して|スクロールして|戻って|切り替えて|入力して)(?:ください|くれる|ね|よ)?[。！!？?\\s]*$")
_ACK = re.compile(
    r"^(?:(?:right|okay|ok|very well|certainly|of course|sure|yes|alright|as you wish|sir|there)[\s,.!]+)*"
    r"(?:(?:it's |it is |that's |that is |all |now |i've |i have |is |already )*(?:done|open(?:ed)?|closed|clicked|pressed|scrolled|switched|typed|"
    r"selected|highlighted|pasted|undone|redone|minimi[sz]ed|maximi[sz]ed|focused|moved|resized|refreshed|reloaded|zoomed|gone|back|up|"
    r"on it|at once|right away|færdig|åbnet|lukket|klikket|skiftet|rullet|sådan)\b|"
    r"(?:there (?:you go|you are|it is)|there|as you wish|certainly|very well|right away|at once|of course)[\s,.!]*(?:sir)?[\s.!]*$)", re.I)
_ACK_ALL = re.compile(
    r"(?:(?:right|okay|ok|very well|certainly|of course|sure|yes|alright|as you wish|sir|there)[\s,.!]+)*"
    r"(?:(?:it's |it is |that's |that is |all |now |i've |i have |is |already )*(?:done|open(?:ed)?|closed|clicked|pressed|scrolled|switched|typed|"
    r"selected|highlighted|pasted|undone|redone|minimi[sz]ed|maximi[sz]ed|focused|moved|resized|refreshed|reloaded|zoomed|gone|"
    r"on it|at once|right away|færdig|åbnet|lukket|klikket|skiftet|rullet|sådan)|"
    r"there (?:you go|you are|it is)|as you wish|certainly|very well|right away|at once|of course)"
    r"(?:[\s,.!]+(?:sir|now))?[\s.!]*", re.I)
_JA_SCRIPT = re.compile("[\u3040-\u30ff\u4e00-\u9fff]")
_ACK_JA = re.compile("(?:ました|完了です)(?:よ)?[。！!\\s]*$")
_ASKS = re.compile(
    r"\?|？|\b(?:tell me|read (?:me|it|out|that|this)|say (?:what|when|who|which|how)|what|when|who|which|why|how|where|whether|find out|"
    r"check (?:if|for)|look up|any(?:thing)? new|hvad|hvornår|hvem|hvilke\w*|hvorfor|hvordan|hvor|fortæl|læs)\b|教えて|読んで|何|いつ|どこ", re.I)
_TROUBLE = re.compile(
    r"\?|？|\b(?:can't|cannot|couldn't|could not|didn't|did not|won't|wasn't|isn't|not|no|nothing|unable|fail\w*|error|sorry|but|"
    r"which|locked|missing|kan ikke|kunne ikke|ikke)\b|ませんでした|できません", re.I)


def looks(text):
    """Whether a line, or the start of one, orders something done on the desktop: a code rule on its opening words."""
    text = " ".join(str(text or "").split())
    if _ORDER_JA.search(text):
        return True
    return bool(_ORDER.match(_LEAD.sub("", text)))


_ACTION_EXTRA = re.compile(
    r"(?:\b(?:(?:go to|open(?: up)?|navigate to|visit|head to|pull up)\s+(?:the\s+)?(?:youtube|you tube|twitch|netflix|spotify|google|github|reddit|browser)|"
    r"(?:volume|turn (?:the )?(?:sound|volume))\s+(?:up|down|to\s+\d+)|louder|quieter|mute|unmute|"
    r"(?:next|previous)\s+(?:track|song|video|tab|window)|"
    r"(?:stage|center|focus|close)\s+(?:the\s+|this\s+|that\s+|my\s+)?\w+|"
    r"full ?screen|seek (?:back|forward)|rewind|fast forward|skip (?:ahead|back|forward)|(?:next|previous) frame|"
    r"pause(?:\s+(?:the|that|this)\s+(?:video|music|song|track|player|youtube|spotify)|\s+(?:it|that|this)|[.!]?$)|"
    r"resume(?:\s+(?:the|that|this)\s+(?:video|music|song|track|player|youtube|spotify)|\s+(?:it|that|this)|[.!]?$)|"
    r"(?:start )?play(?:ing)?\s+(?:it|a video|the video|something|one|music|another)|"
    r"watch\s+(?:something|a video|it|another)|see something from|find something (?:from|else)|"
    r"see what \S+.{0,30}(?:making|posting|uploading|doing)|workspace\s+\d+)\b)",
    re.I,
)
_PURE_QUESTION = re.compile(
    r"^\W*(?:(?:hey|hi|ok|okay)\W+)?(?:(?:diablo|milim)\W+)?"
    r"(?:what(?:'s|s)?|when(?:'s|s)?|who(?:'s|s)?|which|why|how|where(?:'s|s)?|"
    r"is|are|was|were|do|does|did|have|has|should|would|could|will|"
    r"can (?:you|we|i) (?:tell|check|explain|help|remind|search my|look up|resume (?:japanese|practice))|"
    r"tell me|check if|how much|how many|hvad|hvornår|hvem|hvorfor|hvordan|hvor)\b",
    re.I,
)


def is_action_order(text):
    """Whether a line orders something done on the computer (as opposed to asking an actual question)."""
    line = " ".join(str(text or "").split())
    if not line:
        return False
    if _PURE_QUESTION.match(line) and not looks(line):
        return False
    if looks(line):
        return True
    if _ACTION_EXTRA.search(line):
        return True
    return False


def is_direct_question(text):
    """Whether a line is a direct question for the assistant rather than a computer control order."""
    line = " ".join(str(text or "").split())
    if not line:
        return False
    if is_action_order(line):
        return False
    return bool(_PURE_QUESTION.match(line) or "?" in line or "？" in line or _ASKS.search(line))


def plain_done(text, reply):
    """Whether a reply only says that what he ordered was done: nothing on it has to be read, so no card shows it. An
    order that also asks for something always gets its card."""
    reply = " ".join(str(reply or "").split())
    if not looks(text) or _ASKS.search(str(text)) or len(reply) > PLAIN_CHARS or _TROUBLE.search(reply):
        return False
    return bool(not reply or _ACK.match(reply) or _ACK_JA.search(reply))


def read():
    try:
        got = json.loads(FILE.read_text())
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def _on(state, now):
    return bool(state.get("held")) or now < float(state.get("until") or 0)


def on(now=None):
    return _on(read(), time.time() if now is None else now)


def _change(change, now=None):
    """Reads the state, lets change(state, now) edit it, and writes it back. diablo-hands writes here too, from a
    process of its own, so the file lock is taken around the whole of it. False when change wants nothing written."""
    now = time.time() if now is None else now
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        with _lock, open(STATE_DIR / "control.lock", "a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            state = read()
            was = _on(state, now)
            if change(state, now) is False:
                return False
            if _on(state, now) and not was:
                state["since"] = now
            state["at"] = now
            tmp = FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(state))
            tmp.replace(FILE)
        return True
    except OSError:
        return False


def _keep(state, now, seconds):
    state["until"] = max(float(state.get("until") or 0), now + seconds)


def _gone(state, line):
    if line:
        state["gone"] = [*(state.get("gone") or []), str(line)][-GONE:]


def words(line, text, persona=None, now=None, state="live"):
    """The words of a line he is saying, into the field. They start the mode, or make it last, when they give an order;
    any other line shows only while the mode is on, and lets it run out. Live words that come in after the full
    transcription, or after the line was taken away, are too late. True when the field took them."""
    text, at = str(text or "").strip()[-MAX_CHARS:], state

    def change(state, now):
        shown, orders = state.get("line") or {}, looks(text)
        ours = shown.get("id") == str(line)
        if not text or not (_on(state, now) or orders or ours):
            return False
        if at == "live" and (str(line) in (state.get("gone") or []) or ours and shown.get("state") != "live"):
            return False
        if orders:
            _keep(state, now, SPEAKING_S)
        state["persona"] = personas.valid(persona) or state.get("persona") or personas.DIABLO
        state["line"] = {"id": str(line), "text": text, "state": at, "at": now}
    return _change(change, now)


def said(line, text, persona=None, now=None):
    """The full transcription of a line takes the place of its live words."""
    return words(line, text, persona, now, state="said")


def unsay(line, now=None):
    """The line was noise, or nobody talking to us: its words leave the field, and later ones of it stay out."""
    def change(state, now):
        _gone(state, line)
        if (state.get("line") or {}).get("id") == str(line):
            state["line"] = None
    return _change(change, now)


def touch(persona=None, now=None, done=True):
    """Something was done on the desktop for him: the mode is on, and stays LINGER_S from now. done: it was all his
    line asked for, so its words may go."""
    def change(state, now):
        _keep(state, now, LINGER_S)
        if personas.valid(persona):
            state["persona"] = persona
        if done and (state.get("line") or {}).get("state") in ("live", "said"):
            state["line"].update(state="done", at=now)
    return _change(change, now)


def touch_by_hand(now=None):
    """touch() from diablo-hands, which background work uses too: it counts only while he is being answered."""
    try:
        ears = json.loads(EARS.read_text())
    except (OSError, ValueError):
        return False
    if not isinstance(ears, dict) or ears.get("state") not in AWAKE and not ears.get("loop"):
        return False
    return touch(now=now, done=False)


def hold(held, persona=None, now=None, live_mode=None, muted=None):
    """Speech control, or a live session, is on (held) or over. Over, the mode ends with it at once."""
    def change(state, now):
        state["held"] = bool(held)
        if personas.valid(persona):
            state["persona"] = persona
        if live_mode is not None:
            state["live_mode"] = bool(live_mode) if held else False
        elif not held:
            state["live_mode"] = False
        if muted is not None:
            state["muted"] = bool(muted) if held else False
        elif not held:
            state["muted"] = False
        if not held:
            _gone(state, (state.get("line") or {}).get("id"))
            state.update(until=now, line=None, hearing=False, message=None)
    return _change(change, now)


def set_live_muted(muted, now=None):
    """Updates the live-mode microphone mute flag in control.json."""
    def change(state, now):
        state["muted"] = bool(muted)
        if muted:
            state["hearing"] = False
    return _change(change, now)


def set_live_hearing(hearing, now=None):
    """Updates whether live mode is currently hearing speech."""
    def change(state, now):
        want = bool(hearing)
        if state.get("hearing") == want:
            return False
        state["hearing"] = want
    return _change(change, now)


def chatter(text):
    """Whether an answer only says that something was done: during computer control that stays off the screen."""
    text = " ".join(str(text or "").split())
    if not text or len(text) > PLAIN_CHARS or _TROUBLE.search(text):
        return False
    if _JA_SCRIPT.search(text):
        return len(text) <= 12 and bool(_ACK_JA.search(text))
    return bool(_ACK_ALL.fullmatch(text))


def set_live_message(text, now=None):
    """An answer during computer control, shown silently in a card under the field (never spoken aloud). A reply that
    only says it was done is not shown."""
    clean_text = " ".join(str(text or "").split())[:600]
    if chatter(clean_text):
        return False

    def change(state, now):
        if not clean_text:
            state["message"] = None
        else:
            state["message"] = {"text": clean_text, "at": now}
    return _change(change, now)


def end(now=None):
    """The mode is over now, whatever held it: the ears start, or he sent them away."""
    def change(state, now):
        if not state:
            return False
        _gone(state, (state.get("line") or {}).get("id"))
        state.update(held=False, live_mode=False, muted=False, hearing=False, until=now, line=None, message=None)
    return _change(change, now)
