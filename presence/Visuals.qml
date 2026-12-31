import QtQuick
import "visuals.js" as Shown

Column {
    id: visuals

    required property var style
    required property var items
    property string owner: ""
    property real imageMost: 260
    readonly property string drawn: JSON.stringify(visuals.items ?? [])
    signal open(var card)

    spacing: 8
    visible: repeater.count > 0

    function opened(visual, index) {
        if (visual.kind === "image") {
            Qt.openUrlExternally(visual.src);
            return;
        }
        const card = Shown.full(visual, `${visuals.owner}-v${index}`);
        if (card)
            visuals.open(card);
    }

    Repeater {
        id: repeater

        model: Shown.laid(JSON.parse(visuals.drawn))

        Rectangle {
            id: box

            required property var modelData
            readonly property var shown: box.modelData.shown

            width: visuals.width
            height: Math.max(body.implicitHeight, 1)
            radius: 10
            color: box.shown.shape === "image" ? "transparent" : visuals.style.raised
            border.width: box.shown.shape === "image" ? 0 : 1
            border.color: area.containsMouse ? visuals.style.faint : visuals.style.line
            clip: true

            Loader {
                id: body

                width: parent.width
                sourceComponent: ({ image: picture, cells: cells, table: table, rows: rows, code: code, places: placesShape, preview: preview })[box.shown.shape]
            }

            MouseArea {
                id: area

                z: -1
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: visuals.opened(box.modelData.visual, box.modelData.index)
            }

            Component {
                id: picture

                Column {
                    spacing: 4

                    Item {
                        width: box.width
                        height: image.status === Image.Ready ? Shown.imageHeight(image.implicitWidth, image.implicitHeight, box.width, visuals.imageMost) : 0

                        Image {
                            id: image

                            anchors.fill: parent
                            source: box.shown.src
                            fillMode: Image.PreserveAspectFit
                            horizontalAlignment: Image.AlignLeft
                            asynchronous: true
                            cache: true
                            sourceSize.width: 2 * visuals.width
                            smooth: true
                            mipmap: true
                        }
                    }

                    Text {
                        width: box.width
                        visible: text.length > 0
                        textFormat: Text.PlainText
                        text: box.shown.caption
                        color: visuals.style.quiet
                        font.family: visuals.style.family
                        font.pixelSize: visuals.style.caption - 1
                        wrapMode: Text.Wrap
                    }
                }
            }

            Component {
                id: cells

                Column {
                    padding: 12
                    spacing: 6

                    Text {
                        visible: text.length > 0
                        width: box.width - 24
                        textFormat: Text.PlainText
                        text: box.shown.title.toUpperCase()
                        color: visuals.style.quiet
                        font.family: visuals.style.family
                        font.pixelSize: visuals.style.caption - 2
                        font.letterSpacing: 0.8
                        elide: Text.ElideRight
                    }

                    Grid {
                        columns: 3
                        columnSpacing: 12
                        rowSpacing: 8

                        Repeater {
                            model: box.shown.cells

                            Column {
                                required property var modelData

                                width: (box.width - 24 - 24) / 3

                                Text {
                                    width: parent.width
                                    textFormat: Text.PlainText
                                    text: modelData.v
                                    color: visuals.style.strong
                                    font.family: visuals.style.family
                                    font.pixelSize: visuals.style.body + 2
                                    font.weight: Font.DemiBold
                                    elide: Text.ElideRight
                                }

                                Text {
                                    width: parent.width
                                    textFormat: Text.PlainText
                                    text: modelData.k
                                    color: visuals.style.quiet
                                    font.family: visuals.style.family
                                    font.pixelSize: visuals.style.caption - 2
                                    elide: Text.ElideRight
                                }
                            }
                        }
                    }
                }
            }

            Component {
                id: table

                Column {
                    padding: 12
                    spacing: 6

                    Text {
                        visible: text.length > 0
                        width: box.width - 24
                        textFormat: Text.PlainText
                        text: box.shown.title.toUpperCase()
                        color: visuals.style.quiet
                        font.family: visuals.style.family
                        font.pixelSize: visuals.style.caption - 2
                        font.letterSpacing: 0.8
                        elide: Text.ElideRight
                    }

                    Grid {
                        columns: box.shown.columns
                        columnSpacing: 10
                        rowSpacing: 4

                        Repeater {
                            model: box.shown.head.concat(...box.shown.rows).map((t, i) => ({ text: t, header: i < box.shown.head.length }))

                            Text {
                                required property var modelData

                                width: (box.width - 24 - 10 * (box.shown.columns - 1)) / box.shown.columns
                                textFormat: Text.PlainText
                                text: modelData.text
                                color: modelData.header ? visuals.style.quiet : visuals.style.text
                                font.family: visuals.style.family
                                font.pixelSize: visuals.style.caption - (modelData.header ? 2 : 0)
                                font.weight: modelData.header ? Font.DemiBold : Font.Normal
                                elide: Text.ElideRight
                            }
                        }
                    }

                    Text {
                        visible: box.shown.more === true
                        text: "…"
                        color: visuals.style.quiet
                        font.family: visuals.style.family
                        font.pixelSize: visuals.style.caption
                    }
                }
            }

            Component {
                id: rows

                Column {
                    padding: 12
                    spacing: 6

                    Text {
                        visible: text.length > 0
                        width: box.width - 24
                        textFormat: Text.PlainText
                        text: box.shown.title.toUpperCase()
                        color: visuals.style.quiet
                        font.family: visuals.style.family
                        font.pixelSize: visuals.style.caption - 2
                        font.letterSpacing: 0.8
                        elide: Text.ElideRight
                    }

                    Repeater {
                        model: box.shown.rows

                        Item {
                            required property var modelData

                            width: box.width - 24
                            height: Math.max(rowText.implicitHeight, trailing.implicitHeight)

                            Column {
                                id: rowText

                                width: parent.width - (trailing.text ? trailing.implicitWidth + 10 : 0)

                                Text {
                                    width: parent.width
                                    textFormat: Text.PlainText
                                    text: modelData.title
                                    color: visuals.style.text
                                    font.family: visuals.style.family
                                    font.pixelSize: visuals.style.caption
                                    elide: Text.ElideRight
                                }

                                Text {
                                    width: parent.width
                                    visible: text.length > 0
                                    textFormat: Text.PlainText
                                    text: modelData.detail
                                    color: visuals.style.quiet
                                    font.family: visuals.style.family
                                    font.pixelSize: visuals.style.caption - 2
                                    elide: Text.ElideRight
                                }
                            }

                            Text {
                                id: trailing

                                anchors.right: parent.right
                                textFormat: Text.PlainText
                                text: modelData.trailing
                                color: visuals.style.strong
                                font.family: visuals.style.family
                                font.pixelSize: visuals.style.caption
                            }
                        }
                    }

                    Text {
                        visible: box.shown.more === true
                        text: "…"
                        color: visuals.style.quiet
                        font.family: visuals.style.family
                        font.pixelSize: visuals.style.caption
                    }
                }
            }

            Component {
                id: code

                CodeBlock {
                    width: box.width
                    style: visuals.style
                    index: box.modelData.index
                    size: 13
                    block: ({ language: box.shown.language, code: box.shown.code + (box.shown.more ? "\n…" : "") })
                }
            }

            Component {
                id: placesShape

                Places {
                    width: box.width
                    style: visuals.style
                    visual: box.shown.visual
                }
            }

            Component {
                id: preview

                Item {
                    implicitHeight: previewText.implicitHeight + 24

                    Column {
                        id: previewText

                        x: 12
                        y: 12
                        width: box.width - 24 - arrow.width - 10

                        Text {
                            width: parent.width
                            textFormat: Text.PlainText
                            text: box.shown.kind.toUpperCase()
                            color: visuals.style.quiet
                            font.family: visuals.style.family
                            font.pixelSize: visuals.style.caption - 2
                            font.letterSpacing: 0.8
                            elide: Text.ElideRight
                        }

                        Text {
                            width: parent.width
                            textFormat: Text.PlainText
                            text: box.shown.title
                            color: visuals.style.text
                            font.family: visuals.style.family
                            font.pixelSize: visuals.style.caption
                            elide: Text.ElideRight
                        }

                        Text {
                            width: parent.width
                            visible: text.length > 0
                            textFormat: Text.PlainText
                            text: box.shown.detail
                            color: visuals.style.quiet
                            font.family: visuals.style.family
                            font.pixelSize: visuals.style.caption - 2
                            elide: Text.ElideRight
                        }
                    }

                    Text {
                        id: arrow

                        anchors.right: parent.right
                        anchors.rightMargin: 12
                        anchors.verticalCenter: parent.verticalCenter
                        text: "›"
                        color: area.containsMouse ? visuals.style.strong : visuals.style.quiet
                        font.family: visuals.style.family
                        font.pixelSize: visuals.style.body + 4
                    }
                }
            }
        }
    }
}
