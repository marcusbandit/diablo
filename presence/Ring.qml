import QtQuick
import Quickshell
import Quickshell.Wayland
PanelWindow {
    id: overlay

    required property var style
    property var ring: null
    property var ties: []
    property string persona: "diablo"
    property bool still: false
    property bool on: false

    readonly property int gap: 4
    readonly property var box: overlay.ring?.box ?? null
    readonly property string step: overlay.ring?.state ?? ""
    readonly property bool here: !!overlay.box && !!overlay.screen
    readonly property var area: mark.opacity > 0.01 && overlay.visible ? { x: mark.x - 12, y: mark.y - 12, w: mark.width + 24, h: mark.height + 24 } : null

    function areas(): var {
        const tied = overlay.ties.map(box => ({ x: box[0] - overlay.originX - 20, y: box[1] - overlay.originY - 20, w: box[2] + 30, h: box[3] + 30 }));
        const yes = sayYes.opacity > 0.01 && overlay.visible ? [{ x: sayYes.x, y: sayYes.y, w: sayYes.width, h: sayYes.height }] : [];
        return (overlay.area ? [overlay.area, ...tied] : tied).concat(yes);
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

    onStepChanged: if (overlay.step === "pressed" && !overlay.still) pop.restart()

    onBoxChanged: {
        if (unsure.running)
            unsure.restart();
        unsure.passed = false;
        if (!overlay.box)
            return;
        mark.sliding = mark.opacity > 0.01 && !overlay.still;
        mark.x = overlay.box[0] - overlay.originX - overlay.gap;
        mark.y = overlay.box[1] - overlay.originY - overlay.gap;
        mark.width = overlay.box[2] + 2 * overlay.gap;
        mark.height = overlay.box[3] + 2 * overlay.gap;
    }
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
            readonly property color hue: overlay.style.speakerColor(overlay.persona)

            radius: Math.min(10, height / 2)
            color: Qt.rgba(one.hue.r, one.hue.g, one.hue.b, 0.1)
            border.width: 2.5
            border.color: one.hue
            antialiasing: true

            Rectangle {
                anchors.fill: parent
                anchors.margins: -1.5
                radius: parent.radius + 1.5
                color: "transparent"
                border.width: 1
                border.color: Qt.rgba(0, 0, 0, 0.4)
                antialiasing: true
            }

            Rectangle {
                x: -15
                y: -15
                width: 30
                height: 30
                radius: 15
                color: one.hue
                border.width: 2
                border.color: overlay.style.base

                Text {
                    anchors.centerIn: parent
                    textFormat: Text.PlainText
                    text: one.index + 1
                    color: overlay.style.emberText
                    font.family: overlay.style.family
                    font.pixelSize: 17
                    font.weight: Font.Bold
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
        border.width: overlay.step === "guess" ? 2 : 3.5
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
        Rectangle {
            anchors.fill: parent
            anchors.margins: -5
            radius: mark.radius + 5
            color: "transparent"
            border.width: 4
            border.color: Qt.rgba(mark.hue.r, mark.hue.g, mark.hue.b, overlay.step === "guess" ? 0.14 : 0.24)
            antialiasing: true
        }

        Rectangle {
            id: ripple

            property real grow: 0

            anchors.centerIn: parent
            width: mark.width + 2 * ripple.grow
            height: mark.height + 2 * ripple.grow
            radius: mark.radius + ripple.grow
            color: "transparent"
            border.width: 2
            border.color: mark.hue
            opacity: 0
            antialiasing: true

            ParallelAnimation {
                id: pop

                NumberAnimation { target: ripple; property: "grow"; from: 0; to: 9; duration: 420; easing.type: Easing.OutCubic }
                NumberAnimation { target: ripple; property: "opacity"; from: 0.8; to: 0; duration: 420; easing.type: Easing.OutCubic }
            }
        }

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
    Rectangle {
        id: sayYes

        readonly property bool shown: overlay.here && overlay.step === "hold"
        readonly property bool below: mark.y - height - 10 < 8

        x: Math.max(8, Math.min(overlay.width - width - 8, mark.x + mark.width - width))
        y: sayYes.below ? mark.y + mark.height + 10 : mark.y - height - 10
        width: yesRow.implicitWidth + 26
        height: 32
        radius: 16
        color: overlay.style.warn
        border.width: 1
        border.color: Qt.rgba(0, 0, 0, 0.35)
        opacity: sayYes.shown ? 1 : 0
        scale: sayYes.shown ? 1 : 0.9

        Behavior on opacity { NumberAnimation { duration: 160 } }
        Behavior on scale { enabled: !overlay.still; NumberAnimation { duration: 200; easing.type: Easing.OutBack } }

        Row {
            id: yesRow

            anchors.centerIn: parent
            spacing: 8

            Item {
                anchors.verticalCenter: parent.verticalCenter
                width: 12
                height: 16

                Rectangle {
                    x: 3
                    y: 0
                    width: 6
                    height: 9
                    radius: 3
                    color: overlay.style.emberText
                }

                Rectangle {
                    x: 1
                    y: 5
                    width: 10
                    height: 6
                    radius: 5
                    color: "transparent"
                    border.width: 1.5
                    border.color: overlay.style.emberText
                }

                Rectangle {
                    x: 5.25
                    y: 11
                    width: 1.5
                    height: 4
                    color: overlay.style.emberText
                }
            }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "Say yes"
                textFormat: Text.PlainText
                color: overlay.style.emberText
                font.family: overlay.style.family
                font.pixelSize: 15
                font.weight: Font.DemiBold
            }
        }
    }
}
