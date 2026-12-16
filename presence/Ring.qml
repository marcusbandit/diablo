import QtQuick
import Quickshell
import Quickshell.Wayland

// The ring of a live session (voice/live.py, live.json): on the control his words are taken to mean, over every app and
// under the pointer's reach. It slides while the guess changes, fills when the control is pressed, and turns yellow on
// one that he has to press himself. Several that fit equally well get a ring and a number each.
PanelWindow {
    id: overlay

    required property var style
    // {box: [x, y, w, h] in Hyprland's global coordinates, state: "guess" | "pressed" | "hold"}, or null.
    property var ring: null
    // The boxes of several that fit equally well, in the order of their numbers.
    property var ties: []
    property string persona: "diablo"
    property bool still: false
    // Up all through a session, so the first ring does not wait for a window.
    property bool on: false

    readonly property int gap: 4
    readonly property var box: overlay.ring?.box ?? null
    readonly property string step: overlay.ring?.state ?? ""
    readonly property bool here: !!overlay.box && !!overlay.screen
    // Where it is drawn, for Boxes.qml, or null while nothing is. The pulse grows it a little.
    readonly property var area: mark.opacity > 0.01 && overlay.visible ? { x: mark.x - 6, y: mark.y - 6, w: mark.width + 12, h: mark.height + 12 } : null

    function areas(): var {
        const tied = overlay.ties.map(box => ({ x: box[0] - overlay.originX - 18, y: box[1] - overlay.originY - 18, w: box[2] + 28, h: box[3] + 28 }));
        return overlay.area ? [overlay.area, ...tied] : tied;
    }

    readonly property real originX: overlay.screen?.x ?? 0
    readonly property real originY: overlay.screen?.y ?? 0

    visible: overlay.on || overlay.ties.length > 0 || overlay.here || mark.opacity > 0.01
    color: "transparent"
    exclusionMode: ExclusionMode.Ignore
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
    WlrLayershell.namespace: "diablo-ring"
    mask: Region {}

    anchors {
        top: true
        bottom: true
        left: true
        right: true
    }

    onBoxChanged: {
        if (unsure.running)
            unsure.restart();
        unsure.passed = false;
        if (!overlay.box)
            return;
        // It slides from one control to the next, and comes up where it belongs when there was none.
        mark.sliding = mark.opacity > 0.01 && !overlay.still;
        mark.x = overlay.box[0] - overlay.originX - overlay.gap;
        mark.y = overlay.box[1] - overlay.originY - overlay.gap;
        mark.width = overlay.box[2] + 2 * overlay.gap;
        mark.height = overlay.box[3] + 2 * overlay.gap;
    }

    // A guess nothing came of yet: it breathes, so he sees it is still being made out.
    Timer {
        id: unsure

        property bool passed: false

        interval: 1000
        running: overlay.here && overlay.step === "guess"
        onRunningChanged: unsure.passed = false
        onTriggered: unsure.passed = true
    }

    Repeater {
        model: overlay.ties

        Rectangle {
            id: one

            required property var modelData
            required property int index

            x: one.modelData[0] - overlay.originX - overlay.gap
            y: one.modelData[1] - overlay.originY - overlay.gap
            width: one.modelData[2] + 2 * overlay.gap
            height: one.modelData[3] + 2 * overlay.gap
            radius: Math.min(10, height / 2)
            color: "transparent"
            border.width: 2
            border.color: overlay.style.speakerColor(overlay.persona)

            Rectangle {
                x: -13
                y: -13
                width: 26
                height: 26
                radius: 13
                color: overlay.style.speakerColor(overlay.persona)
                border.width: 1
                border.color: Qt.rgba(0, 0, 0, 0.45)

                Text {
                    anchors.centerIn: parent
                    text: one.index + 1
                    color: overlay.style.emberText
                    font.family: overlay.style.family
                    font.pixelSize: 16
                    font.weight: Font.DemiBold
                }
            }
        }
    }

    Rectangle {
        id: mark

        property bool sliding: false
        readonly property color hue: overlay.step === "hold" ? overlay.style.warn : overlay.style.speakerColor(overlay.persona)
        property real breath: 1

        radius: Math.min(10, height / 2)
        color: Qt.rgba(mark.hue.r, mark.hue.g, mark.hue.b, overlay.step === "pressed" ? 0.34 : overlay.step === "hold" ? 0.12 : 0)
        border.width: overlay.step === "guess" ? 2 : 3
        border.color: mark.hue
        opacity: overlay.here ? mark.breath : 0
        antialiasing: true

        Behavior on x { enabled: mark.sliding; NumberAnimation { duration: 130; easing.type: Easing.OutCubic } }
        Behavior on y { enabled: mark.sliding; NumberAnimation { duration: 130; easing.type: Easing.OutCubic } }
        Behavior on width { enabled: mark.sliding; NumberAnimation { duration: 130; easing.type: Easing.OutCubic } }
        Behavior on height { enabled: mark.sliding; NumberAnimation { duration: 130; easing.type: Easing.OutCubic } }
        Behavior on opacity { enabled: !breathing.running; NumberAnimation { duration: overlay.here ? 70 : 220 } }
        Behavior on color { ColorAnimation { duration: 90 } }

        SequentialAnimation on breath {
            id: breathing

            running: !overlay.still && overlay.here && (overlay.step === "hold" || unsure.passed)
            loops: Animation.Infinite
            onRunningChanged: if (!breathing.running) mark.breath = 1
            NumberAnimation { to: 0.45; duration: 560; easing.type: Easing.InOutSine }
            NumberAnimation { to: 1; duration: 560; easing.type: Easing.InOutSine }
        }

        // A dark line on each side, so it reads on a light window and on one of its own colour.
        Rectangle {
            anchors.fill: parent
            anchors.margins: -1
            radius: mark.radius + 1
            color: "transparent"
            border.width: 1
            border.color: Qt.rgba(0, 0, 0, 0.45)
            antialiasing: true
        }

        Rectangle {
            anchors.fill: parent
            anchors.margins: mark.border.width
            radius: Math.max(0, mark.radius - mark.border.width)
            color: "transparent"
            border.width: 1
            border.color: Qt.rgba(0, 0, 0, 0.3)
            antialiasing: true
        }
    }
}
