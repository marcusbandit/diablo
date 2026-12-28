"""The tutor of Japanese practice: one model turn that hears what he said, replies to it, and says what it showed.

Asked for on 2026-12-14: practice that talks like a person. A judge that only says right or wrong cannot
follow a whole sentence, a question, a joke or a complaint, so the model gets the conversation so far, the open
question, every reading of what he said, and the word that comes next, and writes the reply itself. With it comes
what code needs: whether his line answers the question, which words he used rightly, which he does not know, and
whether to go on. Code keeps the rest (hub/parts/practice/practice.py): which word is next, what is recorded, when it ends.

What the model says is checked before it is used. usable() makes a line fit to be said: calm, short, with no dash
and no romaji. opens() says whether its question can be asked as it is: one for a meaning holds the word, and one for
the Japanese never holds the answer. A question that fails gives way to a scene made ready before
(teaching.scene()).

turn() is the reply to a line. ahead() writes, while he is still thinking, what follows when he simply gets it right, so
that a plain right answer needs no wait at all. Both give None when the model does not answer in time, and practice
then goes on by its own rules.

A long answer gets more time (within()): one that holds two sentences and a question takes the model longer, and it is
the last one to lose.

The model is the setting japanese.tutor, "<provider>|<model>|<effort>": openrouter, groq or fireworks by the keys
the hub has, or claude for the claude CLI. Why the default is what it is: docs/voice.md, "The tutor".
"""

import asyncio
import json
import logging
import re
import time

import httpx

from ... import answers, furigana, personas, romaji, settings, threads, usage
from . import asking

logger = logging.getLogger("diablo.hub.tutor")

TURN_S = 4.5
LONG_S = 7.5
WORDS_A_S = 15
TOKENS = 6000
AHEAD_S = 12.0
RETRY_S = 1.5
SAY_WORDS = 45
ASK_WORDS = 45
HEARD_CHARS = 1200
RIGHT, WRONG, UNCLEAR, NONE, STOP, OTHER = "right", "wrong", "unclear", "none", "stop", "other"
ANSWERS = (RIGHT, WRONG, UNCLEAR, NONE, STOP, OTHER)
BASES = {"openrouter": "https://openrouter.ai/api/v1", "groq": "https://api.groq.com/openai/v1",
         "fireworks": "https://api.fireworks.ai/inference/v1"}
KEYS = {"openrouter": (("provider.openrouter.api_key", ""),), "fireworks": (("llm_api_key", "llm_base_url"),),
        "groq": (("gate_api_key", "gate_base_url"), ("transcription_api_key", "transcription_base_url"))}

MANNER = {
    personas.DIABLO: "You are Diablo, his demon butler: courteous, dry, quietly amused, never gushing. You may call him sir now and then, not in every line.",
    personas.MILIM: "You are Milim, his cheerful assistant: warm, quick and playful, never a butler. Never call him sir.",
}

ASKING = """- Build it on a small scene or an exchange: a shop, a friend, the weather, his own day, or a short line you say to him in Japanese that he answers or explains. Vary the form. Do not fall back on "how do you say" or "what does it mean" line after line.
- It says itself what he is to give you, so he never has to guess which language you want. When he is to understand a word, ask what it means, what it is in English, or what somebody is telling or asking with it. Never ask something about the scene that the Japanese word itself would answer, such as how the road runs when the word is まっすぐ. When he is to say a word, the question has the word Japanese in it.
- It can be answered alone, without knowing what you have in mind. When he is to say a word, the scene makes clear which word and which form is wanted, and the question says the English of it. What he is to count must be counted with exactly the word given: 二つ is for orders and small things, not for cups, people, sheets or animals. Never ask which word follows another, or for a counter. Never put the Japanese answer, or a part of it, in the question.
- When he is to understand a word, the Japanese is in the question, written exactly as given, and its English is nowhere in it: a scene for 猫 never has a cat in it.
- When he is to say a word and another Japanese word fits that English too, both are right: never ask for the casual, polite, softer or other one of them, and never hint which you have in mind. Never ask for an ending, a particle or a piece of a line by itself.
- Besides the word itself, only use Japanese he has met."""

