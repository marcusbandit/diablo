import QtQuick

// A phone call on the card: who it is, how long it has run, and the buttons for it. The call
// comes from call.py through shell.qml as {state, name, number, since, muted}; a button sends
// its verb back up with act(), and shell.qml runs call.py with it.
Column {
    id: controls

    required property var style
    required property var call
    property real clock: Date.now() / 1000
    signal act(string verb)

    readonly property var words: ({
        incoming: "Incoming call", waiting: "Call waiting", dialing: "Calling", alerting: "Ringing",
        active: "In call", held: "On hold", unknown: "Unknown caller",
        answer: "Answer", decline: "Decline", mute: "Mute", unmute: "Unmute", hangup: "Hang up" })
    readonly property string state: controls.call?.state ?? ""
    readonly property bool ringing: controls.state === "incoming" || controls.state === "waiting"
    readonly property bool live: controls.state === "active" || controls.state === "held"
    readonly property string who: controls.call?.name || controls.call?.number || controls.words.unknown
    readonly property string second: controls.call?.name && controls.call?.number ? controls.call.number : ""
    readonly property real since: controls.call?.since ?? 0

    function elapsed(s: real): string {
        const t = Math.max(0, Math.floor(s));
        const h = Math.floor(t / 3600);
        const m = Math.floor(t % 3600 / 60);
        const sec = t % 60;
        const two = n => (n < 10 ? "0" : "") + n;
        return h > 0 ? `${h}:${two(m)}:${two(sec)}` : `${two(m)}:${two(sec)}`;
    }

    spacing: 6

    Timer {
        interval: 1000
        repeat: true
        running: controls.live && controls.since > 0
        triggeredOnStart: true
        onTriggered: controls.clock = Date.now() / 1000
    }

    Row {
        width: parent.width
        spacing: 8

        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            width: 8
            height: 8
            radius: 4
            color: controls.ringing ? controls.style.ok : controls.live ? controls.style.speaking : controls.style.listening

            SequentialAnimation on opacity {
                running: controls.ringing
                loops: Animation.Infinite
                alwaysRunToEnd: true
                NumberAnimation { to: 0.25; duration: 600; easing.type: Easing.InOutSine }
                NumberAnimation { to: 1; duration: 600; easing.type: Easing.InOutSine }
            }
        }

        Text {
            textFormat: Text.PlainText
            text: (controls.words[controls.state] ?? controls.words.active).toUpperCase()
            color: controls.style.quiet
            font.family: controls.style.family
            font.pixelSize: controls.style.caption - 1
            font.letterSpacing: 0.8
        }
    }

    Text {
        width: parent.width
        textFormat: Text.PlainText
        text: controls.who
        color: controls.style.strong
        font.family: controls.style.family
        font.pixelSize: controls.style.display
        font.weight: Font.DemiBold
        elide: Text.ElideRight
    }

    Text {
        width: parent.width
        visible: controls.second !== ""
        textFormat: Text.PlainText
        text: controls.second
        color: controls.style.text
        font.family: controls.style.family
        font.pixelSize: controls.style.body
        elide: Text.ElideRight
    }

    Text {
        visible: controls.live && controls.since > 0
        textFormat: Text.PlainText
        text: controls.elapsed(controls.clock - controls.since)
        color: controls.style.text
        font.family: controls.style.family
        font.pixelSize: controls.style.body
        font.features: { "tnum": 1 }
    }

    Text {
        width: parent.width
        visible: (controls.call?.error ?? "") !== ""
        text: controls.call?.error ?? ""
        color: controls.style.fail
        font.family: controls.style.family
        font.pixelSize: controls.style.caption
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
    }

    Row {
        spacing: 6
        topPadding: 8

        Repeater {
            model: controls.ringing
                ? [{ verb: "answer", label: controls.words.answer, tone: controls.style.ok },
                   { verb: "decline", label: controls.words.decline, tone: controls.style.fail }]
                : [{ verb: "mute", label: controls.call?.muted ? controls.words.unmute : controls.words.mute, tone: controls.call?.muted ? controls.style.warn : "" },
                   { verb: "hangup", label: controls.words.hangup, tone: controls.style.fail }]

            Rectangle {
                required property var modelData
                readonly property bool toned: modelData.tone !== ""

                width: label.implicitWidth + 30
                height: 34
                radius: 17
                color: toned ? Qt.rgba(Qt.color(modelData.tone).r, Qt.color(modelData.tone).g, Qt.color(modelData.tone).b, button.containsMouse ? 0.3 : 0.18)
                    : button.containsMouse ? controls.style.line : controls.style.raised
                border.width: 1
                border.color: toned ? Qt.rgba(Qt.color(modelData.tone).r, Qt.color(modelData.tone).g, Qt.color(modelData.tone).b, 0.55) : controls.style.line

                Text {
                    id: label

                    anchors.centerIn: parent
                    textFormat: Text.PlainText
                    text: modelData.label
                    color: parent.toned ? modelData.tone : controls.style.text
                    font.family: controls.style.family
                    font.pixelSize: controls.style.caption
                    font.weight: Font.Medium
                }

                MouseArea {
                    id: button

                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: controls.act(modelData.verb)
                }
            }
        }
    }
}
