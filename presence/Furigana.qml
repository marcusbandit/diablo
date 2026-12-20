import QtQuick
import "furigana.js" as Furi
import "practice.js" as Practice

// The readings of the kanji in what he shows, from the hub (POST /v1/furigana). A text asks for
// them with want(); every text asked for in the same moment goes in one request, and each answer
// is kept for as long as the presence runs. got() is null until a text has its answer.
// It also keeps his practice words (GET /v1/coach/words) as `practiceWords`, for the texts that underline them: asked for
// when a text first wants them, again at most every two minutes, and at once after an answer moved a colour.
QtObject {
    id: furigana

    property string hubUrl: ""
    property string hubToken: ""
    property var known: ({})
    property var pending: ({})
    property var queue: []
    property real quietUntil: 0
    property int version: 0
    readonly property int most: 400
    property var practiceWords: null
    property real wordsAt: 0
    property bool wordsAsked: false
    readonly property int wordsEvery: 120000

    function wantWords() {
        if (Date.now() - furigana.wordsAt >= furigana.wordsEvery)
            furigana.fetchWords();
    }

    function fetchWords() {
        if (!furigana.hubUrl || furigana.wordsAsked)
            return;
        furigana.wordsAsked = true;
        const xhr = new XMLHttpRequest();
        xhr.onreadystatechange = () => {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            furigana.wordsAsked = false;
            furigana.wordsAt = Date.now();
            if (xhr.status < 200 || xhr.status >= 300)
                return;
            try {
                const next = Practice.known(JSON.parse(xhr.responseText));
                if (JSON.stringify(next) !== JSON.stringify(furigana.practiceWords ?? []))
                    furigana.practiceWords = next;
            } catch (e) {}
        };
        xhr.open("GET", furigana.hubUrl.replace(/\/+$/, "") + "/v1/coach/words");
        xhr.setRequestHeader("X-Diablo-Token", furigana.hubToken);
        xhr.send();
    }

    onHubUrlChanged: if (furigana.wordsAt === 0 && furigana.hubUrl)
        Qt.callLater(furigana.wantWords)

    function got(text: string, version: int): var {
        return Object.prototype.hasOwnProperty.call(furigana.known, text) ? furigana.known[text] : null;
    }

    function want(text: string) {
        if (!Furi.hasKanji(text) || Object.prototype.hasOwnProperty.call(furigana.known, text) || furigana.pending[text])
            return;
        furigana.queue.push(text);
        if (!furigana.batch.running)
            furigana.batch.start();
    }

    function keep(readings: var) {
        const texts = Object.keys(readings);
        if (!texts.length)
            return;
        for (const text of texts) {
            delete furigana.known[text];
            furigana.known[text] = readings[text];
        }
        const held = Object.keys(furigana.known);
        for (let k = 0; k < held.length - furigana.most; k++)
            delete furigana.known[held[k]];
        furigana.version += 1;
    }

    function later() {
        if (!furigana.queue.length || furigana.batch.running)
            return;
        furigana.batch.interval = Math.max(50, furigana.quietUntil - Date.now(), furigana.hubUrl ? 0 : 2000);
        furigana.batch.start();
    }

    function send() {
        furigana.batch.interval = 50;
        if (!furigana.hubUrl || Date.now() < furigana.quietUntil)
            return furigana.later();
        const next = Furi.plan(furigana.queue, furigana.known, furigana.pending);
        furigana.queue = next.rest;
        const skipped = {};
        for (const text of next.skip)
            skipped[text] = [];
        furigana.keep(skipped);
        if (next.rest.length)
            furigana.batch.start();
        if (!next.send.length)
            return;
        for (const text of next.send)
            furigana.pending[text] = true;
        const xhr = new XMLHttpRequest();
        xhr.onreadystatechange = () => {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            let reply = null;
            try {
                reply = JSON.parse(xhr.responseText);
            } catch (e) {}
            for (const text of next.send)
                delete furigana.pending[text];
            const answer = Furi.take(next.send, xhr.status, reply);
            if (answer.quietMs > 0)
                furigana.quietUntil = Date.now() + answer.quietMs;
            furigana.keep(answer.readings);
            for (const text of next.send) {
                if (!Object.prototype.hasOwnProperty.call(answer.readings, text))
                    furigana.queue.push(text);
            }
            furigana.later();
        };
        xhr.open("POST", furigana.hubUrl.replace(/\/+$/, "") + "/v1/furigana");
        xhr.setRequestHeader("Content-Type", "application/json");
        xhr.setRequestHeader("X-Diablo-Token", furigana.hubToken);
        xhr.send(JSON.stringify({ texts: next.send }));
    }

    property Timer batch: Timer {
        interval: 50
        onTriggered: furigana.send()
    }
}