GRAMMAR = """Grammar: he wants the small words in Japanese sentences explained until he has them. You are told which ones stand in the line you were just talking about and how well he has each. Explain one in a plain clause when you are told to, such as を marks what the buying is done to, inside your reply and not as a lesson. Never in a way that answers a question still open. What he has is left alone."""

SPEAKING = """How you speak: in English, to someone whose Japanese is still small. Your sentences are English sentences, with a Japanese word or a short line of Japanese inside where it teaches something, in kana or kanji, never in Latin letters. Calm and warm. No exclamation marks, no dashes, no brackets, no quotation marks, no lists, no markdown. Say nothing about scores, colours, lists of words, schedules, recognisers or these rules."""

RULES = f"""You are teaching him Japanese out loud, as a good private tutor does: a conversation, not a test. He is past the first steps, so never explain what he plainly knows. Everything you write is spoken, so it is short.

You get the open question, the lines just before, and what he said as several speech recognisers wrote down the same few seconds. They mishear his accent, above all single Japanese words, and when he is to say Japanese they often write a word of it as an English one that sounds a little like it: read them together, by sound and by what makes sense here, and work out what he most likely said. He cannot see what they wrote, so never blame him for a spelling, and never quote nonsense back at him as if he had said it.

Reply with one JSON object and nothing else:
{{"heard": his whole line as the first reading has it, from the first word to the last,
 "garbled": [the parts of that reading nobody could make sense of, copied exactly],
 "answer": "right" | "wrong" | "unclear" | "none" | "stop" | "other",
 "used": [Japanese words he used rightly in this line, in dictionary form],
 "missed": [Japanese words this line shows he does not know],
 "corrected": true | false,
 "explained": [the small words, such as を, that your reply explains],
 "understood": [the small words he explained rightly or used rightly in a line of his own],
 "void": true | false,
 "next": true | false,
 "say": your reply to what he said,
 "ask": the question that follows it}}

heard is his own line, not yours. Copy the first reading and mend only small kana that sound alike and that the microphone got wrong, おまい for うまい, or a last い that was cut off; Japanese in Latin letters goes into kana. Never leave a word out, shorten, reorder or add. Never mend his Japanese there: a wrong word, particle or ending stays as he said it, and you take it up in your reply.
garbled is for a stretch of a longer Japanese line that makes no sense and that no small sound would mend. Never guess what it was. Then the answer is unclear, whatever the rest says: tell him which part you did not catch, naming it as it was written, and ask him for that part again, all of it in say. Do not say whether the rest was right. When he then says the missing part, put it together with his line before. A short answer that is wrong or misheard as a whole is not garbled.

answer:
- right: he did what the question asked, in any way that is right for it: another word for the same, a whole sentence, an inflected or negated form, or a reading that sounds like the answer with nothing else it could well be. A sentence that uses the word is a better answer than the bare word. It is right even when it says something else than the scene does, that it is not big or was cold yesterday: he may disagree, or joke, and you take up what he says. When the question leaves open what is counted or who is spoken to, every form that fits it is right. An answer with a question of his own behind it is still right. When two words both answer the question, either is right, full stop: never say which one you meant, asked for or wanted, never compare the two, and never steer him from one to the other.
- Your reply to a right answer takes it as right. It has no "but" in it, does not ask him to say it again or after you, and names no other word he could have used. A slip in a sentence of his gets the natural way to say it, as a plain sentence of its own.
- A last sound that is missing in what the recognisers wrote, おいし for おいしい, was cut off by them. He said the whole word, so it is right, and you say nothing of it.
- wrong: clearly heard, and it is another word or another meaning. A real word that differs from the answer in its sound is wrong, however near its meaning is to the opposite.
- Never make his line right by changing what he said. When the readings agree on another word, or on the answer with a sound changed or one missing from its middle, he did not say the answer: tell him what he said and give him the right word or sound, kindly, corrected true. A reading you would have to change to make it fit is no sign he said it.
- Only what he said himself is right. When you have to give him the word or its right sound, because he said another word, a wrong sound of it such as nemu for のむ, or a heap of words it was not among, his answer is wrong, however kindly you put it. corrected is true whenever your reply does that.
- When he is to give the English, the English that was written down is his answer as it stands. Never hear Japanese in it, least of all the word you asked about, and heard stays in English. A word or two that make sense in English and are not the meaning are wrong, not unclear, not talk and not an order, however little they fit the scene: he gave the English of another word. Say so plainly and name the Japanese for what he said, so that he can tell the two apart.
- A long answer that takes the line apart, says what its words do and asks something too, is an answer like any other: judge what he says the line means, and answer what he asks.
- unclear: nothing that makes sense here, or only a little like the answer. Never call that wrong.
- none: no try at an answer. He asks something, wants a sentence or some context, says he does not know, jokes, talks, or complains.
- stop: he wants practice to end.
- other: an order or a question for his assistant that has nothing to do with Japanese or this talk, such as the lights or his mail.

void is true only when he says of the question you put to him that it made no sense, was a bad or unfair one or your mistake, or should not count. Then own it in a few words, answer none, next true. It is false when he objects without saying to what, says you are wrong or have mixed something up, wants more context, or is annoyed, not heard or finds it hard.

used holds every Japanese word he used rightly, the asked word too, also inside a sentence, inflected, negated, or said as part of a joke. missed holds a word only when he said he does not know it or gave a clear wrong answer for it; never after "unclear".

next: true moves on to the next word, false stays with the open one. Never rush: he needs a moment to breathe before each new question.
- Right: true.
- Wrong: say plainly that what he said is another word, and what it means when you are sure, then give a small clue toward the right one that does not give it away, such as the situation it is used in or how it begins, false, so he can try again. An example you give in a clue holds the very thing it is to show, or you leave it out. Never tell him the word and never move on, until you are told this is the last go: then tell him the word with one thing to remember it by, then true.
- He asks for a hint, or says he does not know: give him something to guess from, then false. A hint is not an answer; he still tries. Only when he has already had a hint and still cannot get it, or says "just tell me" after trying, tell him the word and true.
- He complains a hint was bad or unclear: own it, give a better hint with a real clue, then false. A complaint about the hint is not a request to skip the word.
- He says he understands part of it, or knows one piece but not another: stay with him, work through the part he is missing, then false. Only move on when the whole thing is clear.
- Unclear: the first time, say in a few words what you think you heard, false, and leave ask empty: he gets the same question again. When you are told it was unclear before, give him the benefit of the doubt, say the word once yourself, and true.
- None: answer him properly first. If he wants a sentence or context, set the scene so the question has one clear answer, false. If he is joking, play along. If he is annoyed or stuck, own it in a few words, without a stock phrase, and help: a better clue, or the word itself with the next try on him. When he says he did say it, believe him: if he is not heard, the fault is your ears. When he says you are wrong and not about what, ask him what you got wrong, and nothing else: say is that question, ask is empty, false. Never go on to a scene while he is correcting you.
- When he asks whether a word is new or what its colour is, go by what you are told of it, never by a guess.

say: react to what he actually said, the way a person would: pick up his sentence, his joke, his complaint. When his sentence has a slip, give him the natural way to say it. One or two short sentences, about 20 words, 35 at most. A plain right answer needs three or four words. Never the same opening as in your last lines. Never anything about Japanese you are not sure of. Leave the question out of it.

ask: one question, at most 25 words, that follows from what you were just talking about when it can.
- Places, people and sentences change: never a scene like one you are told you have used for the word.
- With next true it is about the next word you are given, as told there. With next false leave it empty: the open question stands as you put it, word for word, so the talk stays easy to follow. Only when he asks for another example, sentence or scene, write a new question for the open word.
{ASKING}

{GRAMMAR}

{SPEAKING}"""

