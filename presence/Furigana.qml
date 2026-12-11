import QtQuick
import "furigana.js" as Furi

// The readings of the kanji in what he shows, from the hub (POST /v1/furigana). A text asks for
// them with want(); every text asked for in the same moment goes in one request, and each answer
// is kept for as long as the presence runs. got() is null until a text has its answer.
QtObject {
    id: furigana

    property string hubUrl: ""
    property string hubToken: ""
    property var known: ({})
    property var pending: ({})
    property var queue: []
    property real quietUntil: 0
    property int version: 0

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
        for (const text of texts)
            furigana.known[text] = readings[text];
        furigana.version += 1;
    }

    function send() {
        if (!furigana.hubUrl || Date.now() < furigana.quietUntil) {
            furigana.queue = [];
            return;
        }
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
