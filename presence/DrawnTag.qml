import QtQuick
import "marks.js" as Mk

// The label on something Diablo drew, while Label drawings and cards is on: its kind and number,
// the number he and Marcus use to bring it back, change it or take it down (hub/onscreen.py).
Rectangle {
    id: tag

    required property var style
    property var item: null

    width: words.implicitWidth + 20
    height: words.implicitHeight + 8
    radius: height / 2
    color: Qt.rgba(0.075, 0.067, 0.071, 0.92)
    border.width: 1.5
    border.color: tag.style.ember

    Text {
        id: words

        anchors.centerIn: parent
        text: Mk.tagText(tag.item)
        color: tag.style.emberInk
        font.family: tag.style.family
        font.pixelSize: tag.style.caption - 1
        font.weight: Font.DemiBold
    }
}
