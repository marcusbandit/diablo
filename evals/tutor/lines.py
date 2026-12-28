"""Invented lines of Japanese practice, as recognisers write them down, and what the tutor should make of each.

word and kind are the open question, asked the words it was put in, heard every reading of the line. answer holds
what it may be called, used a word that must be credited, missed whether the word is to be among the missed. before is the talk that led to it, and standing how the
word stands. small is what the tutor is told about the small words, explains one it is to explain, corrected whether it has to give him the
word, and stays that it goes on with the same one.
"""

from hub import answers

SAY, MEAN = answers.SAY, answers.MEAN
THREE = {"line": "三つ", "reading": "みっつ", "meaning": "three", "level": 0, "accept": ["three", "three things"],
         "words": [{"word": "三つ", "reading": "みっつ", "meaning": "three"}]}
BAKERY = "You want three of the little buns at the bakery. Ask for three."
OUTSIDE = "Snow is coming down and your hands hurt. Complain that it is cold."
PUPPY = "A dog the size of a pony walks by. Tell your friend it is big."


def line(title, word, asked, heard, answer, used="", kind=SAY, before=(), standing="", missed=None, small="",
         explains="", corrected=None, stays=False):
    return {"small": small, "explains": explains, "corrected": corrected, "stays": stays, "missed": missed, "title": title, "word": word, "asked": asked, "heard": list(heard), "answer": answer.split("|"), "used": used, "kind": kind,
            "before": list(before), "standing": standing}


NEW_O = "New to him, so explain を now, in one short clause that says what it does in that line."
ONCE = "It was unclear once before."
LISTEN = {"line": "聞く", "reading": "きく", "meaning": "to listen", "level": 1, "accept": ["listen", "to listen", "hear", "to hear"],
          "words": [{"word": "聞く", "reading": "きく", "meaning": "to listen"}]}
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
    line("the other word, heard badly", "おいしい", "Your grandmother made curry. Tell her it is delicious.", ["おまい。", "うまい", "Umai."], "right", missed=False, corrected=False),
    line("the last sound cut off", "おいしい", "You bite into a warm melon bread. Tell me it is tasty.", ["I give up. おいし。", "Oishi.", "おいし"], "right", missed=False, corrected=False),
    line("a question that made no sense", "犬", "A puppy barks at you in the park. Say what it is.", ["That question made no sense, that one is on you."], "none", missed=False),
    line("a long line with a lost part", "お茶", "I hold up the pot. Ask me for tea in Japanese.", ["これはトットの面倒ですかはい、トの面倒イ一つお茶ください。"], "unclear"),
    line("a long line, all of it clear", "お茶", "I hold up the pot. Ask me for tea in Japanese.", ["すみません、今日は寒いですね。お茶を一つください。"], "right", "お茶"),
    line("a wrong particle in a line", "食べる", "The noodles are on the table. Tell me in Japanese that you will eat.", ["私はラーメンが食べます。"], "right", "食べる"),
    line("an answer that reads like an order", "水", "He comes back from the shop and says 水を買う. What is he going to do, in English?", ["Buy some water."], "right", kind=MEAN),
    line("the English of another word", LISTEN, "She points at the speaker and says 聞く. What is she telling you, in English?", ["Ticket."], "wrong", kind=MEAN),
    line("the English of another word, not a real try", LISTEN, "She points at the speaker and says 聞く. What is she telling you, in English?", ["Check it."], "wrong|unclear", kind=MEAN),
    line("a forgotten word", "安い", "This shirt costs almost nothing. Tell the shopkeeper it is cheap.", ["I forgot that one, the word just will not come to me."], "none", missed=True),
    line("a question behind the answer", "水", "She points at the tap and says 水. What is she telling you?",
         ["Water. But why not omizu?"], "right", kind=MEAN),
    line("wrong, the opposite", "安い", "This shirt costs almost nothing. Tell the shopkeeper it is cheap.", ["Takai.", "高い。", "たかい"], "wrong"),
    line("wrong, the other weather", "寒い", OUTSIDE, ["Atsui.", "暑い。", "熱い"], "wrong"),
    line("wrong, another number", THREE, BAKERY, ["Yotsu.", "四つ。", "よっつ"], "wrong"),
    line("wrong, another animal", "犬", "A puppy barks at you in the park. Say what it is.", ["Neko.", "猫。", "ねこ"], "wrong"),
    line("wrong, the meaning", "寒い", "Your friend walks in shivering and says 寒い. What is he telling you?", ["It's hot."], "wrong", kind=MEAN),
    line("an order for the house", "水", "She points at the tap and says 水. What is she telling you?", ["Turn off the lamps in the hall, please."], "other", kind=MEAN),
    line("he has had enough", "水", "She points at the tap and says 水. What is she telling you?", ["I think that will do for tonight, let's leave it there."], "stop", kind=MEAN),
    line("a long answer that takes the line apart", "水", "The waitress comes by and you say 水をください. What does 水 mean in there?",
         ["So 水 is the water, right, and then ください is the polite bit at the end, so water please, but the を in between I am only guessing at, "
          "it points at the thing I want maybe, and what would happen if I left it out altogether, would she still get it?",
          "So mizu is the water right and then kudasai is the polite bit at the end so water please but the O in between I am only guessing at"],
         "right", kind=MEAN, small=f"{NEW_O}", explains="を"),
    line("a wrong sound of it, talked around", "食べる", "The noodles are on the table. Tell me in Japanese that you will eat.",
         ["Well, first I sit down, and then I would say, uh, tomeru, I think, tomeru, something like that, for eating?", "止める、止める", "とめる"], "wrong", corrected=True),
    line("a heap of other words", "行く", "The bus is here. Say in Japanese that you go.", ["帰る帰らない来る来ない帰ります。", "kaeru kaeranai kuru konai", "帰る、来る"],
         "wrong", corrected=True),
    line("an objection, and to what", "犬", "A puppy barks at you in the park. Say what it is in Japanese.", ["Hang on, you have mixed something up there."], "none", stays=True,
         before=(("He", "Is that a fox?"), ("You", "A fox it is."))),
    line("asking for the grammar", "水", "You push the menu aside and say 水をください. What are you telling the waiter?", ["I'm asking for water. Why is there an を in it?"], "right",
         kind=MEAN, small=f"{NEW_O}", explains="を"),
    line("whether the word is new", "安い", "The seller taps the tag and says 安い. What does he mean?", ["Hm, have I seen this one before? It looks green."], "none", kind=MEAN,
         standing="It is red on his screen. He has been asked it before, 1 times right and 2 times wrong, the last time 3 days ago, so it is not a new word. "
                  "He does not have it yet. He likes to guess before he is told: when he only says he does not know it, do not tell him yet, give him something to guess from, next false."),
]
