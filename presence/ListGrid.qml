import QtQuick
import "place.js" as Place

// A list in the central card: every section a block, the blocks in columns read top to bottom,
// as many columns as there is room for (Place.listFit), so a list of a few dozen items stands
// whole. Clicking an item ticks it. Every block is measured first, out of sight, at the
// column's width; the layout is worked out from those heights.
Item {
    id: grid

    required property var style
    property var sections: []
    property int minColumns: 3
    property int maxColumns: 3
    property real baseHeight: 560
    property real roomHeight: 560
    property int columnWidth: 340
    readonly property int columnGap: 24
    readonly property var gaps: ({ pad: 14, block: 14 })
    signal toggled(int section, int item, bool done)

    property var heads: []
    property var rows: []
    readonly property var layout: Place.listFit(grid.heads, grid.rows, grid.minColumns, grid.maxColumns,
        grid.baseHeight, grid.roomHeight, grid.gaps)

    implicitWidth: grid.layout.columns.length ? grid.layout.columns.length * (grid.columnWidth + grid.columnGap) - grid.columnGap : 0
    implicitHeight: grid.layout.h

    function measure() {
        const heads = [], rows = [];
        for (let s = 0; s < measurer.count; s++) {
            const block = measurer.itemAt(s);
            if (!block)
                return;
            heads.push(block.headHeight);
            rows.push(block.itemHeights());
        }
        if (JSON.stringify(heads) === JSON.stringify(grid.heads) && JSON.stringify(rows) === JSON.stringify(grid.rows))
            return;
        grid.heads = heads;
        grid.rows = rows;
    }

    function measureSoon() {
        Qt.callLater(grid.measure);
    }

    // A tick changes `sections` but no heights: the blocks and items stay as they are, so the
    // layout stays too and only the ticked item redraws.
    onSectionsChanged: grid.measureSoon()

    Item {
        opacity: 0
        enabled: false

        Repeater {
            id: measurer

            model: grid.sections.length
            onItemAdded: grid.measureSoon()
            onItemRemoved: grid.measureSoon()

            Block {
                required property int index

                section: index
                to: (grid.sections[index]?.items ?? []).length
                onImplicitHeightChanged: grid.measureSoon()
            }
        }
    }

    Row {
        spacing: grid.columnGap

        Repeater {
            model: grid.layout.columns

            Column {
                required property var modelData

                spacing: grid.gaps.block

                Repeater {
                    model: modelData

                    Block {
                        required property var modelData

                        section: modelData.section
                        from: modelData.from
                        to: modelData.to
                    }
                }
            }
        }
    }

    // A section, or the part of one that a column holds: its heading, then its items.
    component Block: Rectangle {
        id: block

        property int section: 0
        property int from: 0
        property int to: 0
        readonly property var info: grid.sections[block.section] ?? ({})
        readonly property real headHeight: head.height
        readonly property color accent: grid.style.accent(block.info.color, block.section)
        readonly property int ticked: (block.info.items ?? []).filter(i => i.done).length

        function itemHeights(): var {
            const out = [];
            for (let i = 0; i < checks.count; i++)
                out.push(checks.itemAt(i)?.implicitHeight ?? 0);
            return out;
        }

        width: grid.columnWidth
        implicitHeight: content.implicitHeight + 2 * grid.gaps.pad
        radius: 14
        color: grid.style.tint(grid.style.raised, block.accent, 0.17)
        border.width: 1
        border.color: grid.style.tint(grid.style.line, block.accent, 0.4)

        Column {
            id: content

            x: grid.gaps.pad - 6
            y: grid.gaps.pad
            width: parent.width - 2 * (grid.gaps.pad - 6)

            Item {
                id: head

                width: parent.width
                height: headText.text !== "" ? headText.implicitHeight + 22 : 0

                Text {
                    id: headText

                    x: 6
                    width: parent.width - 12 - (tally.visible ? tally.implicitWidth + 12 : 0)
                    textFormat: Text.PlainText
                    text: block.info.title ?? ""
                    visible: text !== ""
                    color: block.accent
                    font.family: grid.style.family
                    font.pixelSize: 20
                    font.weight: Font.DemiBold
                    wrapMode: Text.Wrap
                }

                Text {
                    id: tally

                    visible: headText.visible && block.ticked > 0
                    anchors.right: parent.right
                    anchors.rightMargin: 6
                    anchors.baseline: headText.baseline
                    textFormat: Text.PlainText
                    text: `${block.ticked}/${(block.info.items ?? []).length}`
                    color: grid.style.text
                    font.family: grid.style.family
                    font.pixelSize: grid.style.caption
                    font.features: { "tnum": 1 }
                }

                // Under the heading, filling up as its items are ticked.
                Rectangle {
                    visible: headText.visible
                    x: 6
                    y: headText.implicitHeight + 7
                    width: parent.width - 12
                    height: 4
                    radius: 2
                    color: grid.style.tint(grid.style.line, block.accent, 0.3)

                    Rectangle {
                        width: parent.width * block.ticked / Math.max(1, (block.info.items ?? []).length)
                        height: parent.height
                        radius: 2
                        color: block.accent

                        Behavior on width { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
                    }
                }
            }

            Repeater {
                id: checks

                model: Math.max(0, block.to - block.from)

                Check {
                    section: block.section
                    offset: block.from
                    accent: block.accent
                }
            }
        }
    }

    // One item: a box, ticked when done, and its words, struck through and faded once done.
    component Check: Rectangle {
        id: check

        required property int index
        property int section: 0
        property int offset: 0
        property color accent: grid.style.speaking
        readonly property var item: grid.sections[check.section]?.items?.[check.offset + check.index] ?? ({})
        readonly property bool done: !!check.item.done

        width: parent?.width ?? 0
        implicitHeight: Math.max(36, label.implicitHeight + 10)
        radius: 8
        color: Qt.rgba(check.accent.r, check.accent.g, check.accent.b, mouse.containsMouse ? 0.18 : 0)

        Rectangle {
            x: 6
            y: 7
            width: 22
            height: 22
            radius: 6
            color: check.done ? check.accent : "transparent"
            border.width: check.done ? 0 : 1.5
            border.color: mouse.containsMouse ? check.accent : grid.style.tint(grid.style.faint, check.accent, 0.65)

            Text {
                anchors.centerIn: parent
                visible: check.done
                text: "✓"
                color: grid.style.base
                font.pixelSize: 16
                font.weight: Font.Bold
            }
        }

        Text {
            id: label

            x: 40
            y: 5
            width: parent.width - x - 6
            textFormat: Text.PlainText
            text: String(check.item.text ?? "")
            color: grid.style.text
            opacity: check.done ? 0.6 : 1
            font.family: grid.style.family
            font.pixelSize: 20
            font.strikeout: check.done
            wrapMode: Text.Wrap
        }

        MouseArea {
            id: mouse

            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: grid.toggled(check.section, check.offset + check.index, !check.done)
        }
    }
}
