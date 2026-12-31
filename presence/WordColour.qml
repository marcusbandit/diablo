import QtQuick
import "practice.js" as Practice

// How well he has a practice word: the dot and the name of its colour, and the word itself when the
// line beside it holds more than that word.
Row {
    id: standing

    required property var style
    property string colour: ""
    property string word: ""
    readonly property color ink: standing.inkOf(standing.colour)

    function inkOf(colour: string): color {
        return ({ green: standing.style.ok, yellow: standing.style.warn, red: standing.style.fail, new: standing.style.fresh })[colour] ?? standing.style.text;
    }

    visible: standing.colour !== ""
    spacing: 8

    Rectangle {
        anchors.verticalCenter: parent.verticalCenter
        width: 11
        height: 11
        radius: 5.5
        color: standing.ink
    }

    Text {
        textFormat: Text.PlainText
        text: Practice.colourName(standing.colour)
        color: standing.ink
        font.family: standing.style.family
        font.pixelSize: standing.style.caption
        font.weight: Font.DemiBold
    }

    Text {
        visible: text !== ""
        textFormat: Text.PlainText
        text: standing.word
        color: standing.style.text
        font.family: standing.style.family
        font.pixelSize: standing.style.caption
    }
}
