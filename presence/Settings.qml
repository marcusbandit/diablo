import QtQuick
import QtQuick.Shapes
import QtQuick.Effects
import "place.js" as Place

// Settings in the central card: a rail of sections on the left and the chosen one beside it,
// its settings in boxed groups. Your voice comes first: Diablo's name and Milim's, each in that
// persona's colour with how well it knows you, the voice setup, and the ears' own switches and
// meters. It talks to the ears' control panel (voice/ears_api.py) on this machine and to the hub
// for what they offer unprompted (/v1/proactive).
Item {
    id: settings

    required property var style
    property bool active: false
    property string earsUrl: "http://127.0.0.1:8758"
    property string hubUrl: ""
    property string hubToken: ""
    property string facesDir: ""
    property bool followCursor: true
    // Where the orb is docked while he does not follow the cursor: {x, y}, each 0 to 1 (place.js dockSpot).
    property var dockPlace: ({ x: 0, y: 1 })
    property bool labelled: false
    property bool textPanel: false
    property string textCorner: "top"
    property int mouthDelayMs: 0
    // The hub's last load snapshot, its last contact and recent outages, from busy.py (hub-load.json).
    property var hubLoad: null
    // A section asked for from outside (panel.json's page): "settings" and "voice" open Your
    // voice, "hub" the hub. pageAt is when it was asked, so asking twice opens it again.
    property string page: ""
    property real pageAt: 0
    property string section: "voice"
    signal followChanged(bool on)
    signal dockPicked(real x, real y)
    signal labelToggled(bool on)
    signal textPanelToggled(bool on)
    signal textCornerPicked(string corner)
    signal tuneMouthRequested

    readonly property var words: ({
        railVoice: "Your voice", railOwn: "Unprompted", railScreen: "On screen", railHub: "Hub status",
        listening: "Listen for their names", hearsName: "Hears a name", duck: "Lower other sound while you talk to them",
        inStep: "In step with the voice", offset: "{ms} ms {when} the voice", after: "after", before: "before", tuneMouth: "Tune the mouth",
        groupListening: "Listening", groupDuck: "Other sound", groupMusic: "Music", groupMail: "Mail",
        groupCheckins: "Check-ins", groupMouth: "Mouth", groupLoad: "Load", groupOutages: "Recent outages",
        statQuiet: "Quiet room", statNoise: "Over noise", statFalse: "False wakes in {hours} h", statRecordings: "Recordings",
        statKept: "Calls kept", learnedOn: "Learned {date}", notTaught: "Not taught yet",
        takesKept: "Kept {kept} of {total} takes", takesAll: "Kept all {total} takes", learning: "Learning your voice",
        noOutages: "None", lastContact: "Last contact", labelSwitch: "Label drawings and cards",
        groupActivation: "Activation recordings", groupTraining: "Training recordings", take: "Take {n}",
        groupStops: "Stopping him", stopWord: "“{word}”", stopLearned: "Learned, {n} heard", stopLearning: "Learning, {n} of {fewest}",
        stopTeach: "Teach him", stopTeachButton: "Start", stopForget: "What he learned", stopForgetButton: "Forget", stopForgetSure: "Yes, forget",
        noneYet: "None yet", showMore: "Show {n} more", deleteClip: "Delete",
        dockRow: "Dock position", dragged: "Dragged here",
        textPanel: "Keep replies at the top", textPlace: "Reply placement", textCorners: ["Left", "Middle", "Right"] })

    readonly property var sections: [
        { id: "voice", label: settings.words.railVoice, icon: settings.icons.mic },
        { id: "own", label: settings.words.railOwn, icon: settings.icons.bell },
        { id: "screen", label: settings.words.railScreen, icon: settings.icons.screen },
        { id: "hub", label: settings.words.railHub, icon: settings.icons.hub }]
    // Material Icons (Apache 2.0), on a 24 px grid.
    readonly property var icons: ({
        mic: "M12 14c1.66 0 2.99-1.34 2.99-3L15 5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3zm5.3-3c0 3-2.54 5.1-5.3 5.1S6.7 14 6.7 11H5c0 3.41 2.72 6.23 6 6.72V21h2v-3.28c3.28-.48 6-3.3 6-6.72h-1.7z",
        bell: "M12 22c1.1 0 2-.9 2-2h-4c0 1.1.89 2 2 2zm6-6v-5c0-3.07-1.64-5.64-4.5-6.32V4c0-.83-.67-1.5-1.5-1.5s-1.5.67-1.5 1.5v.68C7.63 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2z",
        screen: "M21 2H3c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h7v2H8v2h8v-2h-2v-2h7c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2zm0 14H3V4h18v12z",
        hub: "M20 13H4c-.55 0-1 .45-1 1v6c0 .55.45 1 1 1h16c.55 0 1-.45 1-1v-6c0-.55-.45-1-1-1zM7 19c-1.1 0-2-.9-2-2s.9-2 2-2 2 .9 2 2-.9 2-2 2zM20 3H4c-.55 0-1 .45-1 1v6c0 .55.45 1 1 1h16c.55 0 1-.45 1-1V4c0-.55-.45-1-1-1zM7 9c-1.1 0-2-.9-2-2s.9-2 2-2 2 .9 2 2-.9 2-2 2z" })

    // ---- what it reads ------------------------------------------------------------------------
    property var ears: null
    property var live: null
    property string earsError: ""
    // What went wrong with the last press under Your voice, shown beside its buttons for a while.
    property string voiceError: ""
    // Which name the failed press was for, so its error shows on that tile alone.
    property string voiceErrorWord: "diablo"
    property var proactive: null
    property real hubNow: Date.now() / 1000
    readonly property var session: settings.ears?.session ?? null
    readonly property bool training: !!settings.session?.active
    // Whose setup it is; the step for "stop" and "no" is Diablo's.
    readonly property string trainingWord: settings.session?.word === "milim" ? "milim" : "diablo"
    // How often each of his short words was heard, one row each; "nej" only once he has said it.
    readonly property var stopRows: Object.entries(settings.ears?.stops?.words ?? {}).filter(([word, n]) => n > 0 || word !== "nej").map(([word, n]) => ({ word: word, n: n }))
    // Each name's recordings from GET /v1/ears/clips: {diablo: {activation, training}, milim: ...}.
    property var clips: ({})
    // The recording playing back, "word/group/id", until it has had time to finish.
    property string playingClip: ""
    // Read again when the page opens or a name gains or loses a recording; the newest call's
    // stamp moves even when pruning holds the count still.
    readonly property string clipsStamp: !settings.active || settings.section !== "voice" ? ""
        : JSON.stringify(settings.wakeWords.map(w => [w.samples?.pos ?? 0, w.samples?.["live-pos"] ?? 0, w.newest ?? 0]))
    // Per name, the last listing asked for, so an older answer landing late is dropped.
    property var clipsAsked: ({})
    readonly property var wakeWords: [
        { word: "diablo", name: "Diablo", him: true, trained: !!settings.ears?.trained, model: settings.ears?.model ?? null, live: settings.ears?.live_wakes ?? null, samples: settings.ears?.words?.diablo?.samples ?? settings.ears?.samples ?? null, newest: settings.ears?.words?.diablo?.newest_call ?? 0 },
        { word: "milim", name: "Milim", him: false, trained: !!settings.ears?.words?.milim?.trained, model: settings.ears?.words?.milim?.model ?? null, live: settings.ears?.words?.milim?.live_wakes ?? null, samples: settings.ears?.words?.milim?.samples ?? null, newest: settings.ears?.words?.milim?.newest_call ?? 0 }]
    // A setup that ended: failed, stopped or done, with what it said, kept until the next one.
    readonly property bool ended: !!settings.session && !settings.training && ((settings.session?.error ?? "") !== "" || (settings.session?.said ?? "") !== "")
    readonly property bool hubDown: settings.hubLoad?.down_since != null
    readonly property var hubRows: {
        const snap = settings.hubLoad?.snapshot ?? null;
        if (!snap)
            return [];
        const hub = snap.hub ?? {};
        const box = snap.box ?? {};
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
    readonly property var hubOutages: (settings.hubLoad?.outages ?? []).slice().reverse()

    function span(seconds: real): string {
        const s = Math.max(0, Math.round(seconds));
        if (s < 60)
            return `${s} s`;
        const m = Math.round(s / 60);
        return m < 60 ? `${m} min` : `${Math.round(m / 60)} h`;
    }

    function clockOf(seconds: real): string {
        const d = new Date(seconds * 1000);
        const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
        return d.toDateString() === new Date().toDateString() ? hm : `${d.getDate()}/${d.getMonth() + 1} ${hm}`;
    }

    function dayOf(iso: string): string {
        const d = new Date(iso);
        return isNaN(d.getTime()) ? iso.slice(0, 10) : Qt.formatDate(d, "d MMM");
    }

    function percent(value: var): string {
        return `${Math.round((value ?? 0) * 100)}%`;
    }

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
        xhr.open(method, settings.earsUrl + path);
        if (method === "POST") {
            xhr.setRequestHeader("Content-Type", "application/json");
            xhr.setRequestHeader("X-Diablo-Ears", "1");
        }
        xhr.send(body ? JSON.stringify(body) : null);
    }

    function refresh() {
        settings.request("GET", "/v1/ears", null, (status, reply) => {
            if (status === 200 && reply) {
                settings.ears = reply;
                settings.earsError = "";
            } else {
                settings.earsError = status === 0 ? "The ears are not running on this computer." : `The ears answered ${status}.`;
            }
        });
    }

    function act(path: string, body: var, voice: bool) {
        if (voice)
            settings.voiceErrorWord = body?.word ?? settings.trainingWord;
        settings.request("POST", path, body || {}, (status, reply) => {
            const error = status === 200 ? "" : reply?.error ?? (status === 0 ? "The ears are not running on this computer." : `That did not work (${status}).`);
            if (voice)
                settings.voiceError = error;
            else if (error !== "")
                settings.earsError = error;
            settings.refresh();
        });
    }

    function loadClips() {
        for (const w of settings.wakeWords) {
            const asked = (settings.clipsAsked[w.word] ?? 0) + 1;
            settings.clipsAsked[w.word] = asked;
            settings.request("GET", `/v1/ears/clips?word=${w.word}`, null, (status, reply) => {
                if (status !== 200 || !reply || settings.clipsAsked[w.word] !== asked)
                    return;
                const next = Object.assign({}, settings.clips);
                next[reply.word] = { activation: reply.activation ?? [], training: reply.training ?? [] };
                settings.clips = next;
            });
        }
    }

    function playClip(word: string, group: string, id: string) {
        const key = `${word}/${group}/${id}`;
        settings.request("POST", "/v1/ears/play", { kind: group, word: word, id: id }, (status, reply) => {
            if (status !== 200) {
                settings.voiceErrorWord = word;
                settings.voiceError = reply?.error ?? `That did not work (${status}).`;
                return;
            }
            settings.playingClip = key;
            clipDone.interval = Math.max(500, (reply?.seconds ?? 2) * 1000 + 300);
            clipDone.restart();
        });
    }

    function deleteClip(word: string, group: string, id: string) {
        settings.request("POST", "/v1/ears/clips/delete", { word: word, group: group, id: id }, (status, reply) => {
            if (status !== 200 && status !== 404) {
                settings.voiceErrorWord = word;
                settings.voiceError = reply?.error ?? `That did not work (${status}).`;
            }
            settings.refresh();
            settings.loadClips();
        });
    }

    function hub(method: string, path: string, body: var) {
        if (settings.hubUrl === "")
            return;
        const xhr = new XMLHttpRequest();
        xhr.onreadystatechange = () => {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            try {
                const reply = JSON.parse(xhr.responseText);
                if (xhr.status === 200 && reply)
                    settings.proactive = reply;
            } catch (e) {}
        };
        xhr.open(method, settings.hubUrl.replace(/\/$/, "") + path);
        xhr.setRequestHeader("X-Diablo-Token", settings.hubToken);
        if (method === "POST")
            xhr.setRequestHeader("Content-Type", "application/json");
        xhr.send(body ? JSON.stringify(body) : null);
    }

    function proactiveSet(body: var) {
        settings.hub("POST", "/v1/proactive", body);
    }

    function showPage() {
        const to = ({ settings: "voice", voice: "voice", hub: "hub", own: "own", screen: "screen" })[settings.page];
        if (to)
            settings.open(to);
    }

    function open(id: string) {
        if (settings.section !== id) {
            settings.section = id;
            wheel.glide.stop();
            pane.cancelFlick();
            pane.contentY = 0;
            arrive.restart();
        }
    }

    // Tab and Shift+Tab move between sections; the arrows, the page keys, Home and End scroll the
    // open one with the wheel's own glide.
    function key(event: var) {
        const at = settings.sections.findIndex(s => s.id === settings.section);
        const page = pane.height * 0.9;
        const keys = { [Qt.Key_Up]: -wheel.notch, [Qt.Key_Down]: wheel.notch, [Qt.Key_PageUp]: -page, [Qt.Key_PageDown]: page };
        if (event.key === Qt.Key_Tab || event.key === Qt.Key_Backtab) {
            const next = (at + (event.key === Qt.Key_Tab ? 1 : settings.sections.length - 1)) % settings.sections.length;
            settings.open(settings.sections[next].id);
            event.accepted = true;
        } else if (event.key in keys) {
            wheel.scrollBy(keys[event.key]);
            event.accepted = true;
        } else if (event.key === Qt.Key_Home || event.key === Qt.Key_End) {
            wheel.scrollTo(event.key === Qt.Key_Home ? wheel.top : wheel.bottom);
            event.accepted = true;
        }
    }

    onPageAtChanged: settings.showPage()
    onPageChanged: settings.showPage()
    Component.onCompleted: settings.showPage()
    onVoiceErrorChanged: if (settings.voiceError !== "")
        voiceErrorShown.restart()
    onClipsStampChanged: if (settings.clipsStamp !== "" && settings.ears !== null)
        settings.loadClips()

    Timer {
        id: clipDone

        onTriggered: settings.playingClip = ""
    }

    Timer {
        id: voiceErrorShown

        interval: 8000
        onTriggered: settings.voiceError = ""
    }

    // The ears, read while Settings is open: the whole status each second, the meters faster.
    Timer {
        interval: settings.training ? 500 : 1500
        repeat: true
        triggeredOnStart: true
        running: settings.active
        onTriggered: settings.refresh()
    }

    Timer {
        interval: 120
        repeat: true
        running: settings.active && settings.ears !== null && settings.section === "voice"
        onTriggered: settings.request("GET", "/v1/ears/live", null, (status, reply) => {
            if (status === 200)
                settings.live = reply;
        })
    }

    Timer {
        interval: 10000
        repeat: true
        triggeredOnStart: true
        running: settings.active && settings.hubUrl !== ""
        onTriggered: settings.hub("GET", "/v1/proactive", null)
    }

    Timer {
        interval: 5000
        repeat: true
        triggeredOnStart: true
        running: settings.active && settings.section === "hub"
        onTriggered: settings.hubNow = Date.now() / 1000
    }

    // ---- the rail -----------------------------------------------------------------------------
    // Beside the open section, or over it two by two when there is little width.
    readonly property bool slim: settings.width < 720

    Flow {
        id: rail

        width: settings.slim ? settings.width : 232
        spacing: 4

        Repeater {
            model: settings.sections

            Rectangle {
                id: railItem

                required property var modelData
                readonly property bool lit: settings.section === modelData.id
                // A dot when something there wants a look: a setup running, the hub out of reach.
                readonly property color flag: modelData.id === "voice" && settings.training ? settings.style.listening
                    : modelData.id === "hub" && settings.hubDown ? settings.style.trouble
                    : modelData.id === "voice" && settings.earsError !== "" ? settings.style.trouble : "transparent"

                width: settings.slim ? (rail.width - 4) / 2 : rail.width
                height: 50
                radius: 10
                color: railItem.lit ? settings.style.raised : railMouse.containsMouse ? Qt.rgba(1, 1, 1, 0.03) : "transparent"
                border.width: railItem.lit ? 1 : 0
                border.color: settings.style.line

                Shape {
                    x: settings.slim ? 12 : 16
                    anchors.verticalCenter: parent.verticalCenter
                    width: 22
                    height: 22
                    preferredRendererType: Shape.CurveRenderer

                    ShapePath {
                        strokeWidth: -1
                        fillColor: railItem.lit ? settings.style.strong : settings.style.quiet
                        scale: Qt.size(22 / 24, 22 / 24)

                        PathSvg { path: railItem.modelData.icon }
                    }
                }

                Text {
                    x: settings.slim ? 44 : 52
                    anchors.verticalCenter: parent.verticalCenter
                    width: parent.width - x - (railItem.flag.a > 0 ? 34 : 10)
                    textFormat: Text.PlainText
                    text: railItem.modelData.label
                    color: railItem.lit ? settings.style.strong : railMouse.containsMouse ? settings.style.text : settings.style.quiet
                    font.family: settings.style.family
                    font.pixelSize: settings.style.body
                    font.weight: railItem.lit ? Font.DemiBold : Font.Normal
                    elide: Text.ElideRight
                }

                Rectangle {
                    anchors.right: parent.right
                    anchors.rightMargin: 16
                    anchors.verticalCenter: parent.verticalCenter
                    width: 8
                    height: 8
                    radius: 4
                    color: railItem.flag
                }

                MouseArea {
                    id: railMouse

                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: settings.open(railItem.modelData.id)
                }
            }
        }
    }

    // ---- the open section ---------------------------------------------------------------------
    Flickable {
        id: pane

        readonly property int gap: 20
        // Two groups side by side where the card is wide enough, else one under the other.
        readonly property bool wide: pane.width >= 820
        readonly property real half: pane.wide ? (pane.width - pane.gap) / 2 : pane.width

        x: settings.slim ? 0 : rail.width + 36
        y: settings.slim ? rail.height + 16 : 0
        width: parent.width - x
        height: parent.height - y
        contentWidth: width
        contentHeight: paneColumn.implicitHeight + 20
        clip: true
        boundsBehavior: Flickable.StopAtBounds

        WheelStep {
            id: wheel

            flick: pane
        }

        Column {
            id: paneColumn

            width: pane.width
            spacing: 28

            NumberAnimation on opacity {
                id: arrive

                from: 0.35
                to: 1
                duration: 160
                easing.type: Easing.OutCubic
            }

            // ---- Your voice ----
            ErrorLine {
                visible: settings.section === "voice" && settings.earsError !== ""
                text: settings.earsError
            }

            // His name and Milim's side by side; while a setup runs, that one name takes the row.
            Flow {
                width: pane.width
                visible: settings.section === "voice" && !settings.training
                spacing: pane.gap

                Repeater {
                    model: settings.wakeWords

                    WakeTile {
                        required property var modelData

                        width: pane.half
                        info: modelData
                    }
                }
            }

            SessionTile {
                visible: settings.section === "voice" && (settings.training || settings.ended)
                width: pane.width
            }

            // Under each name: the calls that woke it for real, then the takes from its setup.
            Flow {
                width: pane.width
                visible: settings.section === "voice" && settings.ears !== null
                spacing: pane.gap

                Repeater {
                    model: settings.wakeWords

                    Column {
                        id: clipColumn

                        required property var modelData

                        width: pane.half
                        spacing: 24

                        ClipGroup {
                            width: clipColumn.width
                            word: clipColumn.modelData.word
                            group: "activation"
                            title: settings.words.groupActivation
                        }

                        ClipGroup {
                            width: clipColumn.width
                            word: clipColumn.modelData.word
                            group: "training"
                            title: settings.words.groupTraining
                        }
                    }
                }
            }

            Flow {
                width: pane.width
                visible: settings.section === "voice"
                spacing: pane.gap

                Group {
                    width: pane.half
                    title: settings.words.groupListening

                    SwitchRow {
                        first: true
                        label: settings.words.listening
                        on: settings.ears?.listening ?? false
                        enabled: settings.ears !== null
                        onToggled: on => settings.act("/v1/ears/listen", { on: on }, false)
                    }

                    MeterRow {
                        label: "Microphone"
                        value: Math.min(1, Math.sqrt((settings.live?.mic ?? 0) * 12))
                        hue: settings.style.listening
                    }

                    MeterRow {
                        label: settings.words.hearsName
                        value: Math.min(1, settings.live?.score ?? 0)
                        mark: settings.ears?.live?.threshold ?? -1
                        hue: settings.style.speaking
                    }
                }

                Group {
                    width: pane.half
                    title: settings.words.groupDuck

                    SwitchRow {
                        first: true
                        label: settings.words.duck
                        on: settings.ears?.duck?.on ?? true
                        enabled: settings.ears !== null
                        onToggled: on => settings.act("/v1/ears/duck", { on: on }, false)
                    }

                    ChoiceRow {
                        visible: settings.ears?.duck?.on ?? false
                        label: "Down to"
                        choices: settings.ears?.duck?.levels ?? []
                        current: settings.ears?.duck?.level ?? -1
                        unit: "%"
                        onPicked: value => settings.act("/v1/ears/duck", { level: value }, false)
                    }
                }

                Group {
                    width: pane.half
                    visible: settings.stopRows.length > 0
                    title: settings.words.groupStops

                    Repeater {
                        model: settings.stopRows

                        ValueRow {
                            required property var modelData
                            required property int index

                            first: index === 0
                            label: settings.words.stopWord.replace("{word}", modelData.word)
                            value: modelData.n === 0 ? settings.words.noneYet : (modelData.n < settings.ears.stops.fewest ? settings.words.stopLearning : settings.words.stopLearned)
                                .replace("{n}", modelData.n).replace("{fewest}", settings.ears.stops.fewest)
                        }
                    }

                    ButtonRow {
                        label: settings.words.stopTeach
                        button: settings.words.stopTeachButton
                        enabled: !settings.training
                        onPressed: settings.act("/v1/ears/train", { word: "stops" }, true)
                    }

                    ButtonRow {
                        visible: settings.stopRows.some(row => row.n > 0)
                        label: settings.words.stopForget
                        button: settings.words.stopForgetButton
                        sure: settings.words.stopForgetSure
                        enabled: !settings.training
                        onPressed: settings.act("/v1/ears/stops/forget", {}, false)
                    }

                    Item {
                        visible: settings.voiceError !== "" && settings.voiceErrorWord === "stops"
                        width: parent.width
                        height: visible ? stopsError.implicitHeight + 24 : 0

                        ErrorLine {
                            id: stopsError

                            x: 20
                            width: parent.width - 40
                            text: settings.voiceError
                        }
                    }
                }
            }

            // ---- Unprompted ----
            Flow {
                width: pane.width
                visible: settings.section === "own" && settings.proactive !== null
                spacing: pane.gap

                Column {
                    width: pane.half
                    spacing: pane.gap + 8

                    Group {
                        width: parent.width
                        title: settings.words.groupMusic

                        SwitchRow {
                            first: true
                            label: "Offer music when it is quiet"
                            on: settings.proactive?.enabled ?? false
                            onToggled: on => settings.proactiveSet({ enabled: on })
                        }

                        ChoiceRow {
                            visible: settings.proactive?.enabled ?? false
                            label: "Quiet for"
                            choices: settings.proactive?.choices ?? []
                            current: settings.proactive?.quiet_min ?? -1
                            unit: " min"
                            onPicked: value => settings.proactiveSet({ quiet_min: value })
                        }
                    }

                    Group {
                        width: parent.width
                        title: settings.words.groupMail

                        SwitchRow {
                            first: true
                            label: "Announce new mail"
                            on: settings.proactive?.mail?.enabled ?? false
                            onToggled: on => settings.proactiveSet({ mail: on })
                        }

                        SwitchRow {
                            visible: settings.proactive?.mail?.enabled ?? false
                            label: "Speak aloud at the desk"
                            on: settings.proactive?.mail?.spoken ?? false
                            onToggled: on => settings.proactiveSet({ mail_spoken: on })
                        }
                    }
                }

                Group {
                    width: pane.half
                    title: settings.words.groupCheckins

                    SwitchRow {
                        first: true
                        label: "Ask if you have eaten"
                        on: settings.proactive?.checkins?.meal ?? false
                        onToggled: on => settings.proactiveSet({ checkins: { meal: on } })
                    }

                    SwitchRow {
                        label: "Announce GitHub updates"
                        on: settings.proactive?.checkins?.github ?? false
                        onToggled: on => settings.proactiveSet({ checkins: { github: on } })
                    }

                    SwitchRow {
                        label: "Announce failed builds"
                        on: settings.proactive?.checkins?.github_builds ?? false
                        onToggled: on => settings.proactiveSet({ checkins: { github_builds: on } })
                    }

                    SwitchRow {
                        label: "Speak up when T3 needs you"
                        on: settings.proactive?.checkins?.t3 ?? false
                        onToggled: on => settings.proactiveSet({ checkins: { t3: on } })
                    }

                    SwitchRow {
                        label: "Ask about open questions and tasks"
                        on: settings.proactive?.asks ?? false
                        onToggled: on => settings.proactiveSet({ asks: on })
                    }

                    SwitchRow {
                        label: "Ask about creatine"
                        on: settings.proactive?.checkins?.creatine ?? false
                        onToggled: on => settings.proactiveSet({ checkins: { creatine: on } })
                    }

                    SwitchRow {
                        label: "Nudge you to sleep when you read late"
                        on: settings.proactive?.bedtime?.reading ?? false
                        onToggled: on => settings.proactiveSet({ bedtime: on })
                    }
                }
            }

            ErrorLine {
                visible: settings.section === "own" && settings.proactive === null
                text: settings.hubUrl === "" ? "No hub to ask on this computer." : "The hub has not answered yet."
                color: settings.style.quiet
            }

            // ---- On screen ----
            Flow {
                width: pane.width
                visible: settings.section === "screen"
                spacing: pane.gap

                Group {
                    width: pane.half
                    title: settings.words.railScreen

                    SwitchRow {
                        first: true
                        label: "Follow the cursor"
                        on: settings.followCursor
                        onToggled: on => settings.followChanged(on)
                    }

                    DockRow {
                        visible: !settings.followCursor
                    }

                    SwitchRow {
                        label: settings.words.textPanel
                        on: settings.textPanel
                        onToggled: on => settings.textPanelToggled(on)
                    }

                    ChoiceRow {
                        readonly property var corners: ["top-left", "top", "top-right"]

                        visible: settings.textPanel
                        label: settings.words.textPlace
                        choices: [0, 1, 2]
                        names: settings.words.textCorners
                        current: corners.indexOf(settings.textCorner)
                        onPicked: at => settings.textCornerPicked(corners[at])
                    }

                    SwitchRow {
                        label: settings.words.labelSwitch
                        on: settings.labelled
                        onToggled: on => settings.labelToggled(on)
                    }
                }

                Group {
                    width: pane.half
                    title: settings.words.groupMouth

                    ButtonRow {
                        first: true
                        label: settings.mouthDelayMs === 0 ? settings.words.inStep
                            : settings.words.offset.replace("{ms}", Math.abs(settings.mouthDelayMs)).replace("{when}", settings.mouthDelayMs > 0 ? settings.words.after : settings.words.before)
                        button: settings.words.tuneMouth
                        onPressed: settings.tuneMouthRequested()
                    }
                }
            }

            // ---- Hub status ----
            // What the hub says about itself, with the dot in its state's colour.
            Rectangle {
                visible: settings.section === "hub"
                width: pane.width
                height: Math.max(76, hubLine.implicitHeight + (pane.wide ? 40 : contact.implicitHeight + 52))
                radius: 14
                color: settings.style.raised
                border.width: 1
                border.color: settings.hubDown ? settings.style.trouble : settings.style.line

                Rectangle {
                    id: hubDot

                    x: 22
                    y: pane.wide ? (parent.height - height) / 2 : hubLine.y + 8
                    width: 12
                    height: 12
                    radius: 6
                    color: settings.hubLoad === null ? settings.style.faint : settings.hubDown ? settings.style.trouble
                        : (settings.hubLoad?.snapshot?.level ?? "") === "overloaded" ? settings.style.thinking : settings.style.speaking
                }

                Text {
                    id: hubLine

                    x: 48
                    y: pane.wide ? (parent.height - height) / 2 : 20
                    width: parent.width - x - (pane.wide ? contact.implicitWidth + 44 : 22)
                    textFormat: Text.PlainText
                    text: settings.hubLoad === null ? "No word from the hub yet." : settings.hubLoad?.line || (settings.hubLoad?.ok_at ? "Reachable." : "No word from the hub yet.")
                    color: settings.style.strong
                    font.family: settings.style.family
                    font.pixelSize: settings.style.body + 2
                    font.weight: Font.DemiBold
                    wrapMode: Text.Wrap
                }

                Text {
                    id: contact

                    x: pane.wide ? parent.width - width - 22 : 48
                    y: pane.wide ? (parent.height - height) / 2 : hubLine.y + hubLine.height + 6
                    visible: settings.hubLoad !== null
                    textFormat: Text.PlainText
                    text: `${settings.words.lastContact} ${settings.hubLoad?.ok_at ? `${settings.span(settings.hubNow - settings.hubLoad.ok_at)} ago` : "never"}`
                    color: settings.hubDown ? settings.style.trouble : settings.style.quiet
                    font.family: settings.style.family
                    font.pixelSize: settings.style.body
                }
            }

            Group {
                visible: settings.section === "hub" && settings.hubRows.length > 0
                width: pane.width
                title: settings.words.groupLoad

                Grid {
                    columns: pane.wide ? 2 : 1
                    columnSpacing: 0

                    Repeater {
                        model: settings.hubRows

                        ValueRow {
                            required property var modelData
                            required property int index

                            width: pane.wide ? (pane.width - 2) / 2 : pane.width - 2
                            first: index < (pane.wide ? 2 : 1)
                            label: modelData.label
                            value: modelData.value
                            warn: modelData.warn
                        }
                    }
                }
            }

            Group {
                visible: settings.section === "hub" && settings.hubLoad !== null
                width: pane.half
                title: settings.words.groupOutages

                ValueRow {
                    first: true
                    visible: settings.hubOutages.length === 0
                    label: settings.words.noOutages
                    value: ""
                }

                Repeater {
                    model: settings.hubOutages

                    ValueRow {
                        required property var modelData
                        required property int index

                        first: index === 0
                        label: settings.clockOf(modelData.from)
                        value: modelData.to == null ? "Still out" : `Out ${settings.span(modelData.to - modelData.from)}`
                        warn: modelData.to == null
                    }
                }
            }
        }
    }

    // ---- parts ----------------------------------------------------------------------------------

    // A titled box of rows; each row after the first draws the line above it.
    component Group: Column {
        id: group

        property string title
        default property alias rows: box.data

        spacing: 10

        Text {
            x: 4
            textFormat: Text.PlainText
            text: group.title
            color: settings.style.quiet
            font.family: settings.style.family
            font.pixelSize: settings.style.caption + 1
            font.weight: Font.DemiBold
        }

        Rectangle {
            width: group.width
            height: box.implicitHeight
            radius: 14
            color: settings.style.raised
            border.width: 1
            border.color: settings.style.line
            clip: true

            Column {
                id: box

                width: parent.width
            }
        }
    }

    component RowBase: Item {
        id: base

        property bool first: false
        property bool hovered: false

        width: parent ? parent.width : 0

        Rectangle {
            anchors.fill: parent
            anchors.margins: 1
            radius: 13
            color: Qt.rgba(1, 1, 1, 0.025)
            visible: base.hovered && base.enabled
        }

        Rectangle {
            visible: !base.first
            x: 20
            width: parent.width - 40
            height: 1
            color: settings.style.line
        }
    }

    component SwitchRow: RowBase {
        id: row

        property string label
        property bool on
        signal toggled(bool on)

        implicitHeight: Math.max(62, rowLabel.implicitHeight + 28)
        height: implicitHeight
        hovered: rowMouse.containsMouse
        opacity: row.enabled ? 1 : 0.5

        Text {
            id: rowLabel

            x: 20
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width - x - 96
            textFormat: Text.PlainText
            text: row.label
            color: settings.style.strong
            font.family: settings.style.family
            font.pixelSize: settings.style.body
            wrapMode: Text.Wrap
        }

        Rectangle {
            anchors.right: parent.right
            anchors.rightMargin: 20
            anchors.verticalCenter: parent.verticalCenter
            width: 50
            height: 30
            radius: 15
            // Shared by both personas, so neither one's colour: on is the ramp's light end.
            color: row.on ? settings.style.text : settings.style.line

            Behavior on color { ColorAnimation { duration: 150 } }

            Rectangle {
                x: row.on ? parent.width - width - 4 : 4
                anchors.verticalCenter: parent.verticalCenter
                width: 22
                height: 22
                radius: 11
                color: row.on ? settings.style.base : settings.style.text

                Behavior on x { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
            }
        }

        // The whole row is the switch.
        MouseArea {
            id: rowMouse

            anchors.fill: parent
            enabled: row.enabled
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: row.toggled(!row.on)
        }
    }

    // The screen in miniature with a dot at each of the eight places he can dock at, and a ring where he sits when
    // he was dragged to somewhere between them.
    component DockRow: RowBase {
        id: dock

        readonly property var spots: [
            { id: "top-left", label: "Top left" }, { id: "top", label: "Top" }, { id: "top-right", label: "Top right" },
            { id: "left", label: "Left" }, { id: "right", label: "Right" },
            { id: "bottom-left", label: "Bottom left" }, { id: "bottom", label: "Bottom" }, { id: "bottom-right", label: "Bottom right" }]
        readonly property var places: Place.anchors()
        readonly property string at: Place.dockAnchor(settings.dockPlace)
        property string tip: ""

        implicitHeight: 112
        height: implicitHeight

        Text {
            x: 20
            anchors.verticalCenter: parent.verticalCenter
            textFormat: Text.PlainText
            text: settings.words.dockRow
            color: settings.style.text
            font.family: settings.style.family
            font.pixelSize: settings.style.body
        }

        Rectangle {
            id: miniature

            readonly property real pad: 14

            anchors.right: parent.right
            anchors.rightMargin: 20
            anchors.verticalCenter: parent.verticalCenter
            width: 140
            height: 84
            radius: 8
            color: settings.style.base
            border.width: 1
            border.color: settings.style.line

            Repeater {
                model: dock.places

                Rectangle {
                    id: spot

                    required property var modelData
                    readonly property bool lit: spot.modelData.name === dock.at

                    x: miniature.pad + spot.modelData.x * (miniature.width - 2 * miniature.pad) - width / 2
                    y: miniature.pad + spot.modelData.y * (miniature.height - 2 * miniature.pad) - height / 2
                    width: spot.lit ? 18 : 12
                    height: width
                    radius: width / 2
                    color: spot.lit ? settings.style.text : spotMouse.containsMouse ? settings.style.quiet : settings.style.line

                    Behavior on width { NumberAnimation { duration: 120 } }

                    MouseArea {
                        id: spotMouse

                        anchors.centerIn: parent
                        width: 28
                        height: 28
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: settings.dockPicked(spot.modelData.x, spot.modelData.y)
                        onContainsMouseChanged: dock.tip = containsMouse ? (dock.spots.find(k => k.id === spot.modelData.name)?.label ?? "") : ""
                    }
                }
            }

            Rectangle {
                id: between

                visible: dock.at === ""
                x: miniature.pad + settings.dockPlace.x * (miniature.width - 2 * miniature.pad) - width / 2
                y: miniature.pad + settings.dockPlace.y * (miniature.height - 2 * miniature.pad) - height / 2
                width: 18
                height: 18
                radius: 9
                color: "transparent"
                border.width: 2
                border.color: settings.style.text

                HoverHandler {
                    onHoveredChanged: dock.tip = hovered ? settings.words.dragged : ""
                }
            }
        }

        Tip {
            visible: dock.tip !== ""
            style: settings.style
            text: dock.tip
            z: 5
            anchors.right: miniature.left
            anchors.rightMargin: 12
            anchors.verticalCenter: miniature.verticalCenter
        }
    }

    component ChoiceRow: RowBase {
        id: choice

        property string label
        property var choices: []
        property var names: []
        property int current: -1
        property string unit
        signal picked(int value)

        implicitHeight: 62
        height: implicitHeight

        Text {
            x: 20
            anchors.verticalCenter: parent.verticalCenter
            textFormat: Text.PlainText
            text: choice.label
            color: settings.style.text
            font.family: settings.style.family
            font.pixelSize: settings.style.body
        }

        // One track, the picked one lifted out of it.
        Rectangle {
            anchors.right: parent.right
            anchors.rightMargin: 20
            anchors.verticalCenter: parent.verticalCenter
            width: segments.implicitWidth + 8
            height: 40
            radius: 10
            color: settings.style.base
            border.width: 1
            border.color: settings.style.line

            Row {
                id: segments

                x: 4
                anchors.verticalCenter: parent.verticalCenter

                Repeater {
                    model: choice.choices

                    Rectangle {
                        id: segment

                        required property int modelData
                        required property int index
                        readonly property bool lit: segment.modelData === choice.current

                        width: segmentText.implicitWidth + 26
                        height: 32
                        radius: 7
                        color: segment.lit ? settings.style.line : segmentMouse.containsMouse ? settings.style.raised : "transparent"

                        Text {
                            id: segmentText

                            anchors.centerIn: parent
                            textFormat: Text.PlainText
                            text: choice.names[segment.index] ?? `${segment.modelData}${choice.unit}`
                            color: segment.lit ? settings.style.strong : settings.style.quiet
                            font.family: settings.style.family
                            font.pixelSize: settings.style.body - 2
                            font.weight: segment.lit ? Font.DemiBold : Font.Normal
                        }

                        MouseArea {
                            id: segmentMouse

                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: choice.picked(segment.modelData)
                        }
                    }
                }
            }
        }
    }

    component ValueRow: RowBase {
        id: valueRow

        property string label
        property string value
        property bool warn: false

        implicitHeight: 52
        height: implicitHeight
        hovered: valueMouse.containsMouse

        Text {
            x: 20
            anchors.verticalCenter: parent.verticalCenter
            textFormat: Text.PlainText
            text: valueRow.label
            color: settings.style.text
            font.family: settings.style.family
            font.pixelSize: settings.style.body
        }

        Text {
            anchors.right: parent.right
            anchors.rightMargin: 20
            anchors.verticalCenter: parent.verticalCenter
            textFormat: Text.PlainText
            text: valueRow.value
            color: valueRow.warn ? settings.style.trouble : settings.style.strong
            font.family: settings.style.family
            font.pixelSize: settings.style.body
            font.weight: Font.DemiBold
        }

        MouseArea {
            id: valueMouse

            anchors.fill: parent
            hoverEnabled: true
        }
    }

    component ButtonRow: RowBase {
        id: buttonRow

        property string label
        property string button
        // What the button asks after the first press, for one that cannot be undone.
        property string sure: ""
        property bool armed: false
        signal pressed

        implicitHeight: 66
        height: implicitHeight

        Text {
            x: 20
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width - x - rowButton.width - 36
            textFormat: Text.PlainText
            text: buttonRow.label
            color: settings.style.strong
            font.family: settings.style.family
            font.pixelSize: settings.style.body
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
        }

        Button {
            id: rowButton

            anchors.right: parent.right
            anchors.rightMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            text: buttonRow.armed ? buttonRow.sure : buttonRow.button
            fill: buttonRow.armed ? settings.style.trouble : "transparent"
            onClicked: {
                if (buttonRow.sure === "" || buttonRow.armed)
                    buttonRow.pressed();
                buttonRow.armed = buttonRow.sure !== "" && !buttonRow.armed;
            }
        }

        Timer {
            running: buttonRow.armed
            interval: 4000
            onTriggered: buttonRow.armed = false
        }
    }

    // A live level: the label, a bar, and the mark he wakes at.
    component MeterRow: RowBase {
        id: meter

        property string label
        property real value: 0
        property real mark: -1
        property color hue

        implicitHeight: 52
        height: implicitHeight

        Text {
            id: meterLabel

            x: 20
            width: 150
            anchors.verticalCenter: parent.verticalCenter
            textFormat: Text.PlainText
            text: meter.label
            color: settings.style.text
            font.family: settings.style.family
            font.pixelSize: settings.style.body - 1
            elide: Text.ElideRight
        }

        Rectangle {
            id: track

            x: 180
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width - x - 20
            height: 8
            radius: 4
            color: settings.style.line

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
                height: 18
                radius: 1
                color: settings.style.strong
            }
        }
    }

    component Button: Rectangle {
        id: button

        property string text
        // A filled button takes this colour; transparent is the quiet outlined kind.
        property color fill: "transparent"
        readonly property bool filled: button.fill.a > 0
        signal clicked

        implicitWidth: buttonText.implicitWidth + 36
        implicitHeight: 42
        width: implicitWidth
        height: implicitHeight
        radius: 10
        opacity: button.enabled ? 1 : 0.5
        color: button.filled ? (buttonMouse.containsMouse ? Qt.lighter(button.fill, 1.08) : button.fill)
            : (buttonMouse.containsMouse ? settings.style.line : "transparent")
        border.width: button.filled ? 0 : 1
        border.color: settings.style.faint

        Text {
            id: buttonText

            anchors.centerIn: parent
            textFormat: Text.PlainText
            text: button.text
            color: button.filled ? settings.style.base : settings.style.strong
            font.family: settings.style.family
            font.pixelSize: settings.style.body - 1
            font.weight: Font.DemiBold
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

    component ErrorLine: Text {
        width: pane.width
        textFormat: Text.PlainText
        color: settings.style.trouble
        font.family: settings.style.family
        font.pixelSize: settings.style.body
        wrapMode: Text.Wrap
    }

    // A figure and what it counts.
    component Figure: Column {
        id: figure

        property string value
        property string label
        property bool warn: false

        spacing: 2

        Text {
            textFormat: Text.PlainText
            text: figure.value
            // Amber, not the trouble pink, which reads as Milim's own colour on her tile.
            color: figure.warn ? settings.style.warn : settings.style.strong
            font.family: settings.style.family
            font.pixelSize: 30
            font.weight: Font.DemiBold
        }

        Text {
            width: figure.width
            textFormat: Text.PlainText
            text: figure.label
            wrapMode: Text.Wrap
            color: settings.style.quiet
            font.family: settings.style.family
            font.pixelSize: settings.style.caption
        }
    }

    // His face on its disc, as the orb draws it, with the horns in a persona's colour.
    component Avatar: Item {
        id: avatar

        property color hue

        width: 60
        height: 60

        Rectangle {
            anchors.centerIn: parent
            width: 52
            height: 52
            radius: 26
            color: Qt.rgba(0.06, 0.07, 0.08, 0.94)
            border.width: 1
            border.color: Qt.rgba(avatar.hue.r, avatar.hue.g, avatar.hue.b, 0.45)
        }

        Image {
            anchors.centerIn: parent
            width: 88
            height: 88
            source: settings.facesDir !== "" ? `file://${settings.facesDir}/resting/1.png` : ""
            sourceSize: Qt.size(160, 160)
            fillMode: Image.PreserveAspectFit
            smooth: true
            mipmap: true
            layer.enabled: true
            layer.effect: MultiEffect {
                colorization: 1.0
                colorizationColor: Qt.lighter(settings.style.asleep, 1.7)
            }
        }

        Image {
            anchors.centerIn: parent
            width: 88
            height: 88
            source: settings.facesDir !== "" ? `file://${settings.facesDir}/horns/1.png` : ""
            sourceSize: Qt.size(160, 160)
            fillMode: Image.PreserveAspectFit
            smooth: true
            mipmap: true
            layer.enabled: true
            layer.effect: MultiEffect {
                colorization: 1.0
                colorizationColor: Qt.lighter(avatar.hue, 1.1)
            }
        }
    }

    // One name he wakes on: who it is, how well it knows you, and the buttons that teach it.
    component WakeTile: Rectangle {
        id: tile

        property var info
        readonly property color hue: settings.style.speakerColor(tile.info.word)
        readonly property var model: tile.info.model
        readonly property int kept: tile.info.live?.pos ?? 0

        height: tileColumn.implicitHeight + 44
        radius: 14
        color: settings.style.shade(settings.style.raised, tile.info.word, 0.06)
        border.width: 1
        border.color: settings.style.shade(settings.style.line, tile.info.word, 0.45)

        Column {
            id: tileColumn

            x: 24
            y: 22
            width: parent.width - 48
            spacing: 20

            Row {
                spacing: 16

                Avatar { hue: tile.hue }

                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 2

                    Text {
                        textFormat: Text.PlainText
                        text: tile.info.name
                        color: tile.hue
                        font.family: settings.style.family
                        font.pixelSize: 30
                        font.weight: Font.DemiBold
                    }

                    Text {
                        textFormat: Text.PlainText
                        text: tile.info.trained ? settings.words.learnedOn.replace("{date}", settings.dayOf(tile.model?.trained_at ?? ""))
                            : settings.words.notTaught
                        color: settings.style.quiet
                        font.family: settings.style.family
                        font.pixelSize: settings.style.body - 1
                    }
                }
            }

            // How well it knows you: three to a line, each in its own column.
            Grid {
                id: figures

                readonly property real cell: (width - 2 * columnSpacing) / 3

                width: parent.width
                columns: 3
                columnSpacing: 16
                rowSpacing: 18
                visible: tile.info.trained

                Figure {
                    width: figures.cell
                    value: settings.percent(tile.model?.held_out_recall_clean)
                    label: settings.words.statQuiet
                }

                Figure {
                    width: figures.cell
                    value: settings.percent(tile.model?.held_out_recall_noisy)
                    label: settings.words.statNoise
                }

                Figure {
                    width: figures.cell
                    value: String(tile.model?.validation_fires ?? 0)
                    label: settings.words.statFalse.replace("{hours} ", `${Math.round(tile.model?.validation_hours ?? 0)}\u00a0`)
                    warn: (tile.model?.validation_fires ?? 0) > 0
                }

                Figure {
                    width: figures.cell
                    value: String(tile.model?.recordings ?? 0)
                    label: settings.words.statRecordings
                }

                Figure {
                    width: figures.cell
                    visible: tile.kept > 0
                    value: String(tile.kept)
                    label: settings.words.statKept
                }
            }

            ErrorLine {
                width: parent.width
                visible: settings.voiceError !== "" && !settings.training && settings.voiceErrorWord === tile.info.word
                text: settings.voiceError
            }

            Row {
                spacing: 10

                Button {
                    text: tile.info.trained ? (tile.info.him ? "Teach him again" : "Teach her again") : (tile.info.him ? "Teach him your voice" : "Teach her your voice")
                    fill: tile.hue
                    enabled: settings.ears !== null
                    onClicked: settings.act("/v1/ears/train", tile.info.him ? {} : { word: tile.info.word }, true)
                }

                Button {
                    text: "Start over"
                    visible: tile.info.trained
                    onClicked: settings.act("/v1/ears/train", tile.info.him ? { fresh: true } : { fresh: true, word: tile.info.word }, true)
                }
            }
        }
    }

    // One name's recordings of one kind: how many, the newest few, and each one to hear or delete.
    component ClipGroup: Column {
        id: clipGroup

        property string word
        property string group
        property string title
        property int shown: 4
        readonly property var rows: settings.clips[clipGroup.word]?.[clipGroup.group] ?? []
        readonly property color hue: settings.style.speakerColor(clipGroup.word)

        spacing: 10

        Item {
            width: clipGroup.width
            height: groupTitle.implicitHeight

            Text {
                id: groupTitle

                x: 4
                width: parent.width - groupCount.implicitWidth - 16
                textFormat: Text.PlainText
                text: clipGroup.title
                color: settings.style.quiet
                font.family: settings.style.family
                font.pixelSize: settings.style.caption + 1
                font.weight: Font.DemiBold
                wrapMode: Text.Wrap
            }

            Text {
                id: groupCount

                anchors.right: parent.right
                anchors.rightMargin: 4
                textFormat: Text.PlainText
                text: String(clipGroup.rows.length)
                color: clipGroup.hue
                font.family: settings.style.family
                font.pixelSize: settings.style.caption + 1
                font.weight: Font.DemiBold
            }
        }

        Rectangle {
            width: clipGroup.width
            height: clipBox.implicitHeight
            radius: 14
            color: settings.style.shade(settings.style.raised, clipGroup.word, 0.04)
            border.width: 1
            border.color: settings.style.shade(settings.style.line, clipGroup.word, 0.3)
            clip: true

            Column {
                id: clipBox

                width: parent.width

                Text {
                    visible: clipGroup.rows.length === 0
                    x: 20
                    height: 58
                    verticalAlignment: Text.AlignVCenter
                    textFormat: Text.PlainText
                    text: settings.words.noneYet
                    color: settings.style.quiet
                    font.family: settings.style.family
                    font.pixelSize: settings.style.body - 1
                }

                Repeater {
                    model: clipGroup.rows.slice(0, clipGroup.shown)

                    ClipRow {
                        required property var modelData
                        required property int index

                        first: index === 0
                        info: modelData
                        word: clipGroup.word
                        group: clipGroup.group
                        hue: clipGroup.hue
                    }
                }

                RowBase {
                    id: moreRow

                    readonly property int hidden: clipGroup.rows.length - clipGroup.shown

                    visible: moreRow.hidden > 0
                    height: 50
                    hovered: moreMouse.containsMouse

                    Text {
                        anchors.centerIn: parent
                        textFormat: Text.PlainText
                        text: settings.words.showMore.replace("{n}", Math.min(24, moreRow.hidden))
                        color: moreMouse.containsMouse ? settings.style.strong : settings.style.text
                        font.family: settings.style.family
                        font.pixelSize: settings.style.body - 2
                        font.weight: Font.DemiBold
                    }

                    MouseArea {
                        id: moreMouse

                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: clipGroup.shown += 24
                    }
                }
            }
        }
    }

    // One recording: when it was, how sure the wake was, play, and delete on a second press.
    component ClipRow: RowBase {
        id: clipRow

        property var info
        property string word
        property string group
        property color hue
        property bool armed: false
        readonly property string key: `${clipRow.word}/${clipRow.group}/${clipRow.info.id}`
        readonly property bool playing: settings.playingClip === clipRow.key

        height: 58
        hovered: clipMouse.containsMouse || playMouse.containsMouse || binMouse.containsMouse
        onHoveredChanged: if (!clipRow.hovered)
            clipRow.armed = false

        MouseArea {
            id: clipMouse

            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.NoButton
        }

        Rectangle {
            id: playButton

            x: 14
            anchors.verticalCenter: parent.verticalCenter
            width: 34
            height: 34
            radius: 17
            color: clipRow.playing ? clipRow.hue : playMouse.containsMouse ? settings.style.line : "transparent"
            border.width: clipRow.playing ? 0 : 1
            border.color: playMouse.containsMouse ? clipRow.hue : settings.style.faint

            Shape {
                anchors.centerIn: parent
                width: 20
                height: 20
                preferredRendererType: Shape.CurveRenderer

                ShapePath {
                    strokeWidth: -1
                    fillColor: clipRow.playing ? settings.style.base : settings.style.strong
                    scale: Qt.size(20 / 24, 20 / 24)

                    PathSvg { path: clipRow.playing ? "M3 9v6h4l5 5V4L7 9H3zm13.5 3c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02z" : "M8 5v14l11-7z" }
                }
            }

            MouseArea {
                id: playMouse

                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: settings.playClip(clipRow.word, clipRow.group, clipRow.info.id)
            }
        }

        Text {
            id: clipWhen

            x: 64
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width - x - clipScore.implicitWidth - bin.width - 52
            textFormat: Text.PlainText
            text: clipRow.group === "training" ? settings.words.take.replace("{n}", clipRow.info.take ?? Number(clipRow.info.id) + 1)
                : settings.clockOf(clipRow.info.at ?? 0)
            color: clipRow.playing ? clipRow.hue : settings.style.strong
            font.family: settings.style.family
            font.pixelSize: settings.style.body - 1
            elide: Text.ElideRight
        }

        Text {
            id: clipScore

            anchors.right: bin.left
            anchors.rightMargin: 16
            anchors.verticalCenter: parent.verticalCenter
            textFormat: Text.PlainText
            text: clipRow.info.score != null ? Number(clipRow.info.score).toFixed(2) : ""
            color: settings.style.quiet
            font.family: settings.style.family
            font.pixelSize: settings.style.body - 2
            font.features: { "tnum": 1 }
        }

        Rectangle {
            id: bin

            anchors.right: parent.right
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            width: clipRow.armed ? binText.implicitWidth + 28 : 34
            height: 34
            radius: 17
            color: clipRow.armed ? settings.style.trouble : binMouse.containsMouse ? settings.style.line : "transparent"

            Behavior on width { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }

            Shape {
                visible: !clipRow.armed
                anchors.centerIn: parent
                width: 18
                height: 18
                preferredRendererType: Shape.CurveRenderer

                ShapePath {
                    strokeWidth: -1
                    fillColor: binMouse.containsMouse ? settings.style.trouble : settings.style.quiet
                    scale: Qt.size(18 / 24, 18 / 24)

                    PathSvg { path: "M6 19c0 1.1.9 2 2 2h8c1.1 0 2-.9 2-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z" }
                }
            }

            Text {
                id: binText

                visible: clipRow.armed
                anchors.centerIn: parent
                textFormat: Text.PlainText
                text: settings.words.deleteClip
                color: settings.style.base
                font.family: settings.style.family
                font.pixelSize: settings.style.body - 3
                font.weight: Font.DemiBold
            }

            MouseArea {
                id: binMouse

                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: {
                    if (clipRow.armed)
                        settings.deleteClip(clipRow.word, clipRow.group, clipRow.info.id);
                    clipRow.armed = !clipRow.armed;
                }
            }
        }
    }

    // A setup that is running: what he says, the takes so far, and the way to finish or stop.
    component SessionTile: Rectangle {
        id: run

        readonly property var takes: settings.session?.takes ?? []
        readonly property int kept: run.takes.filter(t => t.ok).length
        readonly property color hue: settings.style.speakerColor(settings.trainingWord === "milim" ? "milim" : "diablo")
        readonly property var reasons: ({ short: "too short", long: "too long", cut_start: "cut off at the start", cut_end: "cut off at the end" })

        height: runColumn.implicitHeight + 48
        radius: 14
        color: settings.style.shade(settings.style.raised, settings.trainingWord, 0.06)
        border.width: 1
        border.color: settings.session?.recording ? run.hue : settings.style.shade(settings.style.line, settings.trainingWord, 0.45)

        Column {
            id: runColumn

            x: 24
            y: 24
            width: parent.width - 48
            spacing: 18

            Item {
                width: parent.width
                height: 60

                Row {
                    spacing: 16

                    Avatar { hue: run.hue }

                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        textFormat: Text.PlainText
                        text: settings.trainingWord === "milim" ? "Milim" : "Diablo"
                        color: run.hue
                        font.family: settings.style.family
                        font.pixelSize: 30
                        font.weight: Font.DemiBold
                    }
                }

                Text {
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    visible: run.takes.length > 0
                    textFormat: Text.PlainText
                    text: run.kept === run.takes.length ? settings.words.takesAll.replace("{total}", run.takes.length)
                        : settings.words.takesKept.replace("{kept}", run.kept).replace("{total}", run.takes.length)
                    color: settings.style.text
                    font.family: settings.style.family
                    font.pixelSize: settings.style.body
                }
            }

            Text {
                width: parent.width
                textFormat: Text.PlainText
                text: settings.session?.said || (settings.session?.stage === "learning" ? settings.words.learning : "")
                visible: text.length > 0
                color: settings.style.strong
                font.family: settings.style.family
                font.pixelSize: 24
                wrapMode: Text.Wrap
                lineHeight: 1.15
            }

            // One dot per name heard so far.
            Flow {
                width: parent.width
                spacing: 6
                visible: run.takes.length > 0

                Repeater {
                    model: run.takes

                    Rectangle {
                        required property var modelData

                        width: 14
                        height: 14
                        radius: 7
                        color: modelData.ok ? run.hue : settings.style.trouble
                    }
                }
            }

            // Every take left out, by number, with the reason in plain words.
            Flow {
                width: parent.width
                spacing: 18
                visible: run.takes.some(t => !t.ok)

                Repeater {
                    model: run.takes.map((t, i) => ({ take: t, number: i + 1 })).filter(r => !r.take.ok)

                    Text {
                        required property var modelData

                        textFormat: Text.PlainText
                        text: `Take ${modelData.number}: ${run.reasons[modelData.take.why] ?? "left out"}`
                        color: settings.style.trouble
                        font.family: settings.style.family
                        font.pixelSize: settings.style.body - 1
                    }
                }
            }

            Rectangle {
                width: parent.width
                height: 6
                radius: 3
                visible: settings.session?.stage === "learning"
                color: settings.style.line

                Rectangle {
                    width: parent.width * (settings.session?.progress ?? 0)
                    height: parent.height
                    radius: 3
                    color: run.hue

                    Behavior on width { NumberAnimation { duration: 400 } }
                }
            }

            ErrorLine {
                width: parent.width
                visible: (settings.session?.error ?? "") !== "" || settings.voiceError !== ""
                text: settings.session?.error || settings.voiceError
            }

            Row {
                spacing: 10

                Button {
                    text: "Done"
                    fill: run.hue
                    visible: settings.session?.stage === "names"
                    onClicked: settings.act("/v1/ears/train/done", {}, true)
                }

                Button {
                    text: "Stop the setup"
                    visible: settings.training
                    onClicked: settings.act("/v1/ears/train/stop", {}, true)
                }
            }
        }
    }
}
