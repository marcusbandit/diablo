"""What his answer to a practice line is, worked out on the spot with no model call.

A spoken answer comes through speech to text, so it is read loosely where that is safe. In English
that is case and punctuation, the words around an answer ("I think it means ..."), articles, plurals,
contractions and words that sound the same (weather, whether). A short line is a guess
(guesswork()), never an order, and only a line that says practice should end does end it, so "stop
it" or "that is it" is an answer. Speech to text writes coach mode as code mode, couch mode and the like, so
such a line ends practice too, with other words around it or not (ends()). English that has the sound of an
accepted answer without being it, "ready" for "right", is CLOSE: more likely misheard than wrong, so it is asked
again. In Japanese it is the sound: kanji,
kana and romaji are compared by their reading, so 駅, えき and eki are one answer, and a reading that is
only a little off counts as close, never as a miss, since the ears mishear more than he misspeaks.

judge() reads an answer by the kind of question that is open. Asked what a line means, he may say the
line to himself first: a repeat of it, a piece of it or a fragment of Japanese gives ECHO, a filler
alone gives HUM, and a meaning after it is judged alone. Asked to say something in Japanese, his
Japanese is the answer. A question he puts after an answer (asked()) does not spoil the answer. Where he was
asked whether he knows the word (if_known), a yes alone gives KNOWS, and a yes or no in front of a meaning is
taken off it. What it cannot settle it calls UNSURE and Jev or Opus decides
(hub/parts/practice/practice.py). The ears use the same functions to end his turn the moment a clear answer is in
(voice/practice.py), so both sides always agree.
"""

import difflib
import re
import unicodedata
from functools import lru_cache

from . import furigana, romaji
from .lang import ja

RIGHT, CLOSE, UNSURE, ECHO = "right", "close", "unsure", "echo"
GIVE_UP, REPEAT, STOP, WAIT, HINT, HUM = "give up", "repeat", "stop", "wait", "hint", "hum"
KNOWS, TELL, SENTENCE = "knows", "tell", "sentence"
MEAN, SAY_AFTER, SAY, REPLY = "mean", "repeat", "say", "answer"
SPEAKING = (SAY_AFTER, SAY, REPLY)

SETTLED = (RIGHT, GIVE_UP, REPEAT, STOP, HINT, SENTENCE)
CLOSE_S, UNSURE_S, ECHO_S, THINKING_S = 0.9, 1.5, 3.0, 9.0
FUZZY_CHARS = 7
FUZZY_RATIO = 0.9
MAX_WORDS = 14
ECHO_LATIN = 0.68
ECHO_SCRIPT = 0.5
ECHO_WORDS = 8
TINY_SOUND = 2
LONG_WORD = 5
NEAR_SOUND = 0.75
COUNTED = ("ひとつ", "ふたつ", "みっつ", "よっつ", "いつつ", "むっつ", "ななつ", "やっつ", "ここのつ", "いち", "さん", "よん", "ろく", "なな", "はち", "きゅう", "じゅう",
           *(f"{number}つ" for number in "一二三四五六七八九"))
NUMBERS = {"一": "いち", "二": "に", "三": "さん", "四": "よん", "五": "ご", "六": "ろく", "七": "なな", "八": "はち", "九": "きゅう"}
CLOSE_SOUND = 0.6
CLOSE_MORAE = 3
CLIP_MORAE = 3
FAR_SOUND = 0.45
LONG_SOUND = 8
LONG_RIGHT = 0.89
_POLITE = ("des", "desu", "ne", "yo")
_VERB_END = ("mas", "des")
PHRASE_WORDS = 3

_SOUNDS = {
    "whether": "weather", "wether": "weather", "mourning": "morning", "knight": "night", "nite": "night",
    "bye-bye": "bye bye", "by": "bye", "buy": "bye", "sea": "see", "hear": "here", "their": "there",
    "eight": "ate", "won": "one", "tee": "tea", "t": "tea", "wear": "where", "ware": "where", "knew": "new",
    "know": "no", "reign": "rain", "rein": "rain", "meet": "meat", "flour": "flower", "our": "hour",
    "grate": "great", "yea": "yeah", "ya": "yeah", "ok": "okay", "alright": "all right", "goodnight": "good night",
    "goodmorning": "good morning", "thankyou": "thank you", "goodbye": "good bye", "colour": "color",
    "favourite": "favorite", "delicous": "delicious", "wow": "wow", "thx": "thanks", "steak": "stake",
}
_SHORT = {
    "i'm": "i am", "it's": "it is", "that's": "that is", "what's": "what is", "where's": "where is", "who's": "who is",
    "i'll": "i will", "you're": "you are", "we're": "we are", "let's": "let us", "don't": "do not", "doesn't": "does not",
    "isn't": "is not", "can't": "can not", "cannot": "can not", "i'd": "i would", "i've": "i have", "they're": "they are",
    "there's": "there is", "how's": "how is", "won't": "will not", "didn't": "did not",
}
_LEAD = re.compile(
    r"^(?:(?:um+|uh+|er+|erm|hm+|mm+|ah+|oh|well|so|like|okay so|and|then|maybe|perhaps|probably|possibly|actually|just|"
    r"that one(?: is)?|this one(?: is)?|the answer is|my answer is|i would say|i want to say|i am going to say|i am guessing|"
    r"i am pretty sure|i am sure|i guess|i think|i believe|"
    r"(?:it|that|this|the word|which) (?:means|meant|is|was|would be|has to be|must be|should be|could be|might be)|"
    r"(?:it|that) is like|means|you (?:just )?said|you are saying|something like|is (?:it|that)|is (?:it|that) like|"
    r"does (?:it|that) mean|it)\b\s*)+"
)
_UM = re.compile(r"^(?:u+[hm]+|e+r+m?|h+m+|m+h*m*|o+h+|a+h+)$")
_TAIL = re.compile(
    r"(?:\s+(?:i think|i guess|i believe|i suppose|maybe|perhaps|probably|right|correct|or something|something like that|"
    r"is that (?:right|it|correct)|in english|of course|please|diablo|milim|sir|is it not|for sure|obviously|is it))+$"
)
_ARTICLES = re.compile(r"\b(?:a|an|the|some|very)\b\s*")
_STOP = re.compile(
    r"^(?:(?:ok(?:ay)?|all right|right|no|please|well|let us|can we|could we|can i|could i|may i|we can|i want to|i would like to|you can) )*"
    r"(?:(?:stop|quit)(?: (?:now|here|there|please|for now|for today))*"
    r"|(?:stop|end|quit|finish|pause|turn off|switch off)(?: (?:it|this|that|the|our|my))*"
    r"(?: (?:japanese|language|coach|coaching|practice|practise|practicing|practising|session|lesson|training|mode|lessons))+"
    r"(?: (?:off|now|here|please|for now|for today))*"
    r"|(?:leave|close|exit) (?:(?:the|this|our|my|japanese|language) )*(?:coach|coaching|practice|practise|session|lesson|training|mode)(?: mode)?"
    r"|(?:coach|coaching|language|practice|japanese)(?: (?:coach|mode|session|practice))* off"
    r"|(?:that is|that will be|that was) (?:enough|all)(?: (?:for now|for today|thanks|thank you|now|japanese|practice))*"
    r"|enough(?: (?:for now|for today|japanese|practice|now))+|i am done(?: (?:for now|for today|now|practicing|practising))*"
    r"|we are done(?: (?:for now|for today|now))*|no more(?: (?:japanese|practice|words|for now|for today))+"
    r"|(?:that is|that will be) it (?:for now|for today)|let us call it a day|let us wrap (?:it )?up"
    r"|shut up|stop talking)"
    r"(?: (?:please|thanks|thank you|now|diablo|milim|sir))*$"
)
_COACH_MODE = (r"(?:(?:coach(?:ed|es|ing)?|couch|code[ds]?|coats?|coast|cold|coal|core|cord|cope|court|coke|crouch|roach|poach|goat|ghost) ?"
               r"(?:modes?|mood|mold|mould|mowed|moat|mod|moe?|more))")
