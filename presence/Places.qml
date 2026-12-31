import QtQuick
import QtQuick.Shapes
import "places.js" as Geo

Item {
    id: places

    required property var style
    required property var visual
    property bool big: false
    property real mapMost: 300
    property color backdrop: places.style.base
    readonly property var model: Geo.model(places.visual)
    readonly property int count: places.model.places.length
    readonly property var place: places.model.places[places.selected] ?? null
    readonly property bool wide: places.big && places.width >= 760
    property int selected: 0

    implicitHeight: places.big ? 0 : compact.implicitHeight

    function pick(index: int) {
        places.selected = Math.max(0, Math.min(places.count - 1, index));
        if (places.big)
            list.show(places.selected);
    }

    onModelChanged: places.selected = 0

    Column {
        id: compact

        visible: !places.big
        width: places.width

        Item {
            width: parent.width
            height: 38

            Text {
                x: 12
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - 24
                textFormat: Text.PlainText
                text: places.model.title.toUpperCase()
                color: places.style.quiet
                font.family: places.style.family
                font.pixelSize: places.style.caption - 2
                font.letterSpacing: 0.8
                elide: Text.ElideRight
            }
        }

        Loader {
            active: places.model.mapped && !places.big
            visible: active
            width: parent.width
            height: active ? Math.round(Math.min(parent.width * 10 / 16, places.mapMost)) : 0

            sourceComponent: PlacesMap {
                style: places.style
                model: places.model
                selected: places.selected
                onPicked: index => places.pick(index)
            }
        }

        PlaceCard {
            width: parent.width
            place: places.place
            lit: true
            paging: places.count > 1
            visible: places.place !== null
        }
    }

    Loader {
        id: bigMap

        active: places.big && places.model.mapped
        visible: active
        width: !active ? 0 : places.wide ? Math.round(places.width * 0.6) : places.width
        height: !active ? 0 : places.wide ? places.height : Math.round(Math.min(places.width * 10 / 16, places.height * 0.55))

        sourceComponent: Item {
            id: frame

            readonly property real r: 12

            PlacesMap {
                anchors.fill: parent
                style: places.style
                model: places.model
                selected: places.selected
                pad: 48
                onPicked: index => places.pick(index)
            }

            Shape {
                anchors.fill: parent

                ShapePath {
                    fillColor: places.backdrop
                    strokeColor: "transparent"
                    fillRule: ShapePath.OddEvenFill

                    PathSvg {
                        readonly property real w: frame.width
                        readonly property real h: frame.height
                        readonly property real r: frame.r

                        path: `M 0 0 H ${w} V ${h} H 0 Z M ${r} 0 H ${w - r} A ${r} ${r} 0 0 1 ${w} ${r} V ${h - r} A ${r} ${r} 0 0 1 ${w - r} ${h} `
                            + `H ${r} A ${r} ${r} 0 0 1 0 ${h - r} V ${r} A ${r} ${r} 0 0 1 ${r} 0 Z`
                    }
                }
            }

            Rectangle {
                anchors.fill: parent
                radius: frame.r
                color: "transparent"
                border.width: 1
                border.color: places.style.line
            }
        }
    }

    Flickable {
        id: list

        visible: places.big
        x: places.wide ? bigMap.width + 20 : 0
        y: places.wide ? 0 : bigMap.height + (bigMap.active ? 16 : 0)
        width: bigMap.active ? places.width - x : Math.min(places.width, 720)
        height: places.height - y
        contentWidth: width
        contentHeight: rows.implicitHeight
        interactive: contentHeight > height
        clip: true
        boundsBehavior: Flickable.StopAtBounds

        function show(index: int) {
            const row = rowRepeater.itemAt(index);
            if (!row)
                return;
            if (row.y < listWheel.target || row.y + row.height > listWheel.target + list.height)
                listWheel.scrollTo(row.y + row.height > listWheel.target + list.height ? row.y + row.height - list.height : row.y);
        }

        WheelStep {
            id: listWheel

            flick: list
        }

        Column {
            id: rows

            width: list.width
            spacing: 10

            Repeater {
                id: rowRepeater

                model: places.big ? places.model.places : []

                PlaceCard {
                    required property var modelData
                    required property int index

                    width: rows.width
                    place: modelData
                    lit: index === places.selected
                    boxed: true
                    full: true
                    onChosen: {
                        places.selected = index;
                    }
                }
            }
        }
    }

    component Arrow: Rectangle {
        id: arrow

        property string sign
        property string label
        signal clicked

        width: 26
        height: 26
        radius: 13
        color: arrowMouse.containsMouse ? places.style.line : "transparent"
        Accessible.role: Accessible.Button
        Accessible.name: arrow.label

        Text {
            anchors.centerIn: parent
            anchors.verticalCenterOffset: -1
            textFormat: Text.PlainText
            text: arrow.sign
            color: arrowMouse.containsMouse ? places.style.strong : places.style.text
            font.family: places.style.family
            font.pixelSize: places.style.body + 2
        }

        MouseArea {
            id: arrowMouse

            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: arrow.clicked()
        }
    }

    component PlaceCard: Rectangle {
        id: card

        property var place: null
        property bool lit: false
        property bool boxed: false
        property bool full: false
        property bool paging: false
        signal chosen

        implicitHeight: body.implicitHeight + (card.boxed ? 28 : 24)
        height: implicitHeight
        radius: 12
        color: !card.boxed ? "transparent" : card.lit ? places.style.tint(places.style.raised, places.style.thinking, 0.08)
            : cardMouse.containsMouse ? places.style.tint(places.style.raised, places.style.strong, 0.03) : places.style.raised
        border.width: card.boxed ? 1 : 0
        border.color: card.lit ? places.style.tint(places.style.line, places.style.thinking, 0.6) : places.style.line

        MouseArea {
            id: cardMouse

            anchors.fill: parent
            enabled: card.boxed
            hoverEnabled: true
            cursorShape: card.lit ? Qt.ArrowCursor : Qt.PointingHandCursor
            onClicked: card.chosen()
        }

        Column {
            id: body

            x: card.boxed ? 14 : 12
            y: card.boxed ? 14 : 10
            width: card.width - 2 * x
            spacing: 6

            Item {
                width: parent.width
                height: Math.max(badge.height, name.implicitHeight)

                Rectangle {
                    id: badge

                    width: 22
                    height: 22
                    radius: 11
                    y: Math.max(0, (name.font.pixelSize * 1.3 - height) / 2)
                    color: card.lit ? places.style.thinking : places.style.raised
                    border.width: 1
                    border.color: card.lit ? places.style.strong : places.style.quiet

                    Text {
                        anchors.centerIn: parent
                        textFormat: Text.PlainText
                        text: String(card.place?.n ?? "")
                        color: card.lit ? places.style.emberText : places.style.strong
                        font.family: places.style.family
                        font.pixelSize: places.style.small - 1
                        font.weight: Font.DemiBold
                    }
                }

                Text {
                    id: name

                    x: badge.width + 10
                    width: parent.width - x - (chip.visible ? chip.width + 8 : 0)
                    textFormat: Text.PlainText
                    text: card.place?.name ?? ""
                    color: places.style.strong
                    font.family: places.style.family
                    font.pixelSize: card.full ? places.style.body : places.style.caption + 1
                    font.weight: Font.DemiBold
                    wrapMode: Text.Wrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                }

                Rectangle {
                    id: chip

                    visible: (card.place?.kind ?? "") !== ""
                    anchors.right: parent.right
                    y: Math.max(0, (name.font.pixelSize * 1.3 - height) / 2)
                    width: Math.min(chipText.implicitWidth + 16, parent.width * 0.4)
                    height: 22
                    radius: 11
                    color: "transparent"
                    border.width: 1
                    border.color: places.style.line

                    Text {
                        id: chipText

                        anchors.centerIn: parent
                        width: Math.min(implicitWidth, parent.width - 16)
                        textFormat: Text.PlainText
                        text: card.place?.kind ?? ""
                        color: places.style.quiet
                        font.family: places.style.family
                        font.pixelSize: places.style.small
                        elide: Text.ElideRight
                    }
                }
            }

            Text {
                x: badge.width + 10
                width: parent.width - x
                visible: text.length > 0
                textFormat: Text.PlainText
                text: card.place?.note ?? ""
                color: places.style.text
                font.family: places.style.family
                font.pixelSize: card.full ? places.style.caption + 1 : places.style.caption - 1
                wrapMode: Text.Wrap
                maximumLineCount: card.full ? 4 : 2
                elide: Text.ElideRight
            }

            Text {
                x: badge.width + 10
                width: parent.width - x
                visible: (card.full || card.place?.pinned === false) && text.length > 0
                textFormat: Text.PlainText
                text: card.place?.address ?? ""
                color: places.style.quiet
                font.family: places.style.family
                font.pixelSize: places.style.caption - 2
                wrapMode: Text.Wrap
            }

            Text {
                x: badge.width + 10
                width: parent.width - x
                visible: text.length > 0
                textFormat: Text.PlainText
                text: Geo.meta(card.place)
                color: places.style.quiet
                font.family: places.style.family
                font.pixelSize: card.full ? places.style.caption - 1 : places.style.caption - 2
                wrapMode: Text.Wrap
            }

            Item {
                id: actions

                readonly property bool stacked: switcher.visible && open.x + open.width + 12 + switcher.width > actions.width + 6

                width: parent.width
                height: open.height + 4 + (actions.stacked ? switcher.height + 6 : 0)

                Rectangle {
                    id: open

                    x: badge.width + 10
                    y: 4
                    width: openText.implicitWidth + 28
                    height: 30
                    radius: 15
                    color: openMouse.containsMouse ? places.style.line : "transparent"
                    border.width: 1
                    border.color: openMouse.containsMouse ? places.style.faint : places.style.line
                    Accessible.role: Accessible.Link
                    Accessible.name: openText.text

                    Text {
                        id: openText

                        anchors.centerIn: parent
                        textFormat: Text.PlainText
                        text: Geo.openLabel() + "  ↗"
                        color: places.style.strong
                        font.family: places.style.family
                        font.pixelSize: places.style.caption - 2
                    }

                    MouseArea {
                        id: openMouse

                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: if (card.place?.maps) Qt.openUrlExternally(card.place.maps)
                    }
                }

                Row {
                    id: switcher

                    visible: card.paging
                    anchors.right: parent.right
                    anchors.rightMargin: -6
                    y: actions.stacked ? open.y + open.height + 6 : open.y + (open.height - height) / 2
                    spacing: 2

                    Arrow {
                        sign: "‹"
                        label: "Previous place"
                        onClicked: places.pick(Geo.step(places.selected, -1, places.count))
                    }

                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        width: Math.max(implicitWidth, 40)
                        horizontalAlignment: Text.AlignHCenter
                        textFormat: Text.PlainText
                        text: Geo.counter(places.selected, places.count)
                        color: places.style.text
                        font.family: places.style.family
                        font.pixelSize: places.style.caption - 2
                        font.features: ({ "tnum": 1 })
                    }

                    Arrow {
                        sign: "›"
                        label: "Next place"
                        onClicked: places.pick(Geo.step(places.selected, 1, places.count))
                    }
                }
            }
        }
    }
}
