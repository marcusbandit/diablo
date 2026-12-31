import QtQuick
import "practice.js" as Practice

// What the practice card teaches of the word he just answered (GET /v1/coach, session.was.card): the word itself when the
// line held more than it, what to remember it by, and its examples, each word in the colour he has it, to be played
// at two speeds. The examples past the first ones come on a click.
Column {
    id: lesson

    required property var style
    property var coach: null
    property var was: null
    property string line: ""
    property bool open: false
    readonly property string answered: lesson.was?.id ?? ""
    readonly property var shown: Practice.lesson(lesson.was, lesson.line, lesson.open)

    onAnsweredChanged: lesson.open = false

    visible: !!lesson.shown && (lesson.shown.apart || lesson.shown.tip !== "" || lesson.shown.examples.length > 0)
    spacing: 12

    Item {
        z: 2
        width: parent.width
        height: Math.max(word.height, wordClips.height)
        visible: lesson.shown?.apart === true

        Ruby {
            id: word

            width: Math.min(parent.width - wordClips.width - 14, implicitWidth + 40)
            height: implicitHeight
            text: lesson.shown?.word.word ?? ""
            paint: lesson.shown?.word.paint ?? null
            style: lesson.style
            color: lesson.style.strong
            family: lesson.style.family
            size: lesson.shown?.taught ? lesson.style.display : lesson.style.read
        }

        Text {
            anchors.left: parent.left
            anchors.leftMargin: word.used + 14
            anchors.right: wordClips.left
            anchors.rightMargin: 14
            anchors.bottom: word.bottom
            anchors.bottomMargin: 4
            textFormat: Text.PlainText
            text: lesson.shown?.word.meaning ?? ""
            color: lesson.style.text
            font.family: lesson.style.family
            font.pixelSize: lesson.style.body
            elide: Text.ElideRight
        }

        Clips {
            id: wordClips

            anchors.right: parent.right
            anchors.bottom: parent.bottom
            style: lesson.style
            coach: lesson.coach
            audio: lesson.shown?.word.audio ?? ""
            slow: lesson.shown?.word.slow ?? ""
        }
    }

    Ruby {
        width: parent.width
        height: implicitHeight
        visible: text !== ""
        text: lesson.shown?.tip ?? ""
        paint: lesson.shown?.word.tip_paint ?? null
        style: lesson.style
        color: lesson.style.text
        family: lesson.style.family
        size: lesson.style.body
    }

    Repeater {
        model: lesson.shown?.examples ?? []

        Item {
            id: example

            required property var modelData
            required property int index

            z: lesson.shown.examples.length - example.index
            width: lesson.width
            height: Math.max(texts.height, exampleClips.height)

            Column {
                id: texts

                width: parent.width - exampleClips.width - 14
                spacing: 2

                Ruby {
                    width: parent.width
                    height: implicitHeight
                    text: example.modelData.sentence
                    paint: example.modelData.paint ?? null
                    style: lesson.style
                    color: lesson.style.strong
                    family: lesson.style.family
                    size: lesson.style.body
                }

                Text {
                    width: parent.width
                    visible: text !== ""
                    textFormat: Text.PlainText
                    text: example.modelData.meaning ?? ""
                    color: lesson.style.text
                    font.family: lesson.style.family
                    font.pixelSize: lesson.style.caption
                    wrapMode: Text.Wrap
                }
            }

            Clips {
                id: exampleClips

                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                style: lesson.style
                coach: lesson.coach
                audio: example.modelData.audio ?? ""
                slow: example.modelData.slow ?? ""
            }
        }
    }

    Text {
        visible: (lesson.shown?.more ?? 0) > 0
        textFormat: Text.PlainText
        text: Practice.fill(Practice.WORDS.more, { n: lesson.shown?.more ?? 0 })
        color: moreArea.containsMouse ? lesson.style.strong : lesson.style.text
        font.family: lesson.style.family
        font.pixelSize: lesson.style.caption
        font.features: ({ "tnum": 1 })

        MouseArea {
            id: moreArea

            anchors.fill: parent
            anchors.margins: -8
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: lesson.open = true
        }
    }
}
