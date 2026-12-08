import QtQuick

// The outline round one of his drawings and its label on the top edge, while Label drawings and
// cards is on. `box` is the drawing's box in the layer's own pixels (Mk.bounds, then Mk.toLocal).
Item {
    id: outline

    required property var style
    property var box: null
    property var item: null
    property bool shown: false

    visible: opacity > 0
    opacity: outline.shown && !!outline.item && !!outline.box ? 1 : 0
    x: outline.box?.x ?? 0
    y: outline.box?.y ?? 0
    width: outline.box?.w ?? 0
    height: outline.box?.h ?? 0

    Behavior on opacity { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }

    Rectangle {
        anchors.fill: parent
        radius: 16
        color: "transparent"
        border.width: 1.5
        border.color: Qt.rgba(1, 0.302, 0.18, 0.55)
    }

    DrawnTag {
        x: 14
        y: outline.y - height / 2 < 4 ? 4 - outline.y : -height / 2
        style: outline.style
        item: outline.item
    }
}