_NAMES_IT = re.compile(rf"\b{_COACH_MODE}\b")
_ENDS = re.compile(
    rf"\b(?:end|stop|quit|finish|exit|leave|close|pause|disable|(?:turn|switch|shut) off|shut down)(?: (?:it|this|that|the|our|my|with|japanese|language))* "
    rf"(?:{_COACH_MODE}|coach(?:ing)?)\b"
    rf"|\b(?:{_COACH_MODE}|coach(?:ing)?)(?: (?:please|now|just|is|to|should|can))* (?:end(?:ed|ing|s)?|stop(?:ped|s)?|off|over|quit|finish(?:ed)?|done|exit|closed?)\b"
    rf"|\b{_COACH_MODE} (?:and|ant|an|hand|send|in|n)$|^(?:and|ant|an|hand|send|in)(?: the)? {_COACH_MODE}$"
)
_ENDS_PRACTICE = re.compile(
    r"\b(?:end|stop|quit|finish|exit|leave|close|pause|(?:turn|switch|shut) off)(?: (?:it|this|that|the|our|my|with|japanese|language))* "
    r"(?:practi[cs](?:e|ing)|session|lesson|training)\b"
)
_ANOTHER_MATTER = re.compile(
    r"\b(?:remind(?:er)?|timer|alarm|tell|text|message|e?mail|send|call|calendar|schedule|add|note|list|tomorrow|tonight|yesterday|later|"
    r"morning|evening|week|at|after|what|how|when|why|where|who|which)\b")
_NOT_ENDING = re.compile(r"\b(?:do not|never|not|why|how|when|what time|what happens|before|until|if|whether|did|remind me)"
                         r"(?: (?:you|we|i|to|want|do|does|did|can|could|should|will|would|the|my))* $")
_SENTENCE = re.compile(
    r"^(?:(?:i|we|you|me|us|it|this|that|one|a|an|the|and|but|so|oh|okay|ok|um+|uh+|well|no|yes|please|just|also|maybe|now|then|first|again|"
    r"can|could|would|will|may|do|be|is|are|there|have|has|not|know|sure|idea|like|want|need|to|let|give|tell|say|said|hear|show|get|use|used|using|"
    r"put|make|read|another|more|other|some|any|short|different|new|japanese|example|sample|word|for|in|of|with|how|what|about|sorry) )*"
    r"(?:(?:use|put|say) (?:\w+ ){1,4}in (?:a|an|another) (?:\w+ )?)?(?:sentences?|examples?|context)"
    r"(?: (?:please|me|how|to|use|used|would|do|i|is|with|for|of|in|using|it|this|that|the|word|one|again|first|now|then|too|instead|japanese|sentence|thanks|thank|you|sir|diablo|milim))*$"
)
_GIVE_UP = re.compile(
    r"^(?:(?:um+|uh+|hm+|well|no|nope|nah|oh|sorry|okay) )*(?:(?:i )?(?:really |still )?(?:do not|dunno|did not) ?(?:know|remember|get it|get that|"
    r"have a clue|recall)?(?: (?:that|this)(?: one)?| it| what (?:that |it |this )?(?:is|means?))?(?: yet| either| sorry)?|no idea|no clue|not sure|i am not sure|"
    r"i have no (?:idea|clue)|i do not think so|not really|not yet|never heard (?:it|that|of it|of that)|nope|nah|"
    r"pass|skip(?: (?:it|this|that)(?: one)?)?|next(?: (?:one|word|please))?|i give up|give up|tell me(?: the answer)?|"
    r"what (?:is|was) (?:it|the answer)|what does (?:it|that) mean|i forgot(?: (?:it|that)(?: one)?)?|you tell me|no)$"
)
_TELL = re.compile(
    r"^(?:(?:um+|uh+|hm+|well|no|nope|nah|oh|sorry|okay|yes|please|just|can you|could you|will you|i do not know|no idea|not sure|i want you to) )*"
    r"(?:(?:please |just )?tell me(?: (?:the answer|it|what (?:it|that|this) (?:is|means)))?|you tell me|pass|"
    r"skip(?: (?:it|this|that)(?: one)?)?|next(?: (?:one|word))?|i give up|give up|"
    r"what (?:is|was) (?:it|the answer)|what does (?:it|that|this) mean|"
    r"(?:i )?(?:do not|would not|can not) (?:want to |like to )?(?:guess|try)|no guess(?:es)?)(?: please)?$"
)
_KNOWS = re.compile(
    r"^(?:(?:um+|uh+|oh|well|hm+|ah+) )*(?:(?:yes|yeah|yep|yup|sure|of course|okay|all right|definitely|i (?:think )?(?:i )?(?:do|know)"
    r"(?: (?:it|that|this|that one|this one|what (?:it|that|this) (?:is|means)))?|i think so|i believe so|maybe|"
    r"(?:i will|i can|let me) (?:try|guess)) ?)+$"
)
_MANNERS = re.compile(r"^(?:sorry|sir|diablo|milim|please|really|actually)(?: (?:sorry|sir|diablo|milim))*$")
_OPENING = re.compile(
    r"^\W*(?:(?:um+|uh+|oh|well|hm+)\W+)*(?:(yes|yeah|yep|yup|sure|i do|i know (?:it|that|this)(?: one)?|i think so|maybe)|"
    r"no idea|no|nope|nah|not really|not sure|i'?m not sure|i (?:don'?t|do not)(?: know)?(?: (?:it|that|this)(?: one)?)?)\b[\s,.;:!?、。]+(?:(?:but|and)\s+)?", re.I)
