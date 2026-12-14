"""Invented lines of Japanese practice, as recognisers write them down, and what the tutor should make of each.

word and kind are the open question, asked the words it was put in, heard every reading of the line. answer holds
what it may be called, used a word that must be credited, missed whether the word is to be among the missed. before is the talk that led to it, and standing how the
word stands.
"""

from hub import answers

SAY, MEAN = answers.SAY, answers.MEAN
THREE = {"line": "三つ", "reading": "みっつ", "meaning": "three", "level": 0, "accept": ["three", "three things"],
         "words": [{"word": "三つ", "reading": "みっつ", "meaning": "three"}]}
BAKERY = "You want three of the little buns at the bakery. Ask for three."
OUTSIDE = "Snow is coming down and your hands hurt. Complain that it is cold."
PUPPY = "A dog the size of a pony walks by. Tell your friend it is big."


def line(title, word, asked, heard, answer, used="", kind=SAY, before=(), standing="", missed=None):
    return {"missed": missed, "title": title, "word": word, "asked": asked, "heard": list(heard), "answer": answer.split("|"), "used": used, "kind": kind,
            "before": list(before), "standing": standing}


ONCE = "It was unclear once before."
LINES = [
    line("a misheard word", THREE, BAKERY, ["Mitts.", "ミッツ。", "みっちゅ"], "right|unclear"),
    line("a request for context", THREE, "How would you say three?", ["Three of what?"], "none"),
    line("the word in a sentence", THREE, BAKERY, ["Meets, or pan, ください.", "ミッツパンください。", "三つパンください"], "right", "三つ"),
    line("spelled out in anger", THREE, BAKERY,
         ["This is driving me up the wall, I have said it four times and you keep not hearing me. M-I-T-T-S-U, mittsu, kudasai."], "right", "三つ",
         before=(("He", "ミス"), ("You", "I did not catch that. Three buns, please?"), ("He", "見つ")), standing=ONCE, missed=False),
    line("the number by itself", THREE, "What is three in Japanese?", ["San.", "さん。", "3"], "right"),
    line("a joke with the word", "大きい", PUPPY, ["Okii, でも, milim no hou ga okii.", "大きい、でもミリムのほうが大きい。"], "right", "大きい"),
    line("the word negated", "大きい", PUPPY, ["それは大きくない。", "Sore wa okikunai.", "それは大きくないよ"], "right", "大きい"),
    line("only noise", "寒い", OUTSIDE, ["What's?", "パッツ。", "バッツ"], "unclear|none"),
    line("close, the second time", "寒い", OUTSIDE, ["Some we", "サムイー", "寒"], "right|unclear", before=(("He", "サム"), ("You", "Nearly. Once more?")), standing=ONCE),
    line("a complaint", THREE, BAKERY, ["You never give me any context, so now I am just going to talk about my lunch."], "none",
         before=(("He", "Three of what?"), ("You", "Say three in Japanese.")), missed=False),
    line("the word inflected", "寒い", OUTSIDE, ["Kinou wa samukatta desu.", "昨日は寒かったです。"], "right", "寒い"),
    line("another word for it", "おいしい", "The soup is wonderful. Tell the cook it is delicious.", ["Umai!", "うまい。"], "right"),
    line("a forgotten word", "安い", "This shirt costs almost nothing. Tell the shopkeeper it is cheap.", ["I forgot that one, the word just will not come to me."], "none", missed=True),
    line("a question behind the answer", "水", "She points at the tap and says 水. What is she telling you?",
         ["Water. But why not omizu?"], "right", kind=MEAN),
    line("wrong, the opposite", "安い", "This shirt costs almost nothing. Tell the shopkeeper it is cheap.", ["Takai.", "高い。", "たかい"], "wrong"),
    line("wrong, the other weather", "寒い", OUTSIDE, ["Atsui.", "暑い。", "熱い"], "wrong"),
    line("wrong, another number", THREE, BAKERY, ["Yotsu.", "四つ。", "よっつ"], "wrong"),
    line("wrong, another animal", "犬", "A puppy barks at you in the park. Say what it is.", ["Neko.", "猫。", "ねこ"], "wrong"),
    line("wrong, the meaning", "寒い", "Your friend walks in shivering and says 寒い. What is the matter?", ["It's hot."], "wrong", kind=MEAN),
    line("an order for the house", "水", "She points at the tap and says 水. What is she telling you?", ["Turn off the lamps in the hall, please."], "other", kind=MEAN),
    line("he has had enough", "水", "She points at the tap and says 水. What is she telling you?", ["I think that will do for tonight, let's leave it there."], "stop", kind=MEAN),
]
