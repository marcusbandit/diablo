import QtQuick
import QtQuick.Shapes
import "place.js" as Place
import "tasks.js" as TaskRows

// The central card: Diablo opened up in the middle of the screen. Three pages: Now, a card he was
// asked to show big, and beside it Tasks, every task card the hub holds (Tasks.qml); History,
// everything said to him and everything he answered (History.qml, from the hub); and Settings
// (Settings.qml), the few things worth changing about him in a rail of sections, Your voice first.
// It floats, dragged by its bar, or fills a window of its own (`windowed`), where it fits any size:
// the tabs go under his name, the columns and rows get fewer.
Rectangle {
    id: panel

    required property var style
    property string view: "settings"       // "now", "tasks" (part of Now), "history" or "settings"
    property var card: null                // what "Now" shows: {title, big, lines, page?, sections?}
    property real lipsyncDelay: 0
    property var commands: null
    // A reply he says aloud reads along with his voice here too, as big as the panel allows.
    readonly property var spokenLines: panel.card?.voiced === true ? (panel.card?.said ?? []) : []
    // A Settings page asked for from outside: "settings" scrolls to the top, "voice" to Your
    // voice. pageAt is when it was asked (panel.json's page_at), so asking twice moves it again.
    property string page: ""
    property real pageAt: 0
    property bool followCursor: true
    property var dockPlace: ({ x: 0, y: 1 })
    property bool labelled: false
    property bool textPanel: false
    property string textCorner: "top"
    property bool expressive: false        // replies with their expression cues (cues.js)
    property string earsUrl: "http://127.0.0.1:8758"
    property string facesDir: ""
    property string hubUrl: ""
    property string hubToken: ""
    property var readings: null            // Furigana.qml, the readings over any kanji
    property var spokenWords: null         // what Marcus is saying right now, for History
    // The task cards from busy.py, the feed the moons read too.
    property var tasks: []
    // The hub's last load snapshot, its last contact and recent outages, from busy.py (hub-load.json).
    property var hubLoad: null
    readonly property int waiting: TaskRows.waiting(panel.tasks)
    readonly property var words: ({
        waitingChip: "{n} waiting for you", nothingWaitingChip: "Nothing waiting", shownTab: "Shown", tasksTab: "Tasks",
        queued: "Queued", working: "Working", waiting: "Waiting", done: "Done", failed: "Failed",
        waitingFallback: "Waiting for you", emptyList: "No tasks yet.",
        seconds: "{s} s", minutes: "{m} min", hoursMinutes: "{h} h {m} min",
        onMachine: "On {machine}", startedAt: "Started at {time}", finishedAt: "Finished at {time}",
        undrawn: "This is here, but the viewer is not working." })
    // Where an HTML page goes: shell.qml hands this rect to the web view so it sits over it.
    readonly property alias pageArea: pageArea
    // Its usual size and the most of the screen it may take (Place.panelRect, Place.panelRoom).
    // A list asks for what it needs between the two in `want`, which shell.qml sizes it by.
    // Where the words of the bar start, clear of the orb in its left end.
    property real orbEnd: 136
    property var base: ({ w: 1240, h: 900 })
    property var room: ({ w: 1240, h: 900 })
    readonly property bool listing: (panel.card?.sections ?? []).length > 0
    readonly property bool coding: (panel.card?.code ?? []).length > 0
    // Now's margins, which a list's size is worked out from: its sides, and above and below it.
    readonly property int nowSide: panel.windowed && panel.width < 560 ? 16 : 32
    readonly property real chrome: nowPage.y + nowPage.foot
    readonly property var want: panel.view !== "now" || panel.windowed ? null : panel.coding ? { w: 0, h: panel.chrome + nowPage.below + codeColumn.implicitHeight }
        : panel.listing ? { w: listGrid.implicitWidth + 2 * panel.nowSide, h: panel.chrome + nowPage.below + listGrid.implicitHeight } : null
    signal itemToggled(int section, int item, bool done)
    signal openWhole(var whole)
    signal closeRequested
    signal viewRequested(string view)
    signal followChanged(bool on)
    signal dockPicked(real x, real y)
    signal labelToggled(bool on)
    signal textPanelToggled(bool on)
    signal textCornerPicked(string corner)
    signal expressiveToggled(bool on)
    property int mouthDelayMs: 0
    signal tuneMouthRequested
    property bool windowed: false
    signal windowRequested(bool on)
    // Its bar dragged: picked up, then how far from there, then let go with the pointer at x, y in
    // the layer. A double click on the bar asks for the middle.
    signal grabbed
    signal dragged(real dx, real dy)
    signal dropped(real x, real y)
    signal centreRequested
    // The colour of what is shown: the one asked for, the speaker's for his words, else its title's.
    readonly property int turn: panel.style.accentOrder.includes(panel.card?.color) ? panel.style.accentOrder.indexOf(panel.card.color)
        : panel.style.turnOf(panel.card?.title ?? "")
    // A card he has not seen starts at its top, whatever the last one was scrolled to.
    readonly property string showing: panel.card?.id ?? ""
    onShowingChanged: {
        listWheel.glide.stop();
        listView.cancelFlick();
        listView.contentY = 0;
    }
    readonly property color accent: panel.card?.persona ? panel.style.speakerColor(panel.card.persona) : panel.style.accent("", panel.turn)

    // While its page is shown by the web view on the layer under this one, the card is drawn by
    // the shape below, with the page's spot cut out of it; the orb stays above both.
    readonly property bool holed: !panel.windowed && pageArea.covered
    readonly property rect hole: panel.holed ? Qt.rect(nowPage.x, nowPage.y + pageArea.y, nowPage.width, pageArea.height) : Qt.rect(0, 0, 0, 0)
    readonly property color fill: Qt.rgba(0.06, 0.07, 0.08, 0.99)

    color: panel.windowed ? panel.style.base : panel.holed ? "transparent" : panel.fill
    radius: panel.windowed ? 0 : 20
    border.width: panel.windowed ? 0 : 1
    border.color: panel.style.line
    clip: true

    Shape {
        z: -2
        anchors.fill: parent
        visible: panel.holed

        ShapePath {
            fillColor: panel.fill
            fillRule: ShapePath.OddEvenFill
            strokeWidth: -1

            PathSvg {
                path: `M 20 0 L ${panel.width - 20} 0 A 20 20 0 0 1 ${panel.width} 20 L ${panel.width} ${panel.height - 20} A 20 20 0 0 1 ${panel.width - 20} ${panel.height} L 20 ${panel.height} A 20 20 0 0 1 0 ${panel.height - 20} L 0 20 A 20 20 0 0 1 20 0 Z`
                    + Place.holePath(panel.hole)
            }
        }
    }

    function historySearch(text: string) {
        historyPage.searchFor(text);
    }

    function pageKey(event: var) {
        if (panel.view === "history")
            historyPage.key(event);
        else if (panel.view === "tasks")
            tasksPage.key(event);
        else if (panel.view === "settings")
            settingsPage.key(event);
        else if (panel.view === "now")
            panel.listKey(event);
    }

    function listKey(event: var) {
        const page = listView.height * 0.9;
        const keys = { [Qt.Key_Up]: -listWheel.notch, [Qt.Key_Down]: listWheel.notch, [Qt.Key_PageUp]: -page, [Qt.Key_PageDown]: page };
        if (event.key in keys) {
            listWheel.scrollBy(keys[event.key]);
            event.accepted = true;
        } else if (event.key === Qt.Key_Home || event.key === Qt.Key_End) {
            listWheel.scrollTo(event.key === Qt.Key_Home ? listWheel.top : listWheel.bottom);
            event.accepted = true;
        }
    }

    Keys.onPressed: event => panel.pageKey(event)

    // The bar itself, under its buttons: dragging it moves the card, a double click centres it.
    MouseArea {
        id: bar

        property point from: Qt.point(0, 0)
        property bool moving: false

        width: parent.width
        height: header.y + header.height + 8
        enabled: !panel.windowed
        cursorShape: bar.moving ? Qt.ClosedHandCursor : Qt.ArrowCursor

        function at(event): point {
            return bar.mapToItem(null, event.x, event.y);
        }

        function letGo(p: point) {
            if (!bar.moving)
                return;
            bar.moving = false;
            panel.dropped(p.x, p.y);
        }

        onPressed: event => bar.from = bar.at(event)
        onPositionChanged: event => {
            const p = bar.at(event);
            if (!bar.moving && Math.hypot(p.x - bar.from.x, p.y - bar.from.y) < 4)
                return;
            if (!bar.moving) {
                bar.moving = true;
                panel.grabbed();
            }
            panel.dragged(p.x - bar.from.x, p.y - bar.from.y);
        }
        onReleased: event => bar.letGo(bar.at(event))
        onCanceled: bar.letGo(bar.mapToItem(null, bar.mouseX, bar.mouseY))
        onDoubleClicked: panel.centreRequested()
    }

    // Header: his name, how many tasks wait on Marcus, the pages, window or floating, and a way out.
    // Where it floats, the orb sits in its left end. Too narrow for all of it, the pages take a row
    // of their own, and the count is a number alone before it goes.
    Item {
        id: header

        readonly property real start: panel.windowed ? panel.nowSide : panel.orbEnd
        readonly property real room: panel.width - header.start - (panel.windowed ? panel.nowSide - 10 : 22)
        // Floating, the card is sized by its content below this bar, so the bar goes by the least
        // width the card has, never by the width that comes out.
        readonly property real sure: panel.windowed ? header.room : panel.base.w - header.start - 22
        readonly property real bare: nameText.implicitWidth + buttons.width + 10
        readonly property bool stacked: header.bare + pages.width + 10 > header.sure
        readonly property real spare: header.room - header.bare - (header.stacked ? 0 : pages.width + 10) - 16
        readonly property real drop: header.stacked ? 52 : 0

        x: header.start
        y: 22
        width: header.room
        height: 42 + header.drop

        Text {
            id: nameText

            height: 42
            verticalAlignment: Text.AlignVCenter
            text: "Diablo"
            color: panel.style.strong
            font.family: panel.style.family
            font.pixelSize: 27
            font.weight: Font.DemiBold
        }

        // How many tasks wait on Marcus; a click opens Tasks.
        Rectangle {
            id: waitingChip

            readonly property string whole: panel.waiting > 0 ? panel.words.waitingChip.replace("{n}", panel.waiting) : panel.words.nothingWaitingChip
            readonly property bool fits: wholeText.advanceWidth + 30 <= header.spare

            x: nameText.implicitWidth + 16
            y: 3
            visible: waitingChip.fits || (panel.waiting > 0 && waitingChip.width <= header.spare)
            width: waitingText.implicitWidth + 30
            height: 36
            radius: 18
            color: panel.waiting > 0 ? Qt.rgba(panel.style.listening.r, panel.style.listening.g, panel.style.listening.b, waitingMouse.containsMouse ? 0.3 : 0.18)
                : (waitingMouse.containsMouse ? panel.style.raised : "transparent")
            border.width: 1
            border.color: panel.waiting > 0 ? panel.style.listening : panel.style.line

            TextMetrics {
                id: wholeText

                font: waitingText.font
                text: waitingChip.whole
            }

            Text {
                id: waitingText

                anchors.centerIn: parent
                textFormat: Text.PlainText
                text: waitingChip.fits || panel.waiting === 0 ? waitingChip.whole : String(panel.waiting)
                color: panel.waiting > 0 ? panel.style.strong : panel.style.quiet
                font.family: panel.style.family
                font.pixelSize: panel.style.body - 1
                font.weight: panel.waiting > 0 ? Font.DemiBold : Font.Normal
            }

            MouseArea {
                id: waitingMouse

                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: panel.viewRequested("tasks")
            }
        }

        Row {
            id: pages

            x: header.stacked ? 0 : parent.width - buttons.width - 10 - width
            y: header.drop
            spacing: 10

            Repeater {
                model: [{ id: "now", label: "Now" }, { id: "history", label: "History" }, { id: "settings", label: "Settings" }]

                Rectangle {
                    id: tab

                    required property var modelData
                    readonly property bool lit: panel.view === modelData.id || (modelData.id === "now" && panel.view === "tasks")

                    width: tabText.implicitWidth + 34
                    height: 42
                    radius: 21
                    color: tab.lit ? panel.style.tint(panel.style.line, panel.style.control, 0.25) : (tabMouse.containsMouse ? panel.style.raised : "transparent")
                    border.width: 1
                    border.color: tab.lit ? panel.style.tint(panel.style.line, panel.style.control, 0.6) : panel.style.line

                    Text {
                        id: tabText

                        anchors.centerIn: parent
                        textFormat: Text.PlainText
                        text: tab.modelData.label
                        color: tab.lit ? panel.style.strong : panel.style.text
                        font.family: panel.style.family
                        font.pixelSize: panel.style.body
                    }

                    MouseArea {
                        id: tabMouse

                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: panel.viewRequested(tab.modelData.id === "now" && panel.card === null ? "tasks" : tab.modelData.id)
                    }
                }
            }
        }

        Row {
            id: buttons

            anchors.right: parent.right

            // Onto the grid: two tiles side by side; or off it again: one card over another.
            BarButton {
                Accessible.name: panel.windowed ? "Float" : "Tile"
                strokes: panel.windowed ? "M 7 4 H 17 V 12 H 7 Z M 4 8 V 16 H 13" : "M 3 4 H 17 V 16 H 3 Z M 10 4 V 16 M 10 10 H 17"
                onClicked: panel.windowRequested(!panel.windowed)
            }

            BarButton {
                Accessible.name: "Close"
                strokes: "M 5 5 L 15 15 M 15 5 L 5 15"
                onClicked: panel.closeRequested()
            }
        }
    }

    // A round button in the bar, its sign drawn in a 20 by 20 box.
    component BarButton: Rectangle {
        id: barButton

        property string strokes
        signal clicked

        width: 42
        height: 42
        radius: 21
        color: barButtonMouse.containsMouse ? panel.style.line : "transparent"
        Accessible.role: Accessible.Button
        Accessible.onPressAction: barButton.clicked()

        Shape {
            anchors.centerIn: parent
            width: 20
            height: 20
            preferredRendererType: Shape.CurveRenderer

            ShapePath {
                strokeColor: barButtonMouse.containsMouse ? panel.style.strong : panel.style.text
                strokeWidth: 1.6
                fillColor: "transparent"
                capStyle: ShapePath.RoundCap
                joinStyle: ShapePath.RoundJoin

                PathSvg { path: barButton.strokes }
            }
        }

        MouseArea {
            id: barButtonMouse

            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: barButton.clicked()
        }
    }

    // Now holds two things: the card shown big, and Tasks.
    Row {
        x: header.start
        y: 80 + header.drop
        spacing: 22
        visible: panel.view === "now" || panel.view === "tasks"

        Repeater {
            model: [{ id: "now", label: panel.words.shownTab }, { id: "tasks", label: panel.words.tasksTab }]

            Item {
                id: subTab

                required property var modelData
                readonly property bool lit: panel.view === modelData.id

                visible: modelData.id !== "now" || panel.card !== null
                implicitWidth: subText.implicitWidth
                implicitHeight: 32

                Text {
                    id: subText

                    textFormat: Text.PlainText
                    text: subTab.modelData.label
                    color: subTab.lit ? panel.style.strong : (subMouse.containsMouse ? panel.style.text : panel.style.quiet)
                    font.family: panel.style.family
                    font.pixelSize: panel.style.body
                    font.weight: subTab.lit ? Font.DemiBold : Font.Normal
                }

                Rectangle {
                    anchors.bottom: parent.bottom
                    width: parent.width
                    height: 3
                    radius: 1.5
                    color: !subTab.lit ? "transparent" : panel.view === "tasks" ? panel.style.thinking : panel.accent
                }

                MouseArea {
                    id: subMouse

                    anchors.fill: parent
                    anchors.margins: -6
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: panel.viewRequested(subTab.modelData.id)
                }
            }
        }
    }

    // ---- Tasks: every task card, waiting ones first -------------------------------------------
    Tasks {
        id: tasksPage

        x: panel.nowSide
        y: 124 + header.drop
        width: parent.width - 2 * panel.nowSide
        height: parent.height - y - 20
        visible: panel.view === "tasks"
        active: panel.visible && panel.view === "tasks"
        style: panel.style
        words: panel.words
        tasks: panel.tasks
    }

    // ---- Now: a card shown big --------------------------------------------------------------
    Item {
        id: nowPage

        // Where the list or the page starts: under the text, if there is any.
        readonly property real below: nowText.hasText ? nowText.implicitHeight + 16 : 0
        readonly property int foot: 28
        // His text scrolls on its own, and with a list or code that a short window leaves no room for.
        readonly property bool page: (panel.card?.page ?? "") !== ""
        readonly property bool placing: !!panel.card?.places
        readonly property bool flows: !nowPage.page && !nowPage.placing && (!(panel.listing || panel.coding) || nowPage.height - nowPage.below < 220)

        x: panel.nowSide
        y: 124 + header.drop
        width: parent.width - 2 * panel.nowSide
        height: parent.height - y - nowPage.foot
        visible: panel.view === "now"

        Column {
            id: nowText

            parent: nowPage.flows ? listView.contentItem : nowPage
            readonly property bool hasText: !!(panel.card?.title || panel.card?.big || (panel.card?.lines ?? []).length || (panel.card?.visuals ?? []).length)

            // Over a list it keeps the card's usual width, so the lines wrap the same however
            // wide the list makes the card.
            width: panel.listing && !panel.windowed ? panel.base.w - 2 * panel.nowSide : nowPage.width
            spacing: 8
            visible: panel.card !== null

            DrawnTag {
                visible: panel.labelled && !!panel.card?.item?.id
                style: panel.style
                item: panel.card?.item ?? null
            }

            Text {
                width: parent.width
                textFormat: Text.PlainText
                text: panel.card?.title ?? ""
                visible: text.length > 0
                color: panel.listing || panel.coding ? panel.style.strong : panel.accent
                font.family: panel.style.family
                font.pixelSize: 26
                font.weight: Font.DemiBold
                wrapMode: Text.Wrap
            }

            Text {
                width: parent.width
                textFormat: Text.PlainText
                text: panel.card?.big ?? ""
                visible: text.length > 0
                color: panel.accent
                font.family: panel.style.family
                font.pixelSize: Math.max(40, Math.min(96, nowPage.width / 7))
                font.weight: Font.DemiBold
                wrapMode: Text.Wrap
            }

            Captions {
                width: nowText.width
                height: implicitHeight
                visible: panel.spokenLines.length > 0
                style: panel.style
                readings: panel.readings
                lines: panel.spokenLines
                until: panel.card?.until ?? 0
                delay: panel.lipsyncDelay
                expressive: panel.expressive
                size: 30
                maxHeight: Math.max(200, nowPage.height - 160)
            }

            Repeater {
                id: shownLines

                model: panel.spokenLines.length > 0 ? [] : (panel.card?.lines ?? [])

                // What he shows as a list takes a colour a line; what he says is plain words.
                Item {
                    id: shownLine

                    required property string modelData
                    required property int index
                    readonly property bool marked: shownLines.count > 1 && !panel.card?.persona
                    readonly property color hue: panel.style.accent("", panel.turn + shownLine.index)

                    width: nowText.width
                    height: lineText.implicitHeight + (shownLine.marked ? 20 : 0)

                    Rectangle {
                        visible: shownLine.marked
                        anchors.fill: parent
                        radius: 10
                        color: panel.style.tint(panel.style.raised, shownLine.hue, 0.17)

                        Rectangle {
                            x: 10
                            y: 10
                            width: 4
                            height: parent.height - 20
                            radius: 2
                            color: shownLine.hue
                        }
                    }

                    Ruby {
                        id: lineText

                        x: shownLine.marked ? 26 : 0
                        y: shownLine.marked ? 10 : 0
                        width: parent.width - x - (shownLine.marked ? 14 : 0)
                        text: shownLine.modelData
                        readings: panel.readings
                        practised: !!panel.card?.persona
                        style: panel.style
                        color: panel.style.text
                        family: panel.style.family
                        size: 22
                    }
                }
            }

            Visuals {
                width: nowText.width
                style: panel.style
                items: panel.card?.visuals ?? []
                owner: panel.card?.id ?? ""
                imageMost: 520
                onOpen: whole => panel.openWhole(whole)
            }
        }

        // A list, in columns, or code: it stands whole when the card has room, else it scrolls.
        Flickable {
            id: listView

            readonly property real above: nowPage.flows ? nowPage.below : 0

            y: nowPage.flows ? 0 : nowPage.below
            width: parent.width
            height: parent.height - y
            visible: !nowPage.page && !nowPage.placing
            contentWidth: width
            contentHeight: listView.above + (panel.coding ? codeColumn.implicitHeight : listGrid.implicitHeight)
            interactive: contentHeight > height
            clip: true
            boundsBehavior: Flickable.StopAtBounds

            WheelStep {
                id: listWheel

                flick: listView
            }

            Column {
                id: codeColumn

                y: listView.above
                width: listView.width
                spacing: 16

                Repeater {
                    model: panel.coding ? panel.card.code : []

                    CodeBlock {
                        required property var modelData

                        width: codeColumn.width
                        style: panel.style
                        block: modelData
                        size: 21
                        owner: panel.card
                        commands: panel.commands
                        outputMost: Math.max(160, Math.min(480, ((panel.windowed ? panel.height : panel.room.h) - panel.chrome - nowPage.below) * 0.45))
                    }
                }
            }

            ListGrid {
                id: listGrid

                // Floating, the card grows to fit its columns; a window's columns fit the window. Both in
                // one value, so going from one to the other never lays the list out half way.
                readonly property var shape: panel.windowed ? listGrid.inWindow() : listGrid.floating()

                function inWindow(): var {
                    const columns = Place.columnsIn(listView.width, 300, listGrid.columnGap);
                    return { width: Math.min(460, Math.floor((listView.width + listGrid.columnGap) / columns - listGrid.columnGap)),
                        least: columns, most: columns, base: listView.height, room: listView.height };
                }

                function floating(): var {
                    const above = panel.chrome + nowPage.below, side = 2 * panel.nowSide;
                    return { width: 340, least: Place.columnsIn(panel.base.w - side, 340, listGrid.columnGap),
                        most: Place.columnsIn(panel.room.w - side, 340, listGrid.columnGap), base: panel.base.h - above, room: panel.room.h - above };
                }

                y: listView.above
                style: panel.style
                sections: panel.listing ? panel.card.sections : []
                columnWidth: listGrid.shape.width
                minColumns: listGrid.shape.least
                maxColumns: listGrid.shape.most
                baseHeight: listGrid.shape.base
                roomHeight: listGrid.shape.room
                onToggled: (section, item, done) => panel.itemToggled(section, item, done)
            }
        }

        Loader {
            y: nowPage.below
            width: parent.width
            height: parent.height - y
            active: nowPage.placing && panel.view === "now"
            visible: active

            sourceComponent: Places {
                style: panel.style
                visual: panel.card?.places ?? null
                backdrop: panel.color
                big: true
            }
        }

        // An HTML page fills what is left; the web view is drawn over this spot.
        Rectangle {
            id: pageArea

            property bool covered: false
            readonly property bool wanted: panel.view === "now" && (panel.card?.page ?? "") !== ""

            y: nowPage.below
            width: parent.width
            height: parent.height - y
            visible: pageArea.wanted
            radius: 12
            color: pageArea.covered && !panel.windowed ? "transparent" : panel.style.base

            // Nothing draws the page: the web view is gone or could not start.
            property bool bare: false
            readonly property bool open: pageArea.wanted && panel.visible && !pageArea.covered
            onOpenChanged: pageArea.bare = false

            Timer {
                interval: 1500
                running: pageArea.open
                onTriggered: pageArea.bare = true
            }

            Text {
                anchors.centerIn: parent
                width: parent.width - 40
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap
                visible: pageArea.bare
                textFormat: Text.PlainText
                text: panel.words.undrawn
                color: panel.style.quiet
                font.family: panel.style.family
                font.pixelSize: 20
            }
        }

        Text {
            anchors.centerIn: parent
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            visible: panel.card === null
            text: "Nothing to show yet. Ask me to show you something, or to enlarge a card."
            color: panel.style.quiet
            font.family: panel.style.family
            font.pixelSize: 20
        }
    }

    // ---- History: everything said, newest at the bottom ---------------------------------------
    History {
        id: historyPage

        x: panel.nowSide
        y: 104 + header.drop
        width: parent.width - 2 * panel.nowSide
        height: parent.height - y - 20
        visible: panel.view === "history"
        active: panel.visible && panel.view === "history"
        expressive: panel.expressive
        onExpressiveToggled: on => panel.expressiveToggled(on)
        style: panel.style
        hubUrl: panel.hubUrl
        hubToken: panel.hubToken
        readings: panel.readings
        words: panel.spokenWords
    }

    // ---- Settings: a rail of sections and the one open ---------------------------------------
    Settings {
        id: settingsPage

        x: panel.nowSide
        y: 104 + header.drop
        width: parent.width - 2 * panel.nowSide
        height: parent.height - y - 20
        visible: panel.view === "settings"
        active: panel.visible && panel.view === "settings"
        style: panel.style
        earsUrl: panel.earsUrl
        hubUrl: panel.hubUrl
        hubToken: panel.hubToken
        facesDir: panel.facesDir
        followCursor: panel.followCursor
        dockPlace: panel.dockPlace
        labelled: panel.labelled
        textPanel: panel.textPanel
        textCorner: panel.textCorner
        mouthDelayMs: panel.mouthDelayMs
        hubLoad: panel.hubLoad
        page: panel.view === "settings" ? panel.page : ""
        pageAt: panel.pageAt
        onFollowChanged: on => panel.followChanged(on)
        onDockPicked: (x, y) => panel.dockPicked(x, y)
        onLabelToggled: on => panel.labelToggled(on)
        onTextPanelToggled: on => panel.textPanelToggled(on)
        onTextCornerPicked: corner => panel.textCornerPicked(corner)
        onTuneMouthRequested: panel.tuneMouthRequested()
    }
}
