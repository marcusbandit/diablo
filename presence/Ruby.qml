import QtQuick
import "furigana.js" as Furi
import "typeover.js" as Over

// A text with the reading of each kanji drawn small above it. Until the readings are in, and for
// a text with no kanji, it is the plain Text it always was. With readings it is laid out by hand,
// since Qt's rich text has no ruby: rows of pieces that wrap at its width, every row with room for
// a reading, so the lines stay evenly spaced. `used` is how wide they came out. `marked` underlines one word, for the captions,
// counted in `parts` when they are given. `whole` breaks a row only between `parts`, never inside one. `practised`
// underlines his practice words (Furigana.qml, `practiceWords`) in their learned colour, with the meaning on hover.
// `paint` is a practice text as the hub draws it, {ruby, marks}: its own readings, and every word in the colour he has it.
Item {
    id: ruby

    property string text: ""
    property var readings: null
    property var paint: null
    property bool markdown: false
    property bool plain: true
    property color color: "white"
    property color linkColor: ruby.color
    property color markColor: ruby.color
    property string family: Qt.application.font.family
    property int size: 18
    property int marked: -1
    property var parts: []
    property bool whole: false
    property bool practised: false
    property var style: null
    // The text comes in instead of appearing: letters rise out of nothing in `accent` and settle into
    // `color`, and a word the text changes later is written over where it stands (typeover.js). It
    // starts when the text first shows. Only the plain path does it; readings wait until it is done.
    property bool arrive: false
    property color accent: ruby.color
    property var typed: null
    property string markup: ""
    property bool arriving: false

    readonly property var pairs: ruby.paint ? ruby.paint.ruby : ruby.readings ? ruby.readings.got(ruby.text, ruby.readings.version) : null
    readonly property var marks: ruby.paint?.marks ?? []
    readonly property bool read: !!ruby.pairs && ruby.pairs.length > 0
    readonly property bool lit: ruby.read || ruby.marks.length > 0
    readonly property var known: ruby.practised && ruby.style && ruby.readings ? ruby.readings.practiceWords ?? null : null
    readonly property var rows: ruby.lit ? Furi.layout(ruby.text, ruby.pairs, ruby.markdown, ruby.parts, ruby.whole, ruby.known, ruby.marks) : []
    readonly property var inks: ruby.style ? ({ green: ruby.style.ok, yellow: ruby.style.warn, red: ruby.style.fail, new: ruby.style.fresh }) : ({})
    readonly property int rubySize: Math.max(9, Math.round(ruby.size * 0.55))
    readonly property real band: ruby.read ? Math.ceil(over.ascent + over.descent * 0.4) : 0
    readonly property real lineHeight: Math.ceil(under.height * 1.06)

    property real widest: 0
    property var pointed: null     // the practice word under the pointer, {hit, at}

    // A tip over the next line needs this Ruby above its siblings; a rebuilt row never sends its unhover.
    z: ruby.pointed ? 5 : 0
    onRowsChanged: ruby.pointed = null
    readonly property Text drawn: ruby.arrive ? rising : fallback
    readonly property real used: ruby.lit ? ruby.widest : ruby.drawn.contentWidth

    function measure() {
        let wide = 0;
        for (let at = 0; at < blocks.count; at++)
            wide = Math.max(wide, blocks.itemAt(at)?.childrenRect.width ?? 0);
        ruby.widest = wide;
    }

    implicitWidth: ruby.drawn.implicitWidth
    implicitHeight: ruby.lit ? paragraphs.implicitHeight : ruby.plain ? ruby.drawn.implicitHeight : 0

    readonly property string source: ruby.whole ? Furi.joined(ruby.text, ruby.parts) : ruby.text

    function aim() {
        if (!ruby.arrive || !ruby.visible)
            return;
        if (!ruby.typed)
            ruby.typed = Over.make();
        Over.retarget(ruby.typed, ruby.source);
        ruby.refresh();
        if (ruby.arriving)
            glide.start();
    }

    function refresh() {
        ruby.markup = Over.html(ruby.typed, String(ruby.color), String(ruby.accent), Math.random);
        ruby.arriving = Over.busy(ruby.typed);
    }

    // Later, never from inside the change: the Text below reads these and would loop on itself.
    onSourceChanged: Qt.callLater(ruby.aim)
    onVisibleChanged: if (ruby.visible && !ruby.typed)
        Qt.callLater(ruby.aim)
    onColorChanged: if (ruby.typed)
        ruby.refresh()
    onArrivingChanged: if (!ruby.arriving)
        settle.restart()

    Timer {
        id: glide

        interval: 16
        repeat: true
        onTriggered: {
            Over.step(ruby.typed);
            ruby.refresh();
            if (!ruby.arriving)
                glide.stop();
        }
    }

    onTextChanged: settle.restart()
    onReadingsChanged: settle.restart()
    Component.onCompleted: {
        Qt.callLater(ruby.aim);
        settle.restart();
        if (ruby.practised && ruby.readings?.wantWords)
            ruby.readings.wantWords();
    }

    Timer {
        id: settle

        interval: 250
        onTriggered: if (ruby.readings && !ruby.paint && !ruby.arriving)
            ruby.readings.want(ruby.text)
    }

    FontMetrics {
        id: under

        font.family: ruby.family
        font.pixelSize: ruby.size
    }

    FontMetrics {
        id: over

        font.family: ruby.family
        font.pixelSize: ruby.rubySize
    }

    Text {
        id: fallback

        width: parent.width
        visible: !ruby.lit && ruby.plain && !ruby.arrive
        text: ruby.arrive ? "" : ruby.source
        color: ruby.color
        font.family: ruby.family
        font.pixelSize: ruby.size
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
    }

    Text {
        id: rising

        width: parent.width
        visible: !ruby.lit && ruby.plain && ruby.arrive
        text: ruby.arrive && ruby.typed ? ruby.markup : ""
        color: ruby.color
        font.family: ruby.family
        font.pixelSize: ruby.size
        wrapMode: Text.Wrap
        textFormat: Text.StyledText
    }

    Column {
        id: paragraphs

        width: parent.width
        visible: ruby.lit

        Repeater {
            id: blocks

            model: ruby.rows

            Flow {
                id: paragraph

                required property var modelData

                onPositioningComplete: Qt.callLater(ruby.measure)
                width: paragraphs.width
                height: paragraph.modelData.length ? implicitHeight : Math.round(ruby.lineHeight * 0.6)

                Repeater {
                    model: paragraph.modelData

                    Item {
                        id: unit

                        required property var modelData

                        width: pieces.width
                        height: pieces.height

                        Row {
                            id: pieces

                            Repeater {
                                model: unit.modelData.pieces

                                Item {
                                    id: piece

                                    required property var modelData
                                    readonly property bool topped: piece.modelData.ruby !== ""
                                    readonly property real reach: piece.modelData.open ? ruby.size * 0.5 : 0
                                    readonly property var hit: piece.modelData.hit >= 0 ? ruby.known?.[piece.modelData.hit] ?? null : null

                                    width: base.width + (piece.topped ? Math.max(0, reading.implicitWidth - base.width - 2 * piece.reach) : 0)
                                    height: ruby.band + Math.max(ruby.lineHeight, base.lineCount > 1 ? base.height : 0)

                                    Text {
                                        id: reading

                                        visible: piece.topped
                                        anchors.horizontalCenter: parent.horizontalCenter
                                        y: ruby.band - over.descent * 0.4 - reading.baselineOffset
                                        text: piece.modelData.ruby
                                        color: base.color
                                        opacity: piece.modelData.ink !== "" ? 1 : 0.72
                                        font.family: ruby.family
                                        font.pixelSize: ruby.rubySize
                                        textFormat: Text.PlainText
                                    }

                                    Text {
                                        id: base

                                        x: (piece.width - base.width) / 2
                                        y: ruby.band + under.ascent - base.baselineOffset
                                        width: Math.min(base.implicitWidth, paragraph.width)
                                        text: piece.modelData.text
                                        color: piece.modelData.link !== "" ? ruby.linkColor : ruby.inks[piece.modelData.ink] ?? ruby.color
                                        font.family: piece.modelData.code ? "monospace" : ruby.family
                                        font.pixelSize: piece.modelData.code ? Math.round(ruby.size * 0.9) : ruby.size
                                        font.bold: piece.modelData.bold
                                        font.italic: piece.modelData.italic
                                        font.underline: piece.modelData.link !== ""
                                        wrapMode: Text.WrapAnywhere
                                        textFormat: Text.PlainText
                                    }

                                    // One of his practice words: a thin line in its colour, and its meaning on hover.
                                    Rectangle {
                                        visible: !!piece.hit
                                        x: base.x
                                        y: ruby.band + under.ascent + Math.max(2, under.descent * 0.55)
                                        width: base.width
                                        height: 2
                                        radius: 1
                                        color: ruby.inks[piece.hit?.colour] ?? "transparent"
                                        opacity: knownHover.hovered ? 1 : 0.85
                                    }

                                    HoverHandler {
                                        id: knownHover

                                        enabled: !!piece.hit
                                        onHoveredChanged: {
                                            if (knownHover.hovered)
                                                ruby.pointed = { hit: piece.hit, at: piece.mapToItem(ruby, 0, piece.height + 2) };
                                            else if (ruby.pointed?.hit === piece.hit)
                                                ruby.pointed = null;
                                        }
                                    }

                                    MouseArea {
                                        anchors.fill: parent
                                        enabled: piece.modelData.link !== ""
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: Qt.openUrlExternally(piece.modelData.link)
                                    }
                                }
                            }
                        }

                        Rectangle {
                            y: unit.height + 1
                            width: unit.width
                            height: 3
                            color: ruby.markColor
                            opacity: unit.modelData.word === ruby.marked ? 1 : 0

                            Behavior on opacity { NumberAnimation { duration: 140 } }
                        }
                    }
                }
            }
        }
    }

    Tip {
        z: 10
        visible: !!ruby.pointed && (ruby.pointed.hit?.meaning ?? "") !== ""
        style: ruby.style
        x: Math.max(0, Math.min(ruby.width - width, ruby.pointed?.at.x ?? 0))
        y: ruby.pointed?.at.y ?? 0
        text: ruby.pointed?.hit?.meaning ?? ""
        dot: ruby.inks[ruby.pointed?.hit?.colour] ?? "transparent"
    }
}