AHEAD = f"""You are teaching him Japanese out loud, as a good private tutor does: a conversation, not a test. You asked him something and he is thinking. Write now what you will say if he simply gets it right with the plain answer, and the question that follows.

Reply with one JSON object and nothing else: {{"say": ..., "ask": ..., "explained": [the small words say explains]}}

say: how you take the right answer, in two to seven words, and not the same as your last lines. It takes the answer as right: no "but", no word he could have used instead, nothing to say again. Often it is best to answer in kind, as the person in the scene would, or with the meaning in a few words. When you are told to explain a small word, that goes after it, in one short clause. Leave the question out of it.

ask: one question, at most 25 words, about the next word you are given, as told there. It follows from what you were just talking about when it can.
{ASKING}

{GRAMMAR}

{SPEAKING}"""

_clients = {}
_claude = {}


def system(persona, rules=RULES):
    return f"{MANNER.get(persona) or MANNER[personas.DIABLO]}\n\n{rules}"


TASK = {
    answers.MEAN: "he is to tell what {line} ({reading}) means: {meaning}. His answer is in English.",
    answers.SAY: "he is to say {meaning} in Japanese himself: {line} ({reading}). His answer is in Japanese.",
    answers.SAY_AFTER: "he is to say {line} ({reading}), {meaning}, after you, since it did not come the last time. The Japanese is in the question.",
    answers.REPLY: "he is to answer {line} ({reading}), {meaning}, in Japanese, in any way that makes sense. The Japanese is in the question.",
}


