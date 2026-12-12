import QtQuick
import QtQuick.Layouts
import "place.js" as Place
import "tasks.js" as TaskRows

// The central card: Diablo opened up in the middle of the screen. Three pages: Now, a card he was
// asked to show big, and beside it Tasks, every task card the hub holds (Tasks.qml); History,
// everything said to him and everything he answered (History.qml, from the hub); and Settings
// (Settings.qml), the few things worth changing about him in a rail of sections, Your voice first.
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
    property bool labelled: false
    property bool expressive: false        // replies with their expression cues (cues.js)
    property string earsUrl: "http://127.0.0.1:8758"
    property string facesDir: ""
    property string hubUrl: ""
    property string hubToken: ""
    property var readings: null            // Furigana.qml, the readings over any kanji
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
        onMachine: "On {machine}", startedAt: "Started at {time}", finishedAt: "Finished at {time}" })
    // Where an HTML page goes: shell.qml hands this rect to the web view so it sits over it.
    readonly property alias pageArea: pageArea
    // Its usual size and the most of the screen it may take (Place.panelRect, Place.panelRoom).
    // A list asks for what it needs between the two in `want`, which shell.qml sizes it by.
    property var base: ({ w: 1240, h: 900 })
    property var room: ({ w: 1240, h: 900 })
    readonly property bool listing: (panel.card?.sections ?? []).length > 0
    readonly property bool coding: (panel.card?.code ?? []).length > 0
    // Now's margins, which a list's size is worked out from: its sides, and above and below it.
    readonly property int nowSide: 32
    readonly property real chrome: nowPage.y + nowPage.foot
    readonly property var want: panel.view !== "now" ? null : panel.coding ? { w: 0, h: panel.chrome + nowPage.below + codeColumn.implicitHeight }
        : panel.listing ? { w: listGrid.implicitWidth + 2 * panel.nowSide, h: panel.chrome + nowPage.below + listGrid.implicitHeight } : null
    signal itemToggled(int section, int item, bool done)
    signal closeRequested
    signal viewRequested(string view)
    signal followChanged(bool on)
    signal labelToggled(bool on)
    signal expressiveToggled(bool on)
    property int mouthDelayMs: 0
    signal tuneMouthRequested

    color: Qt.rgba(0.06, 0.07, 0.08, 0.99)
    radius: 20
    border.width: 1
    border.color: panel.style.line
    clip: true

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
        else if (panel.view === "now" && (panel.listing || panel.coding))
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

    // Header: his name, how many tasks wait on Marcus, the pages, and a way out.
    RowLayout {
        id: header

        x: 136
        y: 22
        width: parent.width - x - 22
        spacing: 10

        Text {
            text: "Diablo"
            color: panel.style.strong
            font.family: panel.style.family
            font.pixelSize: 27
            font.weight: Font.DemiBold
        }

        // How many tasks wait on Marcus; a click opens Tasks.
        Rectangle {
            id: waitingChip

            Layout.leftMargin: 6
            implicitWidth: waitingText.implicitWidth + 30
            implicitHeight: 36
            radius: 18
            color: panel.waiting > 0 ? Qt.rgba(panel.style.listening.r, panel.style.listening.g, panel.style.listening.b, waitingMouse.containsMouse ? 0.3 : 0.18)
                : (waitingMouse.containsMouse ? panel.style.raised : "transparent")
            border.width: 1
            border.color: panel.waiting > 0 ? panel.style.listening : panel.style.line

            Text {
                id: waitingText

                anchors.centerIn: parent
                text: panel.waiting > 0 ? panel.words.waitingChip.replace("{n}", panel.waiting) : panel.words.nothingWaitingChip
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

        Item { Layout.fillWidth: true }

        Repeater {
            model: [{ id: "now", label: "Now" }, { id: "history", label: "History" }, { id: "settings", label: "Settings" }]

            Rectangle {
                required property var modelData
                readonly property bool lit: panel.view === modelData.id || (modelData.id === "now" && panel.view === "tasks")

                implicitWidth: tabText.implicitWidth + 34
                implicitHeight: 42
                radius: 21
                color: lit ? panel.style.line : (tabMouse.containsMouse ? panel.style.raised : "transparent")
                border.width: 1
                border.color: panel.style.line

                Text {
                    id: tabText

                    anchors.centerIn: parent
                    text: modelData.label
                    color: parent.lit ? panel.style.strong : panel.style.text
                    font.family: panel.style.family
                    font.pixelSize: panel.style.body
                }

                MouseArea {
                    id: tabMouse

                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: panel.viewRequested(modelData.id === "now" && panel.card === null ? "tasks" : modelData.id)
                }
            }
        }

        Rectangle {
            implicitWidth: 42
            implicitHeight: 42
            radius: 21
            color: closeMouse.containsMouse ? panel.style.line : "transparent"

            Text {
                anchors.centerIn: parent
                text: "✕"
                color: panel.style.text
                font.pixelSize: 19
            }

            MouseArea {
                id: closeMouse

                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: panel.closeRequested()
            }
        }
    }

    // Now holds two things: the card shown big, and Tasks.
    Row {
        x: 136
        y: 80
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

                    text: subTab.modelData.label
                    color: subTab.lit ? panel.style.strong : (subMouse.containsMouse ? panel.style.text : panel.style.quiet)
                    font.family: panel.style.family
                    font.pixelSize: panel.style.body
                    font.weight: subTab.lit ? Font.DemiBold : Font.Normal
                }

                Rectangle {
                    anchors.bottom: parent.bottom
                    width: parent.width
                    height: 2
                    radius: 1
                    color: subTab.lit ? panel.style.strong : "transparent"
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

        x: 32
        y: 124
        width: parent.width - 64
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

        x: panel.nowSide
        y: 124
        width: parent.width - 2 * panel.nowSide
        height: parent.height - y - nowPage.foot
        visible: panel.view === "now"

        Column {
            id: nowText

            readonly property bool hasText: !!(panel.card?.title || panel.card?.big || (panel.card?.lines ?? []).length)

            // Over a list it keeps the card's usual width, so the lines wrap the same however
            // wide the list makes the card.
            width: panel.listing ? panel.base.w - 2 * panel.nowSide : parent.width
            spacing: 8
            visible: panel.card !== null

            DrawnTag {
                visible: panel.labelled && !!panel.card?.item?.id
                style: panel.style
                item: panel.card?.item ?? null
            }

            Text {
                width: parent.width
                text: (panel.card?.title ?? "").toUpperCase()
                visible: text.length > 0
                color: panel.style.quiet
                font.family: panel.style.family
                font.pixelSize: panel.style.body
                font.letterSpacing: 1
                wrapMode: Text.Wrap
            }

            Text {
                width: parent.width
                text: panel.card?.big ?? ""
                visible: text.length > 0
                color: panel.style.strong
                font.family: panel.style.family
                font.pixelSize: 68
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
                model: panel.spokenLines.length > 0 ? [] : (panel.card?.lines ?? [])

                Ruby {
                    required property string modelData

                    width: nowText.width
                    text: modelData
                    readings: panel.readings
                    color: panel.style.text
                    family: panel.style.family
                    size: 22
                    format: Text.AutoText
                }
            }
        }

        // A list, in columns, or code: it stands whole when the card has room, else it scrolls.
        Flickable {
            id: listView

            y: nowPage.below
            width: parent.width
            height: parent.height - y
            visible: panel.listing || panel.coding
            contentWidth: width
            contentHeight: panel.coding ? codeColumn.implicitHeight : listGrid.implicitHeight
            interactive: contentHeight > height
            clip: true
            boundsBehavior: Flickable.StopAtBounds

            WheelStep {
                id: listWheel

                flick: listView
            }

            Column {
                id: codeColumn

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
                        outputMost: Math.max(160, Math.min(480, (panel.room.h - panel.chrome - nowPage.below) * 0.45))
                    }
                }
            }

            ListGrid {
                id: listGrid

                style: panel.style
                sections: panel.listing ? panel.card.sections : []
                minColumns: Place.columnsIn(panel.base.w - 2 * panel.nowSide, listGrid.columnWidth, listGrid.columnGap)
                maxColumns: Place.columnsIn(panel.room.w - 2 * panel.nowSide, listGrid.columnWidth, listGrid.columnGap)
                baseHeight: panel.base.h - panel.chrome - nowPage.below
                roomHeight: panel.room.h - panel.chrome - nowPage.below
                onToggled: (section, item, done) => panel.itemToggled(section, item, done)
            }
        }

        // An HTML page fills what is left; the web view is drawn over this spot.
        Rectangle {
            id: pageArea

            readonly property bool wanted: panel.view === "now" && (panel.card?.page ?? "") !== ""

            y: nowPage.below
            width: parent.width
            height: parent.height - y
            visible: pageArea.wanted
            radius: 12
            color: panel.style.base
        }

        Text {
            anchors.centerIn: parent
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

        x: 32
        y: 104
        width: parent.width - 64
        height: parent.height - y - 20
        visible: panel.view === "history"
        active: panel.visible && panel.view === "history"
        expressive: panel.expressive
        onExpressiveToggled: on => panel.expressiveToggled(on)
        style: panel.style
        hubUrl: panel.hubUrl
        hubToken: panel.hubToken
        readings: panel.readings
    }

    // ---- Settings: a rail of sections and the one open ---------------------------------------
    Settings {
        id: settingsPage

        x: 32
        y: 104
        width: parent.width - 64
        height: parent.height - y - 20
        visible: panel.view === "settings"
        active: panel.visible && panel.view === "settings"
        style: panel.style
        earsUrl: panel.earsUrl
        hubUrl: panel.hubUrl
        hubToken: panel.hubToken
        facesDir: panel.facesDir
        followCursor: panel.followCursor
        labelled: panel.labelled
        mouthDelayMs: panel.mouthDelayMs
        hubLoad: panel.hubLoad
        page: panel.view === "settings" ? panel.page : ""
        pageAt: panel.pageAt
        onFollowChanged: on => panel.followChanged(on)
        onLabelToggled: on => panel.labelToggled(on)
        onTuneMouthRequested: panel.tuneMouthRequested()
    }
}
