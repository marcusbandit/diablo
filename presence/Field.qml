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
    property string words: ""
    property string persona: "diablo"
    // Being heard now, or worked on: the dot swells with the one and breathes with the other.
    property bool hearing: false
    property bool working: false
    // How much of that place the island takes for something of its own: the field goes below it.
    property real taken: 0
    property bool still: false

    readonly property real line: 24
    readonly property real tall: 40
    readonly property real rest: 220
    readonly property real wide: Math.min(720, field.width - 80)
    readonly property int most: 3
    readonly property real drop: 18 + field.taken
    // Where the pill is drawn, for Boxes.qml, or null while nothing is.
    readonly property var box: pill.opacity > 0.01 && field.visible ? { x: pill.x, y: pill.y, w: pill.width, h: pill.height } : null

    visible: field.shown || pill.opacity > 0.01
    color: "transparent"
    implicitHeight: 340
    exclusionMode: ExclusionMode.Ignore
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
    WlrLayershell.namespace: "diablo-field"
    mask: Region {}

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
        width: text.text === "" ? field.rest : Math.max(field.rest, Math.min(field.wide, Math.ceil(measure.advanceWidth) + 64))
        height: field.tall + (pill.lines - 1) * field.line
        radius: field.tall / 2
        color: Qt.rgba(field.style.base.r, field.style.base.g, field.style.base.b, 0.97)
        border.width: 1
        border.color: field.style.line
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
            color: field.style.speakerColor(field.persona)
            scale: field.hearing ? 1.2 : 1
            opacity: field.working ? dot.breath : 1

            Behavior on scale { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
            Behavior on color { ColorAnimation { duration: 160 } }

            SequentialAnimation on breath {
                running: field.working && field.shown && !field.still
                loops: Animation.Infinite
                NumberAnimation { to: 0.35; duration: 620; easing.type: Easing.InOutSine }
                NumberAnimation { to: 1; duration: 620; easing.type: Easing.InOutSine }
            }
        }

        // The last lines of a long line stay in sight: its top goes out at the top of the pill.
        Item {
            x: 40
            y: (field.tall - field.line) / 2
            width: pill.width - 58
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
                y: parent.height - text.lineCount * field.line
                text: field.words
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                lineHeightMode: Text.FixedHeight
                lineHeight: field.line
                verticalAlignment: Text.AlignVCenter
                color: field.working ? field.style.quiet : field.style.strong
                font.family: field.style.family
                font.pixelSize: 18

                Behavior on color { ColorAnimation { duration: 160 } }
            }

            Rectangle {
                id: caret

                visible: !field.working
                x: text.text === "" ? 0 : Math.min(parent.width - 2, text.lastWidth + 3)
                y: parent.height - field.line + 3
                width: 2
                height: 18
                color: field.style.faint
            }
        }

        TextMetrics {
            id: measure

            font: text.font
            text: field.words
        }
    }
}
