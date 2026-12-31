import QtQuick
import "practice.js" as Practice

// The recording of a Japanese text and its slower twin, a button each, for the ones the hub has.
Row {
    id: clips

    required property var style
    property var coach: null
    property string audio: ""
    property string slow: ""

    visible: !!clips.coach && (clips.audio !== "" || clips.slow !== "")
    spacing: 6

    Repeater {
        model: [{ path: clips.audio, name: "", tip: Practice.WORDS.play }, { path: clips.slow, name: Practice.WORDS.slowly, tip: Practice.WORDS.slower }]
            .filter(one => one.path !== "")

        Rectangle {
            id: clip

            required property var modelData

            width: inside.implicitWidth + 18
            height: 28
            radius: height / 2
            color: area.containsMouse ? clips.style.line : "transparent"
            border.width: 1
            border.color: area.containsMouse ? clips.style.faint : clips.style.line

            Row {
                id: inside

                anchors.centerIn: parent
                spacing: 6

                Canvas {
                    id: triangle

                    property color fill: area.containsMouse ? clips.style.strong : clips.style.text

                    anchors.verticalCenter: parent.verticalCenter
                    width: 9
                    height: 10
                    onFillChanged: requestPaint()
                    onPaint: {
                        const ctx = getContext("2d");
                        ctx.reset();
                        ctx.fillStyle = triangle.fill;
                        ctx.beginPath();
                        ctx.moveTo(0, 0);
                        ctx.lineTo(9, 5);
                        ctx.lineTo(0, 10);
                        ctx.closePath();
                        ctx.fill();
                    }
                }

                Text {
                    visible: text !== ""
                    textFormat: Text.PlainText
                    text: clip.modelData.name
                    color: triangle.fill
                    font.family: clips.style.family
                    font.pixelSize: clips.style.caption - 2
                    font.features: ({ "tnum": 1 })
                }
            }

            MouseArea {
                id: area

                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: clips.coach.play([clip.modelData.path])
            }

            Tip {
                z: 10
                visible: area.containsMouse
                style: clips.style
                anchors.right: parent.right
                y: -height - 4
                text: clip.modelData.tip
            }
        }
    }
}
