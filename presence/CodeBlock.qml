import QtQuick
import "code.js" as Code

// Code in a card, in the terminal's colours. A block the brain marked to run has its folder and
// an Execute button above it: one click opens a terminal there that runs exactly this text.
Rectangle {
    id: view

    required property var style
    required property var block   // {language, code, cwd, run}
    property int size: 15
    readonly property var term: view.style.terminal
    readonly property bool runnable: view.block.run === true
    readonly property bool noFolder: view.failed === 3
    property int failed: 0
    signal ran

    function execute() {
        if (!view.runnable || again.running)
            return;
        again.restart();
        view.failed = 0;
        runner.active = true;
        runner.item.start(view.block.code, view.block.cwd ?? "");
    }

    implicitHeight: column.implicitHeight + 2 * column.y
    radius: 10
    color: view.term.background
    border.width: 1
    border.color: view.style.line

    // A second click of a double click never runs it twice.
    Timer {
        id: again

        interval: 1500
    }

    Loader {
        id: runner

        active: false
        source: "CodeRunner.qml"
    }

    Connections {
        target: runner.item

        function onFinished(code) {
            view.failed = code;
            if (code === 0)
                view.ran();
        }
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
                width: parent.width - button.width - 12
                text: view.block.cwd || "~"
                textFormat: Text.PlainText
                color: view.noFolder ? view.term.color1 : view.term.color4
                font.family: view.term.font
                font.pixelSize: view.size
                wrapMode: Text.Wrap
            }

            Rectangle {
                id: button

                anchors.right: parent.right
                width: label.implicitWidth + 2 * view.size
                height: view.size * 2 + 4
                radius: height / 2
                color: mouse.containsMouse ? Qt.lighter(view.term.color2, 1.15) : view.term.color2
                border.width: view.failed !== 0 ? 3 : 0
                border.color: view.term.color1
                opacity: again.running ? 0.5 : 1

                Text {
                    id: label

                    anchors.centerIn: parent
                    text: "Execute"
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
    }
}
