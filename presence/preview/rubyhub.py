#!/usr/bin/env python3
"""A stand-in for the hub's POST /v1/furigana, GET /v1/history, GET /v1/coach and GET /v1/coach/words, for the
furigana and practice scenes.

    rubyhub.py PORT

Readings come from a small fixed word list instead of a real reader, in the shape hub/server.py
answers: per text, [base, reading] pairs in the order the bases occur. The practice session is made up: question q2
of fifteen, with how the ones before it went, and a few practice words in each colour. Only to "preview-token".
"""

import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

PORT = int(sys.argv[1])
TOKEN = "preview-token"
WORDS = {"今日": "きょう", "天気": "てんき", "大丈夫": "だいじょうぶ", "行": "い", "雨": "あめ", "降": "ふ", "傘": "かさ",
         "持": "も", "先": "さき", "寝": "ね", "明日": "あした", "朝": "あさ", "早": "はや", "起": "お", "私": "わたし",
         "日本語": "にほんご", "勉強": "べんきょう", "上手": "じょうず", "電気": "でんき", "消": "け", "犬": "いぬ", "飲": "の", "散歩": "さんぽ", "好": "す", "大": "おお", "窓": "まど", "閉": "し", "雪": "ゆき"}
LINES = [
    ("voice", "Diablo, how do I say it looks like rain?", "You could say **雨が降りそうですね**, sir. Take an umbrella: 傘を持って行ってください。"),
    ("voice", "明日は朝早く起きます", "Very good, sir. 明日の朝、早く起こします。 I will wake you at six."),
    ("telegram", "Is my Japanese getting better?", "It is, sir. 日本語の勉強、上手になりましたね。"),
    ("voice", "電気を消して", "消しました。 The lights are off, sir."),
]


def readings(text):
    out, i = [], 0
    keys = sorted(WORDS, key=len, reverse=True)
    while i < len(text):
        hit = next((k for k in keys if text.startswith(k, i)), None)
        if hit:
            out.append([hit, WORDS[hit]])
            i += len(hit)
        else:
            i += 1
    return out


# GET /v1/coach while question q2 is open: the language from its profile, and how each question before it went.
COACH = {"on": True, "last": None, "language": {"code": "ja", "name": "Japanese", "pitch_standard": "Tokyo", "reading_aid": "furigana"},
         "session": {"id": "s1", "persona": "diablo", "status": "asking", "item": {"id": "q2"}, "size": 15,
                     "results": ["right", "right", "missed", "right", "help", "right", "right", "right", "missed", "right", "right", "help", "right"]}}


def painted(text, *marks):
    return {"ruby": readings(text), "marks": [[text.index(word), text.index(word) + len(word), colour] for word, colour in marks]}


def example(sentence, meaning, *marks):
    return {"sentence": sentence, "reading": "", "meaning": meaning, "paint": painted(sentence, *marks), "audio": "/v1/coach/say?text=x", "slow": "/v1/coach/say?text=x&slow=1"}


# The word he just answered, as GET /v1/coach teaches it, on /new/v1/coach for one he met for the first time and on
# /met/v1/coach for one he has practised before, in a line that holds more than it.
TIP = "犬 sounds like in new, picture me in new boots, walking the dog."
TAUGHT = {
    "new": {"id": "n1", "line": "犬", "paint": painted("犬", ("犬", "red")), "understood": "", "understood_paint": None,
            "card": {"word": "犬", "reading": "いぬ", "meaning": "dog", "colour": "red", "new": True, "paint": painted("犬", ("犬", "red")),
                     "audio": "/v1/coach/say?text=x", "slow": "/v1/coach/say?text=x&slow=1", "tip": TIP, "tip_paint": painted(TIP, ("犬", "red")),
                     "examples": [example("犬が好きです", "I like dogs", ("犬", "red"), ("好きです", "green")),
                                  example("大きい犬ですね", "what a big dog", ("大きい", "yellow"), ("犬", "red")),
                                  example("朝、犬と散歩します", "I walk with the dog in the morning", ("朝", "green"), ("犬", "red"), ("散歩します", "new"))]}},
    "met": {"id": "k1", "line": "明日は雨です", "paint": painted("明日は雨です", ("明日", "green"), ("雨です", "red")), "understood": "明日は雪です",
            "understood_paint": painted("明日は雪です", ("明日", "green"), ("雪です", "new")),
            "card": {"word": "雨", "reading": "あめ", "meaning": "rain", "colour": "red", "new": False, "paint": painted("雨", ("雨", "red")),
                     "audio": "/v1/coach/say?text=x", "slow": "/v1/coach/say?text=x&slow=1", "tip": "", "tip_paint": None,
                     "examples": [example("雨が降ります", "it rains", ("雨", "red"), ("降ります", "yellow")), example("今日は雨ですか", "is it raining today", ("今日", "green"), ("雨です", "red"))]}}}


