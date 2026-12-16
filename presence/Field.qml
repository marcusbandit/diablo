import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

// The input field that stands in for the orb while he works the computer by voice: a pill at the top middle of the
// screen, where dictation's own comes (banditshell's island), with a dot in the colour of who he talks to and his
// words as he says them. It never takes the pointer or the keyboard.
PanelWindow {
    id: field

    required property var style
    property bool shown: false
    property bool liveMode: false
    property bool muted: false
    property string liveStatus: "Listening"
    property string words: ""
    property string hint: ""
    property string persona: "diablo"
    property bool hearing: false
    property bool working: false
    property real taken: 0
    property bool still: false
    signal toggleMute()

    property var target: null
    readonly property string said: field.liveMode ? field.liveStatus : (field.words || field.hint)
    readonly property real line: 24
    readonly property real tall: 40
    readonly property real rest: field.liveMode ? 176 : 220
    readonly property real wide: Math.min(720, field.width - 80)
    readonly property int most: 3
    readonly property real drop: 18 + field.taken
    readonly property var box: pill.opacity > 0.01 && field.visible ? { x: pill.x, y: pill.y, w: pill.width, h: pill.height } : null

    visible: field.shown || pill.opacity > 0.01
    color: "transparent"
    implicitHeight: 340
    exclusionMode: ExclusionMode.Ignore
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
    WlrLayershell.namespace: "diablo-field"
    mask: Region {
        item: field.liveMode && field.shown ? micBtn : null
    }

    anchors {
        top: true
        left: true
        right: true
    }

    Rectangle {
        id: pill

        readonly property real lines: Math.max(1, Math.min(field.most, text.lineCount))

        x: Math.round((field.width - width) / 2)
        y: field.shown ? field.drop : -height - 8
        readonly property real micSpace: field.liveMode ? 38 : 0
        readonly property real beside: (tag.shown ? tag.width + 12 : 0) + pill.micSpace

        width: (field.said === "" ? field.rest : Math.max(field.rest, Math.min(field.wide, Math.ceil(measure.advanceWidth) + 64))) + pill.beside
        height: field.tall + (pill.lines - 1) * field.line
        radius: field.tall / 2
        color: Qt.rgba(field.style.base.r, field.style.base.g, field.style.base.b, 0.97)
        border.width: 1
        border.color: field.liveMode && field.muted ? field.style.warn : field.style.line
        opacity: field.shown ? 1 : 0

        Behavior on y { enabled: !field.still; NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
        Behavior on width { enabled: !field.still; NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
        Behavior on height { enabled: !field.still; NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
        Behavior on opacity { NumberAnimation { duration: 180 } }

        Rectangle {
            id: dot

            property real breath: 1

            x: 15
            y: (field.tall - height) / 2
            width: 12
            height: 12
            radius: 6
            color: field.liveMode ? (field.muted ? field.style.faint : field.style.ok) : field.style.speakerColor(field.persona)
            scale: field.hearing && !field.muted ? 1.2 : 1
            opacity: (field.working || (field.liveMode && !field.muted)) ? dot.breath : 1

            Behavior on scale { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
            Behavior on color { ColorAnimation { duration: 160 } }

            SequentialAnimation on breath {
                running: (field.working || (field.liveMode && !field.muted)) && field.shown && !field.still
                loops: Animation.Infinite
                NumberAnimation { to: 0.45; duration: 750; easing.type: Easing.InOutSine }
                NumberAnimation { to: 1; duration: 750; easing.type: Easing.InOutSine }
            }
        }

        Item {
            x: 40
            y: (field.tall - field.line) / 2
            width: pill.width - pill.beside - 58
            height: pill.lines * field.line
            clip: true

            Text {
                id: text

                property real lastWidth: 0

                onLineLaidOut: line => {
                    if (line.isLast)
                        text.lastWidth = line.implicitWidth;
                }
                width: field.wide - 60
                x: !field.liveMode && field.words === "" ? 7 : 0
                y: parent.height - text.lineCount * field.line
                text: field.said
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                lineHeightMode: Text.FixedHeight
                lineHeight: field.line
                verticalAlignment: Text.AlignVCenter
                color: field.liveMode ? (field.muted ? field.style.quiet : field.style.strong) : (field.working || field.words === "" ? field.style.quiet : field.style.strong)
                font.family: field.style.family
                font.pixelSize: field.liveMode ? 15 : 18

                Behavior on color { ColorAnimation { duration: 160 } }
            }

            Rectangle {
                id: caret

                visible: !field.working && !field.liveMode
                x: field.words === "" ? 0 : Math.min(parent.width - 2, text.lastWidth + 3)
                y: parent.height - field.line + 3
                width: 2
                height: 18
                color: field.style.faint
            }
        }

        Rectangle {
            id: tag

            readonly property bool shown: !!field.target
            readonly property string step: field.target?.state ?? ""
            readonly property color hue: tag.step === "hold" ? field.style.warn : field.style.speakerColor(field.persona)

            property string name: ""

            x: pill.width - width - 8 - pill.micSpace
            y: pill.height - field.tall + (field.tall - height) / 2
            width: Math.min(260, Math.ceil(nameWidth.advanceWidth) + 24)
            height: 26
            radius: 13
            color: Qt.rgba(tag.hue.r, tag.hue.g, tag.hue.b, tag.step === "pressed" ? 0.5 : 0.1)
            border.width: tag.step === "hold" ? 2 : 1
            border.color: tag.hue
            opacity: tag.shown ? 1 : 0

            Connections {
                target: field
                function onTargetChanged() {
                    if (field.target)
                        tag.name = field.target.name ?? "";
                }
            }

            Behavior on opacity { NumberAnimation { duration: tag.shown ? 70 : 220 } }
            Behavior on color { ColorAnimation { duration: 90 } }

            Text {
                anchors.fill: parent
                anchors.leftMargin: 11
                anchors.rightMargin: 11
                verticalAlignment: Text.AlignVCenter
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
                textFormat: Text.PlainText
                text: tag.name
                color: field.style.strong
                font.family: field.style.family
                font.pixelSize: 14
            }

            TextMetrics {
                id: nameWidth

                font.family: field.style.family
                font.pixelSize: 14
                text: tag.name
            }
        }

        Rectangle {
            id: micBtn

            visible: field.liveMode
            x: pill.width - width - 6
            y: (field.tall - height) / 2
            width: 30
            height: 30
            radius: 15
            color: micArea.containsMouse
                ? Qt.rgba(field.style.strong.r, field.style.strong.g, field.style.strong.b, 0.14)
                : (field.muted ? Qt.rgba(field.style.warn.r, field.style.warn.g, field.style.warn.b, 0.22) : "transparent")
            border.width: field.muted ? 1 : 0
            border.color: field.style.warn

            Item {
                anchors.centerIn: parent
                width: 16
                height: 16

                Rectangle {
                    x: 5
                    y: 1
                    width: 6
                    height: 9
                    radius: 3
                    color: field.muted ? field.style.warn : field.style.strong
                }

                Rectangle {
                    x: 3
                    y: 6
                    width: 10
                    height: 6
                    radius: 5
                    color: "transparent"
                    border.width: 1.5
                    border.color: field.muted ? field.style.warn : field.style.strong
                }

                Rectangle {
                    x: 7.25
                    y: 12
                    width: 1.5
                    height: 3
                    color: field.muted ? field.style.warn : field.style.strong
                }

                Rectangle {
                    x: 5
                    y: 14.2
                    width: 6
                    height: 1.5
                    radius: 0.75
                    color: field.muted ? field.style.warn : field.style.strong
                }

                Rectangle {
                    visible: field.muted
                    anchors.centerIn: parent
                    width: 18
                    height: 2
                    radius: 1
                    rotation: -45
                    color: field.style.warn
                }
            }

            MouseArea {
                id: micArea

                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: field.toggleMute()
            }
        }

        TextMetrics {
            id: measure

            font: text.font
            text: field.said
        }
    }
}
