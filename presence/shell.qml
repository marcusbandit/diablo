//@ pragma AppId com.marcusrosado.diablo.card
// Diablo on the screen: an orb that shows what he is doing, and cards for what he answers.
// A card grows out of the orb (presence/place.js works out where): the orb is up whenever a card
// is, and the two are locked to the cursor, moved with it every tick at a fixed offset, with no
// glide. Holding Control (keys.py) keeps them where they are while the pointer moves on, so a
// card can be read up close and clicked; letting go puts them back beside it. Only then does a
// card take the pointer: otherwise every click and hover passes through to what is under it.
// Asleep he is gone: no orb, nothing polls the cursor. Waking brings him up beside the cursor, and
// he follows it from monitor to monitor while Marcus is talking to him (listening, thinking,
// speaking, a voice loop, dictation) or a turn of his runs, then lingers there, sleepy, for
// lingerMs after the last of those before he fades out. The setting "follow the cursor" off docks
// him instead: he, his words and his cards stay in one chosen spot (place.js dockSpot, dragged or picked in
// Settings, kept in presence-settings.json) and open toward the middle of the screen.
// He steps aside when the pointer rests (restMs): over a fullscreen window, a video whose player
// hid the pointer, he fades away; over anything else he glides to the bottom right corner. The
// pointer moving brings him back beside it. Never while Marcus needs him: talking to him, a card
// or the central card up, or a passing moment.
// Its own Quickshell instance, so a crash here never touches banditshell:
//     qs -p ~/Projects/diablo/presence      (diablo-presence.service runs this)
// Quickshell reloads these files on save, so Diablo changes his own look by editing them.
//
// It reads two files the ears write:
//     ~/.local/state/diablo/ears.json      his state: asleep, listening, thinking, speaking...
//     ~/.local/state/diablo/presence.json  {"cards": [{id, kind, title, big, lines, at, ttl}]}
// and the hub's running turns, which busy.py next to this file follows on /v1/busy and
// /v1/events. While any turn runs, typed, spoken, from Telegram or a watcher, a smaller orb sits
// by the cursor with what he is doing in a word or two, until the hub says the turn is over.
import QtQuick
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import Quickshell.Wayland
import "place.js" as Place
import "busy.js" as Busy
import "faceuse.js" as FaceUse
import "captions.js" as Cap
import "roll.js" as Rolling
import "prefs.js" as Prefs
import "desk.js" as Desk

