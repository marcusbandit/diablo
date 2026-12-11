import QtQuick
import QtQuick.Layouts
import "place.js" as Place
import "tasks.js" as TaskRows

// The central card: Diablo opened up in the middle of the screen. Three pages: Now, a card he was
// asked to show big, and beside it Tasks, every task card the hub holds (Tasks.qml); History,
// everything said to him and everything he answered (History.qml, from the hub); and Settings, the few things worth changing about him, the voice setup among
// them. Settings talks to the ears' control panel (voice/ears_api.py) on this machine only.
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
    property string earsUrl: "http://127.0.0.1:8758"
    property string hubUrl: ""
    property string hubToken: ""
    // The task cards from busy.py, the feed the moons read too.
    property var tasks: []
    // The hub's last load snapshot, its last contact and recent outages, from busy.py (hub-load.json).
    property var hubLoad: null
    property real hubNow: Date.now() / 1000
    readonly property var hubSnap: panel.hubLoad?.snapshot ?? null
    readonly property var hubRows: {
        const snap = panel.hubSnap;
        if (!snap)
            return [];
        const hub = snap.hub ?? {}, box = snap.box ?? {};
        const size = mb => mb >= 1024 ? `${(mb / 1024).toFixed(1)} GB` : `${Math.round(mb)} MB`;
        const rows = [["Status", ({ calm: "Calm", busy: "Busy", overloaded: "Overloaded" })[snap.level] ?? snap.level, snap.level === "overloaded"],
            ["Running turns", hub.turns], ["Claude sessions", hub.sessions], ["Helper agents", hub.subagents],
            ["Watched threads", hub.watched_threads], ["MCP servers", hub.mcp],
            ["Diablo processes", hub.processes !== undefined ? `${hub.processes} using ${size(hub.memory_mb ?? 0)}` : undefined],
            ["All processes", hub.box_processes],
            ["CPU", box.load && box.cores ? `Load ${Number(box.load[0]).toFixed(1)} on ${box.cores} cores` : undefined],
            ["Memory", box.memory_available_mb != null && box.memory_total_mb != null ? `${size(box.memory_available_mb)} free of ${size(box.memory_total_mb)}` : undefined],
            ["Swap", box.swap_used_mb != null ? `${size(box.swap_used_mb)} used` : undefined],
            ["Restarts in 24 h", hub.restarts?.day]];
        return rows.filter(r => r[1] !== undefined && r[1] !== null).map(r => ({ label: r[0], value: String(r[1]), warn: r[2] === true }));
    }
    readonly property var hubOutages: (panel.hubLoad?.outages ?? []).slice().reverse()

    function span(seconds) {
        const s = Math.max(0, Math.round(seconds));
        if (s < 60)
            return `${s} s`;
        const m = Math.round(s / 60);
        return m < 60 ? `${m} min` : `${Math.round(m / 60)} h`;
    }

    function clockOf(seconds) {
        const d = new Date(seconds * 1000);
        const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
        return d.toDateString() === new Date().toDateString() ? hm : `${d.getDate()}/${d.getMonth() + 1} ${hm}`;
    }
    readonly property int waiting: TaskRows.waiting(panel.tasks)
    readonly property var words: ({
        waitingChip: "{n} waiting for you", nothingWaitingChip: "Nothing waiting", shownTab: "Shown", tasksTab: "Tasks", labelSwitch: "Label drawings and cards",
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
    property int mouthDelayMs: 0
    signal tuneMouthRequested

    color: Qt.rgba(0.06, 0.07, 0.08, 0.96)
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

    // The ears, read while Settings is open: the whole status each second, the meters faster.
    property var ears: null
    property var live: null
    property string earsError: ""
    // What went wrong with the last press under Your voice, shown beside its buttons for a while.
    property string voiceError: ""
    onVoiceErrorChanged: if (panel.voiceError !== "")
        voiceErrorShown.restart()

    Timer {
        id: voiceErrorShown

        interval: 8000
        onTriggered: panel.voiceError = ""
    }
    readonly property var session: panel.ears?.session ?? null
    readonly property var model: panel.ears?.model ?? null
    readonly property int liveWakes: (panel.ears?.live_wakes?.pos ?? 0) + (panel.ears?.live_wakes?.neg ?? 0)
    // Milim, the second name he wakes on: her own model and takes, trained the same way.
    readonly property var milim: panel.ears?.words?.milim ?? null
    readonly property var milimModel: panel.milim?.model ?? null

    function request(method: string, path: string, body: var, done: var) {
        const xhr = new XMLHttpRequest();
        xhr.onreadystatechange = () => {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            let reply = null;
            try {
                reply = JSON.parse(xhr.responseText);
            } catch (e) {}
            if (done)
                done(xhr.status, reply);
        };
        xhr.open(method, panel.earsUrl + path);
        if (method === "POST") {
            xhr.setRequestHeader("Content-Type", "application/json");
            xhr.setRequestHeader("X-Diablo-Ears", "1");
        }
        xhr.send(body ? JSON.stringify(body) : null);
    }

    function refresh() {
        panel.request("GET", "/v1/ears", null, (status, reply) => {
            if (status === 200 && reply) {
                panel.ears = reply;
                panel.earsError = "";
            } else {
                panel.earsError = status === 0 ? "The ears are not running on this computer." : `The ears answered ${status}.`;
            }
        });
    }

    // What he offers on his own (hub/proactive.py), read from and written to the hub.
    property var proactive: null

    function hub(method: string, path: string, body: var) {
        if (panel.hubUrl === "")
            return;
        const xhr = new XMLHttpRequest();
        xhr.onreadystatechange = () => {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            try {
                const reply = JSON.parse(xhr.responseText);
                if (xhr.status === 200 && reply)
                    panel.proactive = reply;
            } catch (e) {}
        };
        xhr.open(method, panel.hubUrl.replace(/\/$/, "") + path);
        xhr.setRequestHeader("X-Diablo-Token", panel.hubToken);
        if (method === "POST")
            xhr.setRequestHeader("Content-Type", "application/json");
        xhr.send(body ? JSON.stringify(body) : null);
    }

    Timer {
        interval: 10000
        repeat: true
        triggeredOnStart: true
        running: panel.visible && panel.view === "settings" && panel.hubUrl !== ""
        onTriggered: panel.hub("GET", "/v1/proactive", null)
    }

    function act(path: string, body: var, voice: bool) {
        panel.request("POST", path, body || {}, (status, reply) => {
            const error = status === 200 ? "" : reply?.error ?? (status === 0 ? "The ears are not running on this computer." : `That did not work (${status}).`);
            if (voice)
                panel.voiceError = error;
            else if (error !== "")
                panel.earsError = error;
            panel.refresh();
        });
    }

    Timer {
        interval: panel.session?.active ? 500 : 1500
        repeat: true
        triggeredOnStart: true
        running: panel.visible && panel.view === "settings"
        onTriggered: panel.refresh()
    }

    Timer {
        interval: 120
        repeat: true
        running: panel.visible && panel.view === "settings" && panel.ears !== null
        onTriggered: panel.request("GET", "/v1/ears/live", null, (status, reply) => {
            if (status === 200)
                panel.live = reply;
        })
    }

    function showPage() {
        if (panel.view !== "settings" || panel.page === "")
            return;
        const top = panel.page === "voice" ? voiceTitle.y : panel.page === "hub" ? hubTitle.y : 0;
        const target = Math.max(0, Math.min(top, settingsPage.contentHeight - settingsPage.height));
        if (Math.abs(target - settingsPage.contentY) < 1)
            return;
        pageGlide.stop();
        pageGlide.to = target;
        pageGlide.start();
    }

    // The page is found again while what is above and below it is still arriving from the ears.
    onPageAtChanged: {
        if (panel.pageAt <= 0)
            return;
        pageSettle.restart();
        pageHold.restart();
    }
    // Scrolling by hand ends it at once: no glide, nothing queued, no settling after.
    function letGo() {
        pageHold.stop();
        pageSettle.stop();
        pageGlide.stop();
    }
    Timer {
        id: pageSettle

        interval: 60
        onTriggered: panel.showPage()
    }

    Timer {
        id: pageHold

        interval: 2000
    }

    NumberAnimation {
        id: pageGlide

        target: settingsPage
        property: "contentY"
        duration: 220
        easing.type: Easing.OutCubic
    }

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
                lines: panel.spokenLines
                until: panel.card?.until ?? 0
                delay: panel.lipsyncDelay
                size: 30
                maxHeight: Math.max(200, nowPage.height - 160)
            }

            Repeater {
                model: panel.spokenLines.length > 0 ? [] : (panel.card?.lines ?? [])

                Text {
                    required property string modelData

                    width: nowText.width
                    text: modelData
                    color: panel.style.text
                    font.family: panel.style.family
                    font.pixelSize: 22
                    wrapMode: Text.Wrap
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
        style: panel.style
        hubUrl: panel.hubUrl
        hubToken: panel.hubToken
    }

    // ---- Settings ---------------------------------------------------------------------------
    Flickable {
        id: settingsPage

        x: 32
        y: 104
        width: parent.width - 64
        height: parent.height - y - 20
        visible: panel.view === "settings"
        contentHeight: settingsColumn.implicitHeight + 20
        onContentHeightChanged: if (pageHold.running) pageSettle.restart()
        onMovementStarted: panel.letGo()
        clip: true
        boundsBehavior: Flickable.StopAtBounds

        WheelStep {
            flick: settingsPage
            onBegan: panel.letGo()
        }

        Column {
            id: settingsColumn

            width: settingsPage.width
            spacing: 14

            SectionTitle { text: "On screen" }

            SwitchRow {
                label: "Follow the cursor"
                on: panel.followCursor
                onToggled: on => panel.followChanged(on)
            }

            SwitchRow {
                label: panel.words.labelSwitch
                on: panel.labelled
                onToggled: on => panel.labelToggled(on)
            }

            SectionTitle {
                text: "On his own"
                visible: panel.proactive !== null
            }

            SwitchRow {
                label: "Offer music when it is quiet"
                visible: panel.proactive !== null
                on: panel.proactive?.enabled ?? false
                onToggled: on => panel.hub("POST", "/v1/proactive", { enabled: on })
            }

            Item {
                width: settingsColumn.width
                implicitHeight: 50
                visible: panel.proactive?.enabled ?? false

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Quiet for"
                    color: panel.style.text
                    font.family: panel.style.family
                    font.pixelSize: panel.style.body + 1
                }

                Row {
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 8

                    Repeater {
                        model: panel.proactive?.choices ?? []

                        PillButton {
                            required property int modelData

                            text: `${modelData} min`
                            accent: modelData === (panel.proactive?.quiet_min ?? -1)
                            onClicked: panel.hub("POST", "/v1/proactive", { quiet_min: modelData })
                        }
                    }
                }
            }

            SwitchRow {
                label: "Announce new mail"
                visible: panel.proactive !== null
                on: panel.proactive?.mail?.enabled ?? false
                onToggled: on => panel.hub("POST", "/v1/proactive", { mail: on })
            }

            SwitchRow {
                label: "Speak aloud at the desk"
                visible: panel.proactive?.mail?.enabled ?? false
                on: panel.proactive?.mail?.spoken ?? false
                onToggled: on => panel.hub("POST", "/v1/proactive", { mail_spoken: on })
            }

            SwitchRow {
                label: "Ask if you have eaten"
                visible: panel.proactive !== null
                on: panel.proactive?.checkins?.meal ?? false
                onToggled: on => panel.hub("POST", "/v1/proactive", { checkins: { meal: on } })
            }

            SwitchRow {
                label: "Announce GitHub updates"
                visible: panel.proactive !== null
                on: panel.proactive?.checkins?.github ?? false
                onToggled: on => panel.hub("POST", "/v1/proactive", { checkins: { github: on } })
            }

            SwitchRow {
                label: "Speak up when T3 needs you"
                visible: panel.proactive !== null
                on: panel.proactive?.checkins?.t3 ?? false
                onToggled: on => panel.hub("POST", "/v1/proactive", { checkins: { t3: on } })
            }

            SwitchRow {
                label: "Ask about creatine"
                visible: panel.proactive !== null
                on: panel.proactive?.checkins?.creatine ?? false
                onToggled: on => panel.hub("POST", "/v1/proactive", { checkins: { creatine: on } })
            }

            SwitchRow {
                label: "Nudge you to sleep when you read late"
                visible: panel.proactive !== null
                on: panel.proactive?.bedtime?.reading ?? false
                onToggled: on => panel.hub("POST", "/v1/proactive", { bedtime: on })
            }

            SectionTitle { text: "His mouth" }

            Item {
                width: settingsColumn.width
                implicitHeight: 50

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width - tuneButton.width - 16
                    text: panel.mouthDelayMs === 0 ? "In step with his voice"
                        : `${Math.abs(panel.mouthDelayMs)} ms ${panel.mouthDelayMs > 0 ? "after" : "before"} his voice`
                    color: panel.style.strong
                    font.family: panel.style.family
                    font.pixelSize: panel.style.body + 1
                    elide: Text.ElideRight
                }

                PillButton {
                    id: tuneButton

                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Tune his mouth"
                    onClicked: panel.tuneMouthRequested()
                }
            }

            SectionTitle { text: "Ears" }

            Text {
                width: parent.width
                visible: panel.earsError !== ""
                text: panel.earsError
                color: panel.style.trouble
                font.family: panel.style.family
                font.pixelSize: panel.style.body
                wrapMode: Text.Wrap
            }

            SwitchRow {
                label: "Listening for his name"
                detail: !panel.ears ? "" : !panel.ears.listening ? "Not listening. Nothing reaches him by voice."
                    : panel.milim?.trained ? `Awake to "Diablo" and "Milim". He is ${panel.ears.state}.`
                    : `Awake to "Diablo". He is ${panel.ears.state}.`
                on: panel.ears?.listening ?? false
                enabled: panel.ears !== null
                onToggled: on => panel.act("/v1/ears/listen", { on: on }, false)
            }

            SwitchRow {
                label: "Turn other sound down while you talk to him"
                on: panel.ears?.duck?.on ?? true
                enabled: panel.ears !== null
                onToggled: on => panel.act("/v1/ears/duck", { on: on }, false)
            }

            Item {
                width: settingsColumn.width
                implicitHeight: 50
                visible: panel.ears?.duck?.on ?? false

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Down to"
                    color: panel.style.text
                    font.family: panel.style.family
                    font.pixelSize: panel.style.body + 1
                }

                Row {
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 8

                    Repeater {
                        model: panel.ears?.duck?.levels ?? []

                        PillButton {
                            required property int modelData

                            text: `${modelData}%`
                            accent: modelData === (panel.ears?.duck?.level ?? -1)
                            onClicked: panel.act("/v1/ears/duck", { level: modelData }, false)
                        }
                    }
                }
            }

            // The meters: the microphone, and how sure he is that he just heard his name.
            Meter {
                label: "Microphone"
                value: Math.min(1, Math.sqrt((panel.live?.mic ?? 0) * 12))
                hue: panel.style.listening
            }

            Meter {
                label: "Hears his name"
                value: Math.min(1, panel.live?.score ?? 0)
                mark: panel.ears?.live?.threshold ?? -1
                hue: panel.style.speaking
            }

            SectionTitle {
                id: voiceTitle

                text: "Your voice"
            }

            // How well he knows it, in plain words.
            Text {
                width: parent.width
                visible: !panel.session?.active
                text: !panel.ears ? ""
                    : !panel.ears.trained ? "He does not know your voice yet. Say his name a few dozen times to teach him."
                    : `He learned your voice from ${panel.model?.recordings ?? 0} recordings on ${(panel.model?.trained_at ?? "").slice(0, 10)}. `
                      + `He catches ${Math.round((panel.model?.held_out_recall_clean ?? 0) * 100)}% of your calls in a quiet room and `
                      + `${Math.round((panel.model?.held_out_recall_noisy ?? 0) * 100)}% over noise, and woke ${panel.model?.validation_fires ?? 0} times in `
                      + `${Math.round(panel.model?.validation_hours ?? 0)} hours of other sound.`
                      + (panel.liveWakes > 0 ? ` Since then he has kept ${panel.ears?.live_wakes?.pos ?? 0} of your calls and `
                         + `${panel.ears?.live_wakes?.neg ?? 0} misfires to learn from.` : "")
                color: panel.style.text
                font.family: panel.style.family
                font.pixelSize: panel.style.body + 1
                wrapMode: Text.Wrap
                lineHeight: 1.2
            }

            // A setup that is running: what he says, what to read, the takes so far.
            Rectangle {
                width: parent.width
                visible: !!panel.session
                implicitHeight: sessionColumn.implicitHeight + 32
                radius: 14
                color: panel.style.raised
                border.width: 1
                border.color: panel.session?.recording ? panel.style.speaking : panel.style.line

                Column {
                    id: sessionColumn

                    x: 16
                    y: 16
                    width: parent.width - 32
                    spacing: 10

                    Text {
                        width: parent.width
                        text: panel.session?.said || (panel.session?.stage === "learning" ? "Learning your voice." : "")
                        visible: text.length > 0
                        color: panel.style.strong
                        font.family: panel.style.family
                        font.pixelSize: 21
                        wrapMode: Text.Wrap
                    }

                    // One dot per name he has heard so far.
                    Flow {
                        width: parent.width
                        spacing: 5
                        visible: (panel.session?.takes ?? []).length > 0

                        Repeater {
                            model: panel.session?.takes ?? []

                            Rectangle {
                                required property var modelData

                                width: 12
                                height: 12
                                radius: 6
                                color: modelData.ok ? panel.style.speaking : panel.style.trouble
                            }
                        }
                    }

                    Text {
                        readonly property var takes: panel.session?.takes ?? []
                        readonly property int kept: takes.filter(t => t.ok).length

                        width: parent.width
                        visible: takes.length > 0
                        text: kept === takes.length ? `${takes.length} takes` : `${kept} of ${takes.length} takes kept`
                        color: panel.style.strong
                        font.family: panel.style.family
                        font.pixelSize: panel.style.body
                    }

                    // Every take left out, by number, with the reason in plain words.
                    Repeater {
                        model: (panel.session?.takes ?? []).map((t, i) => ({ take: t, number: i + 1 })).filter(row => !row.take.ok)

                        Text {
                            required property var modelData
                            readonly property var reasons: ({
                                short: "too short",
                                long: "too long",
                                cut_start: "cut off at the start",
                                cut_end: "cut off at the end"
                            })

                            width: parent.width
                            text: `Take ${modelData.number}: ${reasons[modelData.take.why] ?? "left out"}`
                            color: panel.style.trouble
                            font.family: panel.style.family
                            font.pixelSize: panel.style.body
                            wrapMode: Text.Wrap
                        }
                    }

                    Rectangle {
                        width: parent.width
                        height: 6
                        radius: 3
                        visible: panel.session?.stage === "learning"
                        color: panel.style.line

                        Rectangle {
                            width: parent.width * (panel.session?.progress ?? 0)
                            height: parent.height
                            radius: 3
                            color: panel.style.thinking

                            Behavior on width { NumberAnimation { duration: 400 } }
                        }
                    }

                    Text {
                        width: parent.width
                        visible: (panel.session?.error ?? "") !== ""
                        text: panel.session?.error ?? ""
                        color: panel.style.trouble
                        font.family: panel.style.family
                        font.pixelSize: panel.style.body
                        wrapMode: Text.Wrap
                    }
                }
            }

            Text {
                width: parent.width
                visible: panel.voiceError !== ""
                text: panel.voiceError
                color: panel.style.trouble
                font.family: panel.style.family
                font.pixelSize: panel.style.body
                wrapMode: Text.Wrap
            }

            Row {
                spacing: 8

                PillButton {
                    text: panel.ears?.trained ? "Teach him again" : "Teach him your voice"
                    accent: true
                    visible: !panel.session?.active
                    enabled: panel.ears !== null
                    onClicked: panel.act("/v1/ears/train", {}, true)
                }

                PillButton {
                    text: "Start over"
                    visible: !panel.session?.active && !!panel.ears?.trained
                    onClicked: panel.act("/v1/ears/train", { fresh: true }, true)
                }

                PillButton {
                    text: "Done"
                    accent: true
                    visible: !!panel.session?.active && panel.session?.stage === "names"
                    onClicked: panel.act("/v1/ears/train/done", {}, true)
                }

                PillButton {
                    text: "Stop the setup"
                    visible: !!panel.session?.active
                    onClicked: panel.act("/v1/ears/train/stop", {}, true)
                }
            }

            SectionTitle {
                id: milimTitle

                text: "Milim's name"
            }

            Text {
                width: parent.width
                visible: !panel.session?.active && !!panel.milim?.trained
                text: !panel.milim?.trained ? ""
                    : `She learned your voice from ${panel.milimModel?.recordings ?? 0} recordings on ${(panel.milimModel?.trained_at ?? "").slice(0, 10)}. `
                      + `She catches ${Math.round((panel.milimModel?.held_out_recall_clean ?? 0) * 100)}% of your calls in a quiet room and `
                      + `${Math.round((panel.milimModel?.held_out_recall_noisy ?? 0) * 100)}% over noise, and woke ${panel.milimModel?.validation_fires ?? 0} times in `
                      + `${Math.round(panel.milimModel?.validation_hours ?? 0)} hours of other sound.`
                color: panel.style.text
                font.family: panel.style.family
                font.pixelSize: panel.style.body + 1
                wrapMode: Text.Wrap
                lineHeight: 1.2
            }

            Row {
                spacing: 8
                visible: !panel.session?.active

                PillButton {
                    text: panel.milim?.trained ? "Teach her again" : "Teach her your voice"
                    accent: true
                    enabled: panel.ears !== null
                    onClicked: panel.act("/v1/ears/train", { word: "milim" }, true)
                }

                PillButton {
                    text: "Start over"
                    visible: !!panel.milim?.trained
                    onClicked: panel.act("/v1/ears/train", { fresh: true, word: "milim" }, true)
                }
            }

            SectionTitle {
                id: hubTitle

                text: "Hub status"
                visible: panel.hubLoad !== null
            }

            Text {
                width: parent.width
                visible: panel.hubLoad !== null && text !== ""
                text: panel.hubLoad?.line ?? ""
                color: panel.hubLoad?.down_since != null ? panel.style.trouble : panel.style.text
                font.family: panel.style.family
                font.pixelSize: panel.style.body + 1
                wrapMode: Text.Wrap
                lineHeight: 1.2
            }

            InfoRow {
                visible: panel.hubLoad !== null
                label: "Last contact"
                value: panel.hubLoad?.ok_at ? `${panel.span(panel.hubNow - panel.hubLoad.ok_at)} ago` : "Never"
                warn: panel.hubLoad?.down_since != null
            }

            Repeater {
                model: panel.hubRows

                InfoRow {
                    required property var modelData

                    label: modelData.label
                    value: modelData.value
                    warn: modelData.warn
                }
            }

            SectionTitle {
                text: "Recent outages"
                visible: panel.hubLoad !== null
            }

            InfoRow {
                visible: panel.hubLoad !== null && panel.hubOutages.length === 0
                label: "None"
                value: ""
            }

            Repeater {
                model: panel.hubLoad !== null ? panel.hubOutages : []

                InfoRow {
                    required property var modelData

                    label: panel.clockOf(modelData.from)
                    value: modelData.to == null ? "Still out" : `Out ${panel.span(modelData.to - modelData.from)}`
                    warn: modelData.to == null
                }
            }
        }
    }

    Timer {
        interval: 5000
        repeat: true
        triggeredOnStart: true
        running: panel.visible && panel.view === "settings"
        onTriggered: panel.hubNow = Date.now() / 1000
    }

    // ---- small parts ------------------------------------------------------------------------
    component InfoRow: Item {
        id: info

        property string label
        property string value
        property bool warn: false

        width: settingsColumn.width
        implicitHeight: 30

        Text {
            text: info.label
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            color: panel.style.strong
            font.family: panel.style.family
            font.pixelSize: panel.style.body + 1
        }

        Text {
            text: info.value
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            color: info.warn ? panel.style.trouble : panel.style.text
            font.family: panel.style.family
            font.pixelSize: panel.style.body + 1
        }
    }

    component SectionTitle: Text {
        topPadding: 6
        color: panel.style.quiet
        font.family: panel.style.family
        font.pixelSize: panel.style.caption
        font.letterSpacing: 1
        font.capitalization: Font.AllUppercase
    }

    component SwitchRow: Item {
        id: row

        property string label
        property string detail
        property bool on
        signal toggled(bool on)

        width: settingsColumn.width
        implicitHeight: Math.max(50, rowText.implicitHeight)
        opacity: row.enabled ? 1 : 0.5

        Column {
            id: rowText

            width: parent.width - 84
            anchors.verticalCenter: parent.verticalCenter
            spacing: 2

            Text {
                text: row.label
                color: panel.style.strong
                font.family: panel.style.family
                font.pixelSize: panel.style.body + 1
            }

            Text {
                width: parent.width
                text: row.detail
                visible: text.length > 0
                color: panel.style.quiet
                font.family: panel.style.family
                font.pixelSize: panel.style.caption + 1
                wrapMode: Text.Wrap
            }
        }

        Rectangle {
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            width: 56
            height: 32
            radius: 16
            color: row.on ? panel.style.speaking : panel.style.line

            Behavior on color { ColorAnimation { duration: 150 } }

            Rectangle {
                x: row.on ? parent.width - width - 3 : 3
                anchors.verticalCenter: parent.verticalCenter
                width: 26
                height: 26
                radius: 13
                color: panel.style.strong

                Behavior on x { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
            }

            MouseArea {
                anchors.fill: parent
                enabled: row.enabled
                cursorShape: Qt.PointingHandCursor
                onClicked: row.toggled(!row.on)
            }
        }
    }

    component Meter: Item {
        id: meter

        property string label
        property real value: 0
        property real mark: -1
        property color hue

        width: settingsColumn.width
        implicitHeight: 30

        Text {
            width: 200
            anchors.verticalCenter: parent.verticalCenter
            text: meter.label
            color: panel.style.text
            font.family: panel.style.family
            font.pixelSize: panel.style.body
        }

        Rectangle {
            id: track

            x: 210
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width - 210
            height: 10
            radius: 5
            color: panel.style.line

            Rectangle {
                width: track.width * Math.max(0, Math.min(1, meter.value))
                height: parent.height
                radius: 4
                color: meter.hue

                Behavior on width { NumberAnimation { duration: 110 } }
            }

            Rectangle {
                visible: meter.mark >= 0
                x: track.width * meter.mark - 1
                y: -5
                width: 2
                height: 20
                color: panel.style.strong
            }
        }
    }

    component PillButton: Rectangle {
        id: button

        property string text
        property bool accent: false
        signal clicked

        implicitWidth: buttonText.implicitWidth + 36
        implicitHeight: 44
        radius: 22
        opacity: button.enabled ? 1 : 0.5
        color: button.accent ? (buttonMouse.containsMouse ? Qt.lighter(panel.style.speaking, 1.1) : panel.style.speaking)
            : (buttonMouse.containsMouse ? panel.style.line : panel.style.raised)
        border.width: button.accent ? 0 : 1
        border.color: panel.style.line

        Text {
            id: buttonText

            anchors.centerIn: parent
            text: button.text
            color: button.accent ? panel.style.base : panel.style.text
            font.family: panel.style.family
            font.pixelSize: panel.style.body
            font.weight: button.accent ? Font.DemiBold : Font.Normal
        }

        MouseArea {
            id: buttonMouse

            anchors.fill: parent
            enabled: button.enabled
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: button.clicked()
        }
    }
}
