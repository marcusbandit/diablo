import QtQuick

// The open question of a Japanese practice session (voice/practice.py): the line he hears, or the
// English he is to say in Japanese, large, with the colour of its word above it and its pitch accent
// beside it, and under it the one he just answered, in the colour his answer gave it. The pitch accent of
// one he had to say himself comes there too.
Column {
    id: practice

    required property var style
    property var readings: null
    property var info: ({})       // {ask, say, colour, word, pitch, right, missed, was: {line, meaning, right, colour, pitch}}
    readonly property bool listening: (practice.info.ask ?? "") !== ""
    readonly property var was: practice.info.was ?? null
    readonly property int asked: (practice.info.right ?? 0) + (practice.info.missed ?? 0)

    spacing: 14
    topPadding: 4
    bottomPadding: 4

    WordColour {
        id: standing

        style: practice.style
        colour: practice.info.colour ?? ""
        word: practice.info.word ?? ""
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

            visible: pitch.phrases.length > 0
            x: pitch.beside ? pitch.start : 0
            y: pitch.beside ? Math.max(0, asked.height - pitch.height - 6) : asked.height + 12
            width: pitch.beside ? pitch.longest : parent.width
            phrases: practice.info.pitch ?? []
            ink: practice.info.colour ? standing.ink : practice.style.quiet
            textColor: practice.style.strong
            family: practice.style.family
        }
    }

    Text {
        width: parent.width
        visible: !practice.listening && text !== ""
        text: practice.info.say ?? ""
        color: practice.style.strong
        font.family: practice.style.family
        font.pixelSize: practice.style.big
        font.weight: Font.DemiBold
        wrapMode: Text.Wrap
    }

    Item {
        width: parent.width
        height: 30
        visible: practice.asked > 0

        Canvas {
            id: mark

            readonly property bool got: practice.was?.right === true
            property color ink: mark.got ? practice.style.ok : practice.style.fail

            visible: !!practice.was
            anchors.verticalCenter: parent.verticalCenter
            width: 16
            height: 16
            onInkChanged: requestPaint()
            onGotChanged: requestPaint()
            onPaint: {
                const ctx = getContext("2d");
                ctx.reset();
                ctx.strokeStyle = mark.ink;
                ctx.lineWidth = 2;
                ctx.lineCap = "round";
                ctx.lineJoin = "round";
                ctx.beginPath();
                if (mark.got) {
                    ctx.moveTo(2, 8.5);
                    ctx.lineTo(6.5, 13);
                    ctx.lineTo(14, 3.5);
                } else {
                    ctx.moveTo(3, 3);
                    ctx.lineTo(13, 13);
                    ctx.moveTo(13, 3);
                    ctx.lineTo(3, 13);
                }
                ctx.stroke();
            }
        }

        Text {
            anchors.left: mark.right
            anchors.leftMargin: 10
            anchors.right: after.visible ? after.left : count.left
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            visible: !!practice.was
            text: `${practice.was?.line ?? ""}  ${practice.was?.meaning ?? ""}`
            color: practice.style.quiet
            font.family: practice.style.family
            font.pixelSize: practice.style.caption
            elide: Text.ElideRight
        }

        WordColour {
            id: after

            anchors.right: count.left
            anchors.rightMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            style: practice.style
            colour: practice.was?.colour ?? ""
        }

        Text {
            id: count

            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            text: `${practice.info.right ?? 0}/${practice.asked}`
            color: practice.style.text
            font.family: practice.style.family
            font.pixelSize: practice.style.caption
            font.features: ({ "tnum": 1 })
        }
    }
    PitchSteps {
        width: parent.width
        visible: phrases.length > 0
        phrases: practice.was?.pitch ?? []
        ink: after.visible ? after.ink : practice.style.quiet
        textColor: practice.style.text
        family: practice.style.family
        size: practice.style.caption - 1
    }
}
