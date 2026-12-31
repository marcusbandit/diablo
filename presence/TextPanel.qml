import QtQuick
import Quickshell
import Quickshell.Hyprland
import Quickshell.Wayland
import "busy.js" as Busy
import "textpanel.js" as Text

PanelWindow {
    id: panel

    required property var style
    required property var place
    required property var face
    required property var cards
    property var words: ({})
    property var turns: []
    property var live: null
    property real heard: 0
    property string moment: ""
    property string step: ""
    property bool on: false
    property bool bare: false
    property bool touchable: true
    property bool passing: false
    property real taken: 0
    property real under: 0
    property var pages: []
    property var fallback: null
    property var where: null
    property bool still: false

    readonly property real margin: 12
    readonly property real gap: 8
    readonly property real tall: 40
    readonly property var room: ({ w: panel.width, h: panel.height })
    readonly property var inset: Text.inset(Hyprland.monitorFor(panel.where)?.lastIpcObject?.reserved, { w: panel.where?.width ?? 0, h: panel.where?.height ?? 0 }, panel.room)
    readonly property real drop: Text.drop(panel.place.corner, panel.margin, panel.inset, panel.taken)
    readonly property real most: panel.height - panel.drop - panel.tall - panel.gap - panel.margin
    readonly property string doing: Text.status({ mood: panel.face.mood, live: liveLine.text, pill: Busy.pillText({ mood: panel.face.mood, moment: panel.moment,
        dictating: panel.face.dictating, control: panel.face.control, step: panel.step, busy: panel.face.thinkingBehind }) }, panel.words)
    readonly property bool barShown: panel.place.fixed && !panel.covered && !panel.bare && (sample.running || (panel.on && (panel.doing !== "" || panel.cards.up || drag.active)))
    readonly property bool cardsShown: panel.on && !panel.covered && panel.cards.up
    readonly property bool held: drag.active || barHover.hovered || (panel.on && panel.cards.hovered)
    readonly property var full: Hyprland.monitors.values.filter(m => Text.isFull(m.activeWorkspace)).map(m => m.name)
    readonly property bool covered: panel.full.includes(panel.where?.name ?? "")
    readonly property var choices: ({ focused: Hyprland.focusedMonitor?.name ?? panel.fallback?.name ?? "", names: Quickshell.screens.map(s => s.name), full: panel.full })
    readonly property alias home: slot
    readonly property alias bar: bar
    readonly property alias sample: sample
    property string said: ""

    onDoingChanged: if (panel.doing !== "") panel.said = panel.doing
    onChoicesChanged: Qt.callLater(panel.move)
    onHeldChanged: panel.move()
    onDropChanged: panel.settle(true)
    onRoomChanged: panel.settle(false)
    onVisibleChanged: if (panel.visible) Hyprland.refreshMonitors()
    Component.onCompleted: {
        panel.said = panel.doing;
        panel.move();
        panel.settle(false);
    }

    function move() {
        const wanted = Text.monitor(panel.choices.focused, panel.choices.names, panel.choices.full, panel.where?.name ?? "");
        const next = Quickshell.screens.find(s => s.name === wanted) ?? null;
        if (panel.held || !next || next === panel.where)
            return;
        panel.where = next;
        Hyprland.refreshMonitors();
    }

    function settle(glide: bool) {
        if (drag.active)
            return;
        const x = Text.across(panel.place.corner, panel.room, bar.width, panel.margin), y = panel.drop;
        slide.stop();
        if (glide && panel.visible && !panel.still) {
            slideX.to = x;
            slideY.to = y;
            slide.start();
        } else {
            bar.x = x;
            bar.y = y;
        }
    }

    function land() {
        const corner = Text.nearest(bar.x, panel.room, bar.width, panel.margin);
        if (corner === panel.place.corner)
            panel.settle(true);
        else
            panel.place.choose({ corner: corner });
    }

    function origin(): point {
        return Qt.point((panel.where?.x ?? 0) + panel.inset.left, (panel.where?.y ?? 0) + panel.inset.top);
    }

    function covers(at: point): bool {
        const o = panel.origin();
        return panel.on && panel.cards.covers(Qt.point(at.x - o.x - slot.x, at.y - o.y - slot.y));
    }

    function areas(): var {
        if (!panel.visible)
            return [];
        const o = panel.origin();
        const out = bar.opacity > 0.01 ? [[o.x + bar.x, o.y + bar.y, bar.width, bar.height]] : [];
        for (const card of panel.on ? panel.cards.drawn() : [])
            out.push([o.x + slot.x + panel.cards.x, o.y + slot.y + card.y, panel.cards.width, card.h]);
        return out;
    }

    Connections {
        target: panel.place

        function onChanged() {
            sample.restart();
            panel.settle(true);
        }
    }

    Timer {
        id: sample

        interval: 4000
    }

    Timer {
        id: leaving

        interval: 700
    }

    onCardsShownChanged: if (!panel.cardsShown) leaving.restart()

    visible: !panel.covered && (panel.barShown || panel.cardsShown || bar.opacity > 0.01 || (panel.on && leaving.running))
    screen: panel.where
    color: "transparent"
    exclusionMode: ExclusionMode.Normal
    WlrLayershell.layer: WlrLayer.Top
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
    WlrLayershell.namespace: "diablo-text"
    mask: Region {
        item: panel.barShown && !panel.passing ? bar : null

        Region {
            item: panel.cardsShown && panel.touchable && !panel.passing ? cardsHit : null
        }

        Region {
            item: panel.pages[0] ?? null
            intersection: Intersection.Subtract
        }

        Region {
            item: panel.pages[1] ?? null
            intersection: Intersection.Subtract
        }
    }

    anchors {
        top: true
        bottom: true
        left: true
        right: true
    }

    LiveLine {
        id: liveLine

        style: panel.style
        words: panel.words
        turns: panel.turns
        live: panel.live
        heard: panel.heard
        opacity: 0
    }

    ParallelAnimation {
        id: slide

        NumberAnimation {
            id: slideX

            target: bar
            property: "x"
            duration: 240
            easing.type: Easing.OutCubic
        }

        NumberAnimation {
            id: slideY

            target: bar
            property: "y"
            duration: 240
            easing.type: Easing.OutCubic
        }
    }

    Rectangle {
        id: bar

        width: Text.width(panel.room, panel.style.cardWidth, panel.margin)
        height: panel.tall
        radius: panel.style.radius
        color: Qt.rgba(0.06, 0.07, 0.08, 0.95)
        border.width: 1
        border.color: panel.style.tint(panel.style.line, panel.face.hue, panel.doing !== "" ? 0.5 : 0)
        opacity: panel.barShown ? 1 : 0

        Behavior on opacity { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
        Behavior on border.color { ColorAnimation { duration: 200 } }

        Rectangle {
            id: dot

            x: 16
            anchors.verticalCenter: parent.verticalCenter
            width: 10
            height: 10
            radius: 5
            color: panel.face.hue

            SequentialAnimation on opacity {
                running: panel.barShown && !panel.still && panel.face.mood !== "speaking" && panel.doing !== ""
                loops: Animation.Infinite
                onRunningChanged: if (!running) dot.opacity = 1
                NumberAnimation { to: 0.35; duration: 700; easing.type: Easing.InOutSine }
                NumberAnimation { to: 1; duration: 700; easing.type: Easing.InOutSine }
            }
        }

        Text {
            id: who

            x: 36
            anchors.verticalCenter: parent.verticalCenter
            textFormat: Text.PlainText
            text: panel.face.persona === "milim" ? "Milim" : "Diablo"
            color: panel.style.speakerColor(panel.face.persona)
            font.family: panel.style.family
            font.pixelSize: panel.style.normal
            font.weight: Font.Bold
        }

        Text {
            anchors.left: who.right
            anchors.leftMargin: 10
            anchors.right: parent.right
            anchors.rightMargin: 16
            anchors.baseline: who.baseline
            horizontalAlignment: Text.AlignRight
            elide: Text.ElideRight
            maximumLineCount: 1
            textFormat: Text.PlainText
            text: panel.said
            opacity: panel.doing !== "" ? 1 : 0
            color: panel.style.text
            font.family: panel.style.family
            font.pixelSize: panel.style.normal
            font.features: { "tnum": 1 }

            Behavior on opacity { NumberAnimation { duration: 180 } }
        }

        HoverHandler {
            id: barHover

            cursorShape: drag.active ? Qt.ClosedHandCursor : Qt.OpenHandCursor
        }

        DragHandler {
            id: drag

            property point from: Qt.point(0, 0)

            target: null
            enabled: panel.barShown
            onActiveChanged: {
                if (drag.active) {
                    slide.stop();
                    drag.from = Qt.point(bar.x, bar.y);
                    return;
                }
                panel.land();
            }
            onTranslationChanged: {
                if (!drag.active)
                    return;
                const at = Text.held({ x: drag.from.x + drag.translation.x, y: drag.from.y + drag.translation.y }, panel.room, { w: bar.width, h: bar.height });
                bar.x = at.x;
                bar.y = at.y;
            }
        }
    }

    Item {
        id: slot

        x: bar.x
        y: panel.bare ? Math.max(0, panel.under - panel.inset.top) + panel.gap : bar.y + bar.height + panel.gap
        width: bar.width
        height: panel.height - slot.y
        clip: true
    }

    Item {
        id: cardsHit

        x: slot.x
        y: slot.y + panel.cards.upper
        width: slot.width
        height: Math.max(0, panel.cards.lower - panel.cards.upper)
    }
}
