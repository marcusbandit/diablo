import QtQuick
import QtQuick.Shapes
import "tone.js" as Tone

// How he said a line (hub/accent_lesson.py): his voice over the steps it should take, mora by mora, with the morae
// that went wrong marked. A second try has the first one behind it.
Column {
    id: graph

    required property var style
    property var tone: ({})
    property color ink: graph.style.quiet
    readonly property var phrases: graph.tone?.phrases ?? []
    readonly property bool good: ["better", "right"].includes(graph.tone?.result ?? "")
    readonly property color mark: graph.good ? graph.style.ok : graph.style.fail
    readonly property int rise: 46
    readonly property int room: 34
    readonly property int gap: 18
    readonly property real count: graph.phrases.reduce((sum, one) => sum + one.moras.length + (one.drop ? 0.5 : 0), 0)
    readonly property real each: Math.min(64, (graph.width - graph.gap * Math.max(0, graph.phrases.length - 1)) / Math.max(1, graph.count))

    spacing: 12

    Text {
        visible: text !== ""
        text: Tone.label(graph.tone)
        color: graph.mark
        font.family: graph.style.family
        font.pixelSize: graph.style.body
        font.weight: Font.DemiBold
    }

    Row {
        spacing: graph.gap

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

                Repeater {
                    model: phrase.modelData.moras

                    Item {
                        id: mora

                        required property var modelData
                        required property int index
                        readonly property bool off: phrase.off.includes(mora.index)

                        x: mora.index * graph.each
                        width: graph.each
                        height: phrase.height

                        Rectangle {
                            anchors.fill: parent
                            anchors.margins: 1
                            visible: mora.off
                            radius: 6
                            color: graph.style.fail
                            opacity: 0.16
                        }

                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            y: phrase.plot
                            height: 28
                            verticalAlignment: Text.AlignVCenter
                            text: mora.modelData[0]
                            color: mora.off ? graph.style.fail : graph.style.strong
                            font.family: graph.style.family
                            font.pixelSize: graph.style.read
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

    Row {
        spacing: 18

        Repeater {
            model: [["Your voice", graph.style.strong], ["Tokyo target", graph.ink]]

            Row {
                id: key

                required property var modelData

                spacing: 7

                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 16
                    height: 3
                    radius: 1.5
                    color: key.modelData[1]
                }

                Text {
                    text: key.modelData[0]
                    color: graph.style.text
                    font.family: graph.style.family
                    font.pixelSize: graph.style.caption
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
