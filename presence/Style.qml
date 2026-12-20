import QtQuick

// The desktop's own ramp (as banditshell and slip use it), plus one hue per thing Diablo does.
QtObject {
    readonly property var ramp: ["#08090b", "#0f1114", "#181b1f", "#1d2126", "#262b31", "#3a4149",
        "#545d67", "#78838f", "#a5aeb8", "#d0d7dd", "#eef2f5"]
    readonly property color base: ramp[1]
    readonly property color raised: ramp[2]
    readonly property color line: ramp[4]
    readonly property color faint: ramp[6]
    readonly property color quiet: ramp[7]
    readonly property color text: ramp[9]
    readonly property color strong: ramp[10]

    // His states. Asleep is the ramp itself, so a resting orb is part of the desktop.
    readonly property color asleep: ramp[6]
    readonly property color listening: "#7fb3d4"
    readonly property color thinking: "#e0915a"
    readonly property color speaking: "#6fc49a"
    readonly property color control: "#a98fe0"
    readonly property color dictating: "#d8c48c"
    readonly property color trouble: "#f29ba8"
    // The orb's own trouble red: the app's pink trouble is too close to Milim's horns.
    readonly property color alarm: "#ff6b4a"

    // Who is speaking, the same two colours as the app's `speaker` in app/src/tokens.ts and the
    // watch's Theme.kt; tests/presence/speakers.test.mjs keeps the three equal.
    readonly property color diablo: "#a58bf5"
    readonly property color milim: "#f07fae"

    function speakerColor(persona: string): color {
        return persona === "milim" ? milim : persona === "diablo" ? diablo : persona === "you" ? listening : "transparent";
    }

    // The colours sections, lists and figures take, from the hues above, in the order they are
    // handed out. Not the two speakers' own: purple and pink beside a name say who is talking.
    readonly property var accents: ({ blue: listening, orange: thinking, green: speaking, purple: control, yellow: warn, pink: fail })
    readonly property var accentOrder: ["blue", "orange", "green", "purple", "yellow", "pink"]

    // The accent asked for by name, else the one whose turn it is.
    function accent(name: var, turn: int): color {
        return accents[name] ?? accents[accentOrder[turn % accentOrder.length]];
    }

    // The same title always takes the same colour.
    function turnOf(title: string): int {
        let n = 0;
        for (let i = 0; i < title.length; i++)
            n = (n * 31 + title.charCodeAt(i)) % 9973;
        return n % accentOrder.length;
    }

    // `amount` of a colour laid over `under`.
    function tint(under: color, over: color, amount: real): color {
        return Qt.tint(under, Qt.rgba(over.r, over.g, over.b, amount));
    }

    // A slight shade of a speaker's colour over `under`: `amount` 0 is under itself, 1 the colour.
    function shade(under: color, persona: string, amount: real): color {
        const c = speakerColor(persona);
        return c.a > 0 ? Qt.tint(under, Qt.rgba(c.r, c.g, c.b, amount)) : under;
    }

    readonly property color ember: "#ff4d2e"
    readonly property color emberInk: "#ff8a70"
    readonly property color emberText: "#131112"
    readonly property color ink: "#f1ebe4"
    readonly property color ok: "#63c7a4"
    readonly property color warn: "#e9b44c"
    readonly property color fail: "#f4708f"
    // A practice word he has not met yet: the dim neutral beside the learned green, yellow and red (app/src/tokens.ts, dim).
    readonly property color fresh: "#868b92"
    readonly property color overlay: "#262122"
    readonly property color halo: Qt.rgba(0.075, 0.067, 0.071, 0.5)
    readonly property color scrim: Qt.rgba(0.024, 0.016, 0.02, 0.6)

    // The terminal's own colours for code (terminal.py), these where its config names none.
    property var terminalConfig: ({})
    readonly property var terminal: Object.assign({ background: String(base), foreground: String(text), color1: String(fail), color2: String(ok),
        color3: String(warn), color4: String(listening), color5: String(control), color6: String(speaking), font: "monospace" }, terminalConfig)

    readonly property string family: Qt.application.font.family
    readonly property int small: 12
    readonly property int normal: 14
    readonly property int big: 30
    readonly property int caption: 15
    readonly property int body: 18
    // A reply read along with his voice, line by line.
    readonly property int read: 23
    readonly property int display: 40
    readonly property int cardWidth: 400
    readonly property int cardStagger: 48
    // An answer at the cursor while he works by voice: read from further off than a card beside the orb.
    readonly property int answerWidth: 500
    readonly property int radius: 14
}
