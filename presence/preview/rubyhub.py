#!/usr/bin/env python3
"""A stand-in for the hub's POST /v1/furigana and GET /v1/history, for the furigana scenes.

    rubyhub.py PORT

Readings come from a small fixed word list instead of a real reader, in the shape hub/server.py
answers: per text, [base, reading] pairs in the order the bases occur. Only to "preview-token".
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
         "日本語": "にほんご", "勉強": "べんきょう", "上手": "じょうず", "電気": "でんき", "消": "け", "犬": "いぬ", "窓": "まど", "閉": "し", "雪": "ゆき"}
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
        if urlparse(self.path).path != "/v1/history":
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
