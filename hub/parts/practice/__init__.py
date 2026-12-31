from ...part import Loop, Pack, Part, Reply, Room, Screen, setting
from .settings import SETTINGS
from .tools import TOOLS

PART = Part(
    id="practice",
    title="Language practice",
    order=180,
    needs=(
        setting("practice.language"),
    ),
    tools=TOOLS,
    charter=".charter:CHARTER",
    hooks={
        "turn note": ".turns:note",
        "awaits his line": ".said:awaits",
        "packs needed": ".packs:needed",
        "last heard": ".store:coach_last_line",
        "already done": ".reminded:already",
        "day records": ".records:since",
        "clip judged": ".practice:heard_him",
        "coaching": ".coach:coaching",
        "opening line": ".turns:opened",
        "language practised": ".language:code",
        "practice words": ".practice_aids:words",
        "clip expected": ".clips:expected",
        "clip heard": ".clips:heard",
        "unheard line": ".clips:unheard",
        "words to say": ".practice:voiced",
        "recording in": ".practice:modelled",
        "line kept": ".said:kept",
        "setting changed": ".said:setting",
        "after reply": ".said:follow",
    },
    packs=(
        Pack(
            name="japanese",
            what="Japanese words, how much of it you use, his practice",
            when="the line is about Japanese, words he is learning, or his practice, which is called coach mode",
            tools=("japanese_level",),
            text=".charter:JAPANESE",
            order=80,
        ),
    ),
    loops=(Loop("practice", ".practice:run"),),
    rooms=(
        Room(
            id="japanese", name="Japanese questions", icon="japanese", accent="#d8737f", position=11,
            brief=(
                "His questions about Japanese, asked on the practice page: what a word or a sentence means, grammar, kanji,"
                " how to say something. Answer in English with the Japanese written out. A lamp or a song inside such a question"
                " is a word he asks about. A plain order, like turn off the lights, is still an order here: carry it out."
            ),
        ),
    ),
    screens=(Screen("japanese", "Japanese", icon="japanese", hint="How your Japanese sounds", words="practice", place=50),),
    used=("coach_sessions", "japanese_tries", "japanese_said"),
    settings=SETTINGS,
    doc="docs/learning.md",
    tables=".store:TABLES",
    upgrade=".store:upgrade",
    routes=".routes:router",
    offers={"daily": ".daily"},
    writable=(("POST", "/v1/japanese/words"), ("POST", "/v1/japanese/word")),
    keys=("japanese", "practice"),
    replies=(Reply(".said:practised", 10),),
)