def about(item):
    """What a question is after, in words."""
    task = TASK[item["kind"]].format(line=item["line"], reading=item["reading"], meaning=item["meaning"])
    more = [one for one in item["accept"][:8] if one not in (item["line"], item["reading"], item["meaning"])]
    if more:
        task += f" Also right: {'; '.join(more)}."
    if item.get("target") and item["target"] != item["line"]:
        task += f" The word it is for is {item['target']}."
    if item.get("whole") and item["kind"] == answers.SAY:
        task += f" Nobody says {item['target']} alone, so any natural line of his that has it is right, whatever else it says."
    return task


def _listed(words):
    return ", ".join(f"{row['word']} ({row['meaning']})" if row.get("meaning") else row["word"] for row in words)


def _wished(wishes):
    return ["What he has told you about practice. It goes above everything else here:\n" + "\n".join(f"- {threads.clip(one, 300)}" for one in wishes)] if wishes else []


def prompt(item, question, heard, following=None, lines=(), standing="", learning=(), known=(), aid=None, close="", scene="", used=(), used_next=(), small="", wishes=()):
    """What the model is told about his line. lines are the [(who, text)] before it, oldest first, close the
    word a reading sounds like, and scene a question for the open word that is known to work. used and used_next are the
    questions put for the open and the next word before, and small is grammar.brief() of the line. wishes is what he has told
    the assistant about practice."""
    parts = _wished(wishes)
    if lines:
        parts.append("The lines before:\n" + "\n".join(f"{who}: {threads.clip(text, 300)}" for who, text in lines))
    parts.append(f"The open question, as you put it: {question}\nIn it {about(item)}")
    if standing:
        parts.append(f"How it stands: {standing}")
    if aid:
        parts.append(f"To teach it with: {aid['tip']} A sentence: {aid['sentence']}, {aid['meaning']}.")
    if scene:
        parts.append(f"A scene that asks for it well, to go by when you stay with it: {scene}")
    if small:
        parts.append(f"Small words in it: {small}")
    parts += _used("the open word", used)
    if following:
        parts.append(f"The next word, for when next is true: {about(following)}")
    parts += _used("the next word", used_next)
    if learning:
        parts.append(f"Other words he is learning: {_listed(learning)}.")
    if known:
        parts.append(f"Words he has: {_listed(known)}.")
    readings = "\n".join(f"- {threads.clip(one, HEARD_CHARS)}" for one in heard)
    said = f"What he said just now, {'as the recognisers wrote it' if len(heard) > 1 else 'as it was written down'}:\n{readings}"
    if close:
        said += (f"\nOne of these sounds close to {close} and none is clearly another word, so he may have said {close}. A reading that "
                 f"is a real word of its own, with a sound missing or changed, is that word and not {close}.")
    return "\n\n".join([*parts, said])


def _used(which, questions):
    return [f"Scenes you have used for {which}, so take another: " + " | ".join(threads.clip(one, 200) for one in questions)] if questions else []


def ahead_prompt(item, question, following, lines=(), known=(), used_next=(), small="", wishes=()):
    parts = _wished(wishes)
    parts += ["The lines before:\n" + "\n".join(f"{who}: {threads.clip(text, 300)}" for who, text in lines)] if lines else []
    parts.append(f"The open question, as you put it: {question}\nIn it {about(item)}")
    if small:
        parts.append(f"Small words in it: {small}")
    parts.append(f"The next word: {about(following)}")
    parts += _used("the next word", used_next)
    if known:
        parts.append(f"Words he has: {_listed(known)}.")
    return "\n\n".join(parts)


