import QtQuick
import "captions.js" as Cap
import "practice.js" as Practice

// Language practice (voice/practice.py) on one card. On top the question that is open, with the line it is
// about, its colour and pitch accent, and what he is saying to it, live and then as it was heard. A pip for each
// question of the session says how it went. Under the rule the one he just answered: his words, how it went, the
// colour it moved to, and the line and its word with reading and meaning. Nothing above the rule tells the answer.
Column {
    id: practice

    required property var style
    property var readings: null
    property var coach: null      // Coach.qml: the hub's view of the session, and playback
    property var info: ({})       // voice/presence.py, show_practice()
    property var spoken: null     // his words as they come, {id, text, section, state}
    readonly property bool listening: (practice.info.ask ?? "") !== ""
    readonly property string question: practice.info.question ?? ""
    readonly property var was: practice.info.was ?? null
    readonly property var mine: Cap.practised(practice.info, practice.spoken)
    readonly property var tone: practice.info.tone ?? null
    readonly property int asked: (practice.info.right ?? 0) + (practice.info.missed ?? 0)
    // What the ears do not carry comes from the hub's own view of the session, once it is about this question.
    readonly property var session: practice.coach?.session?.item?.id === practice.info.id ? practice.coach.session : null
    // The line he answered as the hub draws and teaches it, once the hub's last answer is the card's.
    readonly property var taught: practice.was && practice.coach?.session?.was?.id === practice.was.id ? practice.coach.session.was : null
    readonly property bool newWord: practice.taught?.card?.new === true
    readonly property var results: practice.info.results ?? practice.session?.results ?? null
    readonly property var size: practice.info.size ?? practice.session?.size ?? null
    // Whether the header has pips to show, known here so the header never waits on its own child.
    readonly property bool hasPips: Practice.hasPips(practice.results)
    readonly property var language: practice.info.language ?? practice.coach?.language ?? null
    readonly property var moved: Practice.moved(practice.was)
    // The pitch steps or the drawing spell the reading of the line, so it needs no furigana as well.
    readonly property bool spelled: (practice.info.pitch ?? []).length > 0 || graph.visible
    readonly property string changes: [practice.info.id ?? "", practice.was?.id ?? "", practice.info.last?.id ?? "", practice.asked].join("|")

    onChangesChanged: practice.coach?.refresh()
    // A new string only when an answer moved a colour, so the word list is asked once per change, not per redraw.
    readonly property string movedKey: practice.moved ? [practice.was?.id ?? "", practice.was?.before ?? "", practice.was?.colour ?? ""].join("|") : ""

    onMovedKeyChanged: if (practice.movedKey)
        practice.readings?.fetchWords?.()
    Component.onCompleted: practice.coach?.refresh()

    spacing: 14
    topPadding: 4
    bottomPadding: 4

    Item {
        z: 2
        width: parent.width
        height: Math.max(standing.height, count.visible ? count.height : 0, practice.hasPips ? pips.height : 0)
        visible: standing.colour !== "" || practice.asked > 0 || practice.hasPips

        WordColour {
            id: standing

            style: practice.style
            colour: practice.info.colour ?? ""
            word: practice.info.word ?? ""
        }

        Text {
            id: count

            anchors.right: parent.right
            visible: !pips.visible && practice.asked > 0
            textFormat: Text.PlainText
            text: `${practice.info.right ?? 0}/${practice.asked}`
            color: practice.style.text
            font.family: practice.style.family
            font.pixelSize: practice.style.caption
            font.features: ({ "tnum": 1 })
        }

        // One pip a question: green right, yellow with help, red missed, a ring for the one asked now and faint
        // rings for the ones still to come.
        Row {
            id: pips

            readonly property int each: 16
            readonly property var shown: Practice.pips(practice.results, practice.size, (practice.info.id ?? "") !== "",
                Math.floor((parent.width - (standing.visible ? standing.width + 16 : 0) - 34) / pips.each))

            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            visible: practice.hasPips && pips.shown.pips.length > 0
            spacing: 0

            Text {
                visible: pips.shown.cut > 0
                anchors.verticalCenter: parent.verticalCenter
                rightPadding: 4
                textFormat: Text.PlainText
                text: Practice.fill(Practice.WORDS.pipMore, { n: pips.shown.cut })
                color: practice.style.quiet
                font.family: practice.style.family
                font.pixelSize: practice.style.caption - 2
                font.features: ({ "tnum": 1 })
            }

            Repeater {
                model: pips.shown.pips

                Item {
                    id: pip

                    required property var modelData
                    readonly property string state: pip.modelData.state
                    readonly property bool filled: ["right", "help", "missed"].includes(pip.state)
                    readonly property color ink: ({ right: practice.style.ok, help: practice.style.warn, missed: practice.style.fail,
                        now: practice.style.strong })[pip.state] ?? practice.style.faint

                    width: pips.each
                    height: pips.each

                    Rectangle {
                        anchors.centerIn: parent
                        width: pipHover.hovered ? 12 : 10
                        height: width
                        radius: width / 2
                        color: pip.filled ? pip.ink : "transparent"
                        border.width: pip.filled ? 0 : pip.state === "now" ? 2 : 1.5
                        border.color: pip.ink

                        Behavior on width { NumberAnimation { duration: 120 } }
                    }

                    HoverHandler {
                        id: pipHover
                    }

                    Tip {
                        z: 10
                        visible: pipHover.hovered
                        style: practice.style
                        anchors.right: parent.right
                        y: parent.height + 4
                        text: Practice.pipTip(pip.modelData)
                        dot: pip.filled ? pip.ink : "transparent"
                    }
                }
            }
        }
    }

    Ruby {
        width: parent.width
        height: implicitHeight
        visible: text !== ""
        text: practice.question || (practice.listening ? "" : practice.info.say ?? "")
        readings: practice.listening ? null : practice.readings
        paint: Practice.painted(practice.session?.item?.asked, practice.session?.item?.question ?? "", text, practice.listening)
        style: practice.style
        color: practice.listening ? practice.style.text : practice.style.strong
        family: practice.style.family
        size: practice.listening ? practice.style.body : practice.style.read
    }

    Item {
        width: parent.width
        height: !pitch.visible ? asked.height : pitch.beside ? Math.max(asked.height, pitch.height) : asked.height + 12 + pitch.height
        visible: practice.listening

        // The line at its full size when it fits on one row, else one step smaller; it wraps only where a word ends.
        TextMetrics {
            id: oneRow

            font.family: practice.style.family
            font.pixelSize: practice.style.display
            text: practice.info.ask ?? ""
        }

        Ruby {
            id: asked

            width: parent.width
            height: implicitHeight
            text: practice.info.ask ?? ""
            parts: practice.info.parts ?? []
            whole: true
            readings: practice.spelled ? null : practice.readings
            paint: Practice.painted(practice.session?.item?.paint, practice.session?.item?.line ?? "", text, practice.spelled)
            style: practice.style
            color: practice.style.strong
            family: practice.style.family
            size: oneRow.advanceWidth <= parent.width ? practice.style.display : Math.round(practice.style.display * 0.8)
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
        coach: practice.coach
        language: practice.language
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
        coach: practice.coach
        language: practice.language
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
        paint: Practice.painted(practice.taught?.understood_paint, practice.taught?.understood ?? "", practice.was?.understood ?? "", false)
        mark: practice.was?.mark ?? (practice.was?.right ? "right" : "wrong")
    }

    // The line he answered moved to another colour: where it was and where it is now.
    Rectangle {
        id: change

        z: 2
        readonly property color from: after.inkOf(practice.moved?.from ?? "")
        readonly property color to: after.inkOf(practice.moved?.to ?? "")

        visible: !!practice.moved
        width: changeRow.implicitWidth + 24
        height: changeRow.implicitHeight + 12
        radius: height / 2
        color: practice.style.tint(practice.style.raised, change.to, changeHover.hovered ? 0.26 : 0.18)
        border.width: 1
        border.color: Qt.rgba(change.to.r, change.to.g, change.to.b, 0.55)

        Behavior on color { ColorAnimation { duration: 120 } }

        Row {
            id: changeRow

            anchors.centerIn: parent
            spacing: 8

            Ink {
                anchors.verticalCenter: parent.verticalCenter
                style: practice.style
                ink: change.from
                name: Practice.colourName(practice.moved?.from ?? "")
                strong: false
            }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: "→"
                color: practice.style.text
                font.family: practice.style.family
                font.pixelSize: practice.style.body
            }

            Ink {
                anchors.verticalCenter: parent.verticalCenter
                style: practice.style
                ink: change.to
                name: Practice.colourName(practice.moved?.to ?? "")
                strong: true
            }
        }

        HoverHandler {
            id: changeHover
        }

        Tip {
            z: 10
            visible: changeHover.hovered
            style: practice.style
            y: parent.height + 4
            text: [practice.was?.word?.word || practice.was?.line || "", Practice.fill(Practice.WORDS.moved, {
                from: Practice.colourName(practice.moved?.from ?? ""), to: Practice.colourName(practice.moved?.to ?? "") })].filter(Boolean).join(": ")
            dot: change.to
        }
    }

    Column {
        width: parent.width
        visible: !!practice.was
        spacing: 6

        Item {
            width: parent.width
            height: Math.max(line.height, lineClips.visible ? lineClips.height : 0)

            Ruby {
                id: line

                width: parent.width - (after.visible ? after.width + 14 : 0) - (lineClips.visible ? lineClips.width + 14 : 0)
                height: implicitHeight
                text: practice.was?.line ?? ""
                readings: practice.readings
                paint: Practice.painted(practice.taught?.paint, practice.taught?.line ?? "", text, false)
                style: practice.style
                color: practice.style.strong
                family: practice.style.family
                size: practice.newWord && !lesson.shown?.apart ? practice.style.display : practice.style.read
            }

            Clips {
                id: lineClips

                anchors.right: after.visible ? after.left : parent.right
                anchors.rightMargin: after.visible ? 14 : 0
                anchors.bottom: parent.bottom
                style: practice.style
                coach: practice.coach
                audio: lesson.shown && !lesson.shown.apart ? practice.taught.card.audio ?? "" : ""
                slow: lesson.shown && !lesson.shown.apart ? practice.taught.card.slow ?? "" : ""
            }

            WordColour {
                id: after

                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 4
                visible: colour !== "" && !practice.moved
                style: practice.style
                colour: practice.was?.colour ?? ""
            }
        }

        Text {
            width: parent.width
            visible: text !== ""
            textFormat: Text.PlainText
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
            ink: practice.was?.colour ? after.inkOf(practice.was.colour) : practice.style.quiet
            textColor: practice.style.text
            family: practice.style.family
            size: practice.style.caption
        }
    }

    WordLesson {
        id: lesson

        z: 2
        width: parent.width
        style: practice.style
        coach: practice.coach
        was: practice.taught
        line: practice.was?.line ?? ""
    }

    Grid {
        id: parts

        readonly property var rows: Cap.parts(lesson.shown?.apart && practice.was?.word?.word === lesson.shown.word.word ? Object.assign({}, practice.was, { word: null }) : practice.was)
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
                textFormat: Text.PlainText
                text: (term ? row.word : row.does) ?? ""
                color: term ? practice.style.strong : practice.style.text
                font.family: practice.style.family
                font.pixelSize: practice.style.caption
                wrapMode: term ? Text.NoWrap : Text.Wrap
            }
        }
    }

    component Ink: Row {
        id: ink

        property var style: null
        property color ink: "white"
        property string name: ""
        property bool strong: false

        spacing: 6

        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            width: 10
            height: 10
            radius: 5
            color: ink.ink
        }

        Text {
            textFormat: Text.PlainText
            text: ink.name
            color: ink.ink
            font.family: ink.style.family
            font.pixelSize: ink.style.caption
            font.weight: ink.strong ? Font.DemiBold : Font.Normal
        }
    }
}