_REPEAT = re.compile(
    r"^(?:(?:sorry|um+|uh+|wait|oh|please|can you|could you|will you|would you|hm+|okay) )*"
    r"(?:(?:say|play|repeat|read|do|hear)(?: (?:it|that|this|the word|the line|that one|me))?(?: (?:again|once more|one more time|slower|slowly|more slowly))*"
    r"|(?:once|one) more(?: time)?|again|what(?: did you say| was that| was it)?|pardon|come again|slower|more slowly|huh|"
    r"i did not (?:hear|catch)(?: (?:it|that|you))?|sorry)(?: (?:please|again))*$"
)
_SLOWER = re.compile(r"^(?:(?:sorry|um+|uh+|please|can you|could you|will you|would you|and|okay|now|once more|again) )*"
                     r"(?:(?:say|play|repeat|read|do|hear)(?: (?:it|that|this|them|the (?:word|line|example|sentence)|that (?:one|word|line|example|sentence)))?(?: (?:again|once more))* )?"
                     r"(?:(?:a )?(?:bit|little|lot|much) )?(?:slower|slowly|more slowly)(?: (?:please|again|this time))*$")
_SLOWER_SAID = ("ゆっくり", "もっとゆっくり", "ゆっくりおねがいします", "もっとゆっくりおねがいします")
_WAIT = re.compile(
    r"^(?:(?:um+|uh+|hm+|well|okay|oh) )*(?:let me think(?: about (?:it|that))?|wait(?: (?:a )?(?:second|moment|minute|sec))?|hold on|hang on|"
    r"(?:a|one|just a|give me a|give me one) (?:second|moment|minute|sec)|(?:i am )?(?:still )?thinking|i know this(?: one)?|i know that one)$"
)


_ASKS = re.compile(r"^(?:(?:and|also|but|so|oh|wait|um+|uh+|okay|then|by the way|actually|just) )*"
                   r"(?:is|are|was|were|does|do|did|can|could|would|should|shall|what|which|why|how|who|where|when)\b")
_GUESS = re.compile(r"^(?:(?:and|also|but|so|oh|wait|or|okay|then) )*(?:is|was|could|would|does) (?:it|that|this)(?: be| mean| like)*(?: \w+){0,2}$")
_TAG = re.compile(r"^(?:(?:is|was) (?:it|that|this) (?:right|correct|it|okay|good|not)|(?:is|was|does|do|are|did) (?:not )?(?:it|that|he|she|you|they)(?: not)?|"
                  r"did i (?:say|get) (?:it|that)(?: right)?)$")
_HESITATES = re.compile("^(?:(?:えー?っ?と|ええと|あのー?|うーん)[、。,.\\s]*)+")
_FILLERS = re.compile(r"^(?:\W*\b(?:um+|uh+|er+m?|hm+|oh|ah+|okay|ok|so)\b\W*)+", re.I)
_QUESTION = re.compile(r"^(?:(?:and|also|but|so|oh|wait|okay) )*(?:is|does|did|can|could|would|should|what|which|why|how|who|where|when)\b")
_ORDER = re.compile(r"^(?:(?:and|also|oh|okay|now|then|please) )*(?:turn|switch|set|open|close|play|pause|start|remind|tell|call|send|add|"
                    r"show|put|check|read|stop|end)\b")
_NOT_THAT = re.compile(r"\W*(?:or|no|not|means?)\b", re.I)
_TOLD = re.compile(r"^(?:(?:but|and|well|oh|no|yes|yeah) )*i (?:just |already |did )*(?:say|said)\b")
_ASIDE_WORDS = 3
_GUESS_WORDS = 2
_GUESS_CHARS = 6
_ABOUT_WORD = re.compile(r"\b(?:what|which|why|how|kanji|mean|means|meaning|word|japanese|english|say|spell|pronounce|read|explain|"
                         r"polite|formal|casual|informal|rude|slang|example|grammar|particle|verb|noun|adjective)\b|意味|いみ|どういう|英語|えいご")
_SAYS_IT = re.compile(
    r"^(?:(?:um+|uh+|oh|well|so|okay|and|but|no|wait) )*"
    r"(?:(?:shall|should|must|do|did|can|could|may|am) (?:i|you want me to)(?: (?:have|need) to)?|(?:you )?want me to|"
    r"what (?:do you|should i|am i)(?: (?:want|supposed|meant))?(?: me)?(?: to)?|"
    r"i (?:just |already )?(?:did )?)\s*(?:say|said|saying|repeat|repeated|pronounce|read)(?: (?:it|that|this|the word))?"
    r"(?: (?:again|once more|right|correctly|out loud|after you|now|just now|already|in japanese|many times|ten times))*$"
)
_NOT_KNOWN = re.compile(r"\b(?:(?:do|did|can) not (?:know|remember|recall)|no (?:idea|clue)|i forgot|i have forgotten|not sure|give up|tell me the answer)\b")
_HINT = re.compile(r"^(?:(?:can|could|may) (?:i|you) (?:have|get|give me) |give me |i (?:need|want) )?(?:a |another |the )?"
                   r"(?:hint|clue)(?: (?:please|peace))?$")
_IN_JAPANESE = (
    (GIVE_UP, ("わかりません", "わからない", "しりません", "しらない", "わすれました", "わすれた")),
    (REPEAT, ("もういちど", "もういちどおねがいします", "もういちどおねがい", "もういっかい")),
    (STOP, ("ストップ", "おわり", "おわります", "やめましょう", "やめます", "コーチモードおわり", "コーチモードエンド",
            "コードモードエンド", "コーチモードオフ", "コードモードオフ", "れんしゅうおわり")),
    (SENTENCE, ("れいぶん", "れいぶんをください", "れいぶんをおねがいします")),
    (WAIT, ("ちょっとまって", "ちょっとまってください", "まって", "まってください", "えっと")),
)
_DIGITS = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six", "7": "seven", "8": "eight",
           "9": "nine", "10": "ten", "100": "one hundred", "1000": "one thousand"}
