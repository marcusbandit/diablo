import QtQuick

// What he said in practice, in his own words, with what it was understood as when that is something else, and
// how it went. The words grow and correct themselves in place while he talks, kept to their last two lines until
// they are heard whole.
Item {
    id: said

    required property var style
    property var readings: null
    property string text: ""
    property string understood: ""
    property var paint: null        // what it was understood as, as the hub draws it
    property string mark: ""        // right, corrected, wrong, unheard, open, or "" while nothing is known of it
    property bool growing: false
    property bool marked: true
    readonly property var labels: ({ right: "Right", corrected: "With help", wrong: "Not right", unheard: "Not heard", open: "Answer shown" })
    readonly property color ink: ({ right: said.style.ok, corrected: said.style.warn, wrong: said.style.fail })[said.mark] ?? said.style.text

    visible: said.text !== ""
    implicitHeight: column.implicitHeight

    Rectangle {
        width: 3
        height: parent.height
        radius: 1.5
        color: said.mark === "" ? said.style.listening : said.ink

        Behavior on color { ColorAnimation { duration: 200 } }
    }

    Column {
        id: column

        x: 15
        width: parent.width - 15
        spacing: 6

        Item {
            readonly property real most: Math.ceil(lines.lineSpacing * 2)

            width: parent.width
            height: said.growing ? Math.min(words.implicitHeight, most) : words.implicitHeight
            clip: said.growing

            Ruby {
                id: words

                width: parent.width
                y: parent.height - implicitHeight
                height: implicitHeight
                text: said.text
                readings: said.growing ? null : said.readings
                color: said.style.strong
                family: said.style.family
                size: said.style.body
            }

            FontMetrics {
                id: lines

                font.family: said.style.family
                font.pixelSize: said.style.body
            }
        }

        Text {
            width: parent.width
            visible: said.understood !== ""
            text: "Understood as"
            color: said.style.text
            font.family: said.style.family
            font.pixelSize: said.style.caption
        }

        Ruby {
            width: parent.width
            height: implicitHeight
            visible: said.understood !== ""
            text: said.understood
            readings: said.readings
            paint: said.paint
            style: said.style
            color: said.style.strong
            family: said.style.family
            size: said.style.body
        }

        Row {
            visible: said.marked && said.mark !== ""
            spacing: 8

            Canvas {
                id: sign

                property color ink: said.ink
                property string mark: said.mark

                anchors.verticalCenter: parent.verticalCenter
                width: 16
                height: 16
                onInkChanged: requestPaint()
                onMarkChanged: requestPaint()
                onPaint: {
                    const ctx = getContext("2d");
                    ctx.reset();
                    ctx.strokeStyle = sign.ink;
                    ctx.lineWidth = 2;
                    ctx.lineCap = "round";
                    ctx.lineJoin = "round";
                    const strokes = {
                        right: [[[2, 8.5], [6.5, 13], [14, 3.5]]],
                        wrong: [[[3, 3], [13, 13]], [[13, 3], [3, 13]]],
                        corrected: [[[2, 8.5], [5.5, 5.5], [10, 10.5], [14, 7.5]]]
                    }[sign.mark] ?? [[[3, 8], [13, 8]]];
                    for (const stroke of strokes) {
                        ctx.beginPath();
                        stroke.forEach((at, i) => i ? ctx.lineTo(at[0], at[1]) : ctx.moveTo(at[0], at[1]));
                        ctx.stroke();
                    }
                }
            }

            Text {
                textFormat: Text.PlainText
                text: said.labels[said.mark] ?? ""
                color: said.ink
                font.family: said.style.family
                font.pixelSize: said.style.caption
                font.weight: Font.DemiBold
            }
        }
    }
}
