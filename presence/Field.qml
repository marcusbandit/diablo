import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Wayland

PanelWindow {
    id: field

    required property var style
    property bool shown: false
    property bool liveMode: false
    property bool muted: false
    property var status: ({ text: "Listening", tone: "listen", queued: 0 })
    property string persona: "diablo"
    property var target: null
    property var intro: null
    property var answer: null
    property real taken: 0
    property string side: "top"
    property bool still: false
    signal toggleMute()

    readonly property string said: field.status?.text ?? ""
    readonly property string tone: field.status?.tone ?? "listen"
    readonly property int queued: field.status?.queued ?? 0
    readonly property color own: field.style.speakerColor(field.persona === "milim" ? "milim" : "diablo")
    readonly property color hue: field.toneColor(field.tone)
    readonly property string who: field.persona === "milim" ? "Milim" : "Diablo"
    readonly property real tall: 44
    readonly property real gap: 10
    readonly property real drop: 18 + field.taken
    readonly property var box: pill.opacity > 0.01 && field.visible ? { x: pill.x, y: pill.y, w: pill.width, h: pill.height } : null

    readonly property real reach: Math.max(field.drop + field.tall, introCard.opacity > 0.01 ? introCard.y + introCard.height : 0,
        answerCard.opacity > 0.01 ? answerCard.y + answerCard.height : 0)

    function across(w: real): real {
        return field.side === "top-left" ? 16 : field.side === "top-right" ? field.width - w - 16 : Math.round((field.width - w) / 2);
    }

    function toneColor(tone: string): color {
        if (tone === "work")
            return field.style.thinking;
        if (tone === "ok")
            return field.style.ok;
        if (tone === "hold")
            return field.style.warn;
        if (tone === "fail")
            return field.style.alarm;
        if (tone === "mute")
            return field.style.faint;
        return field.own;
    }

    function areas(): var {
        if (!field.visible)
            return [];
        return [pill, introCard, answerCard].filter(it => it.opacity > 0.01).map(it => ({ x: it.x, y: it.y, w: it.width, h: it.height }));
    }

    visible: field.shown || pill.opacity > 0.01
    color: "transparent"
    implicitHeight: Math.max(80, pill.y + pill.height, introCard.opacity > 0.01 ? introCard.y + introCard.height : 0,
        answerCard.opacity > 0.01 ? answerCard.y + answerCard.height : 0) + 24
    exclusionMode: ExclusionMode.Ignore
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
    WlrLayershell.namespace: "diablo-field"
    mask: Region {
        item: field.liveMode && field.shown ? micBtn : null
    }

    anchors {
        top: true
        left: true
        right: true
    }

    Rectangle {
        id: halo

        x: pill.x - 5
        y: pill.y - 5
        width: pill.width + 10
        height: pill.height + 10
        radius: height / 2
        color: "transparent"
        border.width: 5
        border.color: Qt.rgba(field.hue.r, field.hue.g, field.hue.b, field.tone === "mute" ? 0 : 0.16)
        opacity: pill.opacity

        Behavior on border.color { ColorAnimation { duration: 200 } }
    }

    Rectangle {
        id: pill

        readonly property real micSpace: field.liveMode ? 44 : 0
        readonly property real chipSpace: chip.shown ? chip.width + 10 : 0
        readonly property real countSpace: count.shown ? count.width + 8 : 0

        x: field.across(width)
        y: field.shown ? field.drop : -height - 12
        width: Math.min(field.width - 32, 48 + Math.ceil(measure.advanceWidth) + pill.countSpace + pill.chipSpace + pill.micSpace + 18)
        height: field.tall
        radius: height / 2
        color: field.tone === "mute" ? field.style.base : field.style.tint(field.style.base, field.hue, 0.16)
        border.width: 1.5
        border.color: Qt.rgba(field.hue.r, field.hue.g, field.hue.b, field.tone === "mute" ? 0.5 : 0.75)
        opacity: field.shown ? 1 : 0

        Behavior on y { enabled: !field.still; NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
        Behavior on width { enabled: !field.still; NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
        Behavior on opacity { NumberAnimation { duration: 180 } }
        Behavior on color { ColorAnimation { duration: 200 } }
        Behavior on border.color { ColorAnimation { duration: 200 } }

        Item {
            id: glyph

            property real breath: 1

            x: 16
            y: (pill.height - height) / 2
            width: 20
            height: 20

            SequentialAnimation on breath {
                running: field.shown && !field.still && ["listen", "hold", "pick"].includes(field.tone)
                loops: Animation.Infinite
                onRunningChanged: if (!running) glyph.breath = 1
                NumberAnimation { to: 0.4; duration: 800; easing.type: Easing.InOutSine }
                NumberAnimation { to: 1; duration: 800; easing.type: Easing.InOutSine }
            }

            Rectangle {
                visible: ["listen", "hold", "pick", "mute"].includes(field.tone)
                anchors.centerIn: parent
                width: 12
                height: 12
                radius: 6
                color: field.hue
                opacity: glyph.breath
            }

            Row {
                visible: field.tone === "hear"
                anchors.centerIn: parent
                spacing: 3

                Repeater {
                    model: 4

                    Rectangle {
                        id: bar

                        required property int index
                        property real level: 0.4

                        anchors.verticalCenter: parent.verticalCenter
                        width: 3
                        height: 4 + 14 * bar.level
                        radius: 1.5
                        color: field.hue

                        SequentialAnimation on level {
                            running: field.tone === "hear" && field.shown && !field.still
                            loops: Animation.Infinite
                            PauseAnimation { duration: bar.index * 90 }
                            NumberAnimation { to: 1; duration: 260 + bar.index * 40; easing.type: Easing.InOutSine }
                            NumberAnimation { to: 0.25; duration: 300 + bar.index * 30; easing.type: Easing.InOutSine }
                        }
                    }
                }
            }

            Item {
                visible: field.tone === "work"
                anchors.fill: parent

                Rectangle {
                    anchors.centerIn: parent
                    width: 16
                    height: 16
                    radius: 8
                    color: "transparent"
                    border.width: 2
                    border.color: Qt.rgba(field.hue.r, field.hue.g, field.hue.b, 0.3)
                }

                Item {
                    anchors.fill: parent

                    RotationAnimation on rotation {
                        running: field.tone === "work" && field.shown && !field.still
                        loops: Animation.Infinite
                        from: 0
                        to: 360
                        duration: 900
                    }

                    Rectangle {
                        x: parent.width / 2 - 2.5
                        y: 1
                        width: 5
                        height: 5
                        radius: 2.5
                        color: field.hue
                    }
                }
            }

            Item {
                visible: field.tone === "ok"
                anchors.fill: parent

                Rectangle {
                    x: 3
                    y: 10
                    width: 7
                    height: 2.5
                    radius: 1.25
                    rotation: 45
                    color: field.hue
                    antialiasing: true
                }

                Rectangle {
                    x: 6.5
                    y: 8
                    width: 12
                    height: 2.5
                    radius: 1.25
                    rotation: -50
                    color: field.hue
                    antialiasing: true
                }
            }

            Item {
                visible: field.tone === "fail"
                anchors.fill: parent

                Repeater {
                    model: [45, -45]

                    Rectangle {
                        required property var modelData

                        anchors.centerIn: parent
                        width: 15
                        height: 2.5
                        radius: 1.25
                        rotation: modelData
                        color: field.hue
                        antialiasing: true
                    }
                }
            }
        }

        Text {
            id: text

            x: 46
            width: Math.ceil(measure.advanceWidth) + 2
            height: pill.height
            verticalAlignment: Text.AlignVCenter
            text: field.said
            textFormat: Text.PlainText
            color: ["hold", "fail", "ok"].includes(field.tone) ? field.style.tint(field.style.strong, field.hue, 0.55)
                : field.tone === "mute" ? field.style.quiet : field.style.strong
            font.family: field.style.family
            font.pixelSize: 16
            font.weight: Font.Medium

            Behavior on color { ColorAnimation { duration: 160 } }
        }

        Rectangle {
            id: count

            readonly property bool shown: field.queued > 0

            visible: count.shown
            x: text.x + text.width + 8
            y: (pill.height - height) / 2
            width: countText.implicitWidth + 16
            height: 24
            radius: 12
            color: Qt.rgba(field.hue.r, field.hue.g, field.hue.b, 0.22)

            Text {
                id: countText

                anchors.centerIn: parent
                text: `${field.queued} more`
                textFormat: Text.PlainText
                color: field.style.strong
                font.family: field.style.family
                font.pixelSize: 13
                font.weight: Font.Medium
            }
        }

        Rectangle {
            id: chip

            readonly property bool shown: !!field.target
            readonly property color tint: field.target?.state === "hold" ? field.style.warn : field.own
            property string name: ""

            x: text.x + text.width + pill.countSpace + 10
            y: (pill.height - height) / 2
            width: Math.min(260, Math.ceil(nameWidth.advanceWidth) + 26)
            height: 28
            radius: 14
            color: Qt.rgba(chip.tint.r, chip.tint.g, chip.tint.b, field.target?.state === "pressed" ? 0.45 : 0.2)
            border.width: 1
            border.color: chip.tint
            opacity: chip.shown ? 1 : 0

            Connections {
                target: field
                function onTargetChanged() {
                    if (field.target)
                        chip.name = field.target.name ?? "";
                }
            }

            Behavior on opacity { NumberAnimation { duration: chip.shown ? 70 : 220 } }
            Behavior on color { ColorAnimation { duration: 90 } }

            Text {
                anchors.fill: parent
                anchors.leftMargin: 13
                anchors.rightMargin: 13
                verticalAlignment: Text.AlignVCenter
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
                textFormat: Text.PlainText
                text: chip.name
                color: field.style.strong
                font.family: field.style.family
                font.pixelSize: 14
                font.weight: Font.Medium
            }

            TextMetrics {
                id: nameWidth

                font.family: field.style.family
                font.pixelSize: 14
                font.weight: Font.Medium
                text: chip.name
            }
        }

        Rectangle {
            visible: field.liveMode
            x: micBtn.x - 7
            y: 11
            width: 1
            height: pill.height - 22
            color: Qt.rgba(field.style.strong.r, field.style.strong.g, field.style.strong.b, 0.14)
        }

        Rectangle {
            id: micBtn

            readonly property color ink: field.muted ? field.style.quiet : field.style.strong

            visible: field.liveMode
            x: pill.width - width - 7
            y: (pill.height - height) / 2
            width: 32
            height: 32
            radius: 16
            color: micArea.containsMouse
                ? Qt.rgba(field.style.strong.r, field.style.strong.g, field.style.strong.b, 0.14)
                : field.muted ? field.style.line : "transparent"

            Item {
                anchors.centerIn: parent
                width: 16
                height: 16

                Rectangle {
                    x: 5
                    y: 1
                    width: 6
                    height: 9
                    radius: 3
                    color: micBtn.ink
                }

                Rectangle {
                    x: 3
                    y: 6
                    width: 10
                    height: 6
                    radius: 5
                    color: "transparent"
                    border.width: 1.5
                    border.color: micBtn.ink
                }

                Rectangle {
                    x: 7.25
                    y: 12
                    width: 1.5
                    height: 3
                    color: micBtn.ink
                }

                Rectangle {
                    x: 5
                    y: 14.2
                    width: 6
                    height: 1.5
                    radius: 0.75
                    color: micBtn.ink
                }

                Rectangle {
                    visible: field.muted
                    anchors.centerIn: parent
                    width: 19
                    height: 2
                    radius: 1
                    rotation: -45
                    color: field.style.strong
                    antialiasing: true
                }
            }

            MouseArea {
                id: micArea

                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: field.toggleMute()
            }
        }

        TextMetrics {
            id: measure

            font: text.font
            text: field.said
        }
    }

    Rectangle {
        id: introCard

        readonly property bool shown: field.shown && !!field.intro
        property var step: null

        x: field.across(width)
        y: pill.y + pill.height + field.gap + (introCard.shown ? 0 : -8)
        width: 440
        height: introCol.implicitHeight + 32
        radius: field.style.radius
        color: field.style.tint(field.style.raised, field.own, 0.14)
        border.width: 1
        border.color: Qt.rgba(field.own.r, field.own.g, field.own.b, 0.5)
        opacity: introCard.shown ? 1 : 0

        Connections {
            target: field
            function onIntroChanged() {
                if (field.intro)
                    introCard.step = field.intro;
            }
        }

        Behavior on opacity { NumberAnimation { duration: 200 } }
        Behavior on y { enabled: !field.still; NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
        Behavior on height { enabled: !field.still; NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }

        Column {
            id: introCol

            x: 18
            y: 16
            width: introCard.width - 36
            spacing: 12

            Item {
                width: parent.width
                height: 18

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: introCard.step?.title ?? ""
                    textFormat: Text.PlainText
                    color: field.style.tint(field.style.strong, field.own, 0.6)
                    font.family: field.style.family
                    font.pixelSize: 15
                    font.weight: Font.DemiBold
                }

                Row {
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 5

                    Repeater {
                        model: introCard.step?.count ?? 0

                        Rectangle {
                            required property int index
                            readonly property int at: introCard.step?.index ?? 0

                            width: index === at ? 18 : 6
                            height: 6
                            radius: 3
                            color: index <= at ? field.own : Qt.rgba(field.own.r, field.own.g, field.own.b, 0.25)

                            Behavior on width { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
                        }
                    }
                }
            }

            Flow {
                width: parent.width
                spacing: 8

                Repeater {
                    model: introCard.step?.say ?? []

                    Rectangle {
                        id: say

                        required property var modelData

                        width: sayRow.implicitWidth + 34
                        height: 44
                        radius: 22
                        color: Qt.rgba(field.own.r, field.own.g, field.own.b, 0.2)
                        border.width: 1
                        border.color: Qt.rgba(field.own.r, field.own.g, field.own.b, 0.6)

                        Row {
                            id: sayRow

                            anchors.centerIn: parent
                            spacing: 10

                            Item {
                                anchors.verticalCenter: parent.verticalCenter
                                width: 12
                                height: 17

                                Rectangle {
                                    x: 3
                                    width: 6
                                    height: 10
                                    radius: 3
                                    color: field.own
                                }

                                Rectangle {
                                    x: 1
                                    y: 5
                                    width: 10
                                    height: 7
                                    radius: 5
                                    color: "transparent"
                                    border.width: 1.5
                                    border.color: field.own
                                }

                                Rectangle {
                                    x: 5.25
                                    y: 12
                                    width: 1.5
                                    height: 4
                                    color: field.own
                                }
                            }

                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: say.modelData
                                textFormat: Text.PlainText
                                color: field.style.strong
                                font.family: field.style.family
                                font.pixelSize: 21
                                font.weight: Font.Medium
                            }
                        }
                    }
                }
            }
        }
    }

    Rectangle {
        id: answerCard

        readonly property bool shown: field.shown && !!field.answer
        property string body: ""

        x: field.across(width)
        y: (introCard.shown ? introCard.y + introCard.height : pill.y + pill.height) + field.gap + (answerCard.shown ? 0 : -8)
        width: Math.min(520, Math.max(300, Math.ceil(bodyWidth.advanceWidth) + 40))
        height: answerCol.implicitHeight + 30
        radius: field.style.radius
        color: field.style.tint(field.style.raised, field.own, 0.12)
        border.width: 1
        border.color: Qt.rgba(field.own.r, field.own.g, field.own.b, 0.45)
        opacity: answerCard.shown ? 1 : 0

        Connections {
            target: field
            function onAnswerChanged() {
                if (field.answer)
                    answerCard.body = field.answer.text ?? "";
            }
        }

        Behavior on opacity { NumberAnimation { duration: answerCard.shown ? 160 : 320 } }
        Behavior on y { enabled: !field.still; NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }

        Column {
            id: answerCol

            x: 20
            y: 15
            width: answerCard.width - 40
            spacing: 6

            Row {
                spacing: 8

                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 8
                    height: 8
                    radius: 4
                    color: field.own
                }

                Text {
                    text: field.who
                    textFormat: Text.PlainText
                    color: field.own
                    font.family: field.style.family
                    font.pixelSize: 13
                    font.weight: Font.DemiBold
                }
            }

            Text {
                width: parent.width
                text: answerCard.body
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                maximumLineCount: 8
                elide: Text.ElideRight
                lineHeight: 1.15
                color: field.style.text
                font.family: field.style.family
                font.pixelSize: 17
            }
        }

        TextMetrics {
            id: bodyWidth

            font.family: field.style.family
            font.pixelSize: 17
            text: answerCard.body
        }
    }
}
