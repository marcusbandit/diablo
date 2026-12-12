import QtQuick

// The open question of a Japanese practice session (voice/practice.py): the line he hears, or the
// English he is to say in Japanese, large, and under it the one he just answered.
Column {
    id: practice

    required property var style
    property var readings: null
    property var info: ({})       // {ask, say, right, missed, was: {line, meaning, right}}
    readonly property bool listening: (practice.info.ask ?? "") !== ""
    readonly property var was: practice.info.was ?? null
    readonly property int asked: (practice.info.right ?? 0) + (practice.info.missed ?? 0)

    spacing: 14
    topPadding: 4
    bottomPadding: 4

    Ruby {
        width: parent.width
        visible: practice.listening
        text: practice.info.ask ?? ""
        readings: practice.readings
        color: practice.style.strong
        family: practice.style.family
        size: practice.style.display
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
            anchors.right: count.left
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            visible: !!practice.was
            text: `${practice.was?.line ?? ""}  ${practice.was?.meaning ?? ""}`
            color: practice.style.quiet
            font.family: practice.style.family
            font.pixelSize: practice.style.caption
            elide: Text.ElideRight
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
}