_GLUE = frozenset("です だ ます ね よ か な は が を に の も と で さ わ とても あの えっと うん はい".split())
SCRIPT = ja.PROFILE.script
INVENTED = re.compile("ご視聴|ご清聴|チャンネル登録|次の動画|字幕|お会いしましょう")
SCRIPT_RUN = re.compile(f"{SCRIPT.pattern}+")
_OBJECTS = re.compile(
    r"^(?:(?:no|nope|wait|hey|hold on|but|well|okay|ok|um|uh|sorry) )*"
    r"(?:(?:that is|this is|you are|you were|it is|you got (?:that|it|me|this)) (?:just |totally |completely |all )?(?:wrong|not right|incorrect|not true)|"
    r"that is not (?:right|true|correct|it|what i (?:said|meant|asked|mean))|i (?:did not|never) (?:say|said|mean|meant) that|you (?:misheard|misunderstood)(?: me)?|"
    r"you are not (?:listening|hearing me)|you did not (?:listen|hear me|understand)(?: me)?)"
    r"(?: (?:no|listen|listen to me|at all|again|please|there|to me|look|man|milim|diablo|i said))*$")
_ASKED = r"(?:question|sentence|scene|example|one)"
_FAULTS = re.compile(
    rf"\b(?:that|this|the|your|which)(?: last| whole)? {_ASKED}(?: just| really| also)? (?:(?:made|makes|making) (?:absolutely |literally )?(?:no|zero)|(?:did|does) not (?:even |really )?make (?:any |much )?)(?: \w+)? ?sense\b(?! to me)|"
    rf"\b(?:that|(?:that|this|the) {_ASKED}) (?:is|was) (?:all )?(?:your|the coach s|the coach's|the question's) (?:own )?(?:mistake|fault|error)\b|"
    r"\b(?:that|this) (?:is|was) (?:such )?an? (?:\w+ )?(?:bad|broken|unfair|nonsense|nonsensical|terrible) question\b|"
    rf"\b(?:void|scrap|strike|throw out|discount|do not count|take back) (?:that|this|the)(?: last)? (?:{_ASKED}|miss)\b|"
    rf"\bthat(?: {_ASKED})? (?:should|does|must) not count\b")
_EXPLAINED = r"(?:the )?(?:grammar|particles?)"
_EXPLAINING = r"(?:explain\w*|tell\w*|teach\w*|go(?:ing)? (?:into|over)|talk\w*|break\w*)"
_GRAMMAR_OFF = re.compile(
    rf"\b(?<!do not )(?<!never )(?:stop|quit)\b(?: \w+){{0,4}}? {_EXPLAINED}\b|\b(?:no need to|do not(?! stop)|without)(?: \w+){{0,3}}? {_EXPLAINING}(?: \w+){{0,4}}? {_EXPLAINED}\b|"
    rf"^(?:(?:okay|ok|that is|please|and) )*(?:no more|enough)(?: (?:of|about|with))? {_EXPLAINED}\b")
_LASTING = r"\b(?:always|every time|each time|from now on|keep|until i|do not stop|never stop)\b"
_GRAMMAR_ON = re.compile(rf"^(?=.*{_LASTING})(?=.*\b{_EXPLAINING}\b)(?=.*\b{_EXPLAINED}\b)")
_WONDERS = re.compile(r"^(?:(?:and|so|but|okay|ok|wait|um|uh) )*(?:what|why|how|when|where|which|who|is|are|was|did|does|i (?:do not|never|still|always|cannot|forget|forgot|am))\b")
_MEANING_WANTED = re.compile(
    r"\b(?:means?|meaning|meant|english|translat\w+)\b|"
    r"\bwhat (?:am|is|are|was|were|did|does|do|might|could|would) (?:\w+ ){1,4}?(?:tell|ask|say|wish|warn|offer|want|complain|thank|greet|call|order|promis|announc|suggest|mention|describ|answer|reply)\w*\b", re.I)
_TOKEN = re.compile(f"[{ja.CHARS}]+|[a-z0-9'\\-]+")
_HUMMED = re.compile(r"^(?:u+[hmg]+|e+[hrm]+|a+h+|h+m+|m+h*m*|o+h+|e+to+|a+no+|u+n*|so|and|then|like|okay|ok|well|no wait|wait)$")


def plain(text, fold=True):
    """The words alone: lower case, contractions written out, and with fold, words that sound the same
    folded into one."""
    text = unicodedata.normalize("NFKC", str(text or "")).replace("’", "'").replace("‘", "'").lower()
    words = re.findall(r"[a-z0-9]+(?:'[a-z]+)?|-", text.replace("bye-bye", "bye bye"))
    out = []
    for word in words:
        if word == "-":
            continue
        word = _DIGITS.get(word, _SHORT.get(word, word))
        out.append(" ".join(_SOUNDS.get(part, part) for part in word.split()) if fold else word)
    return " ".join(out)


def stripped(text):
    """plain() without the words around an answer and without articles."""
    text = plain(text)
    for _ in range(3):
        before = text
        shorter = _LEAD.sub("", text).strip()
        text = shorter or text
        shorter = _TAIL.sub("", text).strip()
        text = shorter or text
        if text == before:
            break
    bare = " ".join(_ARTICLES.sub("", text).split())
    return bare or text


def _forms(text):
    """Each way an expected answer may come out once it is stripped."""
    return {form for form in (plain(text), stripped(text), " ".join(_ARTICLES.sub("", plain(text)).split())) if form}


def _single(word):
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def same(said, wanted):
    """Whether two plain phrases are one answer: the same words, a plural either way, or one longer word
    that speech to text spelled a little off. A word that begins another way is another word, so
    expensive is never inexpensive."""
    if said == wanted:
        return True
    mine, theirs = said.split(), wanted.split()
    if len(mine) != len(theirs):
        return "".join(mine) == "".join(theirs)
    off = [(a, b) for a, b in zip(mine, theirs) if _single(a) != _single(b)]
    if not off:
        return True
    if len(off) > 1:
        return False
    a, b = off[0]
    return min(len(a), len(b)) >= FUZZY_CHARS and a[:2] == b[:2] and difflib.SequenceMatcher(None, a, b).ratio() >= FUZZY_RATIO


_SPELLINGS = (("^kn", "n"), ("^wr", "r"), ("^wh", "w"), ("^j", "J"), ("tch|sh|ch|dge|j", "C"), ("g(?=e$)", "C"), ("gh", ""), ("ph", "f"), ("th", "t"),
              ("ck|q", "k"), ("c(?=[eiy])", "s"), ("c", "k"), ("x", "ks"), ("z", "s"))
_VOICED = str.maketrans("dbgv", "tpkf")


def _bones(text):
    """The sound English words keep when they are misheard: how they begin, and their consonants after that."""
    out = ""
    for word in re.findall("[a-z]+", text):
        for spelled, plainly in _SPELLINGS:
            word = re.sub(spelled, plainly, word)
        rest = word if out else word[1:]
        out += ("" if out else word[:1]) + re.sub("[aeiouhwy]", "", rest).translate(_VOICED)
    return re.sub(r"(.)\1+", r"\1", out)


