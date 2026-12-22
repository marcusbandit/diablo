"""The practice lines that ship with the hub: words and short lines by level, easiest first, each with
the English answers that count as right.

A row is (level, line, reading, meaning, accepted). accepted holds the other answers, comma separated;
the meaning counts too. Lines of more than one word name their words in WORDS, so each is marked.
Opus writes more of them once these run out (hub/parts/practice/practice.py) and they are kept in the database.
"""

ROWS = (
    (0, "おはよう", "おはよう", "good morning", "morning"),
    (0, "ありがとう", "ありがとう", "thank you", "thanks, thank you very much, thank you so much, thanks a lot, many thanks"),
    (0, "はい", "はい", "yes", "yeah, yep, yup, right, okay"),
    (0, "いいえ", "いいえ", "no", "nope, nah, not at all"),
    (0, "おやすみ", "おやすみ", "good night", "night, night night, sleep well, goodnight"),
    (0, "大丈夫", "だいじょうぶ", "it's okay", "okay, all right, alright, fine, it's fine, i'm fine, it's all right, i'm okay, no problem, are you okay, don't worry"),
    (0, "こんにちは", "こんにちは", "hello", "hi, good afternoon, good day, hey, afternoon"),
    (0, "こんばんは", "こんばんは", "good evening", "evening"),
    (0, "すごい", "すごい", "amazing", "wow, incredible, awesome, great, cool, impressive, wonderful, terrific"),
    (0, "いいね", "いいね", "nice", "good, that's good, that's nice, sounds good, great, i like it, looks good"),
    (0, "さようなら", "さようなら", "goodbye", "bye, bye bye, farewell, good bye"),
    (0, "すみません", "すみません", "excuse me", "sorry, i'm sorry, pardon, pardon me"),
    (0, "ごめん", "ごめん", "sorry", "i'm sorry, my bad, apologies, forgive me"),
    (0, "水", "みず", "water", "cold water"),
    (0, "猫", "ねこ", "cat", "cats, kitty, kitten"),
    (0, "犬", "いぬ", "dog", "dogs, puppy"),
    (0, "よし", "よし", "all right", "alright, okay, good, right then, let's go, here we go"),
    (0, "お茶", "おちゃ", "tea", "green tea"),
    (0, "今日", "きょう", "today", "this day"),
    (0, "明日", "あした", "tomorrow", ""),
    (0, "昨日", "きのう", "yesterday", ""),
    (0, "私", "わたし", "I", "me, myself"),
    (0, "人", "ひと", "person", "people, human, a man, someone"),
    (0, "ご飯", "ごはん", "rice", "meal, food, cooked rice, dinner, a meal"),
    (0, "家", "いえ", "house", "home, a home, my house"),
    (0, "暑い", "あつい", "hot", "it's hot, warm, hot weather"),
    (0, "寒い", "さむい", "cold", "it's cold, chilly, cold weather, freezing"),
    (0, "おいしい", "おいしい", "delicious", "tasty, yummy, it tastes good, good, it's good"),
    (0, "かわいい", "かわいい", "cute", "pretty, adorable, sweet, lovely"),
    (0, "大きい", "おおきい", "big", "large, huge, great"),
    (0, "小さい", "ちいさい", "small", "little, tiny"),
    (0, "何", "なに", "what", ""),
    (0, "雨", "あめ", "rain", "it's raining, raining, rainy"),
    (0, "天気", "てんき", "weather", "the sky"),
    (0, "友達", "ともだち", "friend", "friends, a buddy, a pal"),
    (0, "好き", "すき", "like", "i like it, liking, love, to like, i like you, favourite, favorite"),
    (1, "もちろん", "もちろん", "of course", "certainly, sure, naturally, absolutely"),
    (1, "了解", "りょうかい", "understood", "got it, roger, copy that, okay, i understand, roger that, all right"),
    (1, "お疲れ様", "おつかれさま", "good work", "well done, good job, thanks for your hard work, you worked hard, thank you for your hard work, great work, nice work, you must be tired"),
    (1, "頑張って", "がんばって", "good luck", "do your best, try your best, hang in there, you can do it, keep it up, keep going, go for it, try hard"),
    (1, "ちょっと待って", "ちょっとまって", "wait a moment", "wait, hold on, wait a second, one moment, just a moment, wait a minute, wait a bit, just a second, hang on, one second, wait a little"),
    (1, "お願いします", "おねがいします", "please", "yes please, i ask you, please do it, if you please"),
    (1, "いただきます", "いただきます", "let's eat", "thanks for the food, thank you for the food, thank you for the meal, i humbly receive, before eating, enjoy your meal, bon appetit, thanks for the meal"),
    (1, "ただいま", "ただいま", "I'm home", "i'm back, i am back, i've come home"),
    (1, "お帰り", "おかえり", "welcome home", "welcome back"),
    (1, "分かりました", "わかりました", "I understand", "understood, got it, i got it, i see, okay, i understood"),
    (1, "分からない", "わからない", "I don't understand", "i don't get it, don't understand, i do not understand, not understood"),
    (1, "すぐに", "すぐに", "right away", "immediately, soon, at once, straight away, now, right now"),
    (1, "電車", "でんしゃ", "train", "trains, a tram"),
    (1, "駅", "えき", "station", "train station, railway station"),
    (1, "本", "ほん", "book", "books"),
    (1, "車", "くるま", "car", "cars, vehicle"),
    (1, "学校", "がっこう", "school", ""),
    (1, "仕事", "しごと", "work", "job, my job, a job"),
    (1, "時間", "じかん", "time", "hour, hours"),
    (1, "楽しい", "たのしい", "fun", "enjoyable, it's fun, having fun, pleasant"),
    (1, "新しい", "あたらしい", "new", "something new, fresh"),
    (1, "高い", "たかい", "expensive", "high, tall, pricey, it's expensive"),
    (1, "安い", "やすい", "cheap", "inexpensive, it's cheap, low price"),
    (1, "元気", "げんき", "well", "healthy, energetic, fine, i'm well, i'm fine, lively, doing well, full of energy"),
    (1, "どこ", "どこ", "where", "where is it"),
    (1, "誰", "だれ", "who", "who is it"),
    (1, "いつ", "いつ", "when", ""),
    (1, "食べる", "たべる", "to eat", "eat, eating"),
    (1, "飲む", "のむ", "to drink", "drink, drinking"),
    (1, "行く", "いく", "to go", "go, going"),
    (1, "見る", "みる", "to see", "see, look, watch, to look, to watch, looking, watching, seeing"),
    (1, "寝る", "ねる", "to sleep", "sleep, go to sleep, sleeping, go to bed"),
    (2, "大丈夫です", "だいじょうぶです", "I'm okay", "it's okay, it's fine, i'm fine, i'm all right, it's all right, okay, all right, no problem, no thanks"),
    (2, "いい天気ですね", "いいてんきですね", "nice weather, isn't it", "nice weather, good weather, the weather is nice, it's nice weather, the weather is good, lovely weather, it's good weather, beautiful weather, what nice weather"),
    (2, "行きましょう", "いきましょう", "let's go", "shall we go"),
    (2, "お腹が空いた", "おなかがすいた", "I'm hungry", "i am hungry, hungry, i got hungry, my stomach is empty"),
    (2, "水をください", "みずをください", "water, please", "please give me water, can i have water, give me water, can i have some water, some water please, i'd like water, may i have water, could i have some water"),
    (2, "すぐに行きます", "すぐにいきます", "I'll go right away", "i'm coming right away, i'll be right there, i'm going right away, i'll come right away, i'm coming, i'll go now, i will go immediately, i'm going now, i'm going right now, i'm coming now, i'm on my way"),
    (2, "また明日", "またあした", "see you tomorrow", "until tomorrow, again tomorrow"),
    (2, "いくらですか", "いくらですか", "how much is it", "how much, how much does it cost, what does it cost, how much is this, what's the price"),
    (2, "駅はどこですか", "えきはどこですか", "where is the station", "where's the train station, where is the train station"),
    (2, "猫が好きです", "ねこがすきです", "I like cats", "i love cats, i like the cat, i like a cat"),
    (2, "何ですか", "なんですか", "what is it", "what is that, what, what is this"),
    (2, "日本語が好き", "にほんごがすき", "I like Japanese", "i love japanese, like japanese"),
    (3, "今日は寒いですね", "きょうはさむいですね", "it's cold today, isn't it", "it's cold today, today is cold, cold today"),
    (3, "明日は雨です", "あしたはあめです", "it will rain tomorrow", "tomorrow it will rain, it's going to rain tomorrow, tomorrow is rain, rain tomorrow, tomorrow it's raining, tomorrow it rains, it's raining tomorrow, tomorrow is rainy"),
    (3, "お茶を飲みますか", "おちゃをのみますか", "will you drink tea", "do you want tea, do you want some tea, do you drink tea, would you like tea, would you like some tea, are you drinking tea, shall we drink tea"),
    (3, "このご飯はおいしいです", "このごはんはおいしいです", "this food is delicious", "this rice is delicious, this meal is delicious, this food is tasty, this food is good, this rice is tasty, this rice is good"),
    (3, "友達と学校に行きます", "ともだちとがっこうにいきます", "I go to school with a friend", "i go to school with my friend, i go to school with friends, i'm going to school with a friend, i go to school with my friends, i'm going to school with my friend, i'm going to school with friends, i will go to school with a friend"),
    (3, "昨日本を買いました", "きのうほんをかいました", "I bought a book yesterday", "yesterday i bought a book, i bought books yesterday, i bought the book yesterday"),
    (3, "この車は高いです", "このくるまはたかいです", "this car is expensive", "the car is expensive, that car is expensive"),
    (3, "仕事は楽しいですか", "しごとはたのしいですか", "is work fun", "is your job fun, is your work fun, is the work fun, do you enjoy your work, do you enjoy your job, is the job fun"),
)

