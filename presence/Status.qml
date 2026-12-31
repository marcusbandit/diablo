import QtQuick
import "busy.js" as Busy

Item {
    id: status

    required property var style
    required property var face
    required property var words
    property var turns: []
    property var live: null
    property real heard: 0
    property string moment: ""
    property string step: ""
    property bool hidden: false
    property real most: 130

    readonly property string doing: status.hidden ? "" : Busy.pillText({ mood: status.face.mood, moment: status.moment,
        dictating: status.face.dictating, control: status.face.control, step: status.step, busy: status.face.thinkingBehind })
    property string said: ""
    onDoingChanged: if (status.doing !== "") status.said = status.doing
    Component.onCompleted: status.said = status.doing

    width: Math.max(pill.visible ? pill.width : 0, liveLine.visible ? liveLine.width : 0)
    height: (pill.visible ? pill.height : 0) + (liveLine.visible ? (pill.visible ? 4 : 0) + liveLine.height : 0)

    Rectangle {
        id: pill

        readonly property bool working: status.moment === "" && !status.face.dictating
            && (status.face.mood === "thinking" || (status.face.mood !== "speaking" && status.face.mood !== "listening" && status.face.thinkingBehind))

        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(status.most, column.wanted + 22)
        height: column.implicitHeight + 10
        radius: Math.min(15, height / 2)
        color: Qt.rgba(0.06, 0.07, 0.08, 0.92)
        border.width: 1
        border.color: Qt.rgba(status.face.hue.r, status.face.hue.g, status.face.hue.b, 0.6)
        opacity: status.doing !== "" ? 1 : 0
        visible: opacity > 0.01

        Behavior on opacity { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
        Behavior on border.color { ColorAnimation { duration: 200 } }

        TextMetrics {
            id: measure

            font: label.font
            text: status.said
        }

        Column {
            id: column

            readonly property real wanted: Math.max(who.implicitWidth, Math.ceil(measure.advanceWidth))

            anchors.centerIn: parent
            width: pill.width - 22
            spacing: 1

            Text {
                id: who

                anchors.horizontalCenter: parent.horizontalCenter
                textFormat: Text.PlainText
                text: status.face.persona === "milim" ? "Milim" : "Diablo"
                color: status.face.hornHue
                font.family: status.style.family
                font.pixelSize: status.style.small
                font.weight: Font.Bold
            }

            Text {
                id: label

                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                maximumLineCount: 3
                elide: Text.ElideRight
                textFormat: Text.PlainText
                text: status.said
                color: status.style.text
                font.family: status.style.family
                font.pixelSize: status.style.normal
            }

            Row {
                id: dots

                property int lit: 0

                anchors.horizontalCenter: parent.horizontalCenter
                spacing: 3
                visible: pill.working

                Repeater {
                    model: 3

                    Rectangle {
                        required property int index

                        width: 4
                        height: 4
                        radius: 2
                        color: status.face.hue
                        opacity: dots.lit === index ? 1 : 0.3

                        Behavior on opacity { NumberAnimation { duration: 160 } }
                    }
                }

                Timer {
                    interval: 320
                    repeat: true
                    running: dots.visible && status.visible
                    onTriggered: dots.lit = (dots.lit + 1) % 3
                }
            }
        }
    }

    LiveLine {
        id: liveLine

        anchors.horizontalCenter: parent.horizontalCenter
        y: pill.visible ? pill.height + 4 : 0
        style: status.style
        words: status.words
        turns: status.turns
        live: status.live
        heard: status.heard
        most: status.most
        visible: liveLine.text !== "" && !status.hidden
    }
}
