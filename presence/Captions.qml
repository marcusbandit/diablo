import QtQuick
import "captions.js" as Cap

// His reply as he says it. Each line comes in just before he starts it, the line he is saying is
// in focus with the ones before it dimmed above, and a mark under the word he is saying moves
// word by word. The times are the playback's own (voice/captions.py), played against the wall
// clock with the saved lipsync delay, the same clock his mouth uses.
Item {
    id: root

    required property var style
    property var lines: []        // [{text, at, words: [[start, end], ...], parts}], `at` on the wall clock
    property real until: 0        // when he stopped following the reply, 0 while he still is
    property real delay: 0        // seconds, from lipsync.json
    property real lead: 0.3       // a line shows this long before its first word
    property int size: style.read
    property real maxHeight: 420
    property real clock: Date.now() / 1000 - root.delay
    property bool following: true
    property bool expressive: false   // the expression cues the voice was sent, between the words
    property var readings: null   // Furigana.qml: a line with kanji reads along with their readings over them
    property bool practised: true // his practice words underlined, in a reply (not in his own words)
    property color arrival: style.listening   // the tint new letters come up in, before they settle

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

    // Once more after the last word, so nothing stays underlined. Later, not inside the change,
    // since `live` reads the clock and would run into its own binding.
    onLiveChanged: Qt.callLater(root.tick)

    function tick() {
        root.clock = Date.now() / 1000 - root.delay;
    }

    // The lines as rows that are only ever appended, so a new line never rebuilds the ones on
    // screen; a new reply, or a cut that took lines back, starts over from where they differ.
    ListModel {
        id: rows
    }

    function sync() {
        const lines = root.lines ?? [];
        let same = 0;
        while (same < rows.count && same < lines.length && rows.get(same).at === lines[same].at
            && (rows.get(same).text === lines[same].text || lines[same].growing === true)) {
            rows.setProperty(same, "text", String(lines[same].text ?? ""));
            rows.setProperty(same, "words", JSON.stringify(lines[same].words ?? []));
            same += 1;
        }
        if (same === 0 && rows.count > 0)
            root.following = true;
        while (rows.count > same)
            rows.remove(rows.count - 1);
        for (let i = same; i < lines.length; i++)
            rows.append({ text: String(lines[i].text ?? ""), at: Number(lines[i].at ?? 0), words: JSON.stringify(lines[i].words ?? []),
                split: JSON.stringify(lines[i].parts ?? []), cues: JSON.stringify(lines[i].cues ?? []) });
    }

    onLinesChanged: root.sync()
    Component.onCompleted: root.sync()
    onCountChanged: follow.restart()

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
                model: rows

                Item {
                    id: line

                    required property int index
                    required property string text
                    required property real at
                    required property string words
                    required property string split
                    required property string cues
                    readonly property var info: ({ at: line.at, words: JSON.parse(line.words) })
                    readonly property bool shown: line.index < root.count
                    readonly property real bornAt: Date.now()
                    readonly property bool inFocus: line.index === root.current
                    readonly property bool acted: root.expressive && line.cues !== "[]"
                    readonly property var tokens: Cap.acted(Cap.tokens(line.text, JSON.parse(line.split)), JSON.parse(line.cues), line.acted)
                    property var parts: []
                    readonly property int firstPart: line.word < 0 ? -1 : line.parts.findIndex(p => p.word === line.word)
                    readonly property int word: line.inFocus ? Cap.wordAt(line.info, root.clock, root.until) : -1
                    readonly property bool lit: ruby.lit && !line.acted
                    readonly property bool whole: line.words === "[]" && !line.acted

                    // Laid out again only when the cut changes, so a resize that moves no cut
                    // keeps the words on screen and the mark on its word.
                    function cut() {
                        if (line.whole)
                            return;
                        const next = Cap.pieces(line.tokens, t => metrics.advanceWidth(t), Math.floor(flow.width) - 1);
                        if (JSON.stringify(next) !== JSON.stringify(line.parts))
                            line.parts = next;
                    }

                    onTokensChanged: line.cut()
                    Component.onCompleted: line.cut()

                    width: column.width
                    height: (line.lit || line.whole ? ruby.implicitHeight : flow.implicitHeight) + 6
                    visible: line.shown
                    opacity: line.shown ? (line.inFocus ? 1 : 0.42) : 0

                    Behavior on opacity { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }

                    Ruby {
                        id: ruby

                        width: parent.width
                        visible: !line.acted
                        plain: line.whole
                        arrive: !line.acted
                        accent: root.arrival
                        text: line.text
                        readings: root.readings
                        practised: root.practised
                        style: root.style
                        marked: line.word
                        parts: JSON.parse(line.split)
                        markColor: root.style.speaking
                        color: line.inFocus ? root.style.strong : root.style.text
                        family: root.style.family
                        size: root.size
                    }

                    Flow {
                        id: flow

                        width: parent.width
                        visible: !line.lit && !line.whole
                        onWidthChanged: line.cut()

                        Repeater {
                            id: wordItems

                            property int built: 0

                            model: line.parts
                            onItemAdded: wordItems.built += 1

                            Text {
                                id: part

                                required property var modelData
                                required property int index

                                // A word comes up with its line: a little late for each word before it, rising
                                // into place. A line that has been up a while and is only laid out again (a
                                // resize) shows its words as they are.
                                property real born: 0
                                readonly property bool fresh: Date.now() - line.bornAt < 800

                                function rise() {
                                    if (part.born < 1)
                                        entrance.restart();
                                }

                                opacity: part.born
                                scale: 0.97 + 0.03 * part.born
                                transformOrigin: Item.BottomLeft
                                transform: Translate { y: (1 - part.born) * 7 }
                                Component.onCompleted: {
                                    if (!line.shown)
                                        return;
                                    if (part.fresh)
                                        part.rise();
                                    else
                                        part.born = 1;
                                }

                                Connections {
                                    target: line

                                    function onShownChanged() {
                                        if (line.shown)
                                            part.rise();
                                    }
                                }

                                SequentialAnimation {
                                    id: entrance

                                    PauseAnimation { duration: Math.min(part.index * 34, 520) }
                                    NumberAnimation { target: part; property: "born"; from: 0; to: 1; duration: 440; easing.type: Easing.OutCubic }
                                }

                                text: part.modelData.text
                                width: Math.min(part.implicitWidth, flow.width + part.rightPadding)
                                rightPadding: part.modelData.last && !part.modelData.tight ? space.advanceWidth : 0
                                wrapMode: Text.Wrap
                                color: part.modelData.cue ? root.style.speaking : line.inFocus ? root.style.strong : root.style.text
                                font.family: root.style.family
                                font.pixelSize: root.size
                                textFormat: Text.PlainText

                                // The rest of a word cut across rows is underlined where it lies;
                                // the gliding mark below holds its first piece.
                                Rectangle {
                                    y: part.height + 1
                                    width: part.contentWidth
                                    height: 3
                                    radius: 1.5
                                    color: root.style.speaking
                                    opacity: !part.modelData.first && part.modelData.word === line.word ? 1 : 0

                                    Behavior on opacity { NumberAnimation { duration: 140 } }
                                }
                            }
                        }
                    }

                    FontMetrics {
                        id: metrics

                        font.family: root.style.family
                        font.pixelSize: root.size
                    }

                    TextMetrics {
                        id: space

                        font.family: root.style.family
                        font.pixelSize: root.size
                        text: " "
                    }

                    Rectangle {
                        id: mark

                        readonly property Item target: wordItems.built > 0 && line.firstPart >= 0 && line.firstPart < wordItems.count ? wordItems.itemAt(line.firstPart) : null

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
                        opacity: mark.target && !line.lit ? 1 : 0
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
