import QtQuick
import QtQuick.Window
import ".."
import "../place.js" as Place
import "../marks.js" as Mk
import "../captions.js" as Cap

// Diablo's pieces drawn offscreen, for scripts/presence-shots.sh: no compositor, no layer
// shell, no real state. Each scene lays the orb, cards and central card out the way shell.qml
// does (the same Place geometry), grabs the window to a PNG and quits.
//     QT_QPA_PLATFORM=offscreen qml presence/preview/Preview.qml -- SCENE OUT.png FACES_DIR [EARS_URL] [HUB_URL]
Window {
    id: win

    readonly property var args: Qt.application.arguments.slice(Qt.application.arguments.indexOf("--") + 1)
    readonly property string scene: args[0] ?? "card-below"
    readonly property string out: args[1] ?? "preview.png"
    readonly property string faces: args[2] ?? ""
    readonly property string ears: args[3] ?? "http://127.0.0.1:18758"
    readonly property string hub: args[4] ?? "http://127.0.0.1:18755"
    readonly property var diagram: { try { return JSON.parse(args[5] ?? "[]"); } catch (e) { return []; } }

    readonly property var heads: { try { return JSON.parse(args[6] ?? "{}"); } catch (e) { return {}; } }

    // A spoken reply part way through, for the read-along scenes: the first line said, the second
    // being said with its fourth word under way at the moment of the grab, the third still to come.
    readonly property real t0: Date.now() / 1000
    function captionLines(grabS) {
        const now = win.t0 + grabS;
        const spans = n => Array.from({ length: n }, (_, i) => i < 3 ? [i * 0.25, (i + 1) * 0.25] : i === 3 ? [0.75, 2.6] : [2.6 + (i - 4) * 0.3, 2.9 + (i - 4) * 0.3]);
        return [
            { text: "Good evening, sir.", at: now - 4, words: spans(3) },
            { text: "The build finished and every test passed on the first try.", at: now - 1.2, words: spans(11) },
            { text: "Shall I open the pull request?", at: now + 6, words: spans(6) }
        ];
    }
    // The same reply with its expression cues, for the expressive text.
    function cuedLines(grabS) {
        const cues = [[[0, "[calm]"]], [[0, "[satisfied]"], [3, "[break]"], [9, "<slow>"], [11, "</slow>"]], [[0, "[curious]"]]];
        return win.captionLines(grabS).map((line, i) => Object.assign(line, { cues: cues[i] }));
    }
    // A reply with a link wider than the card, so the caption has to break inside it, the link
    // being said at the moment of the grab.
    function linkLines(grabS) {
        const now = win.t0 + grabS;
        const spans = n => Array.from({ length: n }, (_, i) => i < 7 ? [i * 0.3, (i + 1) * 0.3] : i === 7 ? [2.1, 4.6] : [4.6 + (i - 8) * 0.3, 4.9 + (i - 8) * 0.3]);
        return [
            { text: "Checking whether the last step went through.", at: now - 5, words: [[0, 0.3], [0.3, 0.6], [0.6, 0.9], [0.9, 1.2], [1.2, 1.5], [1.5, 1.8], [1.8, 2.1]] },
            { text: "The page is up, and the link example.com/someone/a-rather-long-project-name/pulls/42 is on your clipboard.", at: now - 3, words: spans(12) }
        ];
    }
    readonly property var linkText: ["Checking whether the last step went through. The page is up, and the link example.com/someone/a-rather-long-project-name/pulls/42 is on your clipboard."]
    // A reply with his practice words in it, one of each colour (rubyhub.py, /v1/coach/words).
    readonly property var wordsText: ["Good evening, sir. 今日はいい天気ですね。でも明日は雨なので、傘を持って行ってください。", "電気を消しましょうか?"]
    readonly property var rubyText: ["Good evening, sir. 今日はいい天気ですね。大丈夫、すぐに行きます。 Shall I put the kettle on?", "The lights stay as they are."]
    function rubyLines(grabS) {
        const now = win.t0 + grabS;
        return [
            { text: "Good evening, sir.", at: now - 4, words: [[0, 0.3], [0.3, 0.6], [0.6, 1.0]] },
            { text: "今日はいい天気ですね。 大丈夫、すぐに行きます。", at: now - 1.2, words: [[0, 0.3], [0.3, 0.6], [0.6, 1], [1, 9], [9, 9.3], [9.3, 9.6]],
                parts: ["今日は", "いい", "天気ですね。 ", "大丈夫、", "すぐに", "行きます。"] },
            { text: "Shall I put the kettle on?", at: now + 6, words: [[0, 0.2], [0.2, 0.3], [0.3, 0.5], [0.5, 0.6], [0.6, 0.9], [0.9, 1.0]] }
        ];
    }
    function saying(persona: string): var {
        return [{ id: "said", kind: "reply", title: persona === "milim" ? "Milim" : "Diablo", persona: persona, big: "", voiced: true, lines: win.replyText, said: win.captionLines(2.6) }];
    }
    readonly property var replyText: ["Good evening, sir. The build finished and every test passed on the first try. Shall I open the pull request?"]

    readonly property bool panelScene: scene.startsWith("panel")
    readonly property bool marksScene: scene.startsWith("marks") || diagramScene
    readonly property bool diagramScene: scene.startsWith("diagram") || scene.startsWith("choices") || scene.startsWith("timeline")
    width: s.screen?.[0] ?? (panelScene || marksScene ? 1280 : 760)
    height: s.screen?.[1] ?? (panelScene ? 860 : marksScene ? 800 : 560)
    visible: true
    color: "#2a2f36"

    Furigana {
        id: furigana

        hubUrl: win.hub
        hubToken: "preview-token"
    }

    Coach {
        id: coach

        hubUrl: win.hub ? win.hub + (win.s.coach ?? "") : ""
        hubToken: "preview-token"
    }

    Style {
        id: theme

        terminalConfig: ({ background: "#101216", foreground: "#d4d7dc", color1: "#ee8f9d", color2: "#88cc99", color3: "#d6bb70",
            color4: "#77bdee", color5: "#d49fda", color6: "#60cbc8" })
    }

    // Made-up commands to run, one of them longer than any card, and a piece of code that has no button.
    readonly property var commands: [{ language: "bash", run: true, cwd: "~/Projects/example",
        code: "git fetch origin && git status --short\n# then the long one\nrsync -a --exclude 'node_modules' \"$HOME/Pictures/holiday-2020/originals\" backup.example.com:/srv/archive/pictures/a-rather-long-folder-name-without-a-break > sync.log 2>&1\necho \"done <b>&amp;</b>\"" }]
    ListModel {
        id: sampleRows
    }

    // Output as CommandRun.qml keeps it, part way through or ended as the scene says.
    readonly property var sampleRuns: ({ unopened: {}, holds: id => id === "a" && win.s.run === "running", runs: win.s.run ? { "a/0": { phase: win.s.run, rows: sampleRows, why: 0 } } : {} })
    Component.onCompleted: {
        for (let i = 1; i <= 24; i++)
            sampleRows.append({ html: i % 5 === 0 ? `<span style="color:#d6bb70">warning</span>: skipping <span style="color:#77bdee;font-weight:600">picture-${i}.png</span>, already there`
                : `   <span style="color:#88cc99">copied</span> originals/picture-${i}.png` });
    }
    readonly property var snippet: { "language": "python", "run": false, "cwd": "", "code": "def greet(name: str) -> str:\n    # said out loud\n    return f\"Good evening, {name}\" * 2" }

    // A made-up packing list the size of a real one: four sections, 24 items, some ticked.
    readonly property var packing: [
        { title: "Documents and money", items: [{ text: "Passport", done: true }, { text: "Bank card", done: true },
            { text: "A little cash", done: false }, { text: "Travel insurance card", done: true }] },
        { title: "Electronics", items: [{ text: "Laptop", done: true }, { text: "Laptop charger", done: true },
            { text: "Phone charger", done: false }, { text: "Power bank", done: false }, { text: "Headphones", done: false },
            { text: "Travel adapter", done: false }] },
        { title: "Clothes", items: ["4 sets of underwear", "4 pairs of socks", "4 t-shirts", "1 pair of trousers", "Hoodie",
            "Something smart for the dinner", "Warm jacket", "Hat, scarf and gloves", "Comfortable shoes"].map(t => ({ text: t, done: false })) },
        { title: "Toiletries", items: ["Toothbrush and toothpaste", "Deodorant", "Shampoo, 100 ml at most", "Any medicine",
            "Earplugs"].map(t => ({ text: t, done: false })) }
    ]
    // A list far longer than any card: eight sections of twelve.
    readonly property var chores: ["Kitchen", "Bathroom", "Bedroom", "Hall", "Garden", "Garage", "Office", "Attic"].map((room, r) => ({
        title: room, items: Array.from({ length: 12 }, (_, i) => ({ text: `${room} task ${i + 1}`, done: (r + i) % 4 === 0 }))
    }))

    readonly property var scenes: ({
        "orb-listening": { mood: "listening", at: [240, 180], cards: [] },
        "orb-thinking": { mood: "thinking", at: [240, 180], cards: [] },
        "orb-speaking": { mood: "speaking", at: [240, 180], cards: [] },
        "orb-milim-listening": { mood: "listening", persona: "milim", at: [240, 180], cards: [] },
        "orb-milim-thinking": { mood: "thinking", persona: "milim", at: [240, 180], cards: [] },
        "orb-milim-speaking": { mood: "speaking", persona: "milim", at: [240, 180], cards: [] },
        "orb-control": { mood: "listening", control: true, at: [240, 180], cards: [] },
        "orb-milim-control": { mood: "listening", persona: "milim", control: true, at: [240, 180], cards: [], moons: [{ id: "a" }, { id: "b" }, { id: "c", waiting: true }] },
        "orb-trouble": { mood: "untrained", at: [240, 180], cards: [] },
        "act-speaking": { mood: "speaking", at: [240, 180], cards: [], track: true },
        "act-surprised": { mood: "asleep", moment: "surprised", at: [240, 180], cards: [] },
        "act-sorry": { mood: "asleep", moment: "sorry", at: [240, 180], cards: [] },
        "act-delighted": { mood: "asleep", moment: "delighted", at: [240, 180], cards: [] },
        "moons-0": { mood: "asleep", at: [240, 180], cards: [], moons: [] },
        "moons-1": { mood: "asleep", at: [240, 180], cards: [], moons: [{ id: "a" }] },
        "moons-3": { mood: "asleep", at: [240, 180], cards: [], moons: [{ id: "a" }, { id: "b" }, { id: "c", waiting: true }] },
        "moons-9": { mood: "asleep", at: [240, 180], cards: [], moons: [1, 2, 3, 4, 5, 6, 7, 8, 9].map(n => ({ id: `t${n}` })) },
        "live-working": { mood: "asleep", at: [240, 180], cards: [], moons: [{ id: "a" }, { id: "b" }], live: ["Reading your mail", 40] },
        "live-thinking": { mood: "thinking", at: [240, 180], cards: [], live: ["Searching the web", 125] },
        "live-long": { mood: "asleep", at: [240, 180], cards: [], moons: [{ id: "a" }], live: ["Checking T3 on a-much-longer-machine-name", 3900] },
        "words-short": { mood: "listening", at: [240, 180], cards: [], live: ["Running a command", 8], said: "Turn the desk lamp" },
        "words-milim": { mood: "listening", persona: "milim", at: [240, 180], cards: [], live: ["Running a command", 8], said: "Remind me to water the basil when I get home and then put" },
        "words-long": { mood: "listening", at: [240, 180], screen: [760, 760], cards: [], live: ["Running a command", 8], said: "So what I want is a short note to the landlord about the kitchen tap, it has been dripping since Monday, and then one about the stairs, the light up there is out again, and ask whether someone could come by on Thursday after four" },
        "words-japanese": { mood: "listening", persona: "milim", at: [240, 180], cards: [], live: ["Running a command", 8], said: "今日はいい天気ですね、散歩に行きたいんですけど、そのあとで宿題を手伝ってくれますか。" },
        "words-japanese-final-ruby": { mood: "thinking", persona: "milim", at: [240, 180], grab: 2000, cards: [], live: ["Running a command", 8], final: true, said: "今日はいい天気ですね。 大丈夫、すぐに行きます。" },
        "words-reply": { mood: "listening", at: [240, 120], screen: [760, 760], live: ["Running a command", 8], said: "And move it to Friday afternoon instead", cards: [
            { id: "a", kind: "reply", title: "Diablo", persona: "diablo", big: "", lines: ["Your meeting is on Thursday at ten, sir."], at: 1 },
            { id: "reminder-q1", kind: "reminder", title: "Reminder", big: "", lines: ["Stretch your legs and refill the water bottle."], question: "q1", choices: ["Done", "In 10 minutes", "Dismiss"], dismiss: 2, at: 2 }] },
        "words-above": { mood: "listening", at: [240, 640], screen: [1100, 760], live: ["Running a command", 8], said: "And move it to Friday afternoon instead", cards: [
            { id: "a", kind: "reply", title: "Diablo", persona: "diablo", big: "", lines: ["Your meeting is on Thursday at ten, sir."], at: 1 }] },
        "words-tight": { mood: "listening", at: [240, 360], screen: [1100, 760], live: ["Running a command", 8], said: "So what I want is a short note to the landlord about the kitchen tap, it has been dripping since Monday, and then one about the stairs, the light up there is out again, and ask whether someone could come by on Thursday after four, and if not then Friday morning would do as well, though I would have to leave before noon to catch the train", cards: [
            { id: "a", kind: "reply", title: "Diablo", persona: "diablo", big: "", lines: ["Here is how the week looks, sir. Monday is free until three. Tuesday has the dentist at nine and nothing after it. Wednesday is full, with two calls in the morning and the dinner at seven."], at: 1 }] },
        "panel-words": { mood: "listening", screen: [1920, 1080], said: "And put oat milk on the list while you are at it", cards: [], panel: { view: "now", card: { title: "Packing list", sections: win.packing } } },
        "live-receipt": { mood: "listening", at: [240, 180], cards: [], live: ["Reading your mail", 40], heard: 1 },
        "needs-count": { mood: "asleep", at: [240, 180], cards: [], moons: [{ id: "a" }, { id: "b", waiting: true }], live: ["Reading your mail", 40], needs: 3 },
        "needs-awake": { mood: "speaking", at: [240, 180], cards: [], needs: 1 },
        "needs-hover": { mood: "asleep", at: [240, 120], cards: [], moons: [{ id: "a" }, { id: "b", waiting: true }], live: ["Reading your mail", 40], needs: 3, open: true },
        "needs-hover-flip": { mood: "asleep", at: [700, 470], cards: [], moons: [{ id: "a" }], live: ["Running a command", 8], needs: 2, open: true },
        "card-below": { mood: "asleep", at: [240, 120], cards: [{ id: "a", title: "Weather", big: "7°", lines: ["cloudy, feels like 4°"] }] },
        "card-above": { mood: "asleep", at: [240, 420], cards: [{ id: "a", title: "Weather", big: "7°", lines: ["cloudy, feels like 4°"] }] },
        "card-mail": { mood: "asleep", at: [240, 120], cards: [{ id: "mail1", kind: "mail", title: "Important mail", big: "", lines: ["Due Fri 11 Dec 17:00", "Alex Example", "Wants your notes on the draft before the Friday meeting."], open: { label: "Open in Gmail", url: "https://mail.google.com/mail/u/?authuser=you%40example.com" } }] },
        "call-incoming": { mood: "asleep", at: [240, 120], cards: [{ id: "call", kind: "call", call: { state: "incoming", name: "Alex Example", number: "+45 00 00 00 00", since: 0, muted: false } }] },
        "call-incoming-number": { mood: "asleep", at: [240, 120], cards: [{ id: "call", kind: "call", call: { state: "incoming", name: "", number: "+45 00 00 00 00", since: 0, muted: false } }] },
        "call-dialing": { mood: "asleep", at: [240, 120], cards: [{ id: "call", kind: "call", call: { state: "alerting", name: "", number: "+45 00 00 00 00", since: 0, muted: false } }] },
        "call-active": { mood: "asleep", at: [240, 120], cards: [{ id: "call", kind: "call", call: { state: "active", name: "Alex Example", number: "+45 00 00 00 00", since: win.t0 - 83, muted: false } }] },
        "call-muted": { mood: "asleep", at: [240, 120], cards: [{ id: "call", kind: "call", call: { state: "active", name: "Alex Example", number: "+45 00 00 00 00", since: win.t0 - 754, muted: true } }] },
        "card-right-edge": { mood: "asleep", at: [700, 160], cards: [{ id: "a", title: "Next bus", big: "5 min", lines: ["then 20 min"] }] },
        "two-cards": { mood: "speaking", at: [240, 100], cards: [{ id: "a", title: "Weather", big: "7°", lines: ["cloudy, feels like 4°"] },
            { id: "b", title: "Diablo", persona: "diablo", big: "", lines: ["Here is the weather for today, sir."] }] },
        "card-diablo": { mood: "speaking", at: [240, 100], cards: [{ id: "a", kind: "reply", title: "Diablo", persona: "diablo", big: "", lines: ["The lights are dimmed in the living room, sir."] }] },
        "card-reminder": { mood: "speaking", at: [240, 100], cards: [{ id: "reminder-q1", kind: "reminder", title: "Reminder", big: "", lines: ["Stretch your legs and refill the water bottle."],
            question: "q1", choices: ["Done", "In 10 minutes", "Dismiss"], dismiss: 2 }] },
        "card-reminder-unsent": { mood: "speaking", at: [240, 100], unsent: true, cards: [{ id: "reminder-q1", kind: "reminder", title: "Reminder", big: "", lines: ["Stretch your legs and refill the water bottle."],
            question: "q1", choices: ["Done", "In 10 minutes", "Dismiss"], dismiss: 2 }] },
        "card-milim": { mood: "speaking", at: [240, 100], cards: [{ id: "a", kind: "reply", title: "Milim", persona: "milim", big: "", lines: ["Done! Your lights are down, now go relax!"] }] },
        "cards-switch": { mood: "speaking", at: [240, 100], cards: [{ id: "a", kind: "reply", title: "Diablo", persona: "diablo", big: "", lines: ["Your build passed, sir. Shall I merge it?"] },
            { id: "b", kind: "reply", title: "Milim", persona: "milim", big: "", lines: ["I already did! It is merged and shipping now."] }] },
        "card-long-reply": { mood: "speaking", at: [240, 100], screen: [760, 1440], cards: [{ id: "a", title: "Diablo", persona: "diablo", big: "", lines: ["Here is how the build cache works, sir. Every crate is compiled once and kept, so the next build in any checkout picks it up instead of starting over. First, the cache sits in its own folder beside the builds and keeps the newest twenty gigabytes. Second, a build that changes only the interface skips the cache entirely and costs nothing. Third, when a build fails the cache is left as it was, so a broken change never poisons it. To see what it holds, run cache stats in the terminal, or open https://example.com/docs/build-cache/what-it-keeps-and-for-how-long-in-every-checkout to read the whole page. That is all there is to it, and it should make every build after the first one a good deal quicker."] }] },
        "card-code": { mood: "asleep", at: [240, 40], cards: [{ id: "a", title: "Back up the pictures", code: win.commands }] },
        "card-run": { mood: "asleep", at: [240, 20], screen: [760, 760], run: "running", cards: [{ id: "a", title: "Back up the pictures", code: win.commands }] },
        "panel-run": { mood: "asleep", run: "terminal", panel: { view: "now", card: { id: "a", title: "Back up the pictures", code: win.commands } } },
        "card-code-plain": { mood: "asleep", at: [240, 120], cards: [{ id: "a", title: "Greeting", code: [win.snippet] }] },
        "panel-said": { mood: "speaking", screen: [1920, 1080], cards: win.saying("diablo"), panel: { view: "now", tasks: "all", card: { title: "Packing list", sections: win.packing } } },
        "panel-said-milim": { mood: "speaking", persona: "milim", screen: [1920, 1080], cards: win.saying("milim"), panel: { view: "now", tasks: "all", card: { title: "Weather", big: "7°", lines: ["Cloudy, feels like 4°. Rain from 16:00.", "Tomorrow 4 to 8 degrees, light rain."] } } },
        "panel-said-left": { mood: "speaking", screen: [1920, 1080], place: { x: 0, y: 0.5 }, cards: win.saying("diablo"), panel: { view: "now", card: { title: "Packing list", sections: win.packing } } },
        "panel-said-right": { mood: "speaking", screen: [1920, 1080], place: { x: 1, y: 0.5 }, cards: win.saying("diablo"), panel: { view: "tasks", tasks: "all" } },
        "panel-said-top": { mood: "speaking", screen: [1920, 1080], place: { x: 0.5, y: 0 }, cards: win.saying("milim"), persona: "milim", panel: { view: "now", card: { title: "Packing list", sections: win.packing } } },
        "panel-said-bottom": { mood: "speaking", screen: [1920, 1080], place: { x: 0.5, y: 1 }, cards: win.saying("diablo"), panel: { view: "now", card: { title: "Packing list", sections: win.packing } } },
        "panel-said-small": { mood: "speaking", cards: win.saying("diablo"), panel: { view: "now", card: { title: "Packing list", sections: win.packing } } },
        "panel-tile-narrow": { mood: "asleep", tile: true, screen: [420, 1000], panel: { view: "now", tasks: "all", card: { title: "Packing list", sections: win.packing } } },
        "panel-tile-half": { mood: "asleep", tile: true, screen: [960, 1060], panel: { view: "now", tasks: "all", card: { title: "Packing list", sections: win.packing } } },
        "panel-tile-wide": { mood: "asleep", tile: true, screen: [2540, 1400], panel: { view: "now", tasks: "all", card: { title: "Spring cleaning", sections: win.chores } } },
        "panel-tile-short": { mood: "asleep", tile: true, screen: [900, 340], panel: { view: "now", tasks: "all", card: { title: "Packing list", sections: win.packing } } },
        "panel-tile-figure": { mood: "asleep", tile: true, screen: [420, 700], panel: { view: "now", card: { title: "Weather", big: "7°", lines: ["Cloudy, feels like 4°. Rain from 16:00.", "Tomorrow 4 to 8 degrees, light rain."] } } },
        "panel-tile-code": { mood: "asleep", tile: true, screen: [420, 1000], panel: { view: "now", card: { title: "Back up the pictures", code: win.commands } } },
        "panel-tile-tasks": { mood: "asleep", tile: true, screen: [420, 1000], panel: { view: "tasks", tasks: "all" } },
        "panel-tile-tasks-wide": { mood: "asleep", tile: true, screen: [1900, 900], panel: { view: "tasks", tasks: "all" } },
        "panel-tile-history": { mood: "asleep", tile: true, screen: [420, 1000], panel: { view: "history" } },
        "panel-tile-history-wide": { mood: "asleep", tile: true, screen: [1900, 900], panel: { view: "history" } },
        "panel-tile-voice": { mood: "asleep", tile: true, screen: [420, 1000], panel: { view: "settings", page: "voice" } },
        "panel-tile-own": { mood: "asleep", tile: true, screen: [420, 1000], panel: { view: "settings", page: "own" } },
        "panel-tile-screen": { mood: "asleep", tile: true, screen: [420, 1000], panel: { view: "settings", page: "screen" } },
        "panel-tile-hub": { mood: "asleep", tile: true, screen: [420, 1000], panel: { view: "settings", page: "hub", hub: "calm" } },
        "panel-tile-settings-wide": { mood: "asleep", tile: true, screen: [1900, 900], panel: { view: "settings", page: "voice" } },
        "panel-code": { mood: "asleep", panel: { view: "now", card: { title: "Back up the pictures", code: win.commands.concat([win.snippet]) } } },
        "card-captions": { mood: "speaking", at: [240, 100], cards: [{ id: "a", title: "Diablo", persona: "diablo", big: "", voiced: true, lines: win.replyText, said: win.captionLines(1.4) }] },
        "card-cues": { mood: "speaking", at: [240, 100], expressive: true, cards: [{ id: "a", kind: "reply", title: "Diablo", persona: "diablo", big: "", voiced: true, lines: win.replyText, said: win.cuedLines(1.4), voice: { engine: "fish", model: "s3-pro", dropped: false } }] },
        "card-cues-off": { mood: "speaking", at: [240, 100], cards: [{ id: "a", kind: "reply", title: "Diablo", persona: "diablo", big: "", voiced: true, lines: win.replyText, said: win.cuedLines(1.4), voice: { engine: "fish", model: "s3-pro", dropped: false } }] },
        "card-cues-dropped": { mood: "speaking", at: [240, 100], expressive: true, cards: [{ id: "a", kind: "reply", title: "Milim", persona: "milim", big: "", voiced: true, lines: win.replyText, said: win.captionLines(1.4), voice: { engine: "cartesia", model: "sonic-latest", dropped: true } }] },
        "panel-history-cues": { mood: "asleep", expressive: true, panel: { view: "history" } },
        "card-captions-link": { mood: "speaking", at: [240, 100], cards: [{ id: "a", title: "Diablo", persona: "diablo", big: "", voiced: true, lines: win.linkText, said: win.linkLines(1.4) }] },
        "panel-captions-link": { mood: "speaking", panel: { view: "now", card: { title: "Diablo", persona: "diablo", voiced: true, lines: win.linkText, said: win.linkLines(2.6) } } },
        "panel-captions": { mood: "speaking", panel: { view: "now", card: { title: "Diablo", persona: "diablo", voiced: true, lines: win.replyText, said: win.captionLines(2.6) } } },
        "panel-settings": { mood: "asleep", panel: { view: "settings" } },
        "panel-own": { mood: "asleep", panel: { view: "settings", page: "own" } },
        "panel-settings-desk": { mood: "asleep", screen: [2000, 1250], panel: { view: "settings" } },
        "panel-own-desk": { mood: "asleep", screen: [2000, 1250], panel: { view: "settings", page: "own" } },
        "panel-screen-desk": { mood: "asleep", screen: [2000, 1250], panel: { view: "settings", page: "screen" } },
        "panel-voice-failed": { mood: "asleep", screen: [2000, 1250], panel: { view: "settings", page: "voice" } },
        "panel-hub-desk": { mood: "asleep", screen: [2000, 1250], panel: { view: "settings", page: "hub", hub: "calm" } },
        "panel-training-desk": { mood: "listening", screen: [2000, 1250], panel: { view: "settings", page: "voice" } },
        "panel-screen": { mood: "asleep", panel: { view: "settings", page: "screen" } },
        "panel-screen-docked": { mood: "asleep", panel: { view: "settings", page: "screen", dock: { x: 1, y: 1 } }, hover: [1050, 366] },
        "panel-screen-text": { mood: "asleep", panel: { view: "settings", page: "screen", text: "top-left" } },
        "panel-screen-text-desk": { mood: "asleep", screen: [2000, 1250], panel: { view: "settings", page: "screen", text: "top", dock: { x: 1, y: 1 } } },
        "panel-screen-dragged": { mood: "asleep", panel: { view: "settings", page: "screen", dock: { x: 0.3, y: 0.7 } } },
        "panel-hub": { mood: "asleep", panel: { view: "settings", page: "hub", hub: "calm" } },
        "panel-hub-away": { mood: "asleep", panel: { view: "settings", page: "hub", hub: "away" } },
        "panel-voice": { mood: "asleep", panel: { view: "settings", page: "voice", short: true } },
        "panel-voice-recordings": { mood: "asleep", screen: [2000, 1250], panel: { view: "settings", page: "voice" } },
        "panel-voice-training": { mood: "asleep", screen: [2000, 1250], panel: { view: "settings", page: "voice", keys: [Qt.Key_PageDown] } },
        "panel-voice-stops": { mood: "asleep", screen: [2000, 1250], panel: { view: "settings", page: "voice", keys: [Qt.Key_End] } },
        "panel-teaching": { mood: "listening", panel: { view: "settings", page: "voice" } },
        "panel-voice-waiting": { mood: "speaking", panel: { view: "settings", page: "voice", short: true } },
        "panel-training": { mood: "listening", panel: { view: "settings", page: "voice" } },
        "panel-learning": { mood: "listening", panel: { view: "settings", page: "voice" } },
        "panel-history": { mood: "asleep", panel: { view: "history" } },
        "panel-history-words": { mood: "listening", panel: { view: "history" }, said: "And could you move my dentist appointment to" },
        "panel-history-ruby": { mood: "asleep", screen: [1280, 1300], panel: { view: "history" } },
        "panel-now-ruby": { mood: "asleep", panel: { view: "now", card: { title: "Diablo", persona: "diablo", lines: win.rubyText } } },
        "card-ruby": { mood: "speaking", at: [240, 100], grab: 2000, cards: [{ id: "a", kind: "reply", title: "Diablo", persona: "diablo", big: "", lines: win.rubyText }] },
        "card-ruby-captions": { mood: "speaking", at: [240, 100], grab: 2000, cards: [{ id: "a", kind: "reply", title: "Diablo", persona: "diablo", big: "", voiced: true, lines: [win.rubyText[0]], said: win.rubyLines(2) }] },
        "card-ruby-practice": win.practising("diablo", win.heardLine({ question: "The forecast comes on before you leave the house. 明日は雨です。 What does that tell you, in English?" }), win.answered.right),
        "card-ruby-practice-new": win.practising("diablo", { id: "q0", question: "A neighbour points at the garden and says 犬. What is it, in English?", ask: "犬", say: "", colour: "new", word: "",
            pitch: [{ moras: [["い", 0], ["ぬ", 1]], drop: true }], right: 0, missed: 0, last: null }, null),
        "card-ruby-practice-taught": Object.assign(win.practising("diablo", win.draughtLine, win.answered.fresh), { coach: "/new", screen: [760, 1000] }),
        "card-ruby-practice-examples": Object.assign(win.practising("milim", win.draughtLine, Object.assign({}, win.answered.wrong, { id: "k1" })), { coach: "/met", screen: [760, 1000] }),
        "card-ruby-practice-talking": Object.assign(win.practising("diablo", win.heardLine({}), win.answered.right),
            { spoken: { id: "c9", section: "practice", state: "live", text: "I think 明日 is tomorrow, and 雨 is" } }),
        "card-ruby-practice-unheard": win.practising("milim", win.heardLine({ last: { id: "q2", client_id: "c8", text: "It will brain tomorrow", understood: "It will rain tomorrow", verdict: "unclear", mark: "unheard" } }), win.answered.right),
        "card-ruby-practice-say": win.practising("milim", { id: "q3", question: "You are leaving a friend at the station. How do you say see you tomorrow in Japanese?", ask: "", say: "see you tomorrow", colour: "red", word: "",
            pitch: null, right: 11, missed: 3, last: null, size: 15, results: win.results(14) }, win.answered.wrong),
        "card-ruby-practice-long": Object.assign(win.practising("milim", { id: "q3", question: "You want the window shut. How do you ask for that in Japanese?", ask: "", say: "please close the window", colour: "yellow", word: "",
            pitch: null, right: 4, missed: 1, last: null, size: null, results: win.results(5) }, win.answered.corrected),
            { spoken: { id: "c9", section: "practice", state: "final", text: "So window is 窓, and the small word after it is を because I am doing something to the window, so then it would be 窓を閉めてください, I think." } }),
        "card-ruby-practice-tone": win.practising("diablo", Object.assign({ id: "t1", question: "Your voice fell after も, but ともだち stays up to the end. Keep the last three kana on one level. Now you.", ask: "友達", say: "", colour: "green", word: "",
            pitch: [{ moras: [["と", 0], ["も", 1], ["だ", 1], ["ち", 1]], drop: false }], right: 6, missed: 1, last: null }, { tone: win.tones.flat }), win.answered.right),
        "card-ruby-practice-tone-again": win.practising("diablo", win.heardLine({ tone: Object.assign({ result: "better", before: win.tones.flat.phrases }, win.tones.fixed) }), win.answered.right),
        "card-ruby-practice-tone-long": win.practising("milim", Object.assign({ id: "t2", question: "The う in ひこうき was too short. Give it a beat of its own. Now you.", ask: "飛行機", say: "", colour: "yellow", word: "",
            pitch: [{ moras: [["ひ", 0], ["こ", 1], ["う", 0], ["き", 0]], drop: false }], right: 6, missed: 1, last: null }, { tone: win.tones.short }), win.answered.right),
        "card-ruby-practice-tone-sentence": win.practising("diablo", Object.assign({ id: "t3", question: "Your voice stayed low in あした. Let it rise on し. Now you.", ask: "京都は明日雨が降ります", say: "", colour: "yellow", word: "",
            pitch: null, right: 6, missed: 1, last: null, parts: ["京都は", "明日", "雨が", "降ります"] }, { tone: win.tones.sentence }), win.answered.right),
        "card-ruby-practice-wrap": win.practising("milim", { id: "w1", question: "Tell me what you are doing tomorrow morning.", ask: "明日の朝は早く起きて駅まで歩いて行きます",
            parts: ["明日の", "朝は", "早く", "起きて", "駅まで", "歩いて", "行きます"], say: "", colour: "red", word: "駅", pitch: null, right: 3, missed: 2, last: null,
            size: 10, results: win.results(5), language: win.japanese }, win.answered.right),
        "card-ruby-practice-wrap-pitch": win.practising("diablo", { id: "w2", question: "Tell me what you are doing tomorrow morning.", ask: "明日の朝は早く起きて駅まで歩いて行きます",
            parts: ["明日の", "朝は", "早く", "起きて", "駅まで", "歩いて", "行きます"], say: "", colour: "green", word: "",
            pitch: [{ moras: [["あ", 0], ["し", 1], ["た", 1], ["の", 1]], drop: false }, { moras: [["あ", 1], ["さ", 0], ["は", 0]], drop: false }],
            right: 3, missed: 2, last: null, size: 10, results: win.results(5), language: win.japanese }, null),
        "card-ruby-practice-moved-hover": Object.assign(win.practising("milim", { id: "q3", question: "You want the window shut. How do you ask for that in Japanese?", ask: "", say: "please close the window", colour: "yellow", word: "",
            pitch: null, right: 4, missed: 1, last: null, size: 10, results: win.results(5) }, win.answered.corrected), { hover: [350, 388] }),
        "card-ruby-practice-pip-hover": Object.assign(win.practising("diablo", win.heardLine({}), win.answered.right), { hover: [597, 172] }),
        "card-ruby-practice-talking-long": Object.assign(win.practising("milim", { id: "q3", question: "You want the window shut. How do you ask for that in Japanese?", ask: "", say: "please close the window", colour: "yellow", word: "",
            pitch: null, right: 4, missed: 1, last: null, size: 10, results: win.results(5) }, win.answered.corrected),
            { spoken: { id: "c9", section: "practice", state: "live", text: "So window is 窓, and the small word after it is を because I am doing something to the window, so then it would be 窓を閉めて" } }),
        "card-ruby-practice-tone-play": Object.assign(win.practising("diablo", Object.assign({ id: "t3", question: "Your voice stayed low in あした. Let it rise on し. Now you.", ask: "京都は明日雨が降ります", say: "", colour: "yellow", word: "",
            pitch: null, right: 6, missed: 1, last: null, parts: ["京都は", "明日", "雨が", "降ります"], size: 10, results: win.results(7), language: win.japanese },
            { tone: Object.assign({ take: "take-1", model: "model-1" }, win.tones.sentence) }), win.answered.right), { hover: [330, 600] }),
        "card-ruby-practice-kana-hover": Object.assign(win.practising("diablo", Object.assign({ id: "t3", question: "Your voice stayed low in あした. Let it rise on し. Now you.", ask: "京都は明日雨が降ります", say: "", colour: "yellow", word: "",
            pitch: null, right: 6, missed: 1, last: null, parts: ["京都は", "明日", "雨が", "降ります"], size: 10, results: win.results(7), language: win.japanese },
            { tone: Object.assign({ take: "take-1", model: "model-1" }, win.tones.sentence) }), win.answered.right), { hover: [478, 390] }),
        "card-ruby-words": { mood: "speaking", at: [240, 100], grab: 2400, hover: [534, 246], cards: [{ id: "a", kind: "reply", title: "Diablo", persona: "diablo", big: "", lines: win.wordsText }] },
        "card-ruby-words-milim": { mood: "speaking", persona: "milim", at: [240, 100], grab: 2400, cards: [{ id: "a", kind: "reply", title: "Milim", persona: "milim", big: "", lines: win.wordsText }] },
        "panel-history-search": { mood: "asleep", panel: { view: "history", query: "basil" } },
        "panel-tasks": { mood: "asleep", screen: [5120, 1440], panel: { view: "tasks", tasks: "all" } },
        "panel-tasks-calm": { mood: "asleep", screen: [5120, 1440], panel: { view: "tasks", tasks: "calm" } },
        "panel-tasks-empty": { mood: "asleep", panel: { view: "tasks", tasks: "none" } },
        "panel-visuals": { mood: "asleep", panel: { view: "now", card: { id: "v", kind: "reply", title: "Diablo", persona: "diablo", lines: ["Sales by quarter, sir."], visuals: [{ kind: "image", src: "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='640' height='360'%3E%3Crect width='640' height='360' fill='%2322303c'/%3E%3Crect x='60' y='250' width='100' height='50' fill='%237fb3d4'/%3E%3Crect x='200' y='200' width='100' height='100' fill='%23e0915a'/%3E%3Crect x='340' y='150' width='100' height='150' fill='%236fc49a'/%3E%3Crect x='480' y='100' width='100' height='200' fill='%23a98fe0'/%3E%3C/svg%3E", caption: "Sales by quarter" }, { kind: "readout", title: "Totals", cells: [{ v: "412", k: "orders" }, { v: "98%", k: "on time" }] }] } } },
        "panel-now": { mood: "asleep", panel: { view: "now", tasks: "all", card: { title: "Weather", big: "7°", lines: ["Cloudy, feels like 4°. Rain from 16:00.", "Tomorrow 4 to 8 degrees, light rain."] } } },
        "panel-list": { mood: "asleep", panel: { view: "now", card: { title: "Packing list", sections: win.packing } } },
        "panel-list-desk": { mood: "asleep", screen: [5120, 1440], panel: { view: "now", card: { title: "Packing list", sections: win.packing } } },
        "panel-list-wide": { mood: "asleep", screen: [5120, 1440], panel: { view: "now", card: { title: "Spring cleaning", sections: win.chores } } },
        "panel-list-long": { mood: "asleep", panel: { view: "now", card: { title: "Spring cleaning", sections: win.chores } } },
        "marks-all": { mood: "speaking", at: [330, 600], cards: [], marks: d => [
            { kind: "ring", box: d.boxOf(d.exportButton) }, { kind: "arrow", box: d.boxOf(d.exportButton) },
            { kind: "label", text: "Then pick PDF", box: d.boxOf(d.exportButton) }, { kind: "num", n: 1, box: d.boxOf(d.fileMenu) },
            { kind: "underline", box: d.boxOf(d.keyLine) }, { kind: "highlight", box: d.boxOf(d.figure) },
            { kind: "check", box: d.boxOf(d.outline) }, { kind: "cross", box: d.boxOf(d.history) }] },
        "marks-spotlight": { mood: "speaking", at: [330, 600], cards: [], marks: d => [
            { kind: "spotlight", box: d.boxOf(d.exportButton) }, { kind: "ring", box: d.boxOf(d.exportButton) },
            { kind: "label", text: "Export", box: d.boxOf(d.exportButton) }] },
        "marks-steps": { mood: "speaking", at: [330, 600], cards: [], beat: d => ({ say: "Open the File menu, then choose Export.", caption: true,
            marks: [{ kind: "ring", box: d.boxOf(d.fileMenu) }, { kind: "num", n: 1, box: d.boxOf(d.fileMenu) },
                { kind: "arrow", box: d.boxOf(d.fileMenu) }] }) },
        "diagram-early": { mood: "speaking", at: [1500, 900], cards: [], screen: [1920, 1080], upTo: 2 },
        "diagram-last": { mood: "speaking", at: [1500, 900], cards: [], screen: [1920, 1080], upTo: 99 },
        "diagram-labelled": { mood: "speaking", at: [1500, 860], screen: [1920, 1080], upTo: 99, labelled: true,
            item: { id: 12, kind: "diagram", title: "How Linux runs a program" },
            cards: [{ id: "w", title: "Weather", big: "7°", lines: ["cloudy, feels like 4°"], item: { id: 13, kind: "card" } }] },
        "choices-early": { mood: "speaking", at: [1500, 900], cards: [], screen: [1920, 1080], upTo: 2 },
        "choices-all": { mood: "speaking", at: [1500, 900], cards: [], screen: [1920, 1080], upTo: 99 },
        "choices-hover": { mood: "speaking", at: [1500, 900], cards: [], screen: [1920, 1080], upTo: 99 },
        "choices-clicked": { mood: "speaking", at: [1500, 900], cards: [], screen: [1920, 1080], upTo: 99 },
        "choices-four": { mood: "speaking", at: [1500, 900], cards: [], screen: [1920, 1080], upTo: 99 },
        "timeline-early": { mood: "speaking", at: [1500, 900], cards: [], screen: [1920, 1080], upTo: 99, grab: 1300 },
        "timeline-mid": { mood: "speaking", at: [1500, 900], cards: [], screen: [1920, 1080], upTo: 99, grab: 4400 },
        "timeline-all": { mood: "speaking", at: [1500, 900], cards: [], screen: [1920, 1080], upTo: 99, grab: 7500 }
    })
    readonly property var s: scenes[scene] ?? scenes["card-below"]
    // An invented load snapshot for a small four core box, answering or away for a while.
    function sampleLoad(which: string): var {
        if (which === "")
            return null;
        const now = Date.now() / 1000;
        const away = which === "away";
        const snapshot = { level: away ? "overloaded" : "calm", why: away ? ["memory"] : [], lag_ms: 12,
            hub: { turns: away ? 4 : 1, sessions: 3, subagents: away ? 2 : 0, watched_threads: 4, processes: 14, memory_mb: 820, mcp: 6, box_processes: 212,
                restarts: { day: 2 } },
            box: { cores: 4, load: [away ? 6.2 : 1.4, 1.3, 1.6], memory_total_mb: 3778, memory_available_mb: away ? 180 : 2200, swap_used_mb: away ? 900 : 70 } };
        const outages = [{ from: now - 3 * 3600, to: now - 3 * 3600 + 15 }, { from: now - 3600, to: now - 3600 + 40 }];
        if (away)
            outages.push({ from: now - 240, to: null });
        return { snapshot: snapshot, checked_at: now - 300, ok_at: away ? now - 250 : now - 20, down_since: away ? now - 240 : null, outages: outages,
            line: away ? "Couldn't reach Diablo for 4 min. Last check showed him very busy, so he is likely overloaded and should be back soon." : "Reachable and calm." };
    }

    // Made-up task cards, timed from now, in the shape busy.py prints them.
    function sampleTasks(which: string): var {
        const now = Date.now() / 1000;
        const all = [
            { id: "t1", state: "working", title: "Split the settings page", step: "Running the tests", machine: "desk", started_at: now - 14 * 60 - 5, finished_at: null },
            { id: "t2", state: "waiting", title: "Rename the export button", step: "Waits on 1 request from you", machine: "desk", started_at: now - 6 * 60, finished_at: null },
            { id: "t3", state: "done", title: "Fix the weather card", step: "Merged", machine: "server", started_at: now - 22 * 60, finished_at: now - 60 },
            { id: "t4", state: "queued", title: "Tidy the old branches", step: "", machine: "desk", started_at: now - 40, finished_at: null },
            { id: "t5", state: "working", title: "Back up the photo library", step: "Copying 2 of 5 folders", machine: "server", started_at: now - 67 * 60, finished_at: null },
            { id: "t6", state: "failed", title: "Build the phone app", step: "The build ran out of memory", machine: "desk", started_at: now - 9 * 60, finished_at: now - 3 * 60 },
            { id: "t7", state: "waiting", title: "Book a table for Friday", step: "", machine: "", started_at: now - 2 * 60, finished_at: null },
        ];
        if (which === "none")
            return [];
        if (which === "calm")
            return all.filter(t => t.state !== "waiting");
        return all;
    }
    // Made-up asks in the shape busy.py prints its needs line.
    function sampleNeeds(n: int): var {
        const now = Date.now() / 1000;
        return [
            { id: "q1", kind: "question", title: "Deploy", text: "Ship the new settings page tonight, or wait for the morning?", since: now - 300 },
            { id: "t2", kind: "task", title: "Rename the export button", text: "Which name should the button get: Export, Save as or Download?", since: now - 200 },
            { id: "t7", kind: "task", title: "Book a table for Friday", text: "Waits on you", since: now - 100 },
        ].slice(0, n);
    }
    readonly property var liveTurns: win.s.live ? [{ words: "x" }] : []
    readonly property var liveNow: win.s.live ? { text: win.s.live[0], since: Date.now() / 1000 - win.s.live[1] } : null
    readonly property var words: ({
        receipt: "Got it, after this step", seconds: "{s} s", minutes: "{m} min", hoursMinutes: "{h} h {m} min",
        needsOne: "{n} thing needs you", needsMany: "{n} things need you", waitingFallback: "Waiting for you" })
    // As shell.qml places him: his disc under the pointer, the cards beside his face.
    readonly property real disc: orb.reach * 1.35
    readonly property real reachW: Math.max(win.disc / 2 - orbBox.width / 2 + group.width, win.cardsUp ? win.disc + 12 + theme.cardWidth + theme.cardStagger : 0)
    readonly property real reachH: group.height + (win.cardsUp ? Math.max(0, cards.newestHeight - group.height / 2) : 0)
    readonly property bool flipX: !win.panelScene && win.s.at[0] + win.reachW > win.width - 12
    readonly property bool flipY: !win.panelScene && win.s.at[1] + 26 + win.reachH > win.height - 12
    readonly property var orbSpot: win.panelScene ? ({ x: 0, y: 0 }) : Place.orbSpot({ x: win.s.at[0], y: win.s.at[1] },
        { w: group.width, h: group.height }, orbBox.width, win.disc, 26, { x: win.flipX, y: win.flipY })
    readonly property var wordsCard: Cap.mine(win.s.said && !(win.panelScene && win.s.panel?.view === "history")
        ? { id: "preview", text: win.s.said, state: win.s.final ? "final" : "live" } : null, win.t0)
    readonly property var shownCards: Cap.among(win.s.cards ?? [], win.wordsCard)
    readonly property bool cardsUp: shownCards.length > 0 || !!win.s.rounds
    readonly property bool awake: ["listening", "thinking", "speaking"].includes(s.mood)

    // Japanese practice as voice/presence.py writes it, with made-up lines.
    function practising(persona: string, open: var, was: var): var {
        return { mood: "listening", persona: persona, at: [240, 40], screen: [760, 900], grab: 2000,
            cards: [{ id: "a", kind: "practice", title: "Japanese", persona: persona, big: "", lines: [], practice: Object.assign({}, open, { was: was }) }] };
    }
    // How the questions of a session went, as the hub's session.results lists them, the first n.
    function results(n: int): var {
        return ["right", "right", "missed", "right", "help", "right", "right", "right", "missed", "right", "right", "help", "right", "right"].slice(0, n);
    }
    readonly property var japanese: ({ code: "ja", name: "Japanese", pitch_standard: "Tokyo", reading_aid: "furigana" })
    readonly property var draughtLine: ({ id: "q2", question: "You feel a draught. 窓を閉めてください。 What are you asking for?", ask: "窓を閉めてください", parts: ["窓を", "閉めて", "ください"],
        say: "", colour: "yellow", word: "窓", right: 11, missed: 2, last: null, pitch: null })
    function heardLine(more: var): var {
        return Object.assign({ id: "q2", question: "明日は雨です。 What does that tell you, in English?", ask: "明日は雨です", parts: ["明日は", "雨です"], say: "", colour: "yellow", word: "雨", right: 11, missed: 2, last: null,
            pitch: [{ moras: [["あ", 0], ["し", 1], ["た", 1], ["は", 0]], drop: false }, { moras: [["あ", 1], ["め", 0], ["で", 0], ["す", 0]], drop: false }] }, more);
    }
    // Drawings as hub/parts/practice/accent_lesson.py makes them, of a made voice.
    readonly property var tones: ({
        flat: {"phrases": [{"moras": [["と", 0], ["も", 1], ["だ", 1], ["ち", 1]], "drop": false, "his": [[[0.94, 0.91]], [[0.15, 1.2], [0.52, 1.64], [0.83, 1.46]], [[0.02, 1.0], [0.53, 0.24], [0.82, -0.0]], [[0.62, 0.07], [0.78, 0.03]]], "held": [0.15, 0.13, 0.11, 0.2], "off": [2, 3]}], "kind": "fall", "colour": "green"},
        fixed: {"phrases": [{"moras": [["と", 0], ["も", 1], ["だ", 1], ["ち", 1]], "drop": false, "his": [[[0.94, 0.38]], [[0.15, 0.67], [0.52, 1.12], [0.83, 1.06]], [[0.53, 1.03], [0.82, 0.94]], [[0.62, 0.94], [0.86, 0.97]]], "held": [0.15, 0.13, 0.11, 0.2], "off": []}], "kind": "", "colour": "green"},
        short: {"kind": "short", "colour": "yellow", "phrases": [{"moras": [["ひ", 0], ["こ", 1], ["う", 0], ["き", 0]], "drop": false, "his": [[], [[0.4, 1.05], [0.8, 1.0]], [[0.5, 0.2]], [[0.6, -0.1], [0.9, -0.25]]], "held": [0.14, 0.19, 0.06, 0.2], "off": [2]}]},
        sentence: {"kind": "early", "colour": "yellow", "phrases": [{"moras": [["きょ", 1], ["う", 0], ["と", 0], ["は", 0]], "drop": false, "his": [[[0.25, 0.9], [0.75, 1.02]], [[0.25, -0.05], [0.75, 0.04]], [[0.25, 0.05], [0.75, -0.17]], [[0.25, -0.19], [0.75, 0.13]]], "held": [0.14, 0.14, 0.14, 0.14], "off": []}, {"moras": [["あ", 0], ["し", 1], ["た", 1]], "drop": false, "his": [[[0.25, -0.1], [0.75, -0.11]], [[0.3, 0.35], [0.7, 0.15]], [[0.3, 0.05], [0.7, -0.05]]], "held": [0.14, 0.14, 0.14], "off": [1, 2]}, {"moras": [["あ", 1], ["め", 0], ["が", 0]], "drop": false, "his": [[[0.25, 1.06], [0.75, 0.86]], [[0.25, 0.05], [0.75, 0.15]], [[0.25, 0.01], [0.75, 0.1]]], "held": [0.14, 0.14, 0.14], "off": []}, {"moras": [["ふ", 0], ["り", 1], ["ま", 1], ["す", 0]], "drop": false, "his": [[[0.25, 0.07], [0.75, -0.17]], [[0.25, 1.1], [0.75, 1.04]], [[0.25, 0.92], [0.75, 0.81]], [[0.25, 0.15], [0.75, -0.01]]], "held": [0.14, 0.14, 0.14, 0.14], "off": []}]}
    })
    readonly property var answered: ({
        fresh: { id: "n1", line: "犬", reading: "いぬ", meaning: "dog", right: false, mark: "wrong", said: "A cat?", understood: "", colour: "red", before: "new", pitch: [{ moras: [["い", 0], ["ぬ", 1]], drop: true }], word: null, small: [] },
        right: { id: "q1", line: "天気", reading: "てんき", meaning: "weather", right: true, mark: "right", said: "The weather.", understood: "", colour: "green", before: "yellow", pitch: null, word: null, small: [] },
        wrong: { id: "q1", line: "明日は雨です", reading: "あしたはあめです", meaning: "it will rain tomorrow", right: false, mark: "wrong", said: "Ashita wa yuki desu", understood: "明日は雪です", colour: "red", before: "yellow",
            word: { word: "雨", reading: "あめ", meaning: "rain" }, small: [{ word: "は", does: "what you are talking about" }],
            pitch: [{ moras: [["あ", 0], ["し", 1], ["た", 1], ["は", 0]], drop: false }, { moras: [["あ", 1], ["め", 0], ["で", 0], ["す", 0]], drop: false }] },
        corrected: { id: "q1", line: "傘を持っていきます", reading: "かさをもっていきます", meaning: "I will take an umbrella", right: false, mark: "corrected", said: "Kasa wo motte ikimas", understood: "", colour: "yellow", before: "red", pitch: null,
            word: { word: "傘", reading: "かさ", meaning: "umbrella" }, small: [{ word: "を", does: "what it is done to" }] } })

    readonly property bool tile: win.s.tile === true
    readonly property var size: ({ w: win.width, h: win.height })
    readonly property var panelHome: Place.panelRect(win.size, 12, previewPanel.want, win.s.place)
    readonly property var panelSpot: win.tile ? ({ x: 0, y: 0, w: win.width, h: win.height })
        : win.cardsUp ? Place.makeRoom(win.panelHome, win.size, 12, 12) : win.panelHome
    Item {
        id: group

        x: win.panelScene ? win.panelSpot.x + 18 : Math.max(12, Math.min(win.width - width - 12, win.orbSpot.x))
        y: win.panelScene ? win.panelSpot.y + 4 + (orb.reach - 56) * 0.25 : Math.max(12, Math.min(win.height - height - 12, win.orbSpot.y))
        z: 2
        visible: !win.tile
        width: orbBox.width
        height: 100

        Orb {
            id: orb

            anchors.centerIn: orbBox
            hovered: needsYou.open
            scale: win.awake ? 1.35 : 0.9
            style: theme
            facesDir: win.faces
            heads: win.heads
            felt: win.s.feeling ? { feeling: win.s.feeling, at: win.t0 + 1, why: "heard" } : null
            mood: win.s.mood
            persona: win.s.persona ?? "diablo"
            control: !!win.s.control
            moment: win.s.moment ?? ""
            presenting: (win.cardsUp || win.panelScene) && !win.awake
            thinkingBehind: (win.s.moons ?? []).length > 0
            moons: win.s.moons ?? null
            // A measured line in progress: one mouth shape and a look, the way voice/mouth.py writes them.
            mouthTrack: win.s.track ? { start: Date.now() / 1000 - 0.5, duration: 30, cues: [[0, "open"], [0.4, "ee"], [60, "rest"]],
                eyes: [[0, "happy"], [60, "neutral"]] } : { start: 0, duration: 0, cues: [] }
        }

        Item {
            id: orbBox

            width: 100 + (orb.reach - 56) * 1.2
            height: 100
        }

        NeedsYou {
            id: needsYou

            z: 3
            style: theme
            words: win.words
            asks: win.sampleNeeds(win.s.needs ?? 0)
            forceOpen: !!win.s.open
            flipX: win.flipX
            upwards: group.y + orbBox.height + 8 + needsYou.listHeight > win.height - 12
            orbX: orbBox.x
            orbWidth: orbBox.width
            orbHeight: orbBox.height
            discSize: orb.reach * (orb.lit ? 1 : 46 / 56) * orb.scale
        }
    }

    MockDesk {
        id: desk

        anchors.fill: parent
        z: -2
        visible: win.marksScene
    }

    Marks {
        id: marksLayer

        anchors.fill: parent
        z: 1
        style: theme
        visible: win.marksScene && !win.diagramScene
    }

    DrawnOutline {
        z: 1
        style: theme
        shown: win.s.labelled === true
        item: win.s.item ?? null
        box: win.diagramScene ? Mk.bounds([].concat(...win.diagram.slice(0, win.s.upTo ?? 99).map(b => Mk.cleanMarks(b.marks)))) : null
    }

    Repeater {
        model: win.diagramScene ? win.diagram.slice(0, win.s.upTo ?? 99) : []

        Marks {
            required property var modelData

            anchors.fill: parent
            z: 1
            style: theme
            stagger: 300
            hot: win.scene === "choices-hover" ? 2 : 0
            chosen: win.scene === "choices-clicked" ? 3 : 0
            marks: Mk.toLocal(Mk.cleanMarks(modelData.marks), { x: 0, y: 0, w: win.width, h: win.height })
        }
    }

    Timer {
        interval: 80
        running: win.marksScene && !win.diagramScene
        onTriggered: {
            const beat = win.s.beat ? win.s.beat(desk) : { marks: win.s.marks(desk) };
            const orb = { x: group.x + 50, y: group.y + 50 };
            const screens = [{ x: 0, y: 0, w: win.width, h: win.height }];
            marksLayer.marks = Mk.toLocal(Mk.stage(Mk.withCaption(beat), screens, orb, null), screens[0]);
        }
    }

    // A cursor mark, so a shot shows where the pointer was.
    Rectangle {
        visible: !win.panelScene && !win.marksScene
        x: (win.s.at ?? [0, 0])[0] - 4
        y: (win.s.at ?? [0, 0])[1] - 4
        width: 8
        height: 8
        radius: 4
        color: "#ffffff"
    }

    Status {
        id: status

        readonly property var spot: Place.statusSpot({ cx: group.x + orbBox.width / 2, cy: group.y + orbBox.height / 2, r: orb.reach * orb.scale / 2 },
            { w: status.width, h: status.height }, win.size, 12, 4, win.flipY)

        x: status.spot.x
        y: status.spot.y
        z: 1
        visible: !win.panelScene
        style: theme
        face: orb
        words: win.words
        turns: win.liveTurns
        live: win.liveNow
        heard: win.s.heard ? Date.now() / 1000 - 0.5 : 0
        moment: win.s.moment ?? ""
        step: win.s.step ?? ""
        most: Place.statusWidth(win.disc, 12)
    }

    Roll {
        id: cards

        readonly property var side: Place.bubbleSide(win.panelSpot, win.size, 12, 12, theme.cardWidth + theme.cardStagger)
        readonly property var spot: win.panelScene ? Place.bubbleRect(win.panelSpot, cards.side, 12)
            : Place.cardRect({ cx: group.x + orbBox.width / 2, r: win.disc / 2 }, { w: theme.cardWidth + theme.cardStagger }, win.size, 12, 12, { x: win.flipX })

        visible: !win.tile
        x: spot.x
        faceY: win.panelScene ? win.panelSpot.y + 54 : group.y + orbBox.height / 2
        rightSide: spot.right
        over: !win.panelScene && win.flipY
        width: win.panelScene ? cards.side.w : theme.cardWidth + theme.cardStagger
        stagger: theme.cardStagger
        screenHeight: win.height
        style: theme
        cards: win.cardsNow
        talking: win.awake
        unsent: win.s.unsent === true ? win.cardsNow.reduce((all, c) => Object.assign(all, { [c.id]: true }), {}) : ({})
        spoken: win.s.spoken ?? null
        labelled: win.s.labelled === true
        expressive: win.s.expressive === true
        commands: win.sampleRuns
        readings: furigana
        coach: coach
    }

    property int round: 0
    readonly property var cardsNow: win.s.rounds ? win.s.rounds[win.round] : win.shownCards

    Timer {
        interval: 350
        repeat: true
        running: !!win.s.rounds && win.round < win.s.rounds.length - 1
        onTriggered: win.round += 1
    }

    Panel {
        id: previewPanel

        visible: win.panelScene
        windowed: win.tile
        orbEnd: 136 + orb.reach - 56
        base: Place.panelRect({ w: win.width, h: win.height }, 12)
        room: Place.panelRoom({ w: win.width, h: win.height }, 12)
        x: win.panelSpot.x
        y: win.panelSpot.y
        width: win.panelSpot.w
        style: theme
        expressive: win.s.expressive === true
        followCursor: !win.s.panel?.dock
        dockPlace: win.s.panel?.dock ?? ({ x: 0, y: 1 })
        textPanel: !!win.s.panel?.text
        textCorner: win.s.panel?.text ?? "top"
        view: win.s.panel?.view ?? "settings"
        card: win.s.panel?.card ?? null
        page: win.s.panel?.page ?? ""
        pageAt: (win.s.panel?.page ?? "") !== "" ? 1 : 0
        height: win.s.panel?.short ? 520 : win.panelSpot.h
        earsUrl: win.ears
        facesDir: win.faces
        hubUrl: win.hub
        hubToken: "preview-token"
        readings: furigana
        spokenWords: win.s.said && win.panelScene ? { id: "preview", text: win.s.said, state: "live", section: "diablo", persona: "diablo", since: Date.now() / 1000, ttl_s: 60 } : null
        tasks: win.sampleTasks(win.s.panel?.tasks ?? "none")
        hubLoad: win.sampleLoad(win.s.panel?.hub ?? "")
        commands: win.sampleRuns
        Component.onCompleted: if (win.s.panel?.query)
            historySearch(win.s.panel.query)
    }

    // Keys pressed on the panel before the shot, such as Page Down to scroll a page.
    Timer {
        interval: 1500
        running: (win.s.panel?.keys ?? []).length > 0
        onTriggered: win.s.panel.keys.forEach(key => previewPanel.pageKey({ key: key, accepted: false }))
    }

    // A scene with `hover: [x, y]` has the pointer moved there before the shot (render.py), so it shows what
    // answers the pointer.
    readonly property real hoverX: win.s.hover?.[0] ?? -1
    readonly property real hoverY: win.s.hover?.[1] ?? -1
    readonly property int grabAt: win.s.grab ?? (win.panelScene || win.marksScene ? 2600 : 1400)

    Timer {
        interval: win.grabAt
        running: true
        onTriggered: win.contentItem.grabToImage(result => {
            result.saveToFile(win.out);
            Qt.quit();
        })
    }
}
