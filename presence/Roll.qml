import QtQuick
import "roll.js" as Rolling

Item {
    id: roll

    required property var style
    property var cards: []
    property var off: card => false
    property var veiled: card => false
    property real stagger: 0
    property bool talking: false
    property real faceY: 0
    property bool over: false
    property bool rightSide: true
    property real screenHeight: 1080
    property real edge: 12
    property real spacing: 10
    property bool still: false

    property bool labelled: false
    property bool expressive: false
    property real lipsyncDelay: 0
    property int size: roll.style.body
    property bool closable: true
    property var unsent: ({})
    property var spoken: null
    property var commands: null
    property var readings: null
    property var coach: null              // Coach.qml, for the practice card
    signal expressiveToggled(bool on)
    signal act(string verb)
    signal close(string id)
    signal pick(string id, int index)
    signal dismiss(string id)
    signal openWhole(var whole)

    readonly property real most: roll.screenHeight * 0.65
    property int count: 10
    property int quietMs: 15000
    property var linger: Rolling.LINGER_MS
    property int fadeMs: Rolling.FADE_MS

    property var entries: []
    property var evicted: ({})
    property var ages: ({})
    property real upper: roll.faceY
    property real lower: roll.faceY
    property real newestHeight: 0
    property bool up: false
    property int hovers: 0
    property bool pointed: false
    readonly property bool hovered: roll.hovers > 0 || span.hovered || roll.pointed
    property string shape: ""

    height: roll.screenHeight

    onCardsChanged: roll.refresh()
    onFaceYChanged: roll.lay()
    onOverChanged: roll.lay()
    onScreenHeightChanged: roll.lay()
    Component.onCompleted: roll.refresh()

    function refresh() {
        roll.take(Rolling.merge(roll.entries, roll.cards, roll.off, roll.evicted));
    }

    function rowOf(id: string): int {
        for (let i = 0; i < rows.count; i++) {
            if (rows.get(i).cid === id)
                return i;
        }
        return -1;
    }

    function seen(): var {
        return roll.entries.filter(e => !roll.veiled(e.card));
    }

    function leave(i: int, how: string) {
        if (rows.get(i).exit === "")
            rows.setProperty(i, "exit", how);
    }

    function sweep() {
        for (let i = rows.count - 1; i >= 0; i--) {
            if (rows.get(i).exit !== "" && bubbles.itemAt(i)?.done)
                rows.remove(i);
        }
    }

    function remove(id: string, how: string) {
        const entry = roll.entries.find(e => e.id === id);
        if (entry && !entry.live)
            roll.take(roll.entries.filter(e => e.id !== id), how);
    }

    function held(card: var): bool {
        return !!roll.commands && roll.commands.holds(card.id, Date.now() / 1000);
    }

    function covers(p: point): bool {
        return roll.up && p.x >= roll.x && p.x <= roll.x + roll.width && p.y >= roll.upper && p.y <= roll.lower;
    }

    function judge(ms: int) {
        const got = Rolling.age(roll.ages, roll.seen(), ms, roll.held, roll.linger, roll.talking);
        roll.ages = got.ages;
        for (let i = 0; i < rows.count; i++) {
            const spent = got.spent.includes(rows.get(i).cid);
            if (rows.get(i).exit === "" && rows.get(i).spent !== spent)
                rows.setProperty(i, "spent", spent);
        }
    }

    function expire(id: string) {
        const entry = roll.entries.find(e => e.id === id);
        if (!entry)
            return;
        roll.evicted[id] = Rolling.markOf(entry.card);
        roll.take(roll.entries.filter(e => e.id !== id), "here");
    }

    function take(next: var, how: var) {
        roll.entries = next;
        const seen = roll.seen();
        const ids = seen.map(e => e.id);
        for (let i = 0; i < rows.count; i++) {
            if (!ids.includes(rows.get(i).cid))
                roll.leave(i, how || "here");
        }
        for (let k = seen.length - 1; k >= 0; k--) {
            const e = seen[k];
            const row = { cid: e.id, json: JSON.stringify(e.card), live: e.live, faded: Rolling.faded(seen, k), exit: "" };
            const at = roll.rowOf(e.id);
            const after = k + 1 < seen.length ? roll.rowOf(seen[k + 1].id) : -1;
            if (at >= 0) {
                for (const name in row) {
                    if (rows.get(at)[name] !== row[name])
                        rows.setProperty(at, name, row[name]);
                }
                if (after >= 0 && at > after)
                    rows.move(at, after, 1);
            } else {
                rows.insert(after < 0 ? rows.count : after, Object.assign({ spent: false }, row));
            }
        }
        roll.judge(0);
        Qt.callLater(roll.lay);
    }

    function lay() {
        const up = [];
        for (let i = 0; i < bubbles.count; i++) {
            const slot = bubbles.itemAt(i);
            if (slot && slot.exit === "")
                up.push(slot);
        }
        roll.up = up.length > 0;
        if (!up.length) {
            roll.newestHeight = 0;
            roll.upper = roll.lower = roll.faceY;
            roll.shape = "";
            return;
        }
        const seen = roll.seen();
        const order = seen.map(e => e.id);
        const items = up.map(slot => {
            const i = order.indexOf(slot.cid);
            return { h: slot.height, keep: Rolling.keeps(seen, i), pinned: Rolling.pinned(seen[i].card) };
        });
        const got = Rolling.stack(items, { faceY: roll.faceY, over: roll.over, screenH: roll.screenHeight,
            edge: roll.edge, gap: roll.spacing, most: roll.most, count: roll.count });
        const shape = up.map(slot => `${slot.cid}:${slot.height}`).join() + got.below;
        const changed = shape !== roll.shape;
        roll.shape = shape;
        const stays = up.filter((slot, i) => got.y[i] !== null);
        const company = stays.some(slot => slot.placed);
        const oldest = up.findIndex((slot, i) => got.y[i] !== null && slot.placed);
        const rise = oldest < 0 ? 0 : got.y[oldest] - roll.faceY - up[oldest].rel;
        up.forEach((slot, i) => {
            if (got.y[i] === null)
                slot.exitBy = Math.min(rise, -40);
        });
        up.forEach((slot, i) => {
            if (got.y[i] === null)
                return;
            const rel = got.y[i] - roll.faceY;
            if (!slot.placed) {
                slot.rel = rel;
                slot.enter(company);
            } else if (changed && Math.abs(rel - slot.rel) > 0.5) {
                slot.glide(rel);
            } else {
                slot.rel = rel;
            }
        });
        roll.upper = got.top;
        roll.lower = got.bottom;
        const out = up.filter((slot, i) => got.y[i] === null).map(slot => slot.cid);
        if (out.length) {
            for (const e of roll.entries) {
                if (out.includes(e.id))
                    roll.evicted[e.id] = e.at;
            }
            roll.take(roll.entries.filter(e => !out.includes(e.id)), "up");
        }
        roll.newestHeight = up[up.length - 1].height;
    }

    // Where its cards are drawn, also the ones on their way out: {y, h} each.
    function drawn(): var {
        const out = [];
        for (let i = 0; i < bubbles.count; i++) {
            const slot = bubbles.itemAt(i);
            if (slot && slot.placed && slot.opacity > 0.01)
                out.push({ y: slot.y, h: slot.height });
        }
        return out;
    }

    function pageCard(): var {
        for (let i = bubbles.count - 1; i >= 0; i--) {
            const slot = bubbles.itemAt(i);
            if (slot && slot.exit === "" && slot.card.page && slot.resting && !slot.fading)
                return slot.card;
        }
        return null;
    }

    function pop() {
        if (roll.up)
            popUp.restart();
    }

    Timer {
        interval: roll.quietMs
        running: !roll.talking && !roll.hovered && roll.entries.some(e => !e.live) && Rolling.closing(roll.entries) !== roll.entries
        onTriggered: roll.take(Rolling.closing(roll.entries), "close")
    }

    Timer {
        interval: Rolling.TICK_MS
        repeat: true
        running: !roll.hovered && roll.entries.length > 1
        onTriggered: roll.judge(Rolling.TICK_MS)
    }

    NumberAnimation {
        id: popUp

        target: roll
        property: "opacity"
        from: 0
        to: 1
        duration: 220
    }

    ListModel {
        id: rows
    }

    Item {
        y: roll.upper
        width: roll.up ? roll.width : 0
        height: roll.up ? roll.lower - roll.upper : 0

        HoverHandler {
            id: span
        }
    }

    Repeater {
        id: bubbles

        model: rows

        Item {
            id: slot

            required property string cid
            required property string json
            required property bool live
            required property bool faded
            required property bool spent
            required property string exit
            readonly property bool fading: slot.spent && !roll.hovered && slot.exit === ""
            readonly property alias card: card
            property real rel: 0
            property real shift: 0
            property real shown: 0
            property bool placed: false
            property bool under: false
            property real exitBy: 0
            property bool done: false
            readonly property bool resting: slot.shown > 0.999 && Math.abs(slot.shift) < 0.5 && card.scale > 0.999

            function glide(to: real) {
                slide.stop();
                slot.shift = roll.still ? 0 : slot.shift + slot.rel - to;
                slot.rel = to;
                slide.start();
            }

            function enter(company: bool) {
                slot.placed = true;
                if (!roll.still && company) {
                    slot.shift = Math.min(slot.height + roll.spacing, 90);
                    slide.start();
                } else if (!roll.still) {
                    card.scale = 0.6;
                    grow.start();
                }
                appear.start();
            }

            width: roll.width
            height: card.height
            y: roll.faceY + slot.rel + slot.shift
            opacity: slot.shown * (slot.faded ? 0.92 : 1)
            z: slot.exit === "" ? 1 : 0

            onFadingChanged: {
                if (slot.exit !== "")
                    return;
                dim.stop();
                dim.to = slot.fading ? 0 : 1;
                dim.duration = slot.fading ? roll.fadeMs : 180;
                dim.start();
            }
            onHeightChanged: Qt.callLater(roll.lay)
            Component.onCompleted: Qt.callLater(roll.lay)
            onExitChanged: {
                dim.stop();
                if (slot.exit === "") {
                    goAway.stop();
                    slot.done = false;
                    card.scale = 1;
                    card.opacity = 1;
                    appear.start();
                    slide.start();
                } else {
                    goAway.start();
                }
                Qt.callLater(roll.lay);
            }

            Behavior on opacity { enabled: slot.resting; NumberAnimation { duration: 260 } }

            NumberAnimation {
                id: slide

                target: slot
                property: "shift"
                to: 0
                duration: 260
                easing.type: Easing.OutCubic
            }

            NumberAnimation {
                id: appear

                target: slot
                property: "shown"
                to: 1
                duration: 220
                easing.type: Easing.OutCubic
            }

            NumberAnimation {
                id: grow

                target: card
                property: "scale"
                to: 1
                duration: 300
                easing.type: Easing.OutBack
                easing.overshoot: 1.2
            }

            NumberAnimation {
                id: dim

                target: card
                property: "opacity"
                easing.type: Easing.InOutSine
                onFinished: if (slot.fading) roll.expire(slot.cid)
            }

            SequentialAnimation {
                id: goAway

                ParallelAnimation {
                    NumberAnimation { target: slot; property: "shown"; to: 0; duration: slot.exit === "close" ? 320 : 220; easing.type: Easing.OutCubic }
                    NumberAnimation { target: slot; property: "shift"; to: slot.exit === "up" && !roll.still ? slot.shift + slot.exitBy : slot.shift; duration: 260; easing.type: Easing.OutCubic }
                    NumberAnimation { target: card; property: "scale"; to: slot.exit !== "up" && !roll.still ? 0.92 : 1; duration: 280; easing.type: Easing.InCubic }
                }
                ScriptAction {
                    script: {
                        slot.done = true;
                        Qt.callLater(roll.sweep);
                    }
                }
            }

            onUnderChanged: roll.hovers += slot.under ? 1 : -1
            Component.onDestruction: if (slot.under) roll.hovers -= 1

            HoverHandler {
                onHoveredChanged: slot.under = hovered
            }

            Card {
                id: card

                readonly property var corner: Rolling.corners(card.mine, roll.rightSide)

                style: roll.style
                x: Rolling.indent(card.mine, roll.rightSide, roll.stagger)
                width: roll.width - roll.stagger
                enabled: slot.exit === ""
                transformOrigin: roll.rightSide ? Item.TopLeft : Item.TopRight
                info: JSON.parse(slot.json)
                sharp: card.corner.sharp
                round: card.corner.round
                labelled: roll.labelled
                size: roll.size
                closable: roll.closable
                expressive: roll.expressive
                lipsyncDelay: roll.lipsyncDelay
                unsent: roll.unsent[card.info.id] === true
                spoken: roll.spoken
                commands: roll.commands
                readings: roll.readings
                coach: roll.coach
                onExpressiveToggled: on => roll.expressiveToggled(on)
                onAct: verb => roll.act(verb)
                onPick: (id, index) => roll.pick(id, index)
                onOpenWhole: whole => roll.openWhole(whole)
                onClose: id => {
                    roll.close(id);
                    roll.remove(id, "here");
                }
                onDismiss: id => {
                    roll.dismiss(id);
                    roll.remove(id, "here");
                }
            }
        }
    }
}