def coach(kind):
    if kind not in TAUGHT:
        return COACH
    item = {"id": "q2", "line": "窓を閉めてください", "question": "You feel a draught. 窓を閉めてください。 What are you asking for?"}
    marks = (("窓", "yellow"), ("閉めてください", "new"))
    return dict(COACH, session=dict(COACH["session"], item=dict(item, paint=painted(item["line"], *marks), asked=painted(item["question"], *marks)), was=TAUGHT[kind]))


# GET /v1/coach/words, the colours of a few made-up practice words.
WORDS_BY_COLOUR = {"green": [{"word": "天気", "reading": "てんき", "meaning": "weather"}, {"word": "日本語", "reading": "にほんご", "meaning": "Japanese"}],
                   "yellow": [{"word": "雨", "reading": "あめ", "meaning": "rain"}, {"word": "傘", "reading": "かさ", "meaning": "umbrella"},
                              {"word": "勉強", "reading": "べんきょう", "meaning": "study"}],
                   "red": [{"word": "電気", "reading": "でんき", "meaning": "the lights"}, {"word": "上手", "reading": "じょうず", "meaning": "good at"}],
                   "new": [{"word": "犬", "reading": "いぬ", "meaning": "dog"}]}


def history():
    rows, now, mid = [], time.time(), 0
    for n, (channel, said, reply) in enumerate(LINES):
        at = now - (len(LINES) - n) * 600
        mid += 1
        rows.append({"id": mid, "ts": at, "role": "user", "text": said, "channel": channel, "spoken": channel == "voice", "section": ""})
        mid += 1
        rows.append({"id": mid, "ts": at + 4, "role": "assistant", "text": reply, "channel": channel,
                     "spoken": channel == "voice" and n % 5 == 0, "section": "", "persona": "diablo",
                     "aloud": ("all", "cut", "none", "part", "short")[n % 5] if channel == "voice" else None})
    counts = {}
    for r in rows:
        counts[r["channel"]] = counts.get(r["channel"], 0) + 1
    return {"messages": rows, "more": False, "channels": counts, "now": now}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("X-Diablo-Token") != TOKEN:
            return self.reply(403, {"detail": "forbidden"})
        path = urlparse(self.path).path
        kind, _, rest = path[1:].partition("/")
        if kind in TAUGHT:
            path = "/" + rest
        if path == "/v1/coach":
            return self.reply(200, coach(kind))
        if path == "/v1/coach/words":
            return self.reply(200, {"words": WORDS_BY_COLOUR, "green_days": 3, "said": {}})
        if path != "/v1/history":
            return self.reply(404, {"detail": "not here"})
        query = urlparse(self.path).query
        self.reply(200, history() if "after=" not in query else {"messages": [], "more": False, "channels": {}, "now": time.time()})

    def do_POST(self):
        if self.headers.get("X-Diablo-Token") != TOKEN:
            return self.reply(403, {"detail": "forbidden"})
        if urlparse(self.path).path != "/v1/furigana":
            return self.reply(404, {"detail": "not here"})
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        self.reply(200, {"ok": True, "ruby": [readings(t) for t in body.get("texts", [])]})

    def reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
