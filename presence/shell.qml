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
// lingerMs after the last of those before he fades out. The setting "follow the cursor" off puts
// him in the bottom right corner of the cursor's monitor instead.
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
import "prefs.js" as Prefs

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
        settingsFile.setText(Prefs.write({ follow: root.followCursor, expressive: root.expressive, window: root.panelWindow, place: root.panelPlace }));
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

    // Awake is only what Marcus started by talking to him: a turn he is listening to, thinking
    // on or answering, a voice loop, dictation. It picks the big orb and the words beside it;
    // everything else is the small grey one, while he is up at all: "waking" comes
    // before the wake is checked, so a refused one would flash him up, and answers still
    // thinking in the background or a passing moment are not Marcus talking to him.
    readonly property bool awake: ["listening", "thinking", "speaking"].includes(root.ears.state ?? "asleep")
        || !!root.ears.loop || !!root.ears.dictation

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
        needsOne: "{n} thing needs you", needsMany: "{n} things need you", waitingFallback: "Waiting for you" })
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
        || root.cardsUp || root.floating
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
    readonly property bool needed: root.awake || root.moment !== "" || root.cardsUp || root.floating || needsYou.hovered
    // Done with what he was needed for, he stays beside a still pointer for one more rest.
    onNeededChanged: if (!root.needed) root.stirred()
    // The cursor's monitor shows a fullscreen window, as Hyprland reports it over its event socket.
    readonly property bool fullscreenHere: !!follow.screen && !!Hyprland.monitorFor(follow.screen)?.activeWorkspace?.hasFullscreen
    readonly property string rest: Place.restSpot(root.resting, root.needed, root.fullscreenHere)
    // Faded out over a fullscreen window until the pointer moves; his layer is unmapped meanwhile.
    readonly property bool tucked: root.up && root.rest === "away"
    // Where the orb is placed: the corner of the monitor, or beside the cursor.
    readonly property bool cornered: !root.followCursor || root.rest === "corner"

    function hubLine(line: string) {
        const got = root.parse(line, null);
        if (!got)
            return;
        if (got.hub !== undefined) {
            root.hubUrl = Quickshell.env("DIABLO_HUB_URL") || got.hub.url || "";
            root.hubToken = Quickshell.env("DIABLO_HUB_TOKEN") || got.hub.token || "";
            return;
        }
        if (got.hubload !== undefined) {
            root.hubLoad = got.hubload;
            return;
        }
        root.hubSeen = Date.now();
        root.clock = root.hubSeen;
        if (got.words !== undefined) {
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
        const card = root.wordsDone ? null : Cap.mine(root.hubWords, root.wordsAt);
        if (root.hubWords?.section === "practice" && root.answers.some(c => c.kind === "practice"))
            return null;
        const here = root.active || root.moment !== "" || (root.followCursor && lingerClock.running) || root.floating || root.answers.length > 0
            || root.wordsShown === root.hubWords?.id;
        const inHistory = root.floating && (root.panelState.view ?? "settings") === "history";
        return card && here && !inHistory && !root.wasPutAway(card) ? card : null;
    }
    property string wordsShown: ""
    onWordsCardChanged: if (root.wordsCard)
        Qt.callLater(() => root.wordsShown = root.hubWords?.id ?? "")
    readonly property var shown: Cap.among(root.answers, root.wordsCard)
    readonly property bool cardsLive: root.allCards.some(c => root.alive(c))

    // Cards the hub took down, {id: when} from presence.json: gone whatever their command does.
    property var dropped: ({})
    onDroppedChanged: Object.keys(root.dropped).forEach(id => cardCommands.forget(id, root.dropped[id]))

    function takenDown(c: var): bool {
        return c.id in root.dropped && root.dropped[c.id] >= (c.at ?? 0);
    }

    // A card put away by a click or its close button, kept by when it was shown: the same id
    // shown again later comes up as usual.
    function putAway(id: string) {
        const c = root.wordsCard?.id === id ? root.wordsCard : root.allCards.find(k => k?.id === id);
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
        const c = root.allCards.find(k => k?.id === id);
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

    // The cards on screen, kept by id: `shown` is a new array on every clock tick, and a
    // Repeater over it would rebuild every card each time, restarting a playing video.
    ListModel {
        id: cardModel
    }

    onShownChanged: {
        const ids = root.shown.map(c => c.id);
        for (let i = cardModel.count - 1; i >= 0; i--) {
            if (!ids.includes(cardModel.get(i).cid))
                cardModel.remove(i);
        }
        const have = [];
        for (let i = 0; i < cardModel.count; i++)
            have.push(cardModel.get(i).cid);
        for (const c of root.shown) {
            const json = JSON.stringify(c);
            const at = have.indexOf(c.id);
            if (at < 0)
                cardModel.append({ cid: c.id, json: json });
            else if (cardModel.get(at).json !== json)
                cardModel.setProperty(at, "json", json);
        }
        for (let i = 0; i < root.shown.length; i++) {
            let at = -1;
            for (let j = i; j < cardModel.count; j++) {
                if (cardModel.get(j).cid === root.shown[i].id) {
                    at = j;
                    break;
                }
            }
            if (at > i)
                cardModel.move(at, i, 1);
        }
    }

    // The orb's geometry beside the cursor.
    readonly property real orbGap: 26
    readonly property real orbEdge: 12
    readonly property real orbHeight: 100
    // Between his disc and the cards beside it.
    readonly property real cardGap: 12
    // How far below his middle the cards start: level with it, or under the pill when it shows.
    readonly property real cardClear: group.sideHeight > 0 ? group.sideHeight / 2 + root.cardGap : 0

    readonly property bool cardsUp: root.shown.length > 0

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

        function put(t: var) {
            let msg = { page: "" };
            if (t && t.item && t.item.width > 0) {
                const p = t.item.mapToItem(null, 0, 0);
                msg = { page: t.page, x: Math.round(t.x + p.x), y: Math.round(t.y + p.y), w: Math.round(t.item.width), h: Math.round(t.item.height),
                    monitor: t.monitor };
            }
            const line = JSON.stringify(msg);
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
        }

        command: ["env", "LD_PRELOAD=/usr/lib/libgtk4-layer-shell.so", "python3", Quickshell.shellPath("webcard.py")]
        stdinEnabled: true
        onExited: web.sent = ""
    }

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
        return spot ? Object.assign({ page: root.bigPage, item: panel.pageArea }, spot) : null;
    }

    // The newest card beside him with a page.
    function smallTarget(): var {
        if (!follow.visible || !cards.showing || grow.xScale < 0.999 || cardColumn.scale < 0.999)
            return null;
        for (let i = cardColumn.children.length - 1; i >= 0; i--) {
            const c = cardColumn.children[i];
            if (c && c.page && c.visible && c.scale > 0.999)
                return { page: c.page, item: c.pageSlot, x: 0, y: 0, monitor: follow.screen?.name ?? "" };
        }
        return null;
    }

    function sendWeb() {
        webview.put(root.bigPage ? root.bigTarget() : root.smallTarget());
        webBeside.put(root.bigPage ? root.smallTarget() : null);
    }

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

    // Milim's drawings and the moments that wear them, read once: they change only with the code.
    property var milimFaces: null
    property var milimMoments: null

    FileView {
        path: `${Quickshell.shellDir}/../assets/faces/milim/faces.json`
        onLoaded: root.milimFaces = root.parse(text(), null)
    }

    FileView {
        path: `${Quickshell.shellDir}/../assets/faces/milim/moments.json`
        onLoaded: root.milimMoments = root.parse(text(), null)
    }

    // How long and how often each eye look, mouth shape, drawing of Milim's and whole-mood face has been on screen,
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
            root.prefsKnown = true;
        }
        onLoadFailed: root.prefsKnown = true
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
            root.labelled = root.parse(onscreenFile.text(), { indicator: false }).indicator === true;
        }
    }

    // A state file that is not there when the shell starts gets no watch, so on a fresh box the
    // ears' first state, a card or the central card would never be read. Ask again until each loads.
    readonly property var stateFiles: [earsFile, mouthFile, lipsyncFile, panelFile, settingsFile, presenceFile, onscreenFile]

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
            if (!cardArea.containsMouse || root.shown.length === 0)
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
        interval: !root.up || root.tucked ? 100 : !root.followCursor ? (pointing.wantsCursor ? 100 : 500) : root.rest !== "follow" ? 100 : root.frozen ? 33 : 8
        repeat: true
        triggeredOnStart: true
        running: root.up || pointing.wantsCursor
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

    Pointing {
        id: pointing

        stateDir: root.stateDir
        style: theme
        labelled: root.labelled
        cursor: root.cursor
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
        screen: follow.kept ?? root.screenAt(follow.anchor)
        visible: group.shown || group.opacity > 0.01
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
            item: root.floating ? outside : root.reachable ? cards : null

            Region {
                item: root.reachable ? needsHit : null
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
        // How wide he is when awake, his disc or Milim's hair. Smaller states only shrink him in place, so he and his
        // cards are laid out for this one size and never move as he wakes or dozes.
        readonly property real disc: orb.reach * 1.35
        // His place in the central card's bar, a little lower for Milim's taller hair.
        readonly property real panelTop: 4 + (orb.reach - 56) * 0.25
        // How far he and his cards reach past the cursor: the cards hang beside his face, from
        // its middle down.
        readonly property real reachW: Math.max(follow.disc / 2 - orbBox.width / 2 + group.width,
            cards.showing ? follow.disc + root.cardGap + cards.width : 0)
        readonly property real reachH: group.height + (cards.showing ? Math.max(0, root.cardClear + cards.height - group.height / 2) : 0)
        readonly property var spot: Place.orbSpot({ x: follow.localX, y: follow.localY }, { w: group.width, h: group.height },
            orbBox.width, follow.disc, follow.gap, { x: follow.flipX, y: follow.flipY })
        readonly property bool flipX: root.followCursor && follow.localX + follow.reachW > follow.width - follow.edge
        readonly property bool flipY: root.followCursor && follow.localY + follow.gap + follow.reachH > follow.height - follow.edge
        readonly property var size: ({ w: follow.width, h: follow.height })
        // The central card, where he left it or in the middle, and under his hand while he drags it.
        property var held: null
        readonly property var panelHome: Place.panelRect(follow.size, follow.edge, panel.want, root.panelPlace)
        readonly property var panelSpot: follow.held ? Object.assign({}, follow.panelHome, follow.held) : follow.panelHome
        // It steps aside while his words are up and neither side of it has room for them.
        property real aside: !follow.held && root.floating && cards.showing
            ? Place.makeRoom(follow.panelHome, follow.size, follow.edge, root.cardGap).x - follow.panelHome.x : 0

        Behavior on aside { NumberAnimation { duration: 240; easing.type: Easing.OutCubic } }
        // He sits in the card's corner: once there he moves with it, in the same frame.
        property bool docked: false
        readonly property real targetX: root.floating ? panel.x + 18 : Math.max(follow.edge, Math.min(follow.width - group.width - follow.edge,
            root.cornered ? follow.width - group.width - 22
            : follow.spot.x))
        readonly property real targetY: root.floating ? panel.y + follow.panelTop : Math.max(follow.edge, Math.min(follow.height - group.height - follow.edge,
            root.cornered ? follow.height - group.height - 22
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
            follow.anchor = root.cursor;
            group.x = follow.targetX;
            group.y = follow.targetY;
            follow.docked = root.floating;
            cards.x = cards.spot.x;
            cards.y = cards.spot.y;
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
            if (root.floating || root.frozen)
                return;
            follow.anchor = root.cursor;
            follow.pin();
        }

        // Beside the cursor there is no glide: the orb and the cards go straight to their spots.
        readonly property bool locked: !root.floating && !root.cornered

        function pin() {
            if (!(follow.locked || follow.docked) || !follow.visible)
                return;
            group.x = follow.targetX;
            group.y = follow.targetY;
            if (cards.showing) {
                cards.x = cards.spot.x;
                cards.y = cards.spot.y;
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

        // Anything that moves a spot without the cursor moving (a card added, the pill growing,
        // the monitor's size) is caught up on the next frame. The only glides are stepping aside
        // to the corner, an unhurried drift, and moving into and out of the central card. A card
        // on its way out stays put.
        readonly property bool cardsAway: cards.showing && (Math.abs(cards.x - cards.spot.x) > 0.5 || Math.abs(cards.y - cards.spot.y) > 0.5)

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
                if (cards.showing) {
                    cards.x = cards.spot.x;
                    cards.y = cards.spot.y;
                }
                if (root.webUp)
                    root.sendWeb();
            }
        }

        Item {
            id: group

            // The pill and the live line under it, on the orb's far side from the cursor.
            readonly property real sideWidth: Math.max(pill.visible ? pill.width : 0, liveLine.visible ? liveLine.width : 0)
            readonly property real sideHeight: (pill.visible ? pill.height : 0) + (liveLine.visible ? (pill.visible ? 4 : 0) + liveLine.height : 0)
            width: orbBox.width + (group.sideWidth > 0 ? 8 + group.sideWidth : 0)
            height: orbBox.height
            readonly property bool shown: root.up && !root.tucked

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

            // The orb sits nearest the cursor, its words on the far side.
            Item {
                id: orbBox

                x: follow.flipX ? group.width - width : 0
                // One size in every state: dozing only scales the orb down around its centre.
                // Milim's hair is wider than his disc, so her words start further out.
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
                    presenting: (root.cardsUp || root.floating) && !root.awake && !root.busy
                    // He looks at the card he holds out: which side of him its middle is on.
                    cardSide: !cards.showing ? "" : (cards.x + cards.width / 2 < group.x + orbBox.x + orbBox.width / 2 ? "left" : "right")
                    moment: root.moment
                    mouthTrack: root.mouthTrack
                    mouthDelay: root.mouthDelayMs / 1000
                    facesDir: `${Quickshell.shellDir}/../assets/faces`
                    milim: root.milimFaces && root.milimMoments ? { faces: root.milimFaces, moments: root.milimMoments } : null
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

            // What he is doing, in words, so the colours never need learning.
            Rectangle {
                id: pill

                // Words only while he is doing something; holding out a card says it already.
                visible: (root.awake || root.busy || root.moment !== "") && !root.floating
                x: follow.flipX ? group.sideWidth - width : orbBox.width + 8
                y: (orbBox.height - group.sideHeight) / 2
                width: label.implicitWidth + 24 + (dots.visible ? dots.width + 6 : 0)
                height: 30
                radius: 15
                color: Qt.rgba(0.06, 0.07, 0.08, 0.92)
                border.width: 1
                border.color: Qt.rgba(orb.hue.r, orb.hue.g, orb.hue.b, 0.6)

                Behavior on border.color { ColorAnimation { duration: 200 } }

                // Busy: thinking, a tool step, an answer held back, until the turn is over.
                readonly property bool working: root.moment === "" && !orb.dictating
                    && (orb.mood === "thinking" || (orb.mood !== "speaking" && orb.mood !== "listening" && orb.thinkingBehind))

                Text {
                    id: label

                    x: 12
                    anchors.verticalCenter: parent.verticalCenter
                    color: theme.text
                    font.family: theme.family
                    font.pixelSize: theme.normal
                    textFormat: Text.StyledText
                    // Who is on first, in her or his colour, then what he is doing.
                    readonly property string who: orb.persona === "milim" ? "Milim" : "Diablo"
                    text: `<b><font color="${orb.hornHue}">${label.who}</font></b><font color="${theme.faint}"> · </font>${label.doing.replace(/&/g, "&amp;").replace(/</g, "&lt;")}`
                    readonly property string doing: root.moment !== "" ? root.moment
                        : orb.dictating ? "dictating"
                        : orb.mood === "thinking" && root.ears.step ? root.ears.step
                        : orb.mood === "thinking" ? "thinking"
                        : orb.control && (orb.mood === "listening" || orb.mood === "asleep") && !root.busy ? "speech control"
                        : orb.mood === "asleep" && orb.thinkingBehind ? "working"
                        : orb.mood === "waking" ? "listening"
                        : orb.mood
                }

                // Three dots that take turns, so a long step never looks like a stall.
                Row {
                    id: dots

                    property int lit: 0

                    x: label.x + label.implicitWidth + 6
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 3
                    visible: pill.working

                    Repeater {
                        model: 3

                        Rectangle {
                            required property int index

                            width: 4
                            height: 4
                            radius: 2
                            color: orb.hue
                            opacity: dots.lit === index ? 1 : 0.3

                            Behavior on opacity { NumberAnimation { duration: 160 } }
                        }
                    }

                    Timer {
                        interval: 320
                        repeat: true
                        running: dots.visible && follow.visible
                        onTriggered: dots.lit = (dots.lit + 1) % 3
                    }
                }
            }

            // What he is doing now and for how long, or the receipt when Marcus spoke mid-turn.
            LiveLine {
                id: liveLine

                style: theme
                words: root.words
                turns: root.hubTurns
                live: root.hubLive
                heard: root.hubHeard
                visible: liveLine.text !== "" && !root.floating
                x: follow.flipX ? group.sideWidth - width : orbBox.width + 8
                y: pill.visible ? pill.y + pill.height + 4 : (orbBox.height - height) / 2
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
            page: root.panelState.page ?? ""
            pageAt: root.panelState.page_at ?? 0
            followCursor: root.followCursor
            labelled: root.labelled
            onLabelToggled: on => root.setLabelled(on)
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

        // The cards, grown out of the orb: their spot is worked out by Place.cardRect from where
        // the orb is now, on his far side from the cursor, and they scale up from the point
        // nearest him.
        Item {
            id: cards

            // Behind him, so a card swinging round to his other side passes behind the orb.
            z: -0.5

            // Beside the central card while it floats, on its left when there is room (Place.bubbleSide).
            readonly property var side: Place.bubbleSide({ x: panel.x, w: panel.width }, follow.size, follow.edge, root.cardGap, theme.cardWidth)
            readonly property var spot: root.floating ? Place.bubbleRect({ x: panel.x, w: panel.width }, cards.side, Math.max(1, cardColumn.implicitHeight),
                    panel.y + follow.panelTop + orbBox.height / 2, follow.size, follow.edge, root.cardGap, cardModel.count > 1)
                : Place.cardRect({ cx: group.x + orbBox.x + orbBox.width / 2, cy: group.y + orbBox.height / 2,
                    r: follow.disc / 2, side: group.sideHeight / 2,
                    rows: { x: group.x + (follow.flipX ? 0 : orbBox.width + 8), y: group.y + (orbBox.height - group.sideHeight) / 2,
                        w: group.sideWidth, h: group.sideHeight } },
                { w: cards.width, h: Math.max(1, cardColumn.implicitHeight) }, follow.size,
                follow.edge, root.cardGap, { x: follow.flipX, y: follow.flipY, newest: cardModel.count > 1 })
            readonly property bool onRight: cards.spot.right
            onOnRightChanged: if (root.floating) cards.pop()

            // A stack that changes sides grows out of him again there instead of sweeping over the card.
            function pop() {
                if (cards.showing)
                    popUp.restart();
            }

            width: root.floating ? cards.side.w : theme.cardWidth
            height: cardColumn.implicitHeight
            readonly property bool showing: root.cardsUp

            // A stack that appears starts on its spot and grows out of him from there.
            onShowingChanged: {
                if (cards.showing && grow.xScale < 0.2) {
                    cards.x = cards.spot.x;
                    cards.y = cards.spot.y;
                }
            }

            visible: cards.showing || grow.xScale > 0.05
            opacity: cards.showing ? 1 : 0

            Behavior on opacity { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }

            transform: Scale {
                id: grow

                origin.x: cards.spot.originX
                origin.y: cards.spot.originY
                xScale: cards.showing ? 1 : 0.15
                yScale: cards.showing ? 1 : 0.15

                Behavior on xScale { NumberAnimation { duration: 320; easing.type: Easing.OutBack; easing.overshoot: 1.2 } }
                Behavior on yScale { NumberAnimation { duration: 320; easing.type: Easing.OutBack; easing.overshoot: 1.2 } }
            }

            HoverHandler {
                id: cardArea

                readonly property bool containsMouse: hovered
            }

            Column {
                id: cardColumn

                width: parent.width
                spacing: 10
                transformOrigin: cards.onRight ? Item.TopLeft : Item.TopRight

                ParallelAnimation {
                    id: popUp

                    NumberAnimation { target: cardColumn; property: "scale"; from: 0.2; to: 1; duration: 280; easing.type: Easing.OutBack; easing.overshoot: 1.2 }
                    NumberAnimation { target: cardColumn; property: "opacity"; from: 0; to: 1; duration: 180 }
                }

                Repeater {
                    model: cardModel

                    Card {
                        required property string json
                        required property int index

                        style: theme
                        width: cards.width
                        labelled: root.labelled
                        expressive: root.expressive
                        onExpressiveToggled: on => root.setExpressive(on)
                        lipsyncDelay: root.mouthDelayMs / 1000
                        info: JSON.parse(json)
                        unsent: root.unsent[info.id] === true
                        spoken: root.hubWords
                        commands: cardCommands
                        readings: furigana
                        // The card nearest his face points its square corner at him.
                        tail: index === (cards.spot.below ? 0 : cardModel.count - 1) ? cards.spot.corner : ""
                        // A card after the first grows out of the stack the same way.
                        transformOrigin: cards.spot.below ? Item.Top : Item.Bottom
                        scale: 0.6
                        opacity: 0
                        Component.onCompleted: {
                            scale = 1;
                            opacity = 1;
                        }

                        Behavior on scale { NumberAnimation { duration: 280; easing.type: Easing.OutBack } }
                        Behavior on opacity { NumberAnimation { duration: 180 } }

                        onAct: verb => root.callAct(verb)
                        onClose: id => root.closeCard(id)
                        onPick: (id, index) => root.answerCard(id, index)
                        onDismiss: id => {
                            if (cardCommands.running(id))
                                return;
                            cardCommands.release(id);
                            root.dismissCard(id);
                            root.putAway(id);
                        }
                    }
                }
            }
        }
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