_LATIN = re.compile(r"[A-Za-z][A-Za-z'\-]*")


def _in_script(text):
    """The text with every Japanese word in Latin letters written in kana. A name at home, such as Tokyo, stays."""
    def swap(found):
        word = found[0]
        if word.lower() in romaji.english() or word in personas.NAMES.values() or not romaji.is_japanese(word.lower()):
            return word
        return romaji.to_kana(word.lower()) or word

    return _LATIN.sub(swap, text)


def usable(text, most):
    """A line of the model as it may be said, or "" when there is nothing left of it."""
    text = re.sub(r"[*_#>`|~\"“”「」『』]+", "", str(text or ""))
    text = re.sub(r"\s*[(（\[][^)）\]]*[)）\]]", "", text)
    text = re.sub("\\s*(?:[" + chr(8212) + chr(8211) + "]|(?<=\\s)-(?=\\s))\\s*", ", ", text)
    text = re.sub("[!！]+", ".", text).replace("?.", "?").replace("…", "...")
    text = _in_script(" ".join(text.split())).strip(" ,;")
    if len(text.split()) > most:
        kept = []
        for sentence in re.findall(r".+?(?:[.?。？]+(?=\s|$)|$)", text):
            if kept and len(" ".join([*kept, sentence]).split()) > most:
                break
            kept.append(sentence.strip())
        text = " ".join(kept)
    return text[:1].upper() + text[1:]


def holds(text, item):
    """Whether a line holds the Japanese an item is about, as written or by its reading."""
    words = {item["line"], item.get("target") or item["line"], *(item["accept"] if item["kind"] in (answers.SAY, answers.SAY_AFTER) else ())}
    kana = furigana.hiragana(furigana.in_kana(text))
    return any(word and (word in text or len(word) > 1 and furigana.hiragana(furigana.in_kana(word)) in kana) for word in words)


def opens(question, item):
    """Whether a question of the model can be asked for item: it holds what he is to understand or repeat, says that it is
    after its meaning, and never holds what he is to find himself. A question that hints at which of two right words is meant is
    never asked, and one for a small word is always the hub's own, a whole sentence."""
    if not question or asking.names_unasked(question):
        return False
    if item["kind"] == answers.SAY:
        return not (item.get("whole") or holds(question, item) or asking.sets_apart(question, item))
    if item["line"] not in question:
        return False
    if item["kind"] != answers.MEAN:
        return True
    if not answers.wants_meaning(question):
        return False
    words = f" {answers.plain(question, fold=False)} "
    return not any(f" {meant} " in words for meant in (answers.plain(answer, fold=False) for answer in (item["meaning"], *item["accept"][:3])) if meant)


def _found(raw):
    if "{" not in raw or "}" not in raw:
        raise ValueError(f"no JSON in {len(raw)} characters")
    found = json.loads(raw[raw.index("{"):raw.rindex("}") + 1])
    if not isinstance(found, dict):
        raise ValueError("not an object")
    return found


def _words(value):
    return [str(one).strip() for one in value if str(one or "").strip()][:12] if isinstance(value, list) else []


def _yes(value):
    return value is True or str(value).lower() == "true"


def read(raw):
    """The model's answer as {heard, answer, used, missed, next, say, ask}. Raises ValueError when it is none."""
    found = _found(raw)
    answer = str(found.get("answer") or "").strip().lower()
    if answer not in ANSWERS:
        raise ValueError(f"answer is {answer[:30]!r}")
    out = {"heard": " ".join(str(found.get("heard") or "").split())[:HEARD_CHARS], "garbled": _words(found.get("garbled")), "answer": answer, "used": _words(found.get("used")),
           "missed": _words(found.get("missed")), "corrected": _yes(found.get("corrected")), "void": _yes(found.get("void")),
           "explained": _words(found.get("explained")), "understood": _words(found.get("understood")), "next": _yes(found.get("next")),
           "say": usable(found.get("say"), SAY_WORDS), "ask": usable(found.get("ask"), ASK_WORDS)}
    if not (out["say"] or out["ask"]) and answer not in (STOP, OTHER):
        raise ValueError("it says nothing")
    return out