WORDS = {
    "大丈夫です": ("大丈夫",),
    "いい天気ですね": ("天気",),
    "行きましょう": ("行く",),
    "お腹が空いた": ("お腹が空いた",),
    "水をください": ("水", "ください"),
    "すぐに行きます": ("すぐに", "行く"),
    "また明日": ("明日",),
    "駅はどこですか": ("駅", "どこ"),
    "猫が好きです": ("猫", "好き"),
    "何ですか": ("何",),
    "日本語が好き": ("日本語", "好き"),
    "今日は寒いですね": ("今日", "寒い"),
    "明日は雨です": ("明日", "雨"),
    "お茶を飲みますか": ("お茶", "飲む"),
    "このご飯はおいしいです": ("ご飯", "おいしい"),
    "友達と学校に行きます": ("友達", "学校", "行く"),
    "昨日本を買いました": ("昨日", "本"),
    "この車は高いです": ("車", "高い"),
    "仕事は楽しいですか": ("仕事", "楽しい"),
}

EXTRA = {
    "ください": ("ください", "please give me"),
    "日本語": ("にほんご", "Japanese"),
}


def _item(level, line, reading, meaning, accepted, known):
    parts = WORDS.get(line, (line,))
    return {
        "line": line, "reading": reading, "meaning": meaning, "level": level,
        "accept": [meaning] + [part.strip() for part in accepted.split(",") if part.strip()],
        "words": [{"word": word, "reading": known[word][0], "meaning": known[word][1]} for word in parts],
    }


