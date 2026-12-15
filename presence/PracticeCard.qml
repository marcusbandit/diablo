import QtQuick
import "captions.js" as Cap

// Japanese practice (voice/practice.py) on one card. On top the question that is open, with the line it is
// about, its colour and pitch accent, and what he is saying to it, live and then as it was heard. Under the rule the
// one he just answered: his words, how it went, and the line and its word with reading and meaning. Nothing
// above the rule tells the answer.
Column {
    id: practice

    required property var style
    property var readings: null
    property var info: ({})       // voice/presence.py, show_practice()
    property var spoken: null     // his words as they come, {id, text, section, state}
    readonly property bool listening: (practice.info.ask ?? "") !== ""
    readonly property string question: practice.info.question ?? ""
    readonly property var was: practice.info.was ?? null
    readonly property var mine: Cap.practised(practice.info, practice.spoken)
    readonly property var tone: practice.info.tone ?? null
    readonly property int asked: (practice.info.right ?? 0) + (practice.info.missed ?? 0)

    spacing: 14
    topPadding: 4
    bottomPadding: 4

    Item {
        width: parent.width
        height: Math.max(standing.height, count.height)
        visible: standing.colour !== "" || practice.asked > 0

        WordColour {
            id: standing

            style: practice.style
            colour: practice.info.colour ?? ""
            word: practice.info.word ?? ""
        }

        Text {
            id: count

            anchors.right: parent.right
            visible: practice.asked > 0
            text: `${practice.info.right ?? 0}/${practice.asked}`
            color: practice.style.text
            font.family: practice.style.family
            font.pixelSize: practice.style.caption
            font.features: ({ "tnum": 1 })
        }
    }

    Ruby {
        width: parent.width
        height: implicitHeight
        visible: text !== ""
        text: practice.question || (practice.listening ? "" : practice.info.say ?? "")
        readings: practice.listening ? null : practice.readings
        color: practice.listening ? practice.style.text : practice.style.strong
        family: practice.style.family
        size: practice.listening ? practice.style.body : practice.style.read
    }

    Item {
        width: parent.width
        height: !pitch.visible ? asked.height : pitch.beside ? Math.max(asked.height, pitch.height) : asked.height + 12 + pitch.height
        visible: practice.listening

        Ruby {
            id: asked

            width: parent.width
            height: implicitHeight
            text: practice.info.ask ?? ""
            readings: practice.readings
            color: practice.style.strong
            family: practice.style.family
            size: practice.style.display
        }

        PitchSteps {
            id: pitch

            readonly property real start: asked.used + 24
            readonly property bool beside: pitch.longest <= parent.width - pitch.start

            visible: pitch.phrases.length > 0 && !graph.visible
            x: pitch.beside ? pitch.start : 0
            y: pitch.beside ? Math.max(0, asked.height - pitch.height - 6) : asked.height + 12
            width: pitch.beside ? pitch.longest : parent.width
            phrases: practice.info.pitch ?? []
            ink: practice.info.colour ? standing.ink : practice.style.quiet
            textColor: practice.style.strong
            family: practice.style.family
        }
    }

    ToneGraph {
        id: graph

        width: parent.width
        visible: !!practice.tone && !practice.tone.result
        style: practice.style
        tone: visible ? practice.tone : ({})
        ink: practice.info.colour ? standing.ink : practice.style.quiet
    }

    Said {
        width: parent.width
        height: implicitHeight
        style: practice.style
        readings: practice.readings
        text: practice.mine?.text ?? ""
        understood: practice.mine?.understood ?? ""
        mark: practice.mine?.mark ?? ""
        growing: practice.mine?.growing === true
    }

    Item {
        width: parent.width
        height: 13
        visible: !!practice.was

        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width
            height: 1
            color: practice.style.faint
        }
    }

    ToneGraph {
        width: parent.width
        visible: !!practice.tone?.result
        style: practice.style
        tone: visible ? practice.tone : ({})
        ink: hue.colour ? hue.ink : practice.style.quiet

        WordColour {
            id: hue

            visible: false
            style: practice.style
            colour: practice.tone?.colour ?? ""
        }
    }

    Said {
        width: parent.width
        height: implicitHeight
        style: practice.style
        readings: practice.readings
        text: practice.was?.said ?? ""
        understood: practice.was?.understood ?? ""
        mark: practice.was?.mark ?? (practice.was?.right ? "right" : "wrong")
    }

    Column {
        width: parent.width
        visible: !!practice.was
        spacing: 6

        Item {
            width: parent.width
            height: line.height

            Ruby {
                id: line

                width: parent.width - (after.visible ? after.width + 14 : 0)
                height: implicitHeight
                text: practice.was?.line ?? ""
                readings: practice.readings
                color: practice.style.strong
                family: practice.style.family
                size: practice.style.read
            }

            WordColour {
                id: after

                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 4
                style: practice.style
                colour: practice.was?.colour ?? ""
            }
        }

        Text {
            width: parent.width
            visible: text !== ""
            text: practice.was?.meaning ?? ""
            color: practice.style.text
            font.family: practice.style.family
            font.pixelSize: practice.style.body
            wrapMode: Text.Wrap
        }

        PitchSteps {
            width: parent.width
            visible: phrases.length > 0
            phrases: practice.was?.pitch ?? []
            ink: after.visible ? after.ink : practice.style.quiet
            textColor: practice.style.text
            family: practice.style.family
            size: practice.style.caption
        }
    }

    Grid {
        id: parts

        readonly property var rows: Cap.parts(practice.was)
        readonly property real rest: width - columnSpacing - children.reduce((wide, one) => Math.max(wide, one.term ? one.implicitWidth : 0), 0)

        width: parent.width
        visible: parts.rows.length > 0
        columns: 2
        columnSpacing: 14
        rowSpacing: 6

        Repeater {
            model: parts.rows.length * 2

            Text {
                required property int index
                readonly property bool term: index % 2 === 0
                readonly property var row: parts.rows[Math.floor(index / 2)] ?? ({})

                width: term ? implicitWidth : parts.rest
                text: (term ? row.word : row.does) ?? ""
                color: term ? practice.style.strong : practice.style.text
                font.family: practice.style.family
                font.pixelSize: practice.style.caption
                wrapMode: term ? Text.NoWrap : Text.Wrap
            }
        }
    }
}
