import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import "marks.js" as Mk

Scope {
    id: pointing

    required property string stateDir
    required property var style
    property point cursor: Qt.point(-1, -1)
    property var locateOrb: function () {
        return null;
    }
    property string hubUrl: ""
    property string hubToken: ""

    property var show: null
    property bool labelled: false
    readonly property var item: pointing.show?.item ?? null
    property var drawn: null
    property var play: ({ show: "", index: -1, over: true, need: -1 })
    property var resolved: ({})
    property int resolving: -1
    property bool loadedOnce: false
    readonly property bool running: !!pointing.show && !pointing.play.over
    readonly property var current: pointing.running && pointing.play.index >= 0 ? pointing.beatFor(pointing.play.index) : null
    readonly property bool wantsCursor: pointing.running && !pointing.spent && !!pointing.current && pointing.current.wait === "click"
    readonly property bool drawing: beatModel.count > 0
    readonly property string repo: `${Quickshell.shellDir}/..`
    // A question's option cards (hub/parts/desktop/choices.py) take the pointer: a click answers with that option,
    // the same as a tap in the app. Every other mark lets the pointer through.
    // A question that takes several picks is left to the apps, since one click here would settle it.
    readonly property string question: pointing.hubUrl !== "" && pointing.show?.item?.kind === "choices"
        && pointing.show.item.source?.multi !== true ? (pointing.show.item.source?.question ?? "") : ""
    property var choiceCards: []
    property int hot: 0
    property int chosen: 0
    property string chosenFor: ""

    // Layers stack in the order they come up, so after the central card opens over his marks they
    // come up once more, on top of it, where a question's cards can be read and clicked.
    property bool lowered: false

    property bool passing: false

    property bool staying: false
    readonly property bool lasting: pointing.staying && pointing.item?.kind === "pointing"
    readonly property bool spent: pointing.lasting && pointing.play.spent === true
    readonly property int closeSize: 30
    property var kept: []
    property int owed: 0
    property bool paying: false
    onLastingChanged: pointing.relast()
    onStayingChanged: pointing.settleOwed()
    onHubUrlChanged: pointing.settleOwed()

    function relast() {
        for (let i = 0; i < beatModel.count; i++)
            beatModel.setProperty(i, "stays", pointing.lasting && beatModel.get(i).lasts);
        pointing.measure();
        if (pointing.running)
            pointing.tick();
    }

    function closeAt(area: var): var {
        return pointing.kept.length ? Mk.closeSpot(Mk.toLocal(Mk.marksOn(pointing.kept, area, pointing.screens()), area), pointing.closeSize, area) : null;
    }

    function dismiss() {
        pointing.finish();
        pointing.owed = pointing.item?.id ?? 0;
        pointing.settleOwed();
    }

    function finish() {
        pointing.play = { show: pointing.show?.show ?? "", index: -1, over: true, need: -1 };
        pointing.retire();
    }

    function settleOwed() {
        if (pointing.owed <= 0 || pointing.paying || !pointing.staying || pointing.hubUrl === "")
            return;
        const id = pointing.owed;
        const xhr = new XMLHttpRequest();
        pointing.paying = true;
        xhr.onreadystatechange = () => {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            pointing.paying = false;
            const settled = (xhr.status >= 200 && xhr.status < 300) || xhr.status === 404;
            if (settled && pointing.owed === id)
                pointing.owed = 0;
            else if (settled)
                pointing.settleOwed();
        };
        xhr.open("POST", `${pointing.hubUrl.replace(/\/$/, "")}/v1/screen/items/${id}`);
        xhr.setRequestHeader("X-Diablo-Token", pointing.hubToken);
        xhr.setRequestHeader("Content-Type", "application/json");
        xhr.send(JSON.stringify({ action: "hide" }));
    }

    // Where its marks are drawn, in Hyprland's global coordinates.
    function areas(): var {
        const out = [];
        for (let i = 0; i < beatModel.count && !pointing.lowered; i++) {
            for (const mark of JSON.parse(beatModel.get(i).json)) {
                const box = Mk.bounds([mark], 60);
                if (box)
                    out.push([box.x, box.y, box.w, box.h]);
            }
        }
        for (const area of pointing.lowered ? [] : pointing.screens()) {
            const at = pointing.closeAt(area);
            if (at)
                out.push([area.x + at.x, area.y + at.y, at.w, at.h]);
        }
        return out;
    }

    function raise() {
        if (pointing.drawing)
            raiseSoon.restart();
    }

    Timer {
        id: raiseSoon

        interval: 80
        onTriggered: {
            pointing.lowered = true;
            Qt.callLater(() => pointing.lowered = false);
        }
    }

    function pick(num: int) {
        const id = pointing.question;
        if (!id || num < 1 || pointing.chosenFor === id || pointing.hubUrl === "")
            return;
        pointing.chosen = num;
        pointing.chosenFor = id;
        const xhr = new XMLHttpRequest();
        xhr.onreadystatechange = () => {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            // Refused (a locked desk, an answer that already came from elsewhere): the cards stay
            // clickable unless the question is gone, in which case the hub takes them down.
            if ((xhr.status < 200 || xhr.status >= 300) && pointing.chosenFor === id) {
                console.log(`choice ${num} for ${id} refused: ${xhr.status} ${xhr.responseText}`);
                pointing.chosen = 0;
                pointing.chosenFor = "";
            }
        };
        xhr.open("POST", `${pointing.hubUrl.replace(/\/$/, "")}/v1/questions/${encodeURIComponent(id)}/answer`);
        xhr.setRequestHeader("X-Diablo-Token", pointing.hubToken);
        xhr.setRequestHeader("Content-Type", "application/json");
        xhr.send(JSON.stringify({ choices: [num - 1], source: "desktop" }));
    }

    function beatFor(n: int): var {
        const beat = Mk.beatAt(pointing.show, n);
        if (!beat)
            return null;
        return beat.lazy ? (pointing.resolved[n] ?? null) : beat;
    }

    function screens(): var {
        return Quickshell.screens.map(s => ({ x: s.x, y: s.y, w: s.width, h: s.height }));
    }

    function load(text: string) {
        let body = null;
        try {
            body = JSON.parse(text);
        } catch (e) {
            return;
        }
        if (!body || typeof body !== "object")
            return;
        const first = !pointing.loadedOnce;
        pointing.loadedOnce = true;
        const last = Math.max(body.at ?? 0, ...((body.beats ?? []).map(b => b.at ?? 0)));
        if (body.show !== (pointing.show?.show ?? "")) {
            pointing.resolved = {};
            pointing.resolving = -1;
            resolver.running = false;
        }
        pointing.show = body;
        if (body.cleared || (first && Date.now() / 1000 - last > 30)) {
            pointing.finish();
            if (!body.cleared && body.item?.kind === "pointing") {
                pointing.owed = body.item.id ?? 0;
                pointing.settleOwed();
            }
            return;
        }
        pointing.tick();
    }

    function tick() {
        const before = pointing.play;
        const next = Mk.advance(pointing.show, before, Date.now(), { x: pointing.cursor.x, y: pointing.cursor.y }, pointing.resolved,
            { cps: pointing.show?.cps ?? 15, lingerMs: pointing.show?.linger ? pointing.show.linger * 1000 : undefined, stay: pointing.lasting });
        pointing.play = next;
        if (next.spent && !before.spent) {
            pointing.retire("", next.show);
            if (!pointing.kept.length) {
                pointing.dismiss();
                return;
            }
        }
        if (next.over) {
            if (pointing.lasting)
                pointing.dismiss();
            else
                pointing.retire();
            return;
        }
        if (next.index !== before.index || next.show !== before.show)
            pointing.present(next.show, next.index);
        if (next.need >= 0 && pointing.resolving < 0)
            pointing.resolve(next.need);
    }

    function present(showId: string, n: int) {
        const beat = pointing.beatFor(n);
        if (!beat)
            return;
        const keep = Mk.keepsEarlier(beat);
        pointing.retire(keep ? showId : "", showId);
        const orb = pointing.locateOrb();
        const cursor = pointing.cursor.x >= 0 ? { x: pointing.cursor.x, y: pointing.cursor.y } : null;
        const marks = Mk.stage(Mk.withCaption(beat), pointing.screens(), orb, cursor);
        const lasts = Mk.lasting(beat, marks);
        const parts = pointing.lasting && lasts.length && lasts.length < marks.length ? [marks.filter(m => !lasts.includes(m)), lasts] : [marks];
        for (const part of parts) {
            const whole = part.length > 0 && part.every(m => lasts.includes(m));
            beatModel.append({ key: `${showId}:${n}`, show: showId, json: JSON.stringify(part), live: true, keep: keep,
                lasts: whole, stays: pointing.lasting && whole });
        }
        pointing.measure();
    }

    function measure() {
        let all = [], kept = [];
        for (let i = 0; i < beatModel.count; i++) {
            const row = beatModel.get(i);
            if (row.live && row.stays)
                kept = kept.concat(JSON.parse(row.json));
            if (row.live && row.show === (pointing.show?.show ?? ""))
                all = all.concat(JSON.parse(row.json));
        }
        pointing.drawn = Mk.bounds(all);
        pointing.kept = kept;
        const cards = pointing.question ? all.filter(m => m.kind === "choice" && m.num > 0) : [];
        // Only a changed set of cards rebuilds the hit boxes, and that drops the hover with them.
        if (JSON.stringify(cards) !== JSON.stringify(pointing.choiceCards)) {
            pointing.choiceCards = cards;
            pointing.hot = 0;
        }
        if (pointing.chosenFor !== pointing.question) {
            pointing.chosen = 0;
            pointing.chosenFor = "";
        }
    }

    function retire(except, lasting) {
        let gone = false;
        for (let i = 0; i < beatModel.count; i++) {
            const row = beatModel.get(i);
            if ((except && row.show === except) || (lasting && row.stays && row.show === lasting))
                continue;
            beatModel.setProperty(i, "live", false);
            gone = true;
        }
        if (gone)
            sweep.restart();
        pointing.measure();
    }

    function resolve(n: int) {
        const beat = Mk.beatAt(pointing.show, n);
        if (!beat)
            return;
        pointing.resolving = n;
        resolver.showId = pointing.show.show;
        resolver.command = [`${pointing.repo}/.venv-voice/bin/python`, "-m", "hub.parts.desktop.pointing", "resolve", JSON.stringify(beat)];
        resolver.running = true;
        resolveTimeout.restart();
    }

    function settle(n: int, beat: var) {
        if (n < 0 || resolver.showId !== (pointing.show?.show ?? ""))
            return;
        const next = Object.assign({}, pointing.resolved);
        next[n] = beat;
        pointing.resolved = next;
        pointing.resolving = -1;
        pointing.tick();
    }

    ListModel {
        id: beatModel
    }

    Timer {
        id: sweep

        interval: 600
        onTriggered: {
            for (let i = beatModel.count - 1; i >= 0; i--) {
                if (!beatModel.get(i).live)
                    beatModel.remove(i);
            }
        }
    }

    Timer {
        interval: 100
        repeat: true
        running: pointing.running && !pointing.spent
        onTriggered: pointing.tick()
    }

    Process {
        id: resolver

        property string showId: ""

        workingDirectory: pointing.repo
        stdout: SplitParser {
            onRead: line => {
                let got = null;
                try {
                    got = JSON.parse(line);
                } catch (e) {
                    return;
                }
                if (got && got.beat) {
                    resolveTimeout.stop();
                    pointing.settle(pointing.resolving, got.beat);
                }
            }
        }
        onExited: pointing.giveUp()
    }

    function giveUp() {
        resolveTimeout.stop();
        if (pointing.resolving < 0)
            return;
        const beat = Mk.beatAt(pointing.show, pointing.resolving) ?? {};
        pointing.settle(pointing.resolving, Object.assign({}, beat, { lazy: false, marks: [] }));
    }

    Timer {
        id: resolveTimeout

        interval: 12000
        onTriggered: {
            resolver.running = false;
            pointing.giveUp();
        }
    }

    FileView {
        id: marksFile

        property bool seen: false

        path: pointing.stateDir + "/marks.json"
        watchChanges: true
        printErrors: false
        onFileChanged: marksFile.reload()
        onLoaded: {
            marksFile.seen = true;
            pointing.load(marksFile.text());
        }
    }

    Timer {
        interval: 2000
        repeat: true
        running: !marksFile.seen
        onTriggered: marksFile.reload()
    }

    Variants {
        model: Quickshell.screens

        PanelWindow {
            id: overlay

            required property var modelData
            readonly property var area: ({ x: overlay.modelData.x, y: overlay.modelData.y, w: overlay.modelData.width, h: overlay.modelData.height })

            screen: overlay.modelData
            visible: pointing.drawing && !pointing.lowered
            color: "transparent"
            exclusionMode: ExclusionMode.Ignore
            WlrLayershell.layer: WlrLayer.Overlay
            WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
            WlrLayershell.namespace: "diablo-marks"
            readonly property var closeSpot: pointing.closeAt(overlay.area)
            // Only the option cards and the close button on this monitor take the pointer; everywhere else it passes through.
            mask: Region {
                Region {
                    item: !pointing.passing && overlay.closeSpot ? closer : null
                }
                Region {
                    item: !pointing.passing && hits.model && hits.count > 0 ? hits.itemAt(0) : null
                }
                Region {
                    item: !pointing.passing && hits.model && hits.count > 1 ? hits.itemAt(1) : null
                }
                Region {
                    item: !pointing.passing && hits.model && hits.count > 2 ? hits.itemAt(2) : null
                }
                Region {
                    item: !pointing.passing && hits.model && hits.count > 3 ? hits.itemAt(3) : null
                }
            }

            anchors {
                top: true
                bottom: true
                left: true
                right: true
            }

            DrawnOutline {
                style: pointing.style
                shown: pointing.labelled
                item: pointing.item
                box: pointing.drawn ? Mk.toLocal([{ kind: "node", box: pointing.drawn }], overlay.area)[0]?.box ?? null : null
            }

            Repeater {
                model: beatModel

                Marks {
                    required property string json
                    required property bool live
                    required property bool keep

                    anchors.fill: parent
                    style: pointing.style
                    hot: pointing.hot
                    chosen: pointing.chosen
                    shown: live
                    stagger: keep ? 300 : 140
                    marks: Mk.toLocal(JSON.parse(json), overlay.area)
                }
            }

            Rectangle {
                id: closer

                property var spot: ({ x: 0, y: 0 })

                x: closer.spot.x
                y: closer.spot.y
                width: pointing.closeSize
                height: pointing.closeSize
                radius: pointing.closeSize / 2
                color: closeMouse.containsMouse ? pointing.style.ember : pointing.style.overlay
                border.width: 1.5
                border.color: pointing.style.ember
                opacity: overlay.closeSpot ? 1 : 0

                Connections {
                    target: overlay

                    function onCloseSpotChanged() {
                        if (overlay.closeSpot)
                            closer.spot = overlay.closeSpot;
                    }
                }

                Behavior on opacity { NumberAnimation { duration: 240; easing.type: Easing.OutCubic } }
                Behavior on color { ColorAnimation { duration: 120 } }

                Repeater {
                    model: [45, -45]

                    Rectangle {
                        required property var modelData

                        anchors.centerIn: parent
                        width: 14
                        height: 2
                        radius: 1
                        rotation: modelData
                        color: closeMouse.containsMouse ? pointing.style.emberText : pointing.style.ink
                        antialiasing: true
                    }
                }

                MouseArea {
                    id: closeMouse

                    anchors.fill: parent
                    enabled: !!overlay.closeSpot
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: pointing.dismiss()
                }
            }

            // One hit box per card on this monitor (at most four); each is its own piece of the mask.
            Repeater {
                id: hits

                model: Mk.toLocal(pointing.choiceCards, overlay.area)

                MouseArea {
                    required property var modelData

                    x: modelData.box.x
                    y: modelData.box.y
                    width: modelData.box.w
                    height: modelData.box.h
                    hoverEnabled: true
                    cursorShape: pointing.chosenFor ? Qt.ArrowCursor : Qt.PointingHandCursor
                    onContainsMouseChanged: {
                        if (containsMouse)
                            pointing.hot = modelData.num;
                        else if (pointing.hot === modelData.num)
                            pointing.hot = 0;
                    }
                    onClicked: pointing.pick(modelData.num)
                }
            }
        }
    }
}