def _one_off(said, wanted):
    """Whether one word of a phrase came out as another that begins alike: "care well soon" for get well soon."""
    mine, theirs = said.split(), wanted.split()
    off = [(a, b) for a, b in zip(mine, theirs) if a != b]
    if len(mine) != len(theirs) or len(mine) < PHRASE_WORDS or len(off) != 1 or off[0][0] in _meanings():
        return False
    first, second = (_bones(word)[:1].translate(_VOICED) for word in off[0])
    return bool(first) and first == second


def sounds_like(text, accepted):
    """Whether his English has the sound of an accepted answer, so speech to text may have misheard it. A
    word with one consonant has too little sound to tell, and what another practice word means is a guess
    in earnest: water is not weather."""
    said = stripped(text)
    heard = _bones(said)
    return len(heard) > 1 and said not in _meanings() and any(heard == _bones(form) or _one_off(said, form)
                                                              for answer in accepted or () for form in _forms(answer))


def matches(text, accepted):
    """Whether every answer in his line is an accepted one ("hello, or good afternoon" names two)."""
    wanted = set()
    for answer in accepted or []:
        wanted |= _forms(answer)
    if not wanted:
        return False
    whole = {plain(text), stripped(text)}
    if any(same(form, each) for form in whole if form for each in wanted):
        return True
    parts = [stripped(part) for part in re.split(r"[,;.!?/]+|\bor\b", str(text or "").lower().replace("’", "'"))]
    parts = [part for part in parts if part and not _filler(part)]
    return bool(parts) and all(any(same(part, each) for each in wanted) for part in parts)


def _filler(part):
    return not _LEAD.sub("", part).strip() or part in ("oh", "um", "uh", "well", "okay", "hm", "so")


_SPELLED = (("shi", "si"), ("chi", "ti"), ("tsu", "tu"), ("fu", "hu"), ("ji", "zi"), ("sh", "sy"), ("ch", "ty"),
            ("j", "zy"), ("dz", "z"), ("ph", "h"), ("c", "k"), ("q", "k"), ("l", "r"), ("v", "b"), ("w", "u"), ("x", "ks"),
            ("ha", "ua"))
_ENGLISH = frozenset("i i'm i'll i'd it it's is are was a an the to no not go going me my we you your he she they on in of and "
                     "or that that's this what what's do does don't so maybe like but for at can".split())


@lru_cache(maxsize=2048)
def sound(text):
    """The text as bare letters of how it sounds, whatever it was written in: the kanji by their
    reading, kana and romaji in one spelling, long vowels and doubled consonants cut short, and the
    endings desu and masu without the u nobody says."""
    text = unicodedata.normalize("NFKC", str(text or "")).lower()
    out = []
    for part in _TOKEN.findall(furigana.in_kana(text)):
        if SCRIPT.search(part):
            part = romaji.from_kana(re.sub("[ーっッ]", "", part)) or part
        part = re.sub("[^a-z\u3040-\u9fff]", "", part)
        for spelled, plainly in _SPELLED:
            part = part.replace(spelled, plainly)
        out.append(part)
    joined = re.sub(r"(.)\1+", r"\1", "".join(out))
    joined = re.sub(r"ou|oo", "o", joined)
    joined = re.sub(r"uo(?=$|[^aiueo])", "o", joined)
    return re.sub(r"(de|ma)su(?![aiueo])", r"\1s", joined)


def likeness(heard, line):
    """How much of what was heard is somewhere in the line, 0 to 1, both as sound()."""
    if not heard or not line:
        return 0.0
    if heard in line:
        return 1.0
    size = min(len(line), len(heard) + 1)
    best = 0.0
    for at in range(0, len(line) - size + 1):
        best = max(best, difflib.SequenceMatcher(None, heard, line[at:at + size], autojunk=False).ratio())
    return best


def _tokens(text):
    return _TOKEN.findall(unicodedata.normalize("NFKC", str(text or "")).replace("’", "'").lower())


def without_line(text, line, keep=()):
    """The words left once every repeat of the practice line, or of a part of it, is taken out of his
    words, however it was written down. keep holds English words that are never taken for Japanese, and
    nor are everyday ones: a guess at the meaning must not be called a repeat."""
    tokens = _tokens(text)
    wanted = sound(line)
    kept, at = [], 0
    while at < len(tokens):
        taken = 0
        for end in range(min(len(tokens), at + ECHO_WORDS), at, -1):
            part = tokens[at:end]
            script = bool(SCRIPT.search(part[0]))
            if any(word in keep or word in _ENGLISH or word in _common() or bool(SCRIPT.search(word)) != script for word in part):
                continue
            heard = sound(" ".join(part))
            if len(heard) < 2:
                continue
            if likeness(heard, wanted) >= (ECHO_SCRIPT if script else ECHO_LATIN):
                taken = end - at
                break
        if taken:
            at += taken
        else:
            kept.append(tokens[at])
            at += 1
    return " ".join(kept)


_SMALL = frozenset("no go me my i up you we he she us now low new on in out one two six ten eat see sea tea ear eye ice day "
                   "way far hi bye yes big".split())


def _a_word(word):
    """Whether a word that is short in sound is still one he could answer with ("egg", "3")."""
    return word in _SMALL or word.isdigit() or word.isascii() and len(word) > 2 and word not in _ENGLISH


def _nothing_said(words):
    """Whether what is left is only fillers and bits too small to be an answer."""
    left = [word for word in words.split() if not _HUMMED.match(word)]
    return not left or len(sound(" ".join(left))) <= TINY_SOUND and not any(map(_a_word, left))


def guesswork(text):
    """Whether a line is short enough that it can only be his answer: a word or two once the words
    around an answer are taken off, and no more Japanese than a word or a short phrase."""
    words = plain(text, fold=False)
    written = SCRIPT.findall(str(text or ""))
    return len(written) <= _GUESS_CHARS and len((_LEAD.sub("", words).strip() or words).split()) <= _GUESS_WORDS


def about(text):
    """Whether a line asks something about the word, the line or what he is to do."""
    return bool(_ABOUT_WORD.search(plain(text, fold=False)) or _ABOUT_WORD.search(str(text or "")))


def names_practice(text):
    """Whether a line has coach mode in it, as he says it or as speech to text mishears it. That is never a
    guess at a word."""
    return bool(_NAMES_IT.search(plain(text, fold=False)))


def ends(text):
    """Whether a line, or a part of one, asks for practice to end, also when coach mode was heard as code
    mode. Asking why or when it ends, or not to end it, does not. A lesson or a training may be another than this,
    so a line with a reminder, a person or a time in it is none."""
    words = plain(text, fold=False)
    patterns = (_ENDS,) if _ANOTHER_MATTER.search(words) else (_ENDS, _ENDS_PRACTICE)
    return any(not _NOT_ENDING.search(words[:found.start()]) for pattern in patterns for found in pattern.finditer(words))