def _build():
    known = {line: (reading, meaning) for _, line, reading, meaning, _ in ROWS}
    known.update(EXTRA)
    return tuple(_item(*row, known) for row in ROWS)


BANK = _build()
BY_LINE = {item["line"]: item for item in BANK}

PROMPTS = tuple(
    {"line": line, "reading": reading, "meaning": meaning, "level": 2, "accept": accept.split(), "words": [], "answer": answer}
    for line, reading, meaning, answer, accept in (
        ("元気ですか", "げんきですか", "how are you", "元気です", "げんきです はいげんきです げんき まあまあです まあまあ だいじょうぶです"),
        ("猫が好きですか", "ねこがすきですか", "do you like cats", "はい、好きです", "はい いいえ すきです はいすきです うん ねこがすきです はいねこがすきです"),
        ("お茶を飲みますか", "おちゃをのみますか", "will you drink tea", "はい、お願いします", "はい いいえ のみます はいのみます おねがいします はいおねがいします だいじょうぶです"),
        ("今日は寒いですか", "きょうはさむいですか", "is it cold today", "はい、寒いです", "はい いいえ さむいです はいさむいです さむくないです いいえさむくないです あついです"),
        ("日本語が好きですか", "にほんごがすきですか", "do you like Japanese", "はい、好きです", "はい いいえ すきです はいすきです にほんごがすきです"),
        ("楽しいですか", "たのしいですか", "is it fun", "はい、楽しいです", "はい いいえ たのしいです はいたのしいです とてもたのしいです"),
    )
)
