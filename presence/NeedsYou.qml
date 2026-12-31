import QtQuick
import "busy.js" as Busy

// Needs you, on the orb: a small count of the questions pending and the task cards waiting on
// Marcus (busy.py's needs line), and hovering it lists each ask by name. The badge sits on the
// disc; the list opens below the orb, or above it near the bottom of the screen.
Item {
    id: needs

    required property var style
    required property var words
    property var asks: []
    // Which side of the orb is nearest the cursor, and whether the list opens upwards.
    property bool flipX: false
    property bool upwards: false
    // The orb's box, in this item's parent, so the badge lands on his disc.
    property real orbX: 0
    property real orbWidth: 66
    property real orbHeight: 66
    property real discSize: 46
    // The preview opens the list without a pointer.
    property bool forceOpen: false

    readonly property int count: Busy.needsCount(needs.asks)
    readonly property bool hovered: hover.hovered
    readonly property bool open: needs.count > 0 && (needs.hovered || needs.forceOpen)
    // What takes the pointer: the badge, and the list while it is open.
    readonly property alias hit: hit
    readonly property real listHeight: list.height

    visible: needs.count > 0
    anchors.fill: parent

    function heading(): string {
        return (needs.count === 1 ? needs.words.needsOne : needs.words.needsMany).replace("{n}", needs.count);
    }

    Item {
        id: hit

        readonly property real minX: needs.open ? Math.min(badge.x, list.x) : badge.x
        readonly property real minY: needs.open ? Math.min(badge.y, list.y) : badge.y
        x: hit.minX - 4
        y: hit.minY - 4
        width: needs.visible ? (needs.open ? Math.max(badge.x + badge.width, list.x + list.width) : badge.x + badge.width) - hit.minX + 8 : 0
        height: needs.visible ? (needs.open ? Math.max(badge.y + badge.height, list.y + list.height) : badge.y + badge.height) - hit.minY + 8 : 0

        HoverHandler {
            id: hover
        }
    }

    Rectangle {
        id: badge

        readonly property real cx: needs.orbX + needs.orbWidth / 2 + (needs.flipX ? 1 : -1) * needs.discSize * 0.36
        readonly property real cy: needs.orbHeight / 2 - needs.discSize * 0.36

        x: badge.cx - width / 2
        y: badge.cy - height / 2
        z: 2
        width: Math.max(18, countText.implicitWidth + 10)
        height: 18
        radius: 9
        color: needs.style.listening
        border.width: 2
        border.color: needs.style.base
        scale: needs.hovered ? 1.15 : 1

        Behavior on scale { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }

        Text {
            id: countText

            anchors.centerIn: parent
            textFormat: Text.PlainText
            text: needs.count > 9 ? "9+" : String(needs.count)
            color: needs.style.emberText
            font.family: needs.style.family
            font.pixelSize: 11
            font.weight: Font.DemiBold
            font.features: { "tnum": 1 }
        }
    }

    Rectangle {
        id: list

        x: needs.flipX ? needs.orbX + needs.orbWidth - width : needs.orbX
        y: needs.upwards ? -height - 8 : needs.orbHeight + 8
        z: 3
        width: 280
        height: column.implicitHeight + 24
        radius: needs.style.radius
        color: Qt.rgba(0.06, 0.07, 0.08, 0.94)
        border.width: 1
        border.color: needs.style.listening
        visible: opacity > 0.01
        opacity: needs.open ? 1 : 0
        scale: needs.open ? 1 : 0.92
        transformOrigin: needs.upwards ? (needs.flipX ? Item.BottomRight : Item.BottomLeft) : (needs.flipX ? Item.TopRight : Item.TopLeft)

        Behavior on opacity { NumberAnimation { duration: 160 } }
        Behavior on scale { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }

        Column {
            id: column

            x: 14
            y: 12
            width: parent.width - 28
            spacing: 10

            Text {
                width: parent.width
                textFormat: Text.PlainText
                text: needs.heading().toUpperCase()
                color: needs.style.listening
                font.family: needs.style.family
                font.pixelSize: needs.style.small - 1
                font.letterSpacing: 0.8
                elide: Text.ElideRight
            }

            Repeater {
                model: (needs.asks ?? []).slice(0, 5)

                Column {
                    id: ask

                    required property var modelData

                    width: column.width
                    spacing: 2

                    Text {
                        width: parent.width
                        text: ask.modelData.title || ask.modelData.text || needs.words.waitingFallback
                        color: needs.style.strong
                        font.family: needs.style.family
                        font.pixelSize: needs.style.normal - 1
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                        textFormat: Text.PlainText
                    }

                    Text {
                        width: parent.width
                        visible: !!ask.modelData.title && !!ask.modelData.text
                        text: ask.modelData.text || ""
                        color: needs.style.quiet
                        font.family: needs.style.family
                        font.pixelSize: needs.style.small
                        wrapMode: Text.Wrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                        textFormat: Text.PlainText
                    }
                }
            }
        }
    }
}