def slower(text):
    """Whether he asks for what was just said to be said slower."""
    if SCRIPT.search(str(text or "")):
        return kana_only(text) in _SLOWER_SAID
    return bool(_SLOWER.match(plain(text, fold=False)))


def control(text):
    """STOP, SENTENCE, GIVE_UP, REPEAT, HINT or WAIT when the line steers the practice, else "". In
    English, or in the few Japanese words a beginner knows for it."""
    words = plain(text, fold=False)
    if SCRIPT.search(str(text or "")):
        said = sound(text)
        return next((found for found, phrases in _IN_JAPANESE if said in map(sound, phrases)), "")
    if ends(text):
        return STOP
    if not words or len(words.split()) > MAX_WORDS:
        return ""
    for found, pattern in ((STOP, _STOP), (SENTENCE, _SENTENCE), (GIVE_UP, _GIVE_UP), (HINT, _HINT), (REPEAT, _REPEAT), (WAIT, _WAIT)):
        if pattern.match(words):
            return found
    return ""


def tells(text):
    """Whether he asks to be told the answer, or will not guess, rather than only not knowing it."""
    return bool(_TELL.match(plain(text, fold=False)))


def objects(text):
    """Whether he only says that what was said is wrong, and not what: he is asked what it is."""
    return bool(_OBJECTS.match(plain(text, fold=False)))


def faults(text):
    """Whether he says the question made no sense or was a mistake, so that it is not to count. "It makes no sense" may be about
    the grammar, and an order that brings a question up is an order."""
    said = plain(text, fold=False)
    return bool(_FAULTS.search(said)) and not _ORDER.match(said)


def grammar_wish(text):
    """True when he asks to have the grammar explained from now on, False when he has had enough of it, else None."""
    words = plain(text, fold=False)
    if _WONDERS.match(words):
        return None
    return False if _GRAMMAR_OFF.search(words) else True if _GRAMMAR_ON.search(words) else None


def wants_meaning(question):
    """Whether a question makes plain that it is after what the Japanese in it means. "How does it run?" is not: the Japanese
    word itself would answer it."""
    return bool(_MEANING_WANTED.search(plain(question, fold=False)))


def mentions(text, accepted):
    """Whether a long line of his says one of the answers, in so many words, among the rest of what it says."""
    words = f" {plain(text, fold=False)} "
    return len(words.split()) > _GUESS_WORDS and any(f" {one} " in words for one in (plain(answer, fold=False) for answer in accepted) if len(one) > 2)


def kana_only(text):
    """The Japanese of a word alone: を of 「を」 or of を particle."""
    return "".join(SCRIPT.findall(str(text or "")))


def steers(text):
    """Whether these words alone would steer the practice or answer "do you know it?", so a line that has
    them for its meaning is not asked that way."""
    return bool(_KNOWS.match(plain(text, fold=False)) or control(text))


def _opened(text):
    """(the rest, whether he doubts it) of a line that opens with a yes or a no, or (text, False)."""
    rest, doubts = str(text or "").replace("’", "'"), False
    while found := _OPENING.match(rest):
        if not _TOKEN.search(rest[found.end():].lower()):
            break
        rest, doubts = rest[found.end():], doubts or not found.group(1)
    return rest, doubts


_OTHER_ONE = re.compile(
    r"\b(?:another|a different|a new|other|different|new|some other)(?: \w+){0,2} (?:example|scene|sentence|question|context|situation|way)s?\b"
    r"|\b(?:give|show|tell) me (?:an? |some )?(?:example|sentence|context|situation)s?\b"
    r"|\b(?:ask|put|say) (?:it|that|this|the question) (?:another|a different|differently|in another|other)\b"
    r"|\b(?:change|switch) (?:the )?(?:example|scene|question|situation)\b")


def wants_other(text):
    """Whether he asks for another example, scene or way to put the question. Without that the open question stays as
    it was put (#811)."""
    words = plain(text, fold=False)
    return bool(_SENTENCE.match(words) or _OTHER_ONE.search(words))


def doubted(text, accepted=()):
    """Whether he said he does not know it before he gave a meaning in the same line. A meaning that opens
    with a no itself, such as "I don't eat meat", is no doubt."""
    whole = plain(text)
    return _opened(text)[1] and not any(whole == plain(answer) for answer in accepted)


def _known(text, item):
    """judge() for a line to "do you know what it means?" that matches no meaning as it stands."""
    if _KNOWS.match(plain(text, fold=False)):
        return KNOWS, ""
    if tells(text):
        return GIVE_UP, text
    steered = control(text)
    if steered:
        return steered, text
    rest, doubts = _opened(text)
    if rest == text:
        return None
    if doubts and _MANNERS.match(plain(rest, fold=False)):
        return GIVE_UP, ""
    found, left = judge(rest, dict(item, if_known=False))
    if found == UNSURE:
        return UNSURE, text
    return (GIVE_UP if doubts else KNOWS, "") if found in (ECHO, HUM) else (found, left)


def _consonants(heard):
    return re.sub("[aiueo]", "", heard)


def _morae(heard):
    """A sound() cut into its morae: ikura is i, ku, ra."""
    return re.findall(r"n(?![aiueoy])|[^aiueo]*[aiueo]|[^aiueo]+$", heard)


def _swap(one, other):
    """What it costs to hear one mora as another: nothing alike, half when the consonant or the vowel stays."""
    if one == other:
        return 0
    return 0.5 if one[:-1] == other[:-1] or one[-1:] == other[-1:] else 1


def _morae_apart(heard, wanted):
    """How many morae have to change, go or come for one sound to be the other. A mora that keeps its consonant
    or its vowel counts half, ike for eki is one change, and a mora dropped or added counts whole."""
    mine, theirs = _morae(heard), _morae(wanted)
    row = list(range(len(theirs) + 1))
    for at, one in enumerate(mine, 1):
        last, row[0] = row[0], at
        for to, other in enumerate(theirs, 1):
            last, row[to] = row[to], min(row[to] + 1, row[to - 1] + 1, last + _swap(one, other))
    return row[-1]


def _close_enough(heard, wanted):
    """Whether a sound is near enough to the one asked for to be misheard rather than another word: in a short word
    one change at most, somewhere in what he said, so that a filler before it does not count. いらい for いくら drops a mora
    and adds another, so it is another word (#811)."""
    size, said = len(_morae(wanted)), _morae(heard)
    if size > CLOSE_MORAE:
        return True
    parts = {heard, *("".join(said[at:at + size]) for at in range(1, len(said) - size + 1))}
    return any(_morae_apart(part, wanted) <= 1 for part in parts)


