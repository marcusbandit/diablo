import QtQuick
import "busy.js" as Busy

Rectangle {
    id: line

    required property var style
    required property var words
    property var turns: []
    property var live: null
    property real heard: 0
    property real now: Date.now()
    property real most: 160

    readonly property string text: Busy.liveLine(line.live, line.heard, line.turns, line.now, line.words)
    readonly property string shown: line.text.replace(/(\S+) · /, "$1\u00a0·\u00a0")
    readonly property bool receipt: line.heard > 0 && line.text === line.words.receipt

    visible: line.text !== ""
    width: Math.min(line.most, Math.ceil(measure.advanceWidth) + 18)
    height: label.implicitHeight + 6
    radius: 11
    color: Qt.rgba(0.06, 0.07, 0.08, 0.82)
    border.width: 1
    border.color: line.receipt ? Qt.rgba(line.style.speaking.r, line.style.speaking.g, line.style.speaking.b, 0.5) : line.style.line

    Behavior on border.color { ColorAnimation { duration: 200 } }

    onHeardChanged: line.now = Date.now()
    onLiveChanged: line.now = Date.now()

    Timer {
        interval: 1000
        repeat: true
        running: (line.turns ?? []).length > 0
        onTriggered: line.now = Date.now()
    }

    TextMetrics {
        id: measure

        font: label.font
        text: line.shown
    }

    Text {
        id: label

        x: 9
        width: line.width - 18
        anchors.verticalCenter: parent.verticalCenter
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WrapAtWordBoundaryOrAnywhere
        maximumLineCount: 3
        elide: Text.ElideRight
        textFormat: Text.PlainText
        text: line.shown
        color: line.receipt ? line.style.text : line.style.quiet
        font.family: line.style.family
        font.pixelSize: line.style.small
        font.features: { "tnum": 1 }

        Behavior on color { ColorAnimation { duration: 200 } }
    }
}
