import QtQuick

// How well he has a practice word: the dot and the name of its colour, and the word itself when the
// line beside it holds more than that word.
Row {
    id: standing

    required property var style
    property string colour: ""
    property string word: ""
    readonly property color ink: ({ green: standing.style.ok, yellow: standing.style.warn, red: standing.style.fail })[standing.colour] ?? standing.style.text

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
        text: standing.colour.charAt(0).toUpperCase() + standing.colour.slice(1)
        color: standing.ink
        font.family: standing.style.family
        font.pixelSize: standing.style.caption
        font.weight: Font.DemiBold
    }

    Text {
        visible: text !== ""
        text: standing.word
        color: standing.style.text
        font.family: standing.style.family
        font.pixelSize: standing.style.caption
    }
}