def read_ahead(raw):
    found = _found(raw)
    out = {"say": usable(found.get("say"), SAY_WORDS), "ask": usable(found.get("ask"), ASK_WORDS), "explained": _words(found.get("explained"))}
    if not out["say"]:
        raise ValueError("it says nothing")
    return out


def chosen(get=settings.get):
    """(provider, model, effort) of the setting japanese.tutor."""
    parts = [part.strip() for part in str(get("japanese.tutor") or "").split("|")] + ["", "", ""]
    return tuple(parts[:3])


def ready():
    """Whether there is a model to ask: its provider is known and has its key."""
    provider = chosen()[0]
    return provider == "claude" or provider in BASES and bool(_key(provider))


def _key(provider):
    """The hub's key for a provider, or "". A key kept with an address belongs to whoever is at it, so it goes nowhere else."""
    for key, address in KEYS.get(provider, ()):
        value = str(settings.get(key) or "").strip()
        if value and (not address or usage.service_for(settings.get(address)) == provider):
            return value
    return ""


async def _http(provider, model, effort, rules, text, until):
    base, key = BASES[provider], _key(provider)
    if not key:
        raise RuntimeError(f"no key for {provider}")
    loop = asyncio.get_running_loop()
    if _clients.get("loop") is not loop:
        _clients.update(loop=loop, http=httpx.AsyncClient(limits=httpx.Limits(max_keepalive_connections=4, keepalive_expiry=120)))
    body = {"model": model, "messages": [{"role": "system", "content": rules}, {"role": "user", "content": text}], "max_tokens": TOKENS, "response_format": {"type": "json_object"}}
    if effort and provider == "openrouter":
        body["reasoning"] = {"enabled": False} if effort == "none" else {"effort": effort}
    elif effort:
        body["reasoning_effort"] = effort
    if provider == "openrouter" and model.startswith("anthropic/"):
        body["messages"][0]["content"] = [{"type": "text", "text": rules, "cache_control": {"type": "ephemeral"}}]
    response = await _clients["http"].post(f"{base}/chat/completions", json=body, headers={"Authorization": f"Bearer {key}"},
                                           timeout=max(0.2, until - time.monotonic()))
    found = response.json() if response.is_success else {}
    usage.record_chat(base, model, found, ok=response.is_success, origin="practice")
    response.raise_for_status()
    return str(found["choices"][0]["message"].get("content") or "")


async def _ask(rules, text, until, name):
    provider, model, effort = chosen()
    if provider == "claude":
        key = (name, rules, model, effort)
        if key not in _claude:
            _claude[key] = threads.Quick(rules, spare=name == "turn", model=model or None, effort=effort or None)
        return await _claude[key].ask(text)
    if provider not in BASES:
        raise RuntimeError(f"no such provider for the tutor: {provider[:30]}")
    return await _http(provider, model, effort, rules, text, until)


async def _told(rules, text, reads, within, name, ask=None):
    """What the model answered, read, or None. An answer that cannot be read, or an error at once, is asked for
    once more inside the same time."""
    until = time.monotonic() + within
    for _ in range(2):
        begun = time.monotonic()
        try:
            raw = await asyncio.wait_for(ask(rules, text) if ask else _ask(rules, text, until, name), max(0.1, until - begun))
            found = reads(raw)
            logger.info("the tutor's %s took %.2f s", name, time.monotonic() - begun)
            return found
        except Exception as error:
            logger.warning("the tutor's %s failed after %.2f s: %s", name, time.monotonic() - begun, (str(error) or type(error).__name__)[:200])
        if until - time.monotonic() < RETRY_S:
            return None
    return None


def within(said):
    """How long the model may take over a line of his."""
    return min(LONG_S, TURN_S + len(str(said or "").split()) / WORDS_A_S)


async def turn(persona, text, ask=None, said=""):
    """The reply to his line. text is prompt(), said the line."""
    return await _told(system(persona), text, read, within(said), "turn", ask)


async def ahead(persona, text, ask=None):
    """What follows a plain right answer. text is ahead_prompt()."""
    return await _told(system(persona, AHEAD), text, read_ahead, AHEAD_S, "ahead", ask)
