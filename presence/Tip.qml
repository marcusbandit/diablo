import QtQuick

// A small label that answers the pointer: the value or name of what it is over, beside it. Kept above its
// neighbours (z) by whoever places it.
Rectangle {
    id: tip

    property var style: null
    property string text: ""
    property color dot: "transparent"

    width: row.implicitWidth + 20
    height: row.implicitHeight + 12
    radius: 8
    color: tip.style?.base ?? "#0f1114"
    border.width: 1
    border.color: tip.style?.faint ?? "#545d67"

    Row {
        id: row

        anchors.centerIn: parent
        spacing: 7

        Rectangle {
            visible: tip.dot.a > 0
            anchors.verticalCenter: parent.verticalCenter
            width: 8
            height: 8
            radius: 4
            color: tip.dot
        }

        Text {
            text: tip.text
            color: tip.style?.text ?? "#d0d7dd"
            font.family: tip.style?.family ?? Qt.application.font.family
            font.pixelSize: tip.style?.caption ?? 15
            textFormat: Text.PlainText
        }
    }
}
