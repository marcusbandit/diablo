import QtQuick

Rectangle {
    id: box

    required property var style
    property var words: null
    property int maxWidth: 380
    property int maxLines: 4

    readonly property string text: box.words && !box.done ? box.words.text ?? "" : ""
    property bool done: false

    visible: box.text !== ""
    width: Math.min(box.maxWidth, Math.ceil(measure.width) + 25)
    height: Math.min(said.lineCount, box.maxLines) * said.lineStep + 16
    radius: 14
    color: Qt.rgba(0.06, 0.07, 0.08, 0.92)
    border.width: 1
    border.color: Qt.rgba(box.style.listening.r, box.style.listening.g, box.style.listening.b, 0.6)

    onWordsChanged: {
        box.done = false;
        if (box.words?.state === "final")
            stands.restart();
        else
            stands.stop();
    }

    Timer {
        id: stands

        interval: 3500
        onTriggered: box.done = true
    }

    TextMetrics {
        id: measure

        text: box.text
        font: said.font
    }

    Item {
        anchors.fill: parent
        anchors.margins: 8
        anchors.leftMargin: 12
        anchors.rightMargin: 12
        clip: true

        Text {
            id: said

            readonly property real lineStep: said.lineCount > 0 ? said.contentHeight / said.lineCount : 0

            width: box.maxWidth - 24
            anchors.bottom: parent.bottom
            text: box.text
            color: box.style.text
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
            font.family: box.style.family
            font.pixelSize: box.style.normal
        }
    }
}