ShellRoot {
    id: root

    readonly property string stateDir: (Quickshell.env("XDG_STATE_HOME") || `${Quickshell.env("HOME")}/.local/state`) + "/diablo"
    property var ears: ({ state: "asleep" })
    property var mouthTrack: ({ start: 0, duration: 0, cues: [] })
    // How far his mouth runs behind his voice, tuned by eye in presence/tuner.qml.
    readonly property string configDir: (Quickshell.env("XDG_CONFIG_HOME") || `${Quickshell.env("HOME")}/.config`) + "/diablo"
    property int mouthDelayMs: 0
    // The hub, for History in the central card: busy.py prints the hub_url and hub_token it reads
    // from config.toml. DIABLO_HUB_URL and DIABLO_HUB_TOKEN stand in for them on a test run.
    property string hubUrl: Quickshell.env("DIABLO_HUB_URL") ?? ""
    property string hubToken: Quickshell.env("DIABLO_HUB_TOKEN") ?? ""
    property var cards: []
    property real now: Date.now() / 1000
    property var dismissed: ({})
    property var unsent: ({})
    // A feeling after something he did, shown for a moment on his face.
    property string moment: ""

    // The setting: false keeps the orb in the bottom right corner of the cursor's monitor.
    // Settings in the central card flip it; it is kept in presence-settings.json.
    property bool followCursor: true

    // Docked is following off: the orb, his face, his words and his cards stay in one spot and never move with the
    // cursor. dockPlace is {screen, x, y} (prefs.js dock; x and y 0 to 1 across the room his orb has, place.js
    // dockSpot), null for the home corner. The assistants change it through the hub (on_screen place), which
    // says so in onscreen.json; dockAt is the hub's stamp of the last change taken in or sent.
    readonly property bool dockMode: !root.followCursor
    property var dockPlace: null
    property real dockAt: 0
    property var hubDock: null
    readonly property var dockHere: root.dockPlace ?? Place.dockHome()
    readonly property var dockScreen: root.dockPlace?.screen ? root.screenNamed(root.dockPlace.screen) : null
    // What other layers reserve on the monitor he is docked on, from Hyprland: [left, top, right, bottom].
    readonly property var dockInset: {
        const got = Hyprland.monitorFor(follow.screen)?.lastIpcObject?.reserved;
        return Array.isArray(got) && got.length >= 4 ? { left: got[0], top: got[1], right: got[2], bottom: got[3] } : { left: 0, top: 0, right: 0, bottom: 0 };
    }

    TextPlace {
        id: textPlace

        stateDir: root.stateDir
        hubUrl: root.hubUrl
        hubToken: root.hubToken
    }

    readonly property bool housed: textPlace.fixed && !root.floating
    readonly property bool cardsBeside: root.cardsUp && !root.housed
    onHousedChanged: {
        root.seatCards();
        Qt.callLater(root.seatCards);
        cards.pop();
    }

    function seatCards() {
        if (root.faceless && !root.housed && root.planted) {
            root.planted = root.cursor;
            follow.snap();
        }
        cards.x = cards.spot.x;
        cards.faceY = cards.spotY;
        cards.refresh();
        if (!root.floating)
            follow.pin();
        root.sendWeb();
    }

    // Replies shown with the expression cues their voice was sent, on the cards and in History. Kept
    // in presence-settings.json too.
    property bool expressive: false

    // The central card (Panel.qml): Diablo opened up in the middle of the screen. panel.json
    // holds {open, view, card, page}; the ears write it for "open up", "go to your settings",
    // "train your voice", "enlarge this" and "close", busy.py for what the brain shows or opens,
    // and this file writes it when a tab is picked or the card is closed here. `page` and
    // its stamp `page_at` ask Settings to glide to the top or to Your voice, once per stamp.
    property var panelState: ({ open: false, view: "settings", card: null })
    readonly property bool panelOpen: !!root.panelState.open
    // It floats over everything, or it is a window Hyprland tiles (the button in its bar); his choice
    // and where he left the floating one are kept in presence-settings.json.
    property bool prefsKnown: false
    property bool panelWindow: false
    // What the card lays itself out as: follows once it has moved and has its new size.
    property bool panelTiled: false
    onPanelWindowChanged: Qt.callLater(() => root.panelTiled = root.panelWindow)
    property var panelPlace: null
    readonly property string panelMode: Prefs.mode(root.panelOpen, root.prefsKnown, root.panelWindow)
    readonly property bool floating: root.panelMode === "float"
    readonly property bool windowOpen: root.panelMode === "window"

    function setPanel(changes: var) {
        const next = Object.assign({}, root.panelState, changes, { at: Date.now() / 1000 });
        root.panelState = next;
        panelFile.setText(JSON.stringify(next));
    }

    // An item of the list in the central card ticked or unticked, kept in panel.json with it.
    function tick(section: int, item: int, done: bool) {
        const card = JSON.parse(JSON.stringify(root.panelState.card ?? null));
        const items = card?.sections?.[section]?.items;
        if (!items || item < 0 || item >= items.length)
            return;
        items[item].done = done;
        root.setPanel({ card: card });
    }

    property bool labelled: false

    function setLabelled(on: bool) {
        root.labelled = on;
        if (root.hubUrl === "")
            return;
        const xhr = new XMLHttpRequest();
        xhr.open("POST", root.hubUrl.replace(/\/$/, "") + "/v1/screen/indicator");
        xhr.setRequestHeader("X-Diablo-Token", root.hubToken);
        xhr.setRequestHeader("Content-Type", "application/json");
        xhr.send(JSON.stringify({ on: on }));
    }

    function keepPrefs() {
        settingsFile.setText(Prefs.write({ follow: root.followCursor, expressive: root.expressive, window: root.panelWindow, place: root.panelPlace,
            dock: root.dockPlace, dockAt: root.dockAt }));
    }

    function setPanelWindow(on: bool) {
        root.panelWindow = on;
        root.keepPrefs();
    }

    // Shown something new while its window sits on a workspace nobody sees: it comes to the one he is on.
    // It never takes the focus.
    readonly property var panelToplevel: Hyprland.toplevels.values.find(t => t.title === panelTile.title && (t.wayland?.appId ?? t.lastIpcObject?.class) === root.appId) ?? null
    readonly property string appId: "com.marcusrosado.diablo.card"

    function bringWindow() {
        Hyprland.refreshMonitors();
        bringSoon.restart();
    }

    // Once Hyprland has said which special workspace is open: there the window is in sight too.
    Timer {
        id: bringSoon

        interval: 120
        onTriggered: {
            const t = root.panelToplevel;
            const here = Hyprland.focusedMonitor?.activeWorkspace;
            if (!root.windowOpen || !t || !here || !t.workspace || t.workspace.active || t.workspace.name === root.specialOn(t.monitor))
                return;
            const at = `0x${String(t.address).replace(/^0x/, "")}`;
            Hyprland.dispatch(`hl.dsp.window.move({ workspace = ${here.id}, follow = false, window = "address:${at}" })`);
        }
    }

    function setFollow(on: bool) {
        root.followCursor = on;
        if (!on)
            root.dockPlace = root.dockOn(root.dockHere.x, root.dockHere.y);
        root.keepPrefs();
        root.tellHub();
    }

    // The dock place on a monitor: the one he is docked on, else the one the orb is on now.
    function dockOn(x: real, y: real): var {
        return { screen: root.dockPlace?.screen ?? follow.screen?.name ?? Quickshell.screens[0]?.name ?? null, x: x, y: y };
    }

    // A pick in Settings or a drop of his hand: docked there, remembered, told to the hub.
    function setDock(x: real, y: real) {
        root.followCursor = false;
        root.dockPlace = root.dockOn(x, y);
        root.keepPrefs();
        root.tellHub();
    }

    // The hub keeps the mode and place too, for the assistants to read and change: its answer carries the stamp.
    // While a send is out, the hub's own echoes of what he just chose are not taken in (they can arrive in any order),
    // and one that failed is sent again at the next word from the hub, before anything of the hub's is taken in.
    property int dockSending: 0
    property bool dockUnsynced: false

    function tellHub() {
        if (root.hubUrl === "")
            return;
        const xhr = new XMLHttpRequest();
        root.dockSending += 1;
        xhr.onreadystatechange = () => {
            if (xhr.readyState !== XMLHttpRequest.DONE)
                return;
            root.dockSending -= 1;
            root.dockUnsynced = xhr.status !== 200 && root.dockSending === 0;
            if (xhr.status !== 200)
                return;
            const at = root.parse(xhr.responseText, {}).at;
            if (typeof at === "number" && at > root.dockAt) {
                root.dockAt = at;
                root.keepPrefs();
            }
        };
        xhr.open("POST", root.hubUrl.replace(/\/$/, "") + "/v1/screen/dock");
        xhr.setRequestHeader("X-Diablo-Token", root.hubToken);
        xhr.setRequestHeader("Content-Type", "application/json");
        xhr.send(JSON.stringify({ mode: root.followCursor ? "follow" : "dock", x: root.dockHere.x, y: root.dockHere.y }));
    }

    // A change the assistants made, as onscreen.json carries it: newer than the last one taken in or sent.
    function judgeHubDock() {
        if (!root.prefsKnown || root.dockSending > 0)
            return;
        if (root.dockUnsynced) {
            root.tellHub();
            return;
        }
        const got = Prefs.hubDock(root.hubDock, root.dockAt, root.dockPlace);
        if (!got)
            return;
        root.followCursor = got.follow;
        root.dockAt = got.at;
        if (got.dock)
            root.dockPlace = root.dockOn(got.dock.x, got.dock.y);
        root.keepPrefs();
    }

    function setExpressive(on: bool) {
        root.expressive = on;
        root.keepPrefs();
    }

    // For scripts/presence-shots.sh: a fixed cursor ("x,y" in global coordinates) instead of
    // asking Hyprland, and no hub feed, so a test instance never moves or reads anything real.
    // A path instead of "x,y" is a file holding "x,y", read on every tick while he is up, so a
    // script can move a pretend cursor without touching the real one.
    readonly property string fixedCursor: Quickshell.env("DIABLO_PRESENCE_CURSOR") ?? ""
    readonly property bool cursorFromFile: root.fixedCursor.startsWith("/")

    FileView {
        id: cursorFile

        path: root.cursorFromFile ? root.fixedCursor : ""
        watchChanges: true
        printErrors: false
        onFileChanged: cursorFile.reload()
        onLoaded: {
            if (root.up || pointing.wantsCursor)
                root.fixCursor(cursorFile.text());
        }
    }
    readonly property bool testRun: (Quickshell.env("DIABLO_PRESENCE_TEST") ?? "") !== ""

    // Control held on any keyboard: the orb and its cards stay put. keys.py reads the keyboards
    // without grabbing them or taking focus. A test sets DIABLO_PRESENCE_CTRL to a file holding
    // 1 or 0 instead. ctrlKnown false means no keyboard could be read: the cards then take the
    // pointer all the time, so they can still be clicked.
    property bool ctrlHeld: false
    property bool ctrlKnown: true
    readonly property bool frozen: root.ctrlHeld && root.followCursor && !root.floating
    // Whether the cards and the Needs you count take the pointer: held with Control, sitting in
    // the corner with following off, or Control unreadable.
    readonly property bool reachable: !root.floating && (root.frozen || !root.followCursor || !root.ctrlKnown)
    readonly property string fixedCtrl: Quickshell.env("DIABLO_PRESENCE_CTRL") ?? ""

    Process {
        id: ctrlFeed

        command: ["python3", "-I", Quickshell.shellPath("keys.py")]
        readonly property bool wanted: root.up && root.followCursor && root.fixedCtrl === ""
        running: ctrlFeed.wanted
        stdout: SplitParser {
            onRead: line => {
                const got = root.parse(line, {}).ctrl;
                root.ctrlKnown = got === true || got === false;
                root.ctrlHeld = got === true;
            }
        }
        onRunningChanged: if (!ctrlFeed.running) root.ctrlHeld = false
        onExited: if (ctrlFeed.wanted) ctrlAgain.restart()
    }

    Timer {
        id: ctrlAgain

        interval: 1000
        onTriggered: if (ctrlFeed.wanted) ctrlFeed.running = true
    }

    FileView {
        id: ctrlFile

        path: root.fixedCtrl
        watchChanges: true
        printErrors: false
        onFileChanged: ctrlFile.reload()
        onLoaded: root.ctrlHeld = ctrlFile.text().trim() === "1"
    }

    // He works the computer by voice (voice/deskmode.py): the orb, his words, the replies beside it and the working
    // line are all gone, and Field.qml stands in for them. What he has to read still comes as a card, at the
    // cursor's place right then, and stays there.
    property var desk: ({})
    property bool controlling: false
    readonly property bool liveMode: Desk.isLiveMode(root.desk)
    readonly property bool faceless: root.liveMode || (root.controlling && !root.floating)
    property var planted: null
    property var plantedIds: []
    property real deskNow: Date.now()
    onDeskChanged: root.judgeDesk()
    onAwakeChanged: root.judgeDesk()

    function toggleLiveMute() {
        const nextMuted = !(root.desk && root.desk.muted);
        root.desk = Object.assign({}, root.desk, { muted: nextMuted });
        if (root.testRun)
            return;
        const xhr = new XMLHttpRequest();
        xhr.open("POST", "http://127.0.0.1:8758/v1/ears/live/mute");
        xhr.setRequestHeader("X-Diablo-Ears", "1");
        xhr.setRequestHeader("Content-Type", "application/json");
        xhr.send(JSON.stringify({ toggle: true }));
    }

    function judgeDesk() {
        root.deskNow = Date.now();
        root.controlling = Desk.controlling(root.desk, root.deskNow / 1000, root.controlling, root.awake || cards.up);
    }

    onControllingChanged: {
        root.planted = null;
        root.plantedIds = [];
        cards.refresh();
        if (!root.controlling) {
            lingerClock.stop();
            // What he said in the field is in History; it does not come up beside the orb afterwards.
            if (root.hubWords?.state === "final")
                root.wordsDone = true;
        }
    }

    onFacelessChanged: {
        if (!root.faceless) {
            follow.anchor = root.cursor;
            follow.pin();
        }
    }

    Timer {
        interval: 200
        repeat: true
        running: root.controlling
        onTriggered: root.judgeDesk()
    }

    FileView {
        id: deskFile

        property bool seen: false

        path: root.stateDir + "/control.json"
        watchChanges: true
        printErrors: false
        onFileChanged: deskFile.reload()
        onLoaded: {
            deskFile.seen = true;
            root.desk = root.parse(deskFile.text(), root.desk);
        }
    }

    Field {
        id: field

        style: theme
        shown: root.faceless
        liveMode: root.liveMode
        muted: !!root.desk?.muted
        status: Desk.status(root.desk, root.living ? root.live : null, {
            busy: !root.liveMode && (root.ears.state === "thinking" || root.busy),
            hearing: root.liveMode && !!root.desk?.hearing
        })
        screen: root.screenNamed(Hyprland.focusedMonitor?.name ?? "") ?? root.cursorScreen
        persona: root.desk?.persona ?? root.ears.persona ?? "diablo"
        target: root.living ? Desk.target(root.live.ring) : null
        intro: root.living ? Desk.intro(root.live.intro) : null
        answer: Desk.answer(root.desk, root.deskNow)
        taken: Math.max(textPlace.fixed && textPlace.corner !== "top" ? 0 : Desk.islandTakes(island.showing), textPlace.fixed ? textPanel.inset.top : 0)
        side: textPlace.fixed ? textPlace.corner : "top"
        still: root.still
        onToggleMute: root.toggleLiveMute()
    }

    property var live: ({})
    readonly property bool living: root.live?.on === true && root.liveAlive && (root.desk?.held === true || root.controlling)
    property bool liveAlive: true

    FileView {
        id: livePid

        path: root.live?.on === true && root.live?.pid ? `/proc/${root.live.pid}/stat` : ""
        printErrors: false
        onPathChanged: root.liveAlive = true
        onLoaded: root.liveAlive = true
        onLoadFailed: root.liveAlive = false
    }

    Timer {
        interval: 2000
        repeat: true
        running: !root.testRun && livePid.path !== ""
        onTriggered: livePid.reload()
    }

    FileView {
        id: liveFile

        property bool seen: false

        path: root.stateDir + "/live.json"
        watchChanges: true
        printErrors: false
        onFileChanged: liveFile.reload()
        onLoaded: {
            liveFile.seen = true;
            root.live = root.parse(liveFile.text(), root.live);
        }
    }

    Ring {
        id: ring

        readonly property var shown: root.living && root.live.ring?.box ? root.live.ring : null
        readonly property var several: root.living ? root.live.ring?.ties ?? [] : []

        onShownChanged: {
            if (ring.shown?.box)
                ring.screen = root.screenAt(Qt.point(ring.shown.box[0] + ring.shown.box[2] / 2, ring.shown.box[1] + ring.shown.box[3] / 2));
            ring.ring = ring.shown;
        }
        onSeveralChanged: {
            if (ring.several.length)
                ring.screen = root.screenAt(Qt.point(ring.several[0][0], ring.several[0][1]));
            ring.ties = ring.several;
        }
        screen: root.cursorScreen
        style: theme
        on: root.living
        persona: root.desk?.persona ?? "diablo"
        still: root.still
    }

    // Whether banditshell's island shows something where the field goes; without banditshell nothing is there.
    Process {
        id: island

        property string showing: "hidden"

        command: ["qs", "ipc", "-p", `${Quickshell.env("HOME")}/Projects/banditshell`, "call", "island", "status", (root.faceless ? field.screen : textPanel.where)?.name ?? ""]
        stdout: SplitParser {
            onRead: line => {
                const got = /showing=(\w+)/.exec(line);
                if (got)
                    island.showing = got[1];
            }
        }
    }

    Timer {
        interval: 700
        repeat: true
        triggeredOnStart: true
        running: (root.faceless || textPanel.visible) && !root.testRun
        onTriggered: island.running = true
    }

    Boxes {
        id: boxes

        where: root.drawn
        active: !root.testRun
    }

    // Everything drawn here right now, in Hyprland's global coordinates, for screenshots without it. The central card
    // is a page he opened to look at, so it stays in them.
    function drawn(): var {
        const out = [];
        const put = (screen, x, y, w, h) => out.push([Math.round((screen?.x ?? 0) + x), Math.round((screen?.y ?? 0) + y), Math.round(w), Math.round(h)]);
        for (const area of field.areas())
            put(field.screen, area.x, area.y, area.w, area.h);
        for (const area of ring.areas())
            put(ring.screen, area.x, area.y, area.w, area.h);
        if (follow.visible) {
            if (group.opacity > 0.01 && !root.floating) {
                put(follow.screen, group.x, group.y, group.width, group.height);
                put(follow.screen, status.x, status.y, status.width, status.height);
                put(follow.screen, needsHit.x, needsHit.y, needsHit.width, needsHit.height);
            }
            for (const card of root.housed ? [] : cards.drawn())
                put(follow.screen, cards.x, card.y, cards.width, card.h);
        }
        for (const area of textPanel.areas())
            put(null, ...area);
        return out.concat(pointing.areas());
    }

    function screenNamed(name: string): var {
        return Quickshell.screens.find(s => s.name === name) ?? null;
    }

    // Awake is only what Marcus started by talking to him: a turn he is listening to, thinking
    // on or answering, a voice loop, dictation. It picks the big orb and the words beside it;
    // everything else is the small grey one, while he is up at all: "waking" comes
    // before the wake is checked, so a refused one would flash him up, and answers still
    // thinking in the background or a passing moment are not Marcus talking to him.
    readonly property bool awake: ["listening", "thinking", "speaking"].includes(root.ears.state ?? "asleep")
        || !!root.ears.loop || !!root.ears.dictation

    // Voice activity keeps the screen from locking: talking, listening, a voice loop, dictation,
    // or Japanese coach mode (practice cards up). The holdoff timer keeps the inhibitor on for a
    // minute after the last voice activity, so brief pauses or switching between turns do not
    // trigger a lock. Uses systemd-inhibit instead of Wayland IdleInhibitor because the orb window
    // is hidden when asleep. When the inhibitor is released, a small mouse move resets hypridle's
    // timer so it counts from now, not from when the mouse last moved.
    readonly property bool voicePresent: root.awake || root.practising
    readonly property bool inhibitIdle: root.voicePresent || idleHoldoff.running
    onVoicePresentChanged: if (root.voicePresent) idleHoldoff.stop(); else idleHoldoff.restart()
    Timer {
        id: idleHoldoff
        interval: 60000
        onRunningChanged: if (!running && !root.voicePresent) idleReset.running = true
    }

    Process {
        id: idleInhibitor
        command: ["systemd-inhibit", "--what=idle", "--mode=block", "--who=diablo", "--why=voice activity", "cat"]
        running: root.inhibitIdle
    }

    // A tiny mouse move when the inhibitor ends resets hypridle's timer, so it counts from now
    // rather than from when the mouse last moved. Without this, the screen would lock immediately
    // after a long voice session because the mouse has been still the whole time.
    Process {
        id: idleReset
        command: ["ydotool", "mousemove", "-x", "0", "-y", "0"]
    }

    // The hub's running turns, oldest first, as busy.py last printed them. A line comes at least
    // every ten seconds while the link holds; a feed silent for hubStaleMs counts as gone.
    property var hubTurns: []
    property real hubSeen: 0
    property real lastBusyAt: 0
    property real clock: Date.now()
    readonly property int hubStaleMs: 35000
    // The hub's task cards, oldest first: watched T3 threads and update_task work, the finished
    // ones only for a short while. They are not him: a card never makes him busy, raises him or
    // puts its title in his words. While a turn of his own runs, each unfinished one rides along
    // as a moon, one waiting on Marcus in its own colour. Tasks in the central card lists them all.
    property var hubTasks: []
    // The live line under the pill (busy.py's turns line): what the turn he works on does now and
    // since when, and when Marcus last spoke to him while a turn was already running.
    property var hubLive: null
    property real hubHeard: 0
    // What waits on Marcus: pending questions and task cards waiting on him, the count on the orb.
    property var hubNeeds: []
    // How busy the hub was at the last check and when it last answered, from busy.py.
    property var hubLoad: null
    readonly property var words: ({
        receipt: "Got it, after this step", seconds: "{s} s", minutes: "{m} min", hoursMinutes: "{h} h {m} min",
        needsOne: "{n} thing needs you", needsMany: "{n} things need you", waitingFallback: "Waiting for you",
        listening: "Listening", speaking: "Speaking" })
    // An answer the ears hold in the background keeps him busy only while the hub was busy a
    // moment ago, so a count left behind (#215) can never hold the orb up on its own.
    readonly property bool earsBehind: (root.ears.thinking ?? 0) > 0 && root.clock - root.lastBusyAt < 15000
    readonly property bool busy: Busy.isBusy(root.hubTurns, root.earsBehind)
    readonly property var moons: Busy.moons(root.hubTurns, root.hubTasks, root.earsBehind)
    // Marcus talking to him or a turn of his running.
    readonly property bool active: root.awake || root.busy
    // After the last of those, or a moment, he stays beside the cursor this long, sleepy, then
    // fades out. The clock keeps running for as long as he is active, so the instant he stops
    // it is already running and `up` never blinks.
    readonly property int lingerMs: 25000
    onActiveChanged: lingerClock.restart()
    onMomentChanged: if (root.moment !== "") lingerClock.restart()
    Timer {
        id: lingerClock

        interval: root.lingerMs
        onTriggered: if (root.active) lingerClock.restart()
    }
    // Up only while he has a reason: talked to, working, a moment, lingering after those (with
    // following on; the corner goes at once), or showing a card.
    readonly property bool up: root.active || root.moment !== "" || (root.followCursor && lingerClock.running)
        || root.cardsBeside || root.floating || root.controlling
    // The pointer has not moved for restMs: a media player hides it after about this long.
    readonly property int restMs: 2500
    property bool resting: false
    Timer {
        id: restClock

        interval: root.restMs
        onTriggered: root.resting = true
    }
    function stirred() {
        root.resting = false;
        restClock.restart();
    }
    // What keeps him beside the cursor even while it rests.
    readonly property bool needed: root.awake || root.moment !== "" || root.cardsBeside || root.floating || needsYou.hovered
    // Done with what he was needed for, he stays beside a still pointer for one more rest.
    onNeededChanged: if (!root.needed) root.stirred()
    // The cursor's monitor shows a fullscreen window, as Hyprland reports it over its event socket.
    readonly property bool fullscreenHere: !!follow.screen && !!Hyprland.monitorFor(follow.screen)?.activeWorkspace?.hasFullscreen
    readonly property string rest: Place.restSpot(root.resting, root.needed, root.fullscreenHere)
    // Faded out over a fullscreen window until the pointer moves; his layer is unmapped meanwhile.
    readonly property bool tucked: root.up && root.rest === "away"
    // Where the orb is placed: the corner of the monitor, or beside the cursor.
    readonly property bool cornered: !root.faceless && (root.dockMode || root.rest === "corner")

    function hubLine(line: string) {
        const got = root.parse(line, null);
        if (!got)
            return;
        if (got.hub !== undefined) {
            root.hubUrl = Quickshell.env("DIABLO_HUB_URL") || got.hub.url || "";
            root.hubToken = Quickshell.env("DIABLO_HUB_TOKEN") || got.hub.token || "";
            return;
        }
        if (got.artifact !== undefined) {
            if (got.artifact ? root.bigPage === `artifact:${got.artifact}` : root.bigPage.startsWith("artifact:"))
                root.artifactStamp++;
            return;
        }
        if (got.hubload !== undefined) {
            root.hubLoad = got.hubload;
            return;
        }
        root.hubSeen = Date.now();
        root.clock = root.hubSeen;
        if (got.words !== undefined) {
            if (got.words === null && !got.lost && root.hubWords)
                root.retracted[`words-${root.hubWords.id}`] = true;
            root.hubWords = got.words;
            wordsClock.interval = 1000 * (got.words?.ttl_s ?? 6);
            wordsClock.restart();
        }
        if (got.tasks !== undefined)
            root.hubTasks = got.tasks;
        if (got.needs !== undefined)
            root.hubNeeds = got.needs;
        if (got.turns === undefined)
            return;
        if (root.hubTurns.length > 0 || got.turns.length > 0)
            root.lastBusyAt = root.hubSeen;
        root.hubLive = got.live ?? null;
        root.hubHeard = got.heard ?? 0;
        root.hubTurns = got.turns;
    }

    Process {
        id: hubFeed

        command: ["python3", "-I", Quickshell.shellPath("busy.py")]
        running: !root.testRun
        stdout: SplitParser {
            onRead: line => root.hubLine(line)
        }
        onExited: {
            root.wordsLeft();
            root.hubTurns = [];
            root.hubTasks = [];
            root.hubNeeds = [];
            if (!root.testRun)
                feedAgain.restart();
        }
    }

    property var hubWords: null
    property string wordsId: ""
    property real wordsAt: 0
    property bool wordsDone: false
    onHubWordsChanged: {
        const id = root.hubWords?.id ?? "";
        if (id !== "" && id !== root.wordsId) {
            root.wordsId = id;
            root.wordsAt = Date.now() / 1000;
        }
        root.wordsDone = false;
    }

    // What he said stands for as long as anything comes of it: the thinking, the reply and its card. A
    // practice card keeps it until he says the next thing.
    readonly property bool wordsHeld: root.active || root.answers.some(c => c.kind === "reply" && (c.at ?? 0) >= root.wordsAt)

    // Nothing more is heard of words that were still coming: they stay as they are.
    function wordsLeft() {
        if (root.hubWords && root.hubWords.state !== "final")
            root.hubWords = Object.assign({}, root.hubWords, { state: "final" });
    }

    Timer {
        id: wordsStand

        interval: 8000
        running: root.hubWords?.state === "final" && !root.wordsHeld && !root.wordsDone
        onTriggered: root.wordsDone = true
    }

    Timer {
        id: wordsClock

        onTriggered: root.wordsLeft()
    }

    Timer {
        id: feedAgain

        interval: 3000
        onTriggered: hubFeed.running = true
    }

    // The failsafe: while he looks busy the clock ticks, and a feed that went quiet clears it.
    Timer {
        interval: 2000
        repeat: true
        running: root.busy
        onTriggered: {
            root.clock = Date.now();
            if (root.clock - root.hubSeen > root.hubStaleMs) {
                root.hubTurns = [];
                root.hubTasks = [];
                root.hubNeeds = [];
            }
        }
    }

    // The cursor in Hyprland's global layout coordinates, the same space the screens' x and y use.
    property point cursor: Qt.point(-1, -1)
    // Set on waking: the cursor kept above is from the last wake until Hyprland answers again.
    // True until the first answer, so the orb starts where the cursor is now.
    property bool freshWake: true
    readonly property var cursorScreen: root.screenAt(root.cursor)

    // The screen under a point; a point in a gap between monitors (different heights leave
    // dead corners in the layout) goes to the nearest screen, not the first one.
    function screenAt(p: point): var {
        const all = Quickshell.screens;
        const i = Place.nearestRect(p, all.map(s => ({ x: s.x, y: s.y, w: s.width, h: s.height })));
        return i < 0 ? null : all[i];
    }

    onEarsChanged: {
        const m = root.ears.moment;
        if (m && m.mood && Date.now() / 1000 - (m.at ?? 0) < 2.5) {
            root.moment = m.mood;
            momentTimer.restart();
        }
    }

    Timer {
        id: momentTimer

        interval: 1800
        onTriggered: root.moment = ""
    }

    // A phone call through the desk, as call.py last printed it: {state, name, number, since,
    // muted}, or null with no call. While there is one its card stays up first in the stack,
    // whatever else comes and goes, and a click on the card never puts it away.
    property var call: null
    property real callAt: 0
    property string callError: ""
    readonly property var callCard: root.call ? [{ id: "call", kind: "call", call: Object.assign({}, root.call, { error: root.callError }), at: root.callAt, ttl: 86400 }] : []

    Process {
        id: callFeed

        command: ["python3", "-I", Quickshell.shellPath("call.py"), "watch"]
        running: !root.testRun
        stdout: SplitParser {
            onRead: line => {
                const got = root.parse(line, null);
                if (!got || got.call === undefined)
                    return;
                if (got.call && !root.call)
                    root.callAt = Date.now() / 1000;
                root.call = got.call;
            }
        }
        onExited: {
            root.call = null;
            if (!root.testRun)
                callAgain.restart();
        }
    }

    Timer {
        id: callAgain

        interval: 3000
        onTriggered: callFeed.running = true
    }

    // A press while the last one still runs waits its turn; a verb that fails says why on the card.
    property string callNext: ""

    Process {
        id: callVerb

        stdout: SplitParser {
            onRead: line => {
                const got = root.parse(line, null);
                if (got && got.ok === false) {
                    root.callError = got.error ?? "";
                    callErrorClock.restart();
                }
            }
        }
        onExited: {
            if (root.callNext === "")
                return;
            const verb = root.callNext;
            root.callNext = "";
            root.callAct(verb);
        }
    }

    Timer {
        id: callErrorClock

        interval: 4000
        onTriggered: root.callError = ""
    }

    function callAct(verb: string) {
        if (callVerb.running) {
            root.callNext = verb;
            return;
        }
        root.callError = "";
        callVerb.command = ["python3", "-I", Quickshell.shellPath("call.py"), verb].concat(verb === "mute" ? ["toggle"] : []);
        callVerb.running = true;
    }

    // A card whose command runs stays up, also once its file entry is gone or the central card closed.
    readonly property var allCards: root.callCard.concat(root.cards).concat(cardCommands.cards().filter(k => cardCommands.holds(k.id, root.now) && !root.cards.some(c => c?.id === k.id)))
    readonly property string shownBig: Prefs.shownBig(root.panelMode, root.panelState.view ?? "settings", root.panelState.card)
    readonly property var answers: root.allCards.filter(c => root.alive(c) && !root.waitingForVoice(c) && c.id !== root.shownBig)
    readonly property var wordsCard: {
        if (root.faceless)
            return null;
        const card = root.wordsDone ? null : Cap.mine(root.hubWords, root.wordsAt);
        if (root.hubWords?.section === "practice" && root.answers.some(c => c.kind === "practice"))
            return null;
        const here = root.active || root.moment !== "" || (root.followCursor && lingerClock.running) || root.floating || root.answers.length > 0
            || root.wordsShown === root.hubWords?.id;
        return card && here && !root.inHistory && !root.wasPutAway(card) ? card : null;
    }
    property string wordsShown: ""
    onWordsCardChanged: if (root.wordsCard)
        Qt.callLater(() => root.wordsShown = root.hubWords?.id ?? "")
    readonly property var shown: root.faceless ? Desk.cards(root.answers, root.hubNeeds.filter(n => `${n.id}` !== pointing.question && !(`need-${n.id}` in root.dismissed)), root.desk?.since ?? 0, root.now, root.liveMode)
        : Cap.among(root.answers, root.wordsCard)
    // A card up in the field's mode waits for his pick: only then does it take the pointer.
    readonly property bool asked: root.faceless && root.shown.some(c => Desk.waits(c))
    onShownChanged: {
        if (root.faceless) {
            if (Desk.moves(root.plantedIds, root.shown)) {
                root.planted = root.cursor;
                follow.snap();
            }
            root.plantedIds = root.shown.map(c => c.id);
        }
    }
    readonly property bool cardsLive: root.allCards.some(c => root.alive(c))

    // Cards the hub took down, {id: when} from presence.json: gone whatever their command does.
    property var dropped: ({})
    onDroppedChanged: {
        Object.keys(root.dropped).forEach(id => cardCommands.forget(id, root.dropped[id]));
        cards.refresh();
    }

    function takenDown(c: var): bool {
        return c.id in root.dropped && root.dropped[c.id] >= (c.at ?? 0);
    }

    // A card put away by a click or its close button, kept by when it was shown: the same id
    // shown again later comes up as usual.
    function putAway(id: string) {
        const c = root.wordsCard?.id === id ? root.wordsCard : root.allCards.concat(root.shown).find(k => k?.id === id);
        const next = Object.assign({}, root.dismissed);
        next[id] = c?.at ?? root.now;
        root.dismissed = next;
    }

    function wasPutAway(c: var): bool {
        return c.id in root.dismissed && root.dismissed[c.id] >= (c.at ?? 0);
    }

    // An answer on a card that carries a question (a due reminder): the card goes at once, and comes
    // back when the hub did not take the answer, unless the question is settled already.
    function answerCard(id: string, index: int) {
        const c = root.allCards.concat(root.shown).find(k => k?.id === id);
        if (!c?.question || root.hubUrl === "" || root.wasPutAway(c))
            return;
        root.putAway(id);
        root.markUnsent(id, false);
        const xhr = new XMLHttpRequest();
        xhr.onreadystatechange = () => {
            if (xhr.readyState !== XMLHttpRequest.DONE || (xhr.status >= 200 && xhr.status < 300))
                return;
            console.log(`answer ${index} on card ${id} refused: ${xhr.status} ${xhr.responseText}`);
            if ([404, 409, 410].includes(xhr.status))
                return;
            const next = Object.assign({}, root.dismissed);
            delete next[id];
            root.dismissed = next;
            root.markUnsent(id, true);
        };
        xhr.open("POST", `${root.hubUrl.replace(/\/$/, "")}/v1/questions/${encodeURIComponent(c.question)}/answer`);
        xhr.setRequestHeader("X-Diablo-Token", root.hubToken);
        xhr.setRequestHeader("Content-Type", "application/json");
        xhr.send(JSON.stringify({ choices: [index], source: "desktop" }));
    }

    function markUnsent(id: string, failed: bool) {
        const next = Object.assign({}, root.unsent);
        if (failed)
            next[id] = true;
        else
            delete next[id];
        root.unsent = next;
    }

    // Putting a card with a question away is an answer too, the one it names as dismiss.
    function dismissCard(id: string) {
        const c = root.allCards.find(k => k?.id === id);
        if (c?.question && c.dismiss !== undefined)
            root.answerCard(id, c.dismiss);
    }

    // The close button on a card: down at once, its command stopped.
    function closeCard(id: string) {
        root.dismissCard(id);
        root.putAway(id);
        cardCommands.forget(id, 0);
    }

    function alive(c: var): bool {
        if (!c)
            return false;
        if (c.kind === "call")
            return true;
        if (root.takenDown(c))
            return false;
        return (cardCommands.holds(c.id, root.now) || (!root.wasPutAway(c) && root.now < (c.at ?? 0) + (c.ttl ?? 10)));
    }

    // The central card closed: output he has seen goes with it, a running command moves beside the orb.
    onPanelOpenChanged: {
        const id = root.panelState.card?.id;
        if (!root.panelOpen && id && !cardCommands.running(id))
            cardCommands.release(id);
    }

    // A reply about to be spoken comes up with its first line, as he starts saying it, not with
    // the whole text before; if no line comes it shows its text after a few seconds anyway.
    function waitingForVoice(c) {
        return c.voiced === true && !(c.said ?? []).length && root.now < (c.at ?? 0) + 6;
    }

    // The live lines of a card shown big: the card on screen with the same id, as it grows.
    function liveCard(card) {
        if (!card?.id)
            return card;
        return root.cards.find(c => c && c.id === card.id) ?? card;
    }

    // The orb's geometry beside the cursor.
    readonly property real orbGap: 26
    readonly property real orbEdge: 12
    readonly property real orbHeight: 100
    // Between his disc and the cards beside it.
    readonly property real cardGap: 12

    readonly property bool cardsUp: root.shown.length > 0 || cards.up
    readonly property bool talking: ["listening", "thinking", "speaking"].includes(root.ears.state ?? "asleep")
        && !(root.ears.loop && root.ears.state === "listening")

    property var away: ({})
    onAwayChanged: cards.refresh()

    property var retracted: ({})
    readonly property bool practising: root.answers.some(c => c.kind === "practice")
    onPractisingChanged: cards.refresh()
    readonly property bool inHistory: root.floating && (root.panelState.view ?? "settings") === "history"
    onInHistoryChanged: cards.refresh()

    function gone(c: var): bool {
        return root.faceless || root.wasPutAway(c) || root.takenDown(c) || c.id === root.shownBig || Rolling.sentAway(c, root.away, root.shown.some(k => k.id === c.id))
            || (c.kind === "words" && (root.retracted[c.id] === true || (c.section === "practice" && root.practising)));
    }

    property bool still: false
    onTalkingChanged: if (root.talking && !cards.up) motion.running = true

    Process {
        id: motion

        command: ["gsettings", "get", "org.gnome.desktop.interface", "enable-animations"]
        running: true
        stdout: SplitParser {
            onRead: line => root.still = line.trim() === "false"
        }
    }

    function parse(text: string, fallback: var): var {
        try {
            return JSON.parse(text);
        } catch (e) {
            return fallback;
        }
    }

    Style {
        id: theme
    }

    Commands {
        id: cardCommands

        // A terminal opened from the central card would be behind it.
        onOpened: card => {
            if (root.floating && root.panelState.card?.id === card)
                root.setPanel({ open: false, page: "" });
        }
    }

    // His terminal's colours, read when the shell starts and again while code is on screen, so a
    // theme change reaches the cards too.
    readonly property bool codeUp: (root.panelOpen && (root.panelState.card?.code ?? []).length > 0) || root.shown.some(c => (c.code ?? []).length > 0)

    Process {
        id: terminalColors

        command: ["python3", "-I", Quickshell.shellPath("terminal.py"), "palette"]
        running: true
        stdout: SplitParser {
            onRead: line => {
                const got = root.parse(line, null);
                if (got && JSON.stringify(got) !== JSON.stringify(theme.terminalConfig))
                    theme.terminalConfig = got;
            }
        }
    }

    Timer {
        interval: 5000
        repeat: true
        triggeredOnStart: true
        running: root.codeUp
        onTriggered: terminalColors.running = true
    }

    // The web view for HTML pages (webcard.py, its own GTK process: Quickshell cannot host
    // Qt WebEngine). It starts with the first page and stays; it gets one JSON line per change:
    // which page, and where the spot kept free for it is, in the monitor's coordinates.
    component WebPage: Process {
        id: web

        property string sent: ""
        // The spot it is drawn over, which the card there cuts out of itself and leaves open to
        // the pointer, since the view sits on the layer under the orb's.
        property var covering: null

        function cover(item: var) {
            if (web.covering === item)
                return;
            if (web.covering)
                web.covering.covered = false;
            web.covering = item;
            if (item)
                item.covered = true;
        }

        // It died: it gets a rest before it is started again, and the card says so meanwhile.
        property bool down: false
        readonly property Timer rest: Timer {
            interval: 10000
            onTriggered: web.down = false
        }

        function put(t: var) {
            if (web.down)
                return;
            let msg = { page: "" };
            if (t && t.item && t.item.width > 0) {
                const p = t.item.mapToItem(null, 0, 0);
                msg = { page: t.page, x: Math.round(t.x + p.x), y: Math.round(t.y + p.y), w: Math.round(t.item.width), h: Math.round(t.item.height),
                    monitor: t.monitor, stamp: t.stamp ?? 0 };
            }
            const line = JSON.stringify(msg);
            if (line === web.sent && msg.page !== "")
                web.cover(t.item);
            if (line === web.sent || (msg.page === "" && web.sent === ""))
                return;
            // Started on this tick, written on the next one, once it reads its stdin.
            if (msg.page !== "" && !web.running) {
                web.running = true;
                return;
            }
            if (web.running)
                web.write(line + "\n");
            web.sent = msg.page === "" ? "" : line;
            web.cover(msg.page === "" ? null : t.item);
        }

        command: ["env", "LD_PRELOAD=/usr/lib/libgtk4-layer-shell.so", "python3", Quickshell.shellPath("webcard.py")]
        stdinEnabled: true
        onExited: {
            web.sent = "";
            web.cover(null);
            web.down = true;
            web.rest.restart();
        }
    }

    // Counts up when the artifact in the central card changed, so the web view fetches it again.
    property int artifactStamp: 0

    WebPage {
        id: webview
    }

    // Only for a small card's page while the central card holds one of its own.
    WebPage {
        id: webBeside
    }

    readonly property bool webUp: webview.sent !== "" || webBeside.sent !== ""
    readonly property string bigPage: root.panelOpen && root.panelState.view === "now" ? (root.panelState.card?.page ?? "") : ""

    // The central card's page and where it goes, and only once the card has finished growing, so
    // the view never chases a scaling card.
    function bigTarget(): var {
        const spot = root.windowOpen ? root.windowSpot()
            : follow.visible && root.floating && panelGrow.xScale > 0.999 ? { x: 0, y: 0, monitor: follow.screen?.name ?? "" } : null;
        return spot ? Object.assign({ page: root.bigPage, item: panel.pageArea, stamp: root.bigPage.startsWith("artifact:") ? root.artifactStamp : 0 }, spot) : null;
    }

    // The newest card beside him with a page.
    function smallTarget(): var {
        const c = follow.visible || root.housed ? cards.pageCard() : null;
        if (c && root.housed)
            return { page: c.page, item: c.pageSlot, x: textPanel.inset.left, y: textPanel.inset.top, monitor: textPanel.where?.name ?? "" };
        return c ? { page: c.page, item: c.pageSlot, x: 0, y: 0, monitor: follow.screen?.name ?? "" } : null;
    }

    // A covered spot is cut out of the orb's input too, except the central card's own window.
    function inLayer(item: var): var {
        return item && panel.windowed && item === panel.pageArea ? null : item;
    }

    // A fullscreen window is above the view's layer, so a floating card's page is not put up then.
    function sendWeb() {
        const hidden = (root.housed ? textPanel.covered : root.fullscreenHere) && !root.windowOpen;
        webview.put(hidden ? null : root.bigPage ? root.bigTarget() : root.smallTarget());
        webBeside.put(hidden ? null : root.bigPage ? root.smallTarget() : null);
    }

    onFullscreenHereChanged: root.sendWeb()

    // The name of the special workspace open on a monitor, "" for none.
    function specialOn(monitor: var): string {
        return monitor?.lastIpcObject?.specialWorkspace?.name ?? "";
    }

    // Where the card's window lies on its monitor, for the page drawn over it, or null while
    // something covers the window.
    function windowSpot(): var {
        const t = root.panelToplevel, row = t?.lastIpcObject, on = t?.monitor;
        if (!row?.at || !row.workspace || !on)
            return null;
        const rows = Hyprland.toplevels.values.map(k => k.lastIpcObject).filter(k => k?.at && k.workspace);
        if (Place.covered(row, rows, !!t.workspace?.active, root.specialOn(on)))
            return null;
        return { x: row.at[0] - on.x, y: row.at[1] - on.y, monitor: on.name };
    }

    // Hyprland says nothing when a window moves, so it is asked while a page follows one.
    Timer {
        interval: 100
        repeat: true
        triggeredOnStart: true
        running: root.windowOpen && root.panelState.view === "now" && !!root.panelState.card?.page
        onTriggered: {
            Hyprland.refreshToplevels();
            Hyprland.refreshMonitors();
        }
    }

    // Every 50 ms while a card could hold a page, and every frame while one glides, so the page
    // keeps up with its card.
    Timer {
        interval: 50
        repeat: true
        running: root.cardsUp || root.panelOpen || root.webUp
        onTriggered: root.sendWeb()
    }

    FileView {
        id: earsFile

        property bool seen: false

        path: root.stateDir + "/ears.json"
        watchChanges: true
        printErrors: false
        onFileChanged: earsFile.reload()
        onLoaded: {
            earsFile.seen = true;
            root.ears = root.parse(earsFile.text(), root.ears);
        }
    }

    // The mouth while he speaks: voice/mouth.py writes when the sound starts and which shape
    // shows at each moment, measured from the clip itself.
    FileView {
        id: mouthFile

        property bool seen: false

        path: root.stateDir + "/mouth.json"
        watchChanges: true
        printErrors: false
        onFileChanged: mouthFile.reload()
        onLoaded: {
            mouthFile.seen = true;
            root.mouthTrack = root.parse(mouthFile.text(), root.mouthTrack);
        }
    }

    // The saved mouth delay, ~/.config/diablo/lipsync.json, read again whenever the tuner saves.
    FileView {
        id: lipsyncFile

        property bool seen: false

        path: root.configDir + "/lipsync.json"
        watchChanges: true
        printErrors: false
        onFileChanged: lipsyncFile.reload()
        onLoaded: {
            lipsyncFile.seen = true;
            const ms = Number(root.parse(lipsyncFile.text(), { delay_ms: 0 }).delay_ms);
            root.mouthDelayMs = isFinite(ms) ? Math.max(-400, Math.min(400, Math.round(ms))) : 0;
        }
    }

    FileView {
        id: panelFile

        property bool seen: false

        path: root.stateDir + "/panel.json"
        watchChanges: true
        printErrors: false
        onFileChanged: panelFile.reload()
        onLoaded: {
            const before = root.panelState, was = root.windowOpen && panelFile.seen;
            panelFile.seen = true;
            root.panelState = root.parse(panelFile.text(), root.panelState);
            if (was && Prefs.news(before, root.panelState))
                root.bringWindow();
        }
    }

    Heads {
        id: heads

        facesDir: `${Quickshell.shellDir}/../assets/faces`
    }

    // How long and how often each eye look, mouth shape, drawing of their own heads and whole-mood face has been on screen,
    // per persona: the orb's tally, added to face-usage.json every minute. `diablo-ears faces` reads it.
    property var faceUsage: null

    FileView {
        id: faceUsageFile

        path: root.stateDir + "/face-usage.json"
        printErrors: false
        onLoaded: {
            const saved = root.parse(faceUsageFile.text(), null);
            root.faceUsage = saved && typeof saved === "object" && saved.personas ? saved : FaceUse.empty();
        }
        onLoadFailed: root.faceUsage = FaceUse.empty()
    }

    function keepFaceUsage(take: var) {
        if (root.faceUsage === null || root.testRun)
            return;
        const delta = take();
        if (FaceUse.isEmpty(delta))
            return;
        root.faceUsage = FaceUse.merge(root.faceUsage, delta, Date.now() / 1000);
        faceUsageFile.setText(JSON.stringify(root.faceUsage));
    }

    FileView {
        id: settingsFile

        property bool seen: false

        path: root.stateDir + "/presence-settings.json"
        printErrors: false
        onLoaded: {
            settingsFile.seen = true;
            const kept = Prefs.read(root.parse(settingsFile.text(), {}));
            root.followCursor = kept.follow;
            root.expressive = kept.expressive;
            root.panelWindow = kept.window;
            root.panelPlace = kept.place;
            root.dockPlace = kept.dock;
            root.dockAt = kept.dockAt;
            if (!kept.follow && root.dockPlace && !root.dockPlace.screen)
                root.dockPlace = root.dockOn(root.dockPlace.x, root.dockPlace.y);
            root.prefsKnown = true;
            root.judgeHubDock();
        }
        onLoadFailed: {
            root.prefsKnown = true;
            root.judgeHubDock();
        }
    }

    FileView {
        id: presenceFile

        property bool seen: false

        path: root.stateDir + "/presence.json"
        watchChanges: true
        printErrors: false
        onFileChanged: presenceFile.reload()
        onLoaded: {
            presenceFile.seen = true;
            root.now = Date.now() / 1000;
            const got = root.parse(presenceFile.text(), { cards: [] });
            root.cards = (got.cards ?? []).filter(c => !c?.message);
            root.dropped = got.dropped ?? {};
            root.away = got.away ?? {};
        }
    }

    FileView {
        id: onscreenFile

        property bool seen: false

        path: root.stateDir + "/onscreen.json"
        watchChanges: true
        printErrors: false
        onFileChanged: onscreenFile.reload()
        onLoaded: {
            onscreenFile.seen = true;
            const kept = root.parse(onscreenFile.text(), { indicator: false });
            root.labelled = kept.indicator === true;
            root.hubDock = kept.dock ?? null;
            root.judgeHubDock();
            textPlace.hear(kept.text ?? null);
            pointing.settleOwed();
        }
    }

    // A state file that is not there when the shell starts gets no watch, so on a fresh box the
    // ears' first state, a card or the central card would never be read. Ask again until each loads.
    readonly property var stateFiles: [earsFile, mouthFile, lipsyncFile, panelFile, settingsFile, presenceFile, onscreenFile, deskFile, liveFile, textPlace.file]

    Timer {
        interval: 2000
        repeat: true
        running: root.stateFiles.some(f => !f.seen)
        onTriggered: root.stateFiles.forEach(f => {
            if (!f.seen)
                f.reload();
        })
    }

    // Cards fade on their own; the clock only ticks while one is up.
    Timer {
        interval: 500
        repeat: true
        running: root.cardsLive
        onTriggered: {
            if (!cards.hovered || root.shown.length === 0)
                root.now = Date.now() / 1000;
        }
    }

    // Where the cursor is, asked over Hyprland's own socket: one short request per tick, no
    // process spawned. Hyprland answers "x, y" and hangs up, so each tick connects again. The
    // ticks only run while the orb is up; the rate is below. A request Hyprland never answers is
    // dropped after 250 ms (askTimeout) so the next tick asks again, instead of waiting on it.
    Socket {
        id: hypr

        path: `${Quickshell.env("XDG_RUNTIME_DIR")}/hypr/${Quickshell.env("HYPRLAND_INSTANCE_SIGNATURE")}/.socket.sock`
        onConnectedChanged: {
            if (hypr.connected) {
                hypr.write("cursorpos");
                hypr.flush();
                askTimeout.restart();
            } else {
                askTimeout.stop();
            }
        }
        parser: SplitParser {
            splitMarker: ""
            onRead: data => {
                const m = /(-?\d+(?:\.\d+)?),\s*(-?\d+(?:\.\d+)?)/.exec(data);
                if (m)
                    root.moveCursor(Qt.point(Number(m[1]), Number(m[2])));
                // Hang up first, before Hyprland does, which the socket would log as an error.
                hypr.connected = false;
            }
        }
    }

    // A test's cursor, "x,y"; anything else is ignored.
    function fixCursor(text: string) {
        const p = Place.parsePoint(text);
        if (p)
            root.moveCursor(Qt.point(p.x, p.y));
    }

    // Every answer about the cursor: one that moved it restarts the rest clock.
    function moveCursor(at: point) {
        if (Math.abs(at.x - root.cursor.x) > 0.5 || Math.abs(at.y - root.cursor.y) > 0.5) {
            root.cursor = at;
            root.stirred();
        }
        root.answered();
    }

    // A fresh cursor: the first one after appearing is where he starts.
    function answered() {
        if (root.freshWake) {
            root.freshWake = false;
            follow.snap();
        }
    }

    Timer {
        id: askTimeout

        interval: 250
        onTriggered: hypr.connected = false
    }

    // Following asks as fast as Hyprland answers, one request at a time, so the orb keeps up with
    // the pointer; held still with Control, 30 times a second. The corner only needs the monitor
    // and asks twice a second. Stepped aside, ten times a second notices the pointer moving again.
    Timer {
        interval: root.faceless ? 33 : !root.up || root.tucked ? 100 : !root.followCursor ? (pointing.wantsCursor ? 100 : 500) : root.rest !== "follow" ? 100 : root.frozen ? 33 : 8
        repeat: true
        triggeredOnStart: true
        running: root.up || pointing.wantsCursor || (root.housed && root.webUp)
        onTriggered: {
            if (root.cursorFromFile) {
                cursorFile.reload();
                return;
            }
            if (root.fixedCursor !== "") {
                root.fixCursor(root.fixedCursor);
                return;
            }
            if (!hypr.connected)
                hypr.connected = true;
        }
    }

    Furigana {
        id: furigana

        hubUrl: root.hubUrl
        hubToken: root.hubToken
    }

    // The practice session as the hub sees it, for the practice card, and the player of his takes and the target.
    Coach {
        id: coach

        hubUrl: root.hubUrl
        hubToken: root.hubToken
        player: (urls, token) => {
            coachSound.next = { urls: urls, token: token };
            if (coachSound.running)
                coachSound.running = false;
            else
                coachSound.start();
        }
    }

    // Fetches each wav from the hub (the token stays out of the command line), then plays them one after another.
    // A new play stops the one before: its sh catches TERM and stops the curl or pw-play it waits on, and the new one
    // starts once the old has exited, in a folder of its own so it never reads the old one's half-written wav.
    Process {
        id: coachSound

        property var next: null
        readonly property string script: 'dir="$1/$$"; shift; mkdir -p "$dir" || exit 1; '
            + 'trap \'[ -n "$child" ] && kill "$child" 2>/dev/null; rm -rf "$dir"; exit 143\' TERM; '
            + 'n=0; for url; do n=$((n + 1)); curl -sf --max-time 10 -H "X-Diablo-Token: $DIABLO_COACH_TOKEN" -o "$dir/$n.wav" "$url" & child=$!; wait "$child" || { rm -rf "$dir"; exit 1; }; done; '
            + 'i=1; while [ "$i" -le "$n" ]; do pw-play "$dir/$i.wav" & child=$!; wait "$child"; i=$((i + 1)); done; rm -rf "$dir"'

        function start() {
            const one = coachSound.next;
            coachSound.next = null;
            if (!one)
                return;
            coachSound.environment = { DIABLO_COACH_TOKEN: one.token };
            coachSound.command = ["sh", "-c", coachSound.script, "coach", `${Quickshell.env("XDG_RUNTIME_DIR") || "/tmp"}/diablo-coach`].concat(one.urls);
            coachSound.running = true;
        }

        onRunningChanged: if (!coachSound.running)
            coachSound.start()
    }

    Pointing {
        id: pointing

        stateDir: root.stateDir
        style: theme
        labelled: root.labelled
        staying: textPlace.fixed
        cursor: root.cursor
        passing: boxes.passing
        hubUrl: root.hubUrl
        hubToken: root.hubToken
        locateOrb: function () {
            if (!follow.visible || group.opacity < 0.5)
                return null;
            return { x: (follow.screen?.x ?? 0) + group.x + orbBox.x + orbBox.width / 2, y: (follow.screen?.y ?? 0) + group.y + orbBox.y + orbBox.height / 2 };
        }
    }

    // The orb's own layer: the whole of the cursor's monitor, drawn on but never touched. An
    // empty mask hands every click and hover through to whatever is under it, and it never
    // takes the keyboard. It exists only while the orb is awake or still fading out.
    PanelWindow {
        id: follow

        // The point the orb sits beside: the cursor, except while Control holds him still.
        property point anchor: Qt.point(-1, -1)

        // Where he left the central card while it floats, else the monitor the cursor is on.
        readonly property var kept: root.floating && root.panelPlace ? (Quickshell.screens.find(s => s.name === root.panelPlace.screen) ?? null) : null
        screen: follow.kept ?? (root.dockMode && !root.faceless ? root.dockScreen ?? root.screenAt(follow.anchor) : root.screenAt(follow.anchor))
        visible: group.shown || group.opacity > 0.01 || (root.faceless && root.cardsBeside)
        color: "transparent"
        exclusionMode: ExclusionMode.Ignore
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: root.floating ? WlrKeyboardFocus.OnDemand : WlrKeyboardFocus.None
        WlrLayershell.namespace: "diablo-orb"
        // Everything passes the pointer through, except while Control holds him still (or he
        // sits in the corner): then the cards and the Needs you count take it, so they can be
        // clicked. With the central card
        // open the whole screen takes it, so a click outside closes it.
        mask: Region {
            item: boxes.passing ? null : root.floating ? outside : !root.housed && (root.reachable || root.asked) ? cardsHit : null

            Region {
                item: root.reachable && !boxes.passing ? needsHit : null
            }

            Region {
                item: root.dockMode && !root.faceless && !root.floating && !boxes.passing && group.shown ? dockHit : null
            }

            Region {
                item: root.inLayer(webview.covering)
                intersection: Intersection.Subtract
            }

            Region {
                item: root.inLayer(webBeside.covering)
                intersection: Intersection.Subtract
            }
        }

        anchors {
            top: true
            bottom: true
            left: true
            right: true
        }

        // Beside the cursor, tucked under the pointer's slanted side so it never covers what he
        // points at (Place.orbSpot); near a right or bottom edge, where he and his cards would
        // not fit, it swaps to the other side, and it always stays on the screen.
        readonly property real gap: root.orbGap
        readonly property real edge: root.orbEdge
        readonly property real localX: follow.anchor.x - (follow.screen?.x ?? 0)
        readonly property real localY: follow.anchor.y - (follow.screen?.y ?? 0)
        // How wide he is when awake, his hair or Milim's. Smaller states only shrink him in place, so he and his
        // cards are laid out for this one size and never move as he wakes or dozes.
        readonly property real disc: orb.reach * 1.35
        // His place in the central card's bar, a little lower for a head taller than the disc.
        readonly property real panelTop: 4 + (orb.reach - 56) * 0.25
        // How far he and his cards reach past the cursor: the cards hang beside his face, from
        // its middle down.
        readonly property bool beside: cards.up && !root.housed
        readonly property real reachW: Math.max(follow.disc / 2 - orbBox.width / 2 + group.width,
            follow.beside ? follow.disc + root.cardGap + cards.width : 0)
        readonly property real reachH: group.height + (follow.beside ? Math.max(0, cards.newestHeight - group.height / 2) : 0)
        readonly property var spot: Place.orbSpot({ x: follow.localX, y: follow.localY }, { w: group.width, h: group.height },
            orbBox.width, follow.disc, follow.gap, { x: follow.flipX, y: follow.flipY })
        readonly property var answer: Place.answerSpot({ x: follow.localX, y: follow.localY }, cards.width, follow.size, follow.edge)
        readonly property bool flipX: root.dockMode ? !root.faceless && follow.dockSide.x
            : follow.localX + follow.reachW > follow.width - follow.edge
        readonly property bool flipY: root.dockMode ? !root.faceless && follow.dockSide.y
            : follow.localY + follow.gap + follow.reachH > follow.height - follow.edge
        // Docked: the place under his hand while he drags the orb, else the one kept. The cards open toward the
        // middle of the screen, the half he is not in.
        property var dockHeld: null
        readonly property var dockNow: follow.dockHeld ?? root.dockHere
        readonly property var dockSide: Place.dockSide(follow.dockNow)
        readonly property var dockSpot: Place.dockSpot(follow.dockNow, { w: group.width, h: group.height }, follow.size, follow.edge, root.dockInset)
        readonly property var size: ({ w: follow.width, h: follow.height })
        // The central card, where he left it or in the middle, and under his hand while he drags it.
        property var held: null
        readonly property var panelHome: Place.panelRect(follow.size, follow.edge, panel.want, root.panelPlace)
        readonly property var panelSpot: follow.held ? Object.assign({}, follow.panelHome, follow.held) : follow.panelHome
        // It steps aside while his words are up and neither side of it has room for them.
        property real aside: !follow.held && root.floating && cards.up
            ? Place.makeRoom(follow.panelHome, follow.size, follow.edge, root.cardGap).x - follow.panelHome.x : 0

        Behavior on aside { NumberAnimation { duration: 240; easing.type: Easing.OutCubic } }
        // He sits in the card's corner: once there he moves with it, in the same frame.
        property bool docked: false
        readonly property real targetX: root.floating ? panel.x + 18 : Math.max(follow.edge, Math.min(follow.width - group.width - follow.edge,
            root.dockMode ? follow.dockSpot.x : root.cornered ? follow.width - group.width - 22
            : follow.spot.x))
        readonly property real targetY: root.floating ? panel.y + follow.panelTop : Math.max(follow.edge, Math.min(follow.height - group.height - follow.edge,
            root.dockMode ? follow.dockSpot.y : root.cornered ? follow.height - group.height - 22
            : follow.spot.y))

        property bool ready: false

        Component.onCompleted: {
            follow.ready = true;
            follow.snap();
        }

        // A fresh appearance, or a jump to another monitor, starts where he is, not where the
        // orb last was.
        function snap() {
            if (!follow.ready)
                return;
            follow.anchor = root.faceless && root.planted ? root.planted : root.cursor;
            group.x = follow.targetX;
            group.y = follow.targetY;
            follow.docked = root.floating;
            cards.x = cards.spot.x;
            cards.faceY = cards.spotY;
        }

        Connections {
            target: root

            // The central card closed or became a window: back beside the cursor, even with Control held.
            function onFloatingChanged() {
                follow.docked = false;
                follow.held = null;
                cards.pop();
                if (root.floating) {
                    panel.on = follow.screen;
                    pointing.raise();
                } else if (root.up) {
                    follow.anchor = root.cursor;
                    follow.pin();
                }
            }

            // Control let go: straight back beside the cursor.
            function onFrozenChanged() {
                if (!root.frozen)
                    follow.chase();
            }

            function onCursorChanged() {
                follow.chase();
            }
        }

        // Locked to the cursor, unless the central card is open or Control holds him still: the
        // anchor moves with it and he and his cards are put there in the same tick, not a frame
        // later.
        function chase() {
            if (root.floating || root.frozen || root.faceless)
                return;
            follow.anchor = root.cursor;
            follow.pin();
        }

        // Beside the cursor there is no glide: the orb and the cards go straight to their spots.
        readonly property bool locked: !root.floating && !root.cornered

        // Straight to the target, as while the orb is dragged: no glide.
        function put() {
            group.x = follow.targetX;
            group.y = follow.targetY;
            if (cards.up) {
                cards.x = cards.spot.x;
                cards.faceY = cards.spotY;
            }
            if (root.webUp)
                root.sendWeb();
        }

        function pin() {
            if (!(follow.locked || follow.docked) || !follow.visible)
                return;
            group.x = follow.targetX;
            group.y = follow.targetY;
            if (cards.up) {
                cards.x = cards.spot.x;
                cards.faceY = cards.spotY;
            }
            if (root.webUp)
                root.sendWeb();
        }

        onScreenChanged: {
            if (root.floating)
                panel.on = follow.screen;
            follow.snap();
        }
        onWidthChanged: if (!root.up || group.opacity < 0.05) follow.snap()

        Connections {
            target: root

            // Coming up keeps a pointer that was resting as resting, so a turn starting in the
            // background never flashes him over a video; only a pointer that moved brings him.
            function onUpChanged() {
                if (root.up && !root.resting)
                    restClock.restart();
                if (root.up && group.opacity < 0.05) {
                    root.freshWake = true;
                    follow.snap();
                }
            }

            // Back from fading away: he comes up where the pointer is now.
            function onTuckedChanged() {
                if (!root.tucked && root.up && group.opacity < 0.05)
                    follow.snap();
            }
        }

        readonly property bool cardsAway: cards.up && (Math.abs(cards.x - cards.spot.x) > 0.5 || Math.abs(cards.faceY - cards.spotY) > 0.5)

        FrameAnimation {
            running: follow.visible && (Math.abs(group.x - follow.targetX) > 0.5 || Math.abs(group.y - follow.targetY) > 0.5 || follow.cardsAway)
            onTriggered: {
                if (follow.locked || follow.docked) {
                    follow.pin();
                    return;
                }
                const k = 1 - Math.exp(-frameTime * (root.rest === "corner" && root.followCursor ? 5 : 16));
                group.x += (follow.targetX - group.x) * k;
                group.y += (follow.targetY - group.y) * k;
                if (root.floating && Math.abs(group.x - follow.targetX) <= 1 && Math.abs(group.y - follow.targetY) <= 1)
                    follow.docked = true;
                if (cards.up) {
                    cards.x = cards.spot.x;
                    cards.faceY = cards.spotY;
                }
                if (root.webUp)
                    root.sendWeb();
            }
        }

        Item {
            id: group

            width: orbBox.width
            height: orbBox.height
            readonly property bool shown: root.up && !root.tucked && !root.faceless

            opacity: 0
            scale: root.up ? 1 : 0.6
            transformOrigin: follow.flipX ? Item.Right : Item.Left

            // Fading away over a video is slow, so it never draws the eye; coming back is quick.
            onShownChanged: {
                fade.stop();
                fade.duration = !group.shown && root.up ? 700 : 240;
                fade.to = group.shown ? 1 : 0;
                fade.start();
            }

            NumberAnimation {
                id: fade

                target: group
                property: "opacity"
                easing.type: Easing.OutCubic
            }
            Behavior on scale { NumberAnimation { duration: 280; easing.type: Easing.OutBack } }

            Item {
                id: orbBox

                width: 100 + (orb.reach - 56) * 1.2
                height: root.orbHeight

                Orb {
                    id: orb

                    anchors.centerIn: parent
                    scale: root.awake || orb.lingering ? 1.35 : 0.9
                    visible: follow.visible
                    style: theme
                    mood: root.awake ? (root.ears.state ?? "asleep") : "asleep"
                    control: !!root.ears.loop
                    dictating: !!root.ears.dictation
                    persona: root.ears.persona ?? "diablo"
                    thinkingBehind: root.busy
                    moons: root.moons
                    hovered: needsYou.hovered
                    presenting: (root.cardsBeside || root.floating) && !root.awake && !root.busy
                    // He looks at the card he holds out: which side of him its middle is on.
                    cardSide: !follow.beside ? "" : (cards.x + cards.width / 2 < group.x + orbBox.x + orbBox.width / 2 ? "left" : "right")
                    moment: root.moment
                    mouthTrack: root.mouthTrack
                    mouthDelay: root.mouthDelayMs / 1000
                    facesDir: `${Quickshell.shellDir}/../assets/faces`
                    heads: heads.all
                    felt: root.ears.feeling ?? null

                    Behavior on scale { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
                }

                Timer {
                    interval: 60000
                    repeat: true
                    running: !root.testRun
                    onTriggered: root.keepFaceUsage(orb.takeUsage)
                    Component.onDestruction: root.keepFaceUsage(orb.takeUsage)
                }
            }

            // Docked, the orb is dragged by his disc to any spot: the place under the hand is kept on drop.
            Item {
                id: dockGrip

                x: orbBox.x + (orbBox.width - follow.disc) / 2
                y: orbBox.y + (orbBox.height - follow.disc) / 2
                width: follow.disc
                height: follow.disc
                z: 2
                readonly property bool grabbable: root.dockMode && !root.faceless && !root.floating && group.shown

                HoverHandler {
                    enabled: dockGrip.grabbable
                    cursorShape: dockDrag.active ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                }

                DragHandler {
                    id: dockDrag

                    property point from: Qt.point(0, 0)

                    target: null
                    enabled: dockGrip.grabbable
                    onActiveChanged: {
                        if (dockDrag.active) {
                            dockDrag.from = Qt.point(group.x, group.y);
                            follow.dockHeld = follow.dockNow;
                        } else if (follow.dockHeld) {
                            const at = follow.dockHeld;
                            follow.dockHeld = null;
                            if (Math.abs(at.x - root.dockHere.x) > 0.0005 || Math.abs(at.y - root.dockHere.y) > 0.0005)
                                root.setDock(at.x, at.y);
                        }
                    }
                    onTranslationChanged: {
                        if (!dockDrag.active)
                            return;
                        follow.dockHeld = Place.dockPlace({ x: dockDrag.from.x + dockDrag.translation.x, y: dockDrag.from.y + dockDrag.translation.y },
                            { w: group.width, h: group.height }, follow.size, follow.edge, root.dockInset);
                        follow.put();
                    }
                }
            }

            // The count of what waits on Marcus, on his disc; hovering it lists the asks.
            NeedsYou {
                id: needsYou

                z: 3
                style: theme
                words: root.words
                asks: root.floating ? [] : root.hubNeeds
                flipX: follow.flipX
                upwards: group.y + orbBox.height + 8 + needsYou.listHeight > follow.height - follow.edge
                orbX: orbBox.x
                orbWidth: orbBox.width
                orbHeight: orbBox.height
                discSize: orb.reach * (orb.lit ? 1 : 46 / 56) * orb.scale
            }
        }

        Status {
            id: status

            readonly property var spot: Place.statusSpot({ cx: group.x + orbBox.width / 2, cy: group.y + orbBox.height / 2, r: orb.reach * orb.scale / 2 },
                { w: status.width, h: status.height }, follow.size, follow.edge, 4, follow.flipY)

            x: status.spot.x
            y: status.spot.y
            z: -0.25
            opacity: group.opacity
            visible: follow.visible
            style: theme
            face: orb
            words: root.words
            turns: root.hubTurns
            live: root.hubLive
            heard: root.hubHeard
            moment: root.moment
            step: root.ears.step ?? ""
            hidden: root.floating || root.faceless || textPlace.fixed
            most: Place.statusWidth(follow.disc, root.cardGap)
        }

        // Where the docked orb takes the pointer, so it can be dragged: his disc and nothing else of him.
        Item {
            id: dockHit

            x: group.x + dockGrip.x
            y: group.y + dockGrip.y
            width: dockGrip.grabbable ? dockGrip.width : 0
            height: dockGrip.grabbable ? dockGrip.height : 0
        }

        // Where the Needs you count and its list take the pointer, in the layer's own space: the
        // mask follows this item, which moves itself as the orb glides.
        Item {
            id: needsHit

            x: group.x + needsYou.hit.x
            y: group.y + needsYou.hit.y
            width: group.shown ? needsYou.hit.width : 0
            height: group.shown ? needsYou.hit.height : 0
        }

        // Behind the central card: a click anywhere else closes it.
        MouseArea {
            id: outside

            anchors.fill: parent
            z: -2
            enabled: root.floating
            onClicked: root.setPanel({ open: false, page: "" })
        }

        Item {
            id: floatHome

            anchors.fill: parent
            z: -1
        }

        // The central card, grown out of the orb: it scales up from where he was and he moves
        // into its top left corner. Escape closes it. As a window it is the same card moved into
        // panelTile, so its tab, scroll position and ticks go with it.
        Panel {
            id: panel

            readonly property var spot: follow.panelSpot
            property bool gliding: false
            // The monitor it floats on: it shrinks away there, or is gone at once when the layer leaves it.
            property var on: null

            function glide() {
                panel.gliding = true;
                glideOver.restart();
            }

            parent: root.panelWindow ? tileHome : floatHome
            windowed: root.panelTiled
            orbEnd: 136 + orb.reach - 56
            x: root.panelWindow ? 0 : panel.spot.x + (follow.held ? 0 : follow.aside)
            y: root.panelWindow ? 0 : panel.spot.y
            width: root.panelWindow ? tileHome.width : panel.spot.w
            height: root.panelWindow ? tileHome.height : panel.spot.h
            onXChanged: follow.pin()
            onYChanged: follow.pin()
            onWindowRequested: on => {
                root.setPanelWindow(on);
                panel.forceActiveFocus();
            }

            Behavior on x {
                enabled: panel.gliding
                NumberAnimation { duration: 240; easing.type: Easing.OutCubic }
            }
            Behavior on y {
                enabled: panel.gliding
                NumberAnimation { duration: 240; easing.type: Easing.OutCubic }
            }

            Timer {
                id: glideOver

                interval: 260
                onTriggered: panel.gliding = false
            }

            // Dragged by its bar: under the hand exactly, off the edge too, and back on screen when
            // let go. Let go over another monitor it lives there.
            property point from: Qt.point(0, 0)
            onGrabbed: {
                panel.gliding = false;
                panel.from = Qt.point(panel.x, panel.y);
                ghosts.lift();
            }
            onDragged: (dx, dy) => follow.held = { x: panel.from.x + dx, y: panel.from.y + dy }
            onDropped: (px, py) => {
                const here = follow.screen;
                const there = root.screenAt(Qt.point(here.x + px, here.y + py)) ?? here;
                const home = there === here ? follow.panelHome : Place.panelRect({ w: there.width, h: there.height }, follow.edge, panel.want);
                const at = { x: here.x + panel.x - there.x, y: here.y + panel.y - there.y, w: home.w, h: home.h };
                root.panelPlace = Object.assign({ screen: there.name }, Place.panelPlace(at, { w: there.width, h: there.height }, follow.edge));
                if (there === here)
                    panel.glide();
                follow.held = null;
                ghosts.drop();
                root.keepPrefs();
            }
            onCentreRequested: {
                panel.glide();
                follow.anchor = Qt.point((follow.screen?.x ?? 0) + follow.width / 2, (follow.screen?.y ?? 0) + follow.height / 2);
                root.panelPlace = null;
                root.keepPrefs();
            }

            style: theme
            visible: root.panelMode !== "" || (!root.panelWindow && panelGrow.xScale > 0.05 && panel.on === follow.screen)
            opacity: root.floating || root.panelWindow ? 1 : 0
            view: root.panelState.view ?? "settings"
            card: root.liveCard(root.panelState.card ?? null)
            lipsyncDelay: root.mouthDelayMs / 1000
            commands: cardCommands
            base: Place.panelRect({ w: follow.width, h: follow.height }, follow.edge)
            room: Place.panelRoom({ w: follow.width, h: follow.height }, follow.edge)
            onItemToggled: (section, item, done) => root.tick(section, item, done)
            onOpenWhole: whole => root.setPanel({ open: true, view: "now", card: whole, page: "" })
            page: root.panelState.page ?? ""
            pageAt: root.panelState.page_at ?? 0
            followCursor: root.followCursor
            dockPlace: root.dockHere
            onDockPicked: (x, y) => root.setDock(x, y)
            labelled: root.labelled
            onLabelToggled: on => root.setLabelled(on)
            textPanel: textPlace.fixed
            textCorner: textPlace.corner
            onTextPanelToggled: on => textPlace.choose({ mode: on ? "panel" : "beside" })
            onTextCornerPicked: corner => textPlace.choose({ corner: corner })
            earsUrl: Quickshell.env("DIABLO_EARS_URL") || "http://127.0.0.1:8758"
            facesDir: `${Quickshell.shellDir}/../assets/faces`
            hubUrl: root.hubUrl
            hubToken: root.hubToken
            readings: furigana
            spokenWords: root.hubWords
            tasks: root.hubTasks
            hubLoad: root.hubLoad
            focus: root.panelOpen
            Keys.onEscapePressed: event => {
                if (root.floating)
                    root.setPanel({ open: false, page: "" });
                else
                    event.accepted = false;
            }
            onCloseRequested: root.setPanel({ open: false, page: "" })
            onViewRequested: view => root.setPanel({ view: view, page: "" })
            onFollowChanged: on => root.setFollow(on)
            expressive: root.expressive
            onExpressiveToggled: on => root.setExpressive(on)
            mouthDelayMs: root.mouthDelayMs
            onTuneMouthRequested: {
                if (root.floating)
                    root.setPanel({ open: false, page: "" });
                Quickshell.execDetached(["sh", "-c", 'pgrep -f "$1" >/dev/null || exec qs -n -p "$1"', "sh", `${Quickshell.shellDir}/tuner.qml`]);
            }

            Behavior on opacity { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }

            transform: Scale {
                id: panelGrow

                origin.x: group.x + orbBox.width / 2 - panel.x
                origin.y: group.y + orbBox.height / 2 - panel.y
                xScale: root.floating || root.panelWindow ? 1 : 0.05
                yScale: panelGrow.xScale

                Behavior on xScale {
                    enabled: !root.panelWindow
                    NumberAnimation { duration: 380; easing.type: Easing.OutCubic }
                }
            }

            // Clicks on the card itself stay in it.
            MouseArea {
                anchors.fill: parent
                z: -1
                onClicked: {}
            }
        }

        Item {
            id: cardsHome

            anchors.fill: parent
            // Behind him, so a card swinging round to his other side passes behind the orb.
            z: -0.5
        }

        Roll {
            id: cards

            parent: root.housed ? textPanel.home : cardsHome

            // Beside the central card while it floats, on its left when there is room (Place.bubbleSide).
            readonly property var side: Place.bubbleSide({ x: panel.x, w: panel.width }, follow.size, follow.edge, root.cardGap, theme.cardWidth + theme.cardStagger)
            readonly property real spotY: root.housed ? 0 : root.floating ? panel.y + follow.panelTop + orbBox.height / 2 : root.faceless ? follow.answer.y : group.y + orbBox.height / 2
            readonly property var spot: root.housed ? { x: 0, right: true } : root.floating ? Place.bubbleRect({ x: panel.x, w: panel.width }, cards.side, root.cardGap)
                : root.faceless ? follow.answer : Place.cardRect({ cx: group.x + orbBox.width / 2, r: follow.disc / 2 }, { w: cards.width }, follow.size,
                follow.edge, root.cardGap, { x: follow.flipX })
            rightSide: cards.spot.right
            over: !root.floating && !root.housed && (root.faceless ? follow.answer.over : follow.flipY)
            onRightSideChanged: if (root.floating) cards.pop()

            width: root.housed ? textPanel.home.width : root.floating ? cards.side.w : root.faceless ? theme.answerWidth : theme.cardWidth + theme.cardStagger
            stagger: root.faceless || root.housed ? 0 : theme.cardStagger
            size: root.faceless ? theme.read : theme.body
            closable: !root.faceless || root.asked || (root.reachable && !root.housed)
            screenHeight: root.housed ? textPanel.most : follow.height
            most: cards.screenHeight * (root.housed ? 0.5 : 0.65)
            count: root.housed ? 3 : 10
            edge: root.housed ? 0 : follow.edge
            // A stack that appears starts on its spot and grows out of him from there.
            onUpChanged: {
                if (cards.up) {
                    cards.x = cards.spot.x;
                    cards.faceY = cards.spotY;
                }
            }

            style: theme
            cards: root.shown
            off: c => root.gone(c)
            veiled: c => c.kind === "words" && root.inHistory
            talking: root.talking
            pointed: root.housed ? root.webUp && textPanel.covers(root.cursor) : root.reachable && root.webUp && cards.covers(Qt.point(root.cursor.x - (follow.screen?.x ?? 0), root.cursor.y - (follow.screen?.y ?? 0)))
            still: root.still
            labelled: root.labelled
            expressive: root.expressive
            lipsyncDelay: root.mouthDelayMs / 1000
            unsent: root.unsent
            spoken: root.hubWords
            commands: cardCommands
            readings: furigana
            coach: coach
            onExpressiveToggled: on => root.setExpressive(on)
            onAct: verb => root.callAct(verb)
            onClose: id => root.closeCard(id)
            onPick: (id, index) => root.answerCard(id, index)
            onOpenWhole: whole => root.setPanel({ open: true, view: "now", card: whole, page: "" })
            onDismiss: id => {
                if (cardCommands.running(id))
                    return;
                cardCommands.release(id);
                root.dismissCard(id);
                root.putAway(id);
            }
        }

        Item {
            id: cardsHit

            x: cards.x
            y: cards.upper
            width: cards.up ? cards.width : 0
            height: cards.up ? cards.lower - cards.upper : 0
        }
    }

    TextPanel {
        id: textPanel

        style: theme
        place: textPlace
        face: orb
        cards: cards
        words: root.words
        turns: root.hubTurns
        live: root.hubLive
        heard: root.hubHeard
        moment: root.moment
        step: root.ears.step ?? ""
        on: root.housed
        bare: root.faceless
        touchable: !root.faceless || root.asked
        passing: boxes.passing
        taken: Desk.islandTakes(island.showing)
        under: field.reach
        pages: [webview.covering, webBeside.covering].map(item => root.housed && item !== panel.pageArea ? item : null)
        fallback: root.cursorScreen
        still: root.still
    }

    // The central card as a normal window, tiled, moved, focused and closed like any other.
    FloatingWindow {
        id: panelTile

        title: "Diablo card"
        visible: false
        color: theme.base
        implicitWidth: 1240
        implicitHeight: 900
        minimumSize: Qt.size(340, 260)
        onClosed: Qt.callLater(root.setPanel, { open: false, page: "" })

        Item {
            id: tileHome

            anchors.fill: parent
        }
    }

    // Set, not bound: closing the window from outside sets visible itself, which would end a binding.
    onWindowOpenChanged: {
        panelTile.visible = root.windowOpen;
        if (root.windowOpen)
            panel.forceActiveFocus();
    }

    // While the card is dragged its layer ends at its own monitor, so the others show a picture
    // of it where it reaches over them.
    QtObject {
        id: ghosts

        property string picture: ""
        property var grab: null
        property bool up: false

        function lift() {
            if (Quickshell.screens.length < 2)
                return;
            ghosts.up = true;
            panel.grabToImage(got => {
                if (!ghosts.up)
                    return;
                ghosts.grab = got;
                ghosts.picture = got.url;
            });
        }

        function drop() {
            ghosts.up = false;
            ghosts.picture = "";
            ghosts.grab = null;
        }
    }

    Variants {
        model: ghosts.up ? Quickshell.screens.filter(s => s !== follow.screen) : []

        PanelWindow {
            id: ghost

            required property var modelData

            screen: ghost.modelData
            color: "transparent"
            exclusionMode: ExclusionMode.Ignore
            WlrLayershell.layer: WlrLayer.Overlay
            WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
            WlrLayershell.namespace: "diablo-orb-drag"
            mask: Region {}

            anchors {
                top: true
                bottom: true
                left: true
                right: true
            }

            Image {
                x: (follow.screen?.x ?? 0) + panel.x - ghost.modelData.x
                y: (follow.screen?.y ?? 0) + panel.y - ghost.modelData.y
                width: panel.width
                height: panel.height
                source: ghosts.picture
            }
        }
    }
}
