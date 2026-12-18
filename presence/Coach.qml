import QtQuick

// The practice session as the hub sees it (GET /v1/coach), for what the practice card cannot get from the ears: the
// language practised (its name and pitch standard), how each question went and how many the session has. The card
// asks again with refresh() when its question or its last answer changes. play() hands a list of hub paths (a take,
// the target, one kana of either) to `player`, which the shell gives it: fetching and playing a wav needs a process.
QtObject {
    id: coach

    property string hubUrl: ""
    property string hubToken: ""
    property var view: null
    property var player: null       // function (urls, token): plays the wavs one after another
    property bool asking: false
    property bool again: false
    readonly property var language: coach.view?.language ?? null
    readonly property var session: coach.view?.session ?? null

    onHubUrlChanged: if (coach.hubUrl)
        coach.refresh()

    function refresh() {
        wait.restart();
    }

    function fetch() {
        if (!coach.hubUrl)
            return;
        if (coach.asking) {
            coach.again = true;
            return;
        }
        coach.asking = true;
        const xhr = new XMLHttpRequest();
        xhr.onreadystatechange = () => {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            coach.asking = false;
            if (xhr.status >= 200 && xhr.status < 300) {
                try {
                    coach.view = JSON.parse(xhr.responseText);
                } catch (e) {}
            }
            if (coach.again) {
                coach.again = false;
                coach.fetch();
            }
        };
        xhr.open("GET", coach.hubUrl.replace(/\/+$/, "") + "/v1/coach");
        xhr.setRequestHeader("X-Diablo-Token", coach.hubToken);
        xhr.send();
    }

    function play(paths: var) {
        const urls = (paths ?? []).filter(p => !!p).map(p => coach.hubUrl.replace(/\/+$/, "") + p);
        if (!coach.hubUrl || !urls.length)
            return false;
        coach.lastPlayed = urls;
        if (typeof coach.player === "function")
            coach.player(urls, coach.hubToken);
        return true;
    }

    property var lastPlayed: []

    property Timer wait: Timer {
        interval: 300
        onTriggered: coach.fetch()
    }
}
