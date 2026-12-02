import QtQuick
import "captions.js" as Cap

// His reply as he says it. Each line comes in just before he starts it, the line he is saying is
// in focus with the ones before it dimmed above, and a mark under the word he is saying moves
// word by word. The times are the playback's own (voice/captions.py), played against the wall
// clock with the saved lipsync delay, the same clock his mouth uses.
Item {
    id: root

    required property var style
    property var lines: []        // [{text, at, words: [[start, end], ...]}], `at` on the wall clock
    property real until: 0        // when he stopped following the reply, 0 while he still is
    property real delay: 0        // seconds, from lipsync.json
    property real lead: 0.3       // a line shows this long before its first word
    property int size: style.read
    property real maxHeight: 420
    property real clock: Date.now() / 1000 - root.delay
    property bool following: true

    readonly property int count: Cap.shownCount(root.lines, root.clock, root.lead)
    readonly property int current: root.count - 1
    readonly property real ends: Cap.endsAt(root.lines)
    readonly property bool live: root.lines.length > 0 && root.clock < root.ends + 0.5
        && (root.until <= 0 || root.clock < root.until)

    implicitHeight: Math.min(column.implicitHeight, root.maxHeight)
    implicitWidth: 300

    FrameAnimation {
        running: root.visible && root.live
        onTriggered: root.clock = Date.now() / 1000 - root.delay
    }

    // Once more after the last word, so nothing stays underlined.
    onLiveChanged: root.clock = Date.now() / 1000 - root.delay
    onLinesChanged: root.clock = Date.now() / 1000 - root.delay

    onCountChanged: {
        root.following = true;
        follow.restart();
    }

    Timer {
        id: follow

        interval: 16
        onTriggered: {
            if (root.following)
                wheel.scrollTo(flick.contentHeight - flick.height);
        }
    }

    Flickable {
        id: flick

        anchors.fill: parent
        contentWidth: width
        contentHeight: column.implicitHeight
        interactive: contentHeight > height
        clip: contentHeight > height
        boundsBehavior: Flickable.StopAtBounds
        onContentHeightChanged: follow.restart()

        WheelStep {
            id: wheel

            flick: flick
            onBegan: root.following = false
        }

        Column {
            id: column

            width: flick.width
            spacing: 10

            Repeater {
                model: root.count

                Item {
                    id: line

                    required property int index
                    readonly property var info: root.lines[line.index] ?? ({ text: "", at: 0, words: [] })
                    readonly property bool inFocus: line.index === root.current
                    readonly property var tokens: String(line.info.text ?? "").split(" ").filter(t => t.length > 0)
                    readonly property int word: line.inFocus ? Cap.wordAt(line.info, root.clock, root.until) : -1

                    width: column.width
                    height: flow.implicitHeight + 6
                    opacity: 0
                    Component.onCompleted: opacity = Qt.binding(() => line.inFocus ? 1 : 0.42)

                    Behavior on opacity { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }

                    Flow {
                        id: flow

                        width: parent.width

                        Repeater {
                            id: words

                            model: line.tokens

                            Text {
                                required property string modelData
                                required property int index

                                text: modelData
                                rightPadding: space.advanceWidth
                                color: line.inFocus ? root.style.strong : root.style.text
                                font.family: root.style.family
                                font.pixelSize: root.size
                                textFormat: Text.PlainText
                            }
                        }
                    }

                    TextMetrics {
                        id: space

                        font.family: root.style.family
                        font.pixelSize: root.size
                        text: " "
                    }

                    Rectangle {
                        id: mark

                        readonly property Item target: line.word >= 0 ? words.itemAt(line.word) : null

                        // Along a row it glides to the next word; onto the next row it jumps
                        // there, never sweeping back across the line.
                        function place() {
                            if (!mark.target)
                                return;
                            const y = mark.target.y + mark.target.height + 1;
                            const glide = mark.opacity > 0.5 && Math.abs(y - mark.y) < 1;
                            slideX.enabled = glide;
                            slideW.enabled = glide;
                            mark.y = y;
                            mark.x = mark.target.x;
                            mark.width = mark.target.contentWidth;
                            slideX.enabled = true;
                            slideW.enabled = true;
                        }

                        height: 3
                        radius: 1.5
                        color: root.style.speaking
                        opacity: mark.target ? 1 : 0
                        onTargetChanged: mark.place()

                        Connections {
                            target: mark.target

                            function onXChanged() {
                                mark.place();
                            }

                            function onYChanged() {
                                mark.place();
                            }
                        }

                        Behavior on x {
                            id: slideX

                            NumberAnimation { duration: 110; easing.type: Easing.OutCubic }
                        }
                        Behavior on width {
                            id: slideW

                            NumberAnimation { duration: 110; easing.type: Easing.OutCubic }
                        }
                        Behavior on opacity { NumberAnimation { duration: 140 } }
                    }
                }
            }
        }
    }
}
