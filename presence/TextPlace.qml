import QtQuick
import Quickshell
import Quickshell.Io
import "textpanel.js" as Text

Scope {
    id: place

    required property string stateDir
    property string hubUrl: ""
    property string hubToken: ""
    property var kept: Text.read(null)
    property bool known: false
    property var heard: null
    property int sending: 0
    readonly property bool fixed: place.kept.mode === "panel"
    readonly property string corner: place.kept.corner
    readonly property alias file: textFile
    signal changed()
    onHubUrlChanged: if (place.known && place.kept.unsent) place.tell()

    function keep(next: var) {
        const moved = next.mode !== place.kept.mode || next.corner !== place.kept.corner;
        place.kept = next;
        textFile.setText(JSON.stringify(next));
        if (moved)
            place.changed();
    }

    function choose(asked: var) {
        const next = Text.change(place.kept, asked);
        if (!next)
            return;
        place.keep(next);
        place.tell();
    }

    function tell() {
        if (place.hubUrl === "")
            return;
        const xhr = new XMLHttpRequest();
        place.sending += 1;
        xhr.onreadystatechange = () => {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            place.sending -= 1;
            if (xhr.status !== 200)
                return;
            const at = Text.read(JSON.parse(xhr.responseText)).at;
            place.keep(Object.assign({}, place.kept, { at: Math.max(at, place.kept.at), unsent: place.sending > 0 }));
        };
        xhr.open("POST", place.hubUrl.replace(/\/$/, "") + "/v1/screen/text");
        xhr.setRequestHeader("X-Diablo-Token", place.hubToken);
        xhr.setRequestHeader("Content-Type", "application/json");
        xhr.send(JSON.stringify({ mode: place.kept.mode, corner: place.kept.corner }));
    }

    function hear(hub: var) {
        place.heard = hub;
        if (!place.known || place.sending > 0)
            return;
        if (place.kept.unsent) {
            place.tell();
            return;
        }
        const next = Text.news(hub, place.kept);
        if (next)
            place.keep(next);
    }

    function start(saved: var) {
        place.kept = Text.read(saved);
        place.known = true;
        place.hear(place.heard);
    }

    FileView {
        id: textFile

        property bool seen: false

        path: place.stateDir + "/text-place.json"
        printErrors: false
        onLoaded: {
            textFile.seen = true;
            let saved = null;
            try {
                saved = JSON.parse(textFile.text());
            } catch (e) {
                console.log(`text-place.json is not readable: ${e}`);
            }
            if (!place.known)
                place.start(saved);
        }
        onLoadFailed: {
            textFile.seen = true;
            if (!place.known)
                place.start(null);
        }
    }
}