def said_right(text, accepted):
    """RIGHT, CLOSE or "" for his Japanese against the Japanese that was asked for, by its sound. An
    answer said twice, or with a filler around it, is still the answer."""
    words = [word for word in _TOKEN.findall(str(text or "").lower()) if not _HUMMED.match(word)]
    heard = sound(" ".join(words))
    if clipped(text, accepted):
        return RIGHT
    best = 0.0
    for wanted in filter(None, {sound(answer) for answer in accepted or ()}):
        once = re.sub("(?:des|desne|desu|ne|yo)$", "", heard) or heard
        if wanted in (heard, once) or heard == sound(wanted * 2) or heard and not heard.replace(wanted, ""):
            return RIGHT
        if len(wanted) > 3 and wanted in heard and len(heard) - len(wanted) <= 3:
            return RIGHT
        ratio = difflib.SequenceMatcher(None, heard, wanted, autojunk=False).ratio()
        if len(wanted) >= LONG_SOUND and ratio >= LONG_RIGHT:
            return RIGHT
        if abs(len(heard) - len(wanted)) <= 1 and heard and _consonants(heard) == _consonants(wanted):
            ratio = 1.0
        if _close_enough(heard, wanted) or _close_enough(once, wanted):
            best = max(best, ratio)
    return CLOSE if best >= CLOSE_SOUND else ""


def clipped(text, accepted):
    """The answer whose last sound the transcript lost, さむ for さむい, or "". What is left has to be long enough to know it by
    and no word of practice itself, so いく is never いくら."""
    words = [word for word in _TOKEN.findall(str(text or "").lower()) if not _HUMMED.match(word)]
    heard = sound(" ".join(words))
    for answer in accepted or ():
        wanted = _morae(sound(answer))
        left = "".join(wanted[:-1])
        enough = len(wanted) > CLIP_MORAE or len(wanted) == CLIP_MORAE and wanted[-1] == "i"
        if heard and enough and heard == left and heard not in _words_by_sound():
            return answer
    return ""


def slipped(text, item):
    """Whether a sentence of his counts as the one asked for while it is not quite that: another particle, another
    ending. The ears mishear, so said_right() forgives that much, and whoever answers him has to see it."""
    accepted = item.get("accept") or ()
    if item.get("kind") not in (SAY, SAY_AFTER) or _spoken_answer(text, accepted) != RIGHT:
        return False
    said = str(text or "").lower()
    heard = {sound(" ".join(word for word in _TOKEN.findall(line) if not _HUMMED.match(word))) for line in (said, _HESITATES.sub("", said))}
    wanted = [one for one in map(sound, accepted) if one]
    return any(len(one) >= LONG_SOUND or one.endswith(_VERB_END) for one in wanted) and not any(_just(one, line) for one in wanted for line in heard)


def _just(wanted, heard):
    """Whether his line ends on the line asked for, give or take a polite end: ません and ますか go on after ます."""
    before, found, after = heard.rpartition(wanted)
    return bool(found) and after in ("", *_POLITE, "desne") or bool(heard) and wanted.startswith(heard) and wanted[len(heard):] in _POLITE


def near(text, accepted):
    """Whether what was asked for, or something that sounds a little like it, is in his Japanese, so it was more
    likely misheard than wrong."""
    heard = sound(text)
    return bool(said_right(text, accepted)) or len(heard) > TINY_SOUND and any(
        len(wanted) >= LONG_WORD and len(heard) > len(wanted) and likeness(wanted, heard) >= NEAR_SOUND for wanted in map(sound, accepted or ()))


def settled(text, item):
    """The verdict when his words so far already answer the open question, else None."""
    found = judge(text, item)[0] if str(text or "").strip() else None
    if item.get("kind") in SPEAKING and clipped(text, item.get("accept")):
        return None
    if found not in SETTLED or may_guess(text, item, found) or aside(found, text, item) or found == RIGHT and slipped(text, item):
        return None
    return found


def may_guess(text, item, found):
    """Whether he only said he does not know a word he was asked about, and did not ask to be told it. A
    guess may follow, so his turn waits as long as after a near answer."""
    return bool(found == GIVE_UP and (item or {}).get("if_known") and not tells(text))


def quiet_s(text, item):
    """Seconds of quiet that end his turn after these words: none after a clear answer, long after a hum or the line said to
    himself, some after anything else."""
    if settled(text, item):
        return 0.0
    found = judge(text, item)[0] if str(text or "").strip() else HUM
    if found == HUM:
        return THINKING_S
    if found == ECHO:
        return ECHO_S
    return CLOSE_S if may_guess(text, item, found) or found == CLOSE and not aside(found, text, item) else UNSURE_S


def another(text, accepted):
    """Whether his line is, by its sound, just another word of practice than what was asked for."""
    heard = re.sub("(?:des|desne|ne|yo)$", "", sound(text)) or sound(text)
    return len(heard) > TINY_SOUND and heard in _words_by_sound() and heard not in map(sound, accepted or ())


def _practised():
    """The words he can be asked in practice, as {reading, accept}."""
    from . import parts

    return [item for words in parts.hooks("practice words") for item in words()]


@lru_cache(maxsize=1)
def _words_by_sound():
    return frozenset(sound(word) for word in (*(item["reading"] for item in _practised()), *COUNTED))


def _its_number(text, accepted):
    """Whether his line is the plain number of what is counted, さん for 三つ: a slip of form, not another word."""
    plain_ones = {sound(NUMBERS[word[0]]) for word in accepted or () if word[1:] == "つ" and word[0] in NUMBERS}
    return sound(text) in plain_ones


def clearly_other(readings, accepted):
    """Whether he said something else than the Japanese asked for, rather than being misheard: another word of
    practice, or one that two readings agree on and that sounds nothing like it."""
    if any(said_right(one, accepted) == RIGHT or _its_number(one, accepted) or any(holds_word(one, word) for word in accepted or ()) for one in readings):
        return False
    others = [another(one, accepted) for one in readings]
    alike = sum(near(one, accepted) for one, other in zip(readings, others) if not other)
    if sum(others) > alike:
        return True
    if alike:
        return False
    written = [sound(one) for one in readings if SCRIPT.search(one)]
    return any(one and written.count(one) > 1 and not _a_little_like(one, accepted) for one in written)


def _a_little_like(heard, accepted):
    return any(difflib.SequenceMatcher(None, heard, sound(answer), autojunk=False).ratio() >= FAR_SOUND for answer in accepted or ())


def gives_up(text, word="", missed=()):
    """Whether he says he does not know the word, or wants to be told. Inside a longer line that may be about something
    else, the microphone or what to say to it, so there the word has to be among those the tutor calls missed."""
    if tells(text) or control(text) == GIVE_UP:
        return True
    return bool(_NOT_KNOWN.search(plain(text, fold=False))) and sound(word) in map(sound, missed)


