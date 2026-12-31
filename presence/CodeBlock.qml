import QtQuick
import QtQuick.Shapes
import "code.js" as Code

// Code in a card, in the terminal's colours. A block the brain marked to run has its folder above
// it, Execute, which runs exactly this text and shows its output below, and a button that runs it
// in a new terminal window instead.
Rectangle {
    id: view

    required property var style
    required property var block   // {language, code, cwd, run}
    required property int index
    property var owner: null     // the card it is in
    property var commands: null
    property int size: 15
    property real outputMost: 230
    readonly property var term: view.style.terminal
    readonly property bool runnable: view.block.run === true
    readonly property string key: `${view.owner?.id ?? ""}/${view.index}`
    readonly property var job: view.runnable ? (view.commands?.runs[view.key] ?? null) : null
    readonly property string phase: view.job?.phase ?? ""
    readonly property bool running: view.phase === "running"
    readonly property int unopened: view.commands?.unopened[view.key] ?? 0
    readonly property bool noFolder: view.unopened === 3 || view.job?.why === 3
    // A click meant for what was here a moment ago does nothing.
    property bool armed: false
    readonly property var phases: ({
        running: { word: "Running", color: view.term.color4 }, done: { word: "Done", color: view.term.color2 },
        failed: { word: "Failed", color: view.term.color1 }, stopped: { word: "Stopped", color: view.term.color3 },
        terminal: { word: "Needs a terminal", color: view.term.color3 } })

    function execute() {
        if (!view.armed)
            return;
        if (view.running)
            view.job.stop();
        else
            view.commands.start(view.owner, view.key, view.block, Math.max(20, Math.floor(output.width / cell.advanceWidth)));
        view.armed = false;
        arm.restart();
    }

    function openTerminal() {
        if (!view.armed)
            return;
        view.commands.open(view.key, view.block);
        view.armed = false;
        arm.restart();
    }

    implicitHeight: column.implicitHeight + 2 * column.y
    radius: 10
    color: view.term.background
    border.width: 1
    border.color: view.style.line
    onVisibleChanged: {
        view.armed = false;
        if (view.visible)
            arm.restart();
    }

    Timer {
        id: arm

        interval: 800
        running: true
        onTriggered: view.armed = true
    }

    TextMetrics {
        id: cell

        font.family: view.term.font
        font.pixelSize: view.size - 1
        text: "0"
    }

    Column {
        id: column

        x: view.size - 1
        y: view.size - 3
        width: parent.width - 2 * x
        spacing: view.size - 5

        Item {
            width: parent.width
            height: Math.max(folder.implicitHeight, button.height)
            visible: view.runnable

            Text {
                id: folder

                anchors.verticalCenter: parent.verticalCenter
                width: button.x - 12
                text: view.block.cwd || "~"
                textFormat: Text.PlainText
                color: view.noFolder ? view.term.color1 : view.term.color4
                font.family: view.term.font
                font.pixelSize: view.size
                wrapMode: Text.Wrap
            }

            Rectangle {
                id: button

                readonly property color tone: view.running ? view.term.color1 : view.term.color2

                x: external.x - width - 8
                width: label.implicitWidth + 2 * view.size
                height: view.size * 2 + 4
                radius: height / 2
                color: mouse.containsMouse ? Qt.lighter(button.tone, 1.15) : button.tone
                Accessible.role: Accessible.Button
                Accessible.name: label.text
                Accessible.onPressAction: view.execute()

                Text {
                    id: label

                    anchors.centerIn: parent
                    textFormat: Text.PlainText
                    text: view.running ? "Stop" : "Execute"
                    color: view.term.background
                    font.family: view.style.family
                    font.pixelSize: view.size
                    font.weight: Font.DemiBold
                }

                MouseArea {
                    id: mouse

                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: view.execute()
                }
            }

            Rectangle {
                id: external

                anchors.right: parent.right
                width: button.height
                height: button.height
                radius: height / 2
                color: externalMouse.containsMouse ? view.style.line : "transparent"
                border.width: view.unopened !== 0 || view.phase === "terminal" ? 2 : 1
                border.color: view.unopened !== 0 ? view.term.color1 : view.phase === "terminal" ? view.term.color3 : view.style.line
                Accessible.role: Accessible.Button
                Accessible.name: "Open in terminal"
                Accessible.onPressAction: view.openTerminal()

                Shape {
                    anchors.centerIn: parent
                    width: 24
                    height: 24
                    scale: view.size * 1.2 / 24
                    preferredRendererType: Shape.CurveRenderer

                    ShapePath {
                        strokeColor: view.term.foreground
                        strokeWidth: 2
                        fillColor: "transparent"
                        capStyle: ShapePath.RoundCap
                        joinStyle: ShapePath.RoundJoin

                        PathSvg {
                            path: "M15 3h6v6 M10 14L21 3 M18 13v6a2 2 0 0 1 -2 2H5a2 2 0 0 1 -2 -2V8a2 2 0 0 1 2 -2h6"
                        }
                    }
                }

                MouseArea {
                    id: externalMouse

                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: view.openTerminal()
                }
            }
        }

        Text {
            width: parent.width
            text: Code.html(view.block.code ?? "", view.block.language, {
                command: view.term.color2, string: view.term.color3, variable: view.term.color6, keyword: view.term.color5,
                number: view.term.color3, name: view.term.color4, removed: view.term.color1,
                comment: String(Qt.tint(view.term.background, Qt.alpha(view.term.foreground, 0.55))) }, view.size * 2)
            textFormat: Text.RichText
            color: view.term.foreground
            font.family: view.term.font
            font.pixelSize: view.size
            wrapMode: Text.Wrap
        }

        Rectangle {
            width: parent.width
            height: 1
            visible: view.phase !== ""
            color: view.style.line
        }

        Row {
            visible: view.phase !== ""
            spacing: 8

            Rectangle {
                id: dot

                anchors.verticalCenter: parent.verticalCenter
                width: 10
                height: 10
                radius: 5
                color: state.color

                SequentialAnimation on opacity {
                    running: view.running && view.visible
                    loops: Animation.Infinite
                    onStopped: dot.opacity = 1

                    NumberAnimation { to: 0.25; duration: 500 }
                    NumberAnimation { to: 1; duration: 500 }
                }
            }

            Text {
                id: state

                textFormat: Text.PlainText
                text: view.phases[view.phase]?.word ?? ""
                color: view.phases[view.phase]?.color ?? "transparent"
                font.family: view.style.family
                font.pixelSize: view.size
                font.weight: Font.DemiBold
            }
        }

        // The output follows its newest line until the wheel takes over, and again from the end.
        ListView {
            id: output

            property bool following: true
            property real endBefore: 0

            function follow() {
                if (output.following)
                    output.positionViewAtEnd();
            }

            width: parent.width
            height: Math.min(contentHeight, view.outputMost)
            visible: count > 0
            model: view.job?.rows ?? null
            interactive: contentHeight > height
            boundsBehavior: Flickable.StopAtBounds
            clip: true
            onContentHeightChanged: Qt.callLater(output.follow)
            onMovementStarted: output.steered()

            function steered() {
                if (output.following)
                    output.endBefore = output.originY + output.contentHeight;
                output.following = false;
                settled.restart();
            }

            Timer {
                id: settled

                interval: 300
                onTriggered: {
                    if (output.moving)
                        settled.restart();
                    else
                        output.following = output.atYEnd || output.contentY + output.height >= output.endBefore - 2;
                }
            }

            WheelStep {
                flick: output
                onBegan: output.steered()
            }

            delegate: Text {
                required property string html

                width: output.width
                text: `<p style="margin:0; white-space:pre-wrap">${html || "&nbsp;"}</p>`
                textFormat: Text.RichText
                color: view.term.foreground
                font.family: view.term.font
                font.pixelSize: view.size - 1
                wrapMode: Text.Wrap
            }
        }
    }
}
