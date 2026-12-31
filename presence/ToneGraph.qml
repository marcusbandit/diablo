import QtQuick
import QtQuick.Shapes
import "tone.js" as Tone
import "practice.js" as Practice

// How he said a line (hub/parts/practice/accent_lesson.py): his voice over the steps it should take, mora by mora, with the morae
// that went wrong marked. A second try has the first one behind it. The key under it plays his try and the target
// (Coach.qml), and a click on a kana plays that one, the target's and then his.
Column {
    id: graph

    required property var style
    property var tone: ({})
    property color ink: graph.style.quiet
    property var coach: null
    property var language: null
    readonly property string take: graph.tone?.take ?? ""
    readonly property string model: graph.tone?.model ?? ""
    readonly property bool playable: !!graph.coach && (graph.take !== "" || graph.model !== "")
    readonly property var phrases: graph.tone?.phrases ?? []
    readonly property bool good: ["better", "right"].includes(graph.tone?.result ?? "")
    readonly property color mark: graph.good ? graph.style.ok : graph.style.fail
    readonly property int rise: 46
    readonly property int room: 34
    readonly property int gap: 18
    readonly property var fit: Tone.fit(graph.phrases, graph.width, graph.gap)
    readonly property real each: graph.fit.each

    spacing: 12

    Text {
        visible: text !== ""
        textFormat: Text.PlainText
        text: Tone.label(graph.tone)
        color: graph.mark
        font.family: graph.style.family
        font.pixelSize: graph.style.body
        font.weight: Font.DemiBold
    }

    Flow {
        // Above the key row while a kana is pointed at, so the kana's tip is not drawn under the buttons.
        z: flowHover.hovered ? 2 : 0
        width: graph.width
        spacing: graph.gap

        HoverHandler {
            id: flowHover
        }

        Repeater {
            model: graph.phrases

            Item {
                id: phrase

                required property var modelData
                required property int index
                readonly property var off: phrase.modelData.off ?? []
                readonly property var beats: Tone.beats(graph.tone, phrase.modelData)
                readonly property int plot: graph.rise + 2 * graph.room

                function line(points: var): var {
                    return points.map(([x, height]) => Qt.point(x * graph.each, graph.room + (1 - height) * graph.rise));
                }

                width: (phrase.modelData.moras.length + (phrase.modelData.drop ? 0.5 : 0)) * graph.each
                height: phrase.plot + 30 + (phrase.beats.length ? 14 : 0)
                z: phraseHover.hovered ? 1 : 0

                HoverHandler {
                    id: phraseHover
                }

                Repeater {
                    model: phrase.modelData.moras

                    Item {
                        id: mora

                        required property var modelData
                        required property int index
                        readonly property bool off: phrase.off.includes(mora.index)
                        readonly property int counted: Practice.moraIndex(graph.phrases, phrase.index, mora.index)

                        x: mora.index * graph.each
                        z: kanaArea.containsMouse ? 2 : 0
                        width: graph.each
                        height: phrase.height

                        Rectangle {
                            anchors.fill: parent
                            anchors.margins: 1
                            visible: mora.off || kanaArea.containsMouse
                            radius: 6
                            color: mora.off ? graph.style.fail : graph.style.strong
                            opacity: mora.off ? (kanaArea.containsMouse ? 0.28 : 0.16) : 0.08
                        }

                        MouseArea {
                            id: kanaArea

                            anchors.fill: parent
                            enabled: graph.playable
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: graph.coach.play(Practice.moraPaths(graph.tone, mora.counted))
                        }

                        Tip {
                            z: 10
                            visible: kanaArea.containsMouse
                            style: graph.style
                            x: Math.min(0, graph.width - (phrase.x + mora.x) - width)
                            y: phrase.plot + 32
                            text: Practice.moraTip(graph.tone, mora.modelData[0])
                        }

                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            y: phrase.plot
                            height: 28
                            verticalAlignment: Text.AlignVCenter
                            text: mora.modelData[0]
                            color: mora.off ? graph.style.fail : graph.style.strong
                            font.family: graph.style.family
                            font.pixelSize: graph.fit.kana
                            textFormat: Text.PlainText
                        }

                        Rectangle {
                            visible: phrase.beats.length > 0
                            anchors.horizontalCenter: parent.horizontalCenter
                            y: phrase.plot + 32
                            width: (graph.each - 12) * (phrase.beats[mora.index] ?? 0)
                            height: 4
                            radius: 2
                            color: mora.off ? graph.style.fail : graph.style.quiet
                        }
                    }
                }

                Shape {
                    width: phrase.width
                    height: phrase.plot
                    preferredRendererType: Shape.CurveRenderer

                    ShapePath {
                        strokeColor: graph.ink
                        strokeWidth: 4
                        fillColor: "transparent"
                        joinStyle: ShapePath.MiterJoin
                        capStyle: ShapePath.FlatCap

                        PathPolyline {
                            path: phrase.line(Tone.steps(phrase.modelData))
                        }
                    }
                }

                Repeater {
                    model: Tone.runs(graph.tone.before?.[phrase.index]?.his)

                    Voice {
                        required property var modelData

                        points: phrase.line(modelData)
                        ink: graph.style.faint
                    }
                }

                Repeater {
                    model: Tone.runs(phrase.modelData.his)

                    Voice {
                        required property var modelData

                        points: phrase.line(modelData)
                        ink: graph.style.strong
                    }
                }
            }
        }
    }

    // The key: his voice and the target, each a button that plays it when the hub has it.
    Row {
        spacing: 10

        Repeater {
            model: [
                { name: Practice.WORDS.yourVoice, ink: graph.style.strong, path: graph.take ? `/v1/coach/take/${encodeURIComponent(graph.take)}` : "", tip: Practice.WORDS.playYours },
                { name: Practice.targetName(graph.language), ink: graph.ink, path: graph.model ? `/v1/coach/model/${encodeURIComponent(graph.model)}` : "", tip: Practice.WORDS.playTarget }
            ]

            Rectangle {
                id: key

                required property var modelData
                readonly property bool plays: !!graph.coach && key.modelData.path !== ""

                width: keyRow.implicitWidth + (key.plays ? 22 : 4)
                height: keyRow.implicitHeight + 10
                radius: height / 2
                color: key.plays && keyArea.containsMouse ? graph.style.line : "transparent"
                border.width: key.plays ? 1 : 0
                border.color: keyArea.containsMouse ? graph.style.faint : graph.style.line

                Row {
                    id: keyRow

                    x: key.plays ? 11 : 0
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 7

                    Canvas {
                        id: triangle

                        property color fill: keyArea.containsMouse ? graph.style.strong : graph.style.text

                        visible: key.plays
                        anchors.verticalCenter: parent.verticalCenter
                        width: 9
                        height: 10
                        onFillChanged: requestPaint()
                        onPaint: {
                            const ctx = getContext("2d");
                            ctx.reset();
                            ctx.fillStyle = triangle.fill;
                            ctx.beginPath();
                            ctx.moveTo(0, 0);
                            ctx.lineTo(9, 5);
                            ctx.lineTo(0, 10);
                            ctx.closePath();
                            ctx.fill();
                        }
                    }

                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: 16
                        height: 3
                        radius: 1.5
                        color: key.modelData.ink
                    }

                    Text {
                        textFormat: Text.PlainText
                        text: key.modelData.name
                        color: keyArea.containsMouse ? graph.style.strong : graph.style.text
                        font.family: graph.style.family
                        font.pixelSize: graph.style.caption
                    }
                }

                MouseArea {
                    id: keyArea

                    anchors.fill: parent
                    enabled: key.plays
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: graph.coach.play([key.modelData.path])
                }

                Tip {
                    z: 10
                    visible: keyArea.containsMouse
                    style: graph.style
                    y: -height - 4
                    text: key.modelData.tip
                }
            }
        }
    }

    component Voice: Item {
        id: voice

        property var points: []
        property color ink: "white"

        Shape {
            preferredRendererType: Shape.CurveRenderer

            ShapePath {
                strokeColor: voice.ink
                strokeWidth: 3
                fillColor: "transparent"
                joinStyle: ShapePath.RoundJoin
                capStyle: ShapePath.RoundCap

                PathPolyline {
                    path: voice.points
                }
            }
        }

        Rectangle {
            visible: voice.points.length === 1
            x: (voice.points[0]?.x ?? 0) - 3
            y: (voice.points[0]?.y ?? 0) - 3
            width: 6
            height: 6
            radius: 3
            color: voice.ink
        }
    }
}