def holds_word(text, word, reading=""):
    """Whether a line of his holds a word, as written, by its reading or inflected: かわいくない holds かわいい."""
    text = str(text or "")
    if not SCRIPT.search(text):
        return False
    if word in text and len(word) > 1 or any(word in pair for pair in furigana.lemmas(text)):
        return True
    wanted = sound(reading or word)
    if len(wanted) <= TINY_SOUND:
        return False
    return len(wanted) >= LONG_WORD and furigana.hiragana(reading or word) in furigana.hiragana(furigana.in_kana(text)) or any(sound(found) == wanted for pair in furigana.lemmas(text) for found in pair)


def in_sentence(text, word, reading=""):
    """Whether he used a word in a line of his own, more than the word alone, said twice or with a polite end."""
    if not holds_word(text, word, reading):
        return False
    mine = {sound(word), sound(reading or word)}
    return any(SCRIPT.search(form) and form not in _GLUE and form not in word and form not in reading and sound(form) not in mine
               for _, form in furigana.lemmas(text))


def asked(text):
    """(what he said before it, the question or order he put besides his answer), or (text, "") when
    there is none. It begins a sentence, or follows the Japanese: "犬. Is that the kanji for it?"."""
    text = str(text or "")
    starts = [found.end() for found in re.finditer(r"[.?!,;。？！、]+\s*", text)]
    starts += [found.end() for found in re.finditer(rf"{SCRIPT.pattern}\s*(?=[A-Za-z])", text)]
    for at in sorted(set(starts)):
        words = plain(text[at:], fold=False)
        asks = len(words.split()) >= _ASIDE_WORDS and (_ASKS.match(words) or _ORDER.match(words)) or control(text[at:]) in (STOP, SENTENCE)
        if asks and _TOKEN.search(text[:at].lower()) and not SCRIPT.match(text[at:]):
            return text[:at], text[at:].strip()
    return text, ""


def _first_said(text):
    """The Japanese script a line opens with, past a filler, or "" when it opens in other words."""
    words = _FILLERS.sub("", text)
    found = re.match("[^A-Za-z0-9]+", words)
    rest = words[found.end():] if found else ""
    if not found or not SCRIPT.search(found[0]) or _NOT_THAT.match(rest) or control(rest):
        return ""
    return found[0]


def _spoken_answer(text, accepted):
    """said_right() for a line that may go on after the answer: the Japanese it opens with, or what comes
    before a question, counts as well. Japanese in the middle of an English line does not, since "what
    does 犬 mean" is no answer."""
    found = said_right(text, accepted)
    words = plain(text, fold=False)
    if len(_tokens(text)) > 1 and (not SCRIPT.match(text.lstrip()) and _QUESTION.match(words) or re.search(r"\bmeans? what\b", words)):
        return ""
    if found == RIGHT or not re.search("[A-Za-z]", text):
        return found
    if any(said_right(part, accepted) == RIGHT for part in (_first_said(text), asked(text)[0]) if part and part != text):
        return RIGHT
    return "" if SCRIPT.search(text) else found


def aside(verdict, text, item):
    """The question of his own he put after an answer that is settled, or "". Asking whether it was
    right is none, nor is an answer that is a question itself."""
    if verdict not in (RIGHT, CLOSE):
        return ""
    before, question = asked(text)
    if not question or _TAG.match(plain(question, fold=False)):
        return ""
    accepted = item.get("accept") or ()
    if item.get("kind") in SPEAKING:
        return question if said_right(text, accepted) != RIGHT else ""
    return question if not matches(text, accepted) and not matches(question, accepted) and judge(before, item)[0] == RIGHT else ""


@lru_cache(maxsize=1)
def _common():
    """English words he is likely to mean as English, also when they sound like a piece of Japanese."""
    return frozenset(word for item in _practised() for answer in item["accept"] for word in plain(answer, fold=False).split())


@lru_cache(maxsize=1)
def _meanings():
    """Every answer to a practice word, as stripped() leaves it."""
    return frozenset(stripped(answer) for item in _practised() for answer in item["accept"])


def _one_word_off(text, left, line):
    """Whether all that was taken for the line is one word in English letters that does not sound just
    like it: a guess such as "phone" for 本 as likely as a repeat, so the model decides."""
    left = left.split()
    taken = {word for word in _tokens(text) if word not in left}
    return len(taken) == 1 and sound(next(iter(taken))) != sound(line)


def judge(text, item):
    """(verdict, words) for his line while item is the open question. words is what is left of his line
    to judge, without the practice line he said to himself. item has kind, line, reading, accept and if_known."""
    text = str(text or "")
    accepted = item.get("accept") or ()
    if item.get("kind") in SPEAKING:
        if item.get("kind") == REPLY:
            return (RIGHT if _spoken_answer(text, accepted) == RIGHT else control(text) or UNSURE), text
        found = _spoken_answer(text, accepted)
        if found == RIGHT:
            return RIGHT, text
        return control(text) or found or UNSURE, text
    if matches(text, accepted):
        return RIGHT, text
    bare = " ".join(word for word in _tokens(text) if not _UM.match(word))
    if any(plain(bare) == plain(answer) for answer in accepted):
        return RIGHT, text
    before, question = asked(text)
    if question and not _GUESS.match(plain(question, fold=False)) and judge(before, item)[0] == RIGHT:
        return RIGHT, text
    if item.get("if_known"):
        found = _known(text, item)
        if found:
            return found
    steered = control(text)
    if steered and sound(text) not in sound(item.get("reading") or item.get("line")):
        return steered, text
    keep = {word for answer in accepted for word in f"{answer.lower()} {plain(answer, fold=False)}".split()}
    line = item.get("reading") or item.get("line") or ""
    left = without_line(text, line, keep)
    if not SCRIPT.search(text) and _one_word_off(text, left, line):
        return (CLOSE if sounds_like(text, accepted) else UNSURE), text
    if len(left.split()) < len(_tokens(text)) and _TOLD.match(plain(text, fold=False)):
        return ECHO, ""
    if _SAYS_IT.match(plain(text, fold=False)):
        return ECHO, ""
    if _nothing_said(left):
        if len(left.split()) < len(_tokens(text)):
            return ECHO, ""
        return (UNSURE, left) if re.search(r"\bok(?:ay)?\b", left) else (HUM, "")
    if matches(left, accepted):
        return RIGHT, left
    steered = control(left)
    if steered:
        return steered, left
    if all(SCRIPT.search(word) or _HUMMED.match(word) for word in left.split()) or _SAYS_IT.match(plain(left, fold=False)):
        return ECHO, ""
    return (CLOSE if sounds_like(left, accepted) else UNSURE), left
