import QtQuick

// The pitch accent of a Japanese line (hub/parts/practice/pitch.py) as a staircase: every kana stands on its own step,
// high or low, and a line joins the steps. A short step down after the last kana says the voice falls
// there once something follows. Phrases stand apart, and wrap when they do not fit.
Flow {
    id: pitch

    property var phrases: []          // [{moras: [[kana, high], ...], drop}]
    property color ink: "white"
    property color textColor: "white"
    property string family: Qt.application.font.family
    property int size: 17
    readonly property int step: Math.round(pitch.size * 1.5)
    readonly property int rise: Math.round(pitch.size * 0.85)
    readonly property int line: 3
    readonly property int kanaHeight: Math.round(pitch.size * 1.3)

    readonly property real longest: pitch.phrases.reduce((sum, one) => sum + (one.moras.length + (one.drop ? 0.5 : 0)) * pitch.step, 0)
                                    + Math.max(0, pitch.phrases.length - 1) * pitch.spacing + 1

    spacing: Math.round(pitch.size * 0.7)

    Repeater {
        model: pitch.phrases

        Item {
            id: phrase

            required property var modelData
            readonly property var moras: phrase.modelData.moras ?? []
            readonly property real tail: phrase.modelData.drop ? pitch.step * 0.5 : 0
            readonly property real each: Math.min(pitch.step, (pitch.width - phrase.tail) / Math.max(1, phrase.moras.length))

            width: phrase.moras.length * phrase.each + phrase.tail
            height: pitch.kanaHeight + pitch.rise + pitch.line

            Repeater {
                model: phrase.moras

                Item {
                    id: mora

                    required property var modelData
                    required property int index
                    readonly property bool high: mora.modelData[1] === 1
                    readonly property bool turns: mora.index > 0 && phrase.moras[mora.index - 1][1] !== mora.modelData[1]

                    x: mora.index * phrase.each
                    width: phrase.each
                    height: phrase.height

                    Text {
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: mora.high ? 0 : pitch.rise
                        height: pitch.kanaHeight
                        verticalAlignment: Text.AlignVCenter
                        text: mora.modelData[0]
                        color: pitch.textColor
                        font.family: pitch.family
                        font.pixelSize: pitch.size
                        textFormat: Text.PlainText
                    }

                    Rectangle {
                        y: pitch.kanaHeight + (mora.high ? 0 : pitch.rise)
                        width: parent.width
                        height: pitch.line
                        color: pitch.ink
                    }

                    Rectangle {
                        visible: mora.turns
                        x: mora.high ? 0 : -pitch.line
                        y: pitch.kanaHeight
                        width: pitch.line
                        height: pitch.rise + pitch.line
                        color: pitch.ink
                    }
                }
            }

            Rectangle {
                visible: phrase.tail > 0
                x: phrase.width - phrase.tail - pitch.line
                y: pitch.kanaHeight
                width: pitch.line
                height: pitch.rise + pitch.line
                color: pitch.ink
            }

            Rectangle {
                visible: phrase.tail > 0
                x: phrase.width - phrase.tail
                y: pitch.kanaHeight + pitch.rise
                width: phrase.tail
                height: pitch.line
                color: pitch.ink
            }
        }
    }
}
