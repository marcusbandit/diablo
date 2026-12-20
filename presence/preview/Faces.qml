import QtQuick
import QtQuick.Window
import ".."

// Milim's 35 drawings, or Diablo's 12, on the live orb at its real size, for presence/preview/render.py:
// `milim-faces` on a dark desktop, `milim-faces-light` on a light one, `milim-faces-asleep` at the
// small size of a resting orb, and `milim-saying`, one line spoken from before the first sound to
// after the last; the same four start with `diablo-` for him. Arguments as Preview.qml takes them; the table is the last one.
Window {
    id: win

    readonly property var args: Qt.application.arguments.slice(Qt.application.arguments.indexOf("--") + 1)
    readonly property string scene: args[0]
    readonly property string who: scene.split("-")[0]
    readonly property var table: JSON.parse(args[6])[win.who]
    readonly property bool light: scene.endsWith("-light")
    readonly property bool saying: scene.includes("-saying")
    property bool shot: false
    property bool late: false
    readonly property var names: Object.keys(win.table.faces)
    // Hers stand as on her sheet, a row for each mood; his fill the rows in order.
    readonly property var moods: [...new Set(win.names.map(n => n.slice(0, -2)))]
    readonly property bool byMood: win.who === "milim"
    readonly property int rows: win.byMood ? win.moods.length : Math.ceil(win.names.length / 4)
    // The line of `-saying`: a joke that ends in a pout, and the moment each orb stands at.
    readonly property var cues: [[0, "rest"], [0.1, "open"], [0.3, "ee"], [0.5, "oo"], [0.8, "mid"], [1, "open"], [1.3, "rest"],
        [2, "fv"], [2.2, "open"], [2.5, "oo"], [2.8, "ee"], [3, "rest"]]
    readonly property var feelings: [[0, "joke"], [1.9, "sulky"]]
    readonly property var moments: [-0.2, 0.2, 0.6, 1.6, 2.3, 2.6, 3.6]

    width: win.saying ? win.moments.length * 136 + 16 : 4 * 136 + 16
    height: win.saying ? 168 : win.rows * 136 + 16
    visible: true
    color: win.light ? "#f1f2f4" : "#1b1e24"

    Style {
        id: theme

        terminalConfig: ({ background: "#101216", foreground: "#d4d7dc", color1: "#ee8f9d", color2: "#88cc99", color3: "#d6bb70",
            color4: "#77bdee", color5: "#d49fda", color6: "#60cbc8" })
    }

    // The table with one face in every pool, so the orb can wear nothing else.
    function only(face: string): var {
        const all = pools => Object.keys(pools).reduce((out, key) => Object.assign(out, { [key]: [face] }), {});
        const m = win.table.moments;
        return { faces: win.table.faces, moments: { head: m.head, timing: Object.assign({}, m.timing, { wind: [] }), feelings: all(m.feelings), moments: all(m.moments), states: all(m.states) } };
    }

    Rectangle {
        anchors.fill: parent
        color: win.color
    }

    Repeater {
        model: win.saying ? win.moments : win.names

        Item {
            id: cell

            required property var modelData
            required property int index
            readonly property string face: win.names[index]
            // The last orb has said the line before it stands at its moment after it.
            readonly property real at: win.saying ? (cell.modelData > 3.2 && !win.late ? 2.6 : cell.modelData) : 0

            x: 8 + (win.saying ? index : (win.byMood ? Number(cell.face.slice(-1)) - 1 : index % 4)) * 136
            y: 8 + (win.saying ? 8 : (win.byMood ? win.moods.indexOf(cell.face.slice(0, -2)) : Math.floor(index / 4)) * 136)
            width: 136
            height: 136

            Orb {
                id: orb

                anchors.centerIn: parent
                style: theme
                facesDir: win.args[2]
                mood: win.scene.includes("asleep") ? "asleep" : win.saying && cell.at > 0 && cell.at < 3.2 ? "speaking" : "listening"
                scale: mood === "asleep" ? 0.9 : 1.35
                Component.onCompleted: {
                    orb.persona = win.who;
                    orb.heads = { [win.who]: win.saying ? win.table : win.only(cell.face) };
                }
                felt: win.saying ? { feeling: "joke", at: Date.now() / 1000, why: "reply" } : null
            }

            // A line that never moves on: started again every frame, so it stays at this orb's moment.
            Timer {
                interval: 16
                repeat: true
                running: win.saying && !win.shot
                onTriggered: orb.mouthTrack = { start: Date.now() / 1000 - cell.at, duration: 3.2, cues: win.cues, feelings: win.feelings }
            }
        }
    }

    Timer {
        interval: 2000
        running: true
        onTriggered: win.late = true
    }

    Timer {
        interval: win.saying ? 2600 : 1600
        running: true
        onTriggered: win.contentItem.grabToImage(result => {
            result.saveToFile(win.args[1]);
            win.shot = true;
            Qt.quit();
        }, Qt.size(win.width * 2, win.height * 2))
    }
}
