import QtQuick
import QtQuick.Effects
import "milimface.js" as Milim

// Milim's head in Marcus's drawings (assets/faces/milim, cut by design/brand/faces/milim.py), from
// back to front: the glow around her outline, the hair behind and her skin, the eyes and the mouth,
// the hair in front, what floats around her, the eyes again faintly where hair covers them, and the
// eyebrows over everything. Which drawing it is, and what moves, Orb.qml decides.
Item {
    id: head

    required property var her
    required property int frame

    readonly property string dir: `file://${head.her.facesDir}/milim`
    // What she is doing is the colour around her. Resting is a lighter grey than the one Diablo
    // dozes in, so her outline stays.
    readonly property color state: Qt.colorEqual(head.her.hue, head.her.style.asleep) ? "#a5aeb8" : head.her.hue
    readonly property bool live: head.her.mood === "listening" || head.her.mood === "speaking"
    readonly property bool halo: head.her.control || head.her.dictating
    readonly property var hair: Milim.boil(head.frame, 3)

    function part(name) {
        return head.her.drawn?.[name] ? `${head.dir}/${name}/${head.her.drawn[name]}.png` : "";
    }

    // A deep haze with a bright rim inside it: the rim reads on a dark desktop, the haze on a white one.
    Glow {
        id: haze

        source: `${head.dir}/haze.png`
        tint: Qt.hsva(head.state.hsvHue, Math.min(1, head.state.hsvSaturation * 1.7), head.state.hsvValue * 0.8, 1)
        strength: 1.33

        // It breathes while she listens and quickens while she speaks. The rim keeps to her outline.
        SequentialAnimation on opacity {
            running: head.live && head.visible
            loops: Animation.Infinite
            alwaysRunToEnd: true
            NumberAnimation { to: 0.6; duration: head.her.mood === "speaking" ? 260 : 900; easing.type: Easing.InOutSine }
            NumberAnimation { to: 1; duration: head.her.mood === "speaking" ? 260 : 900; easing.type: Easing.InOutSine }
        }
    }
    // Speech control and dictation: a thin line around her, further out.
    Glow {
        source: `${head.dir}/halo.png`
        tint: head.state
        opacity: head.halo ? 0.8 : 0
        scale: head.halo ? 1 : 0.9

        Behavior on opacity { NumberAnimation { duration: 220 } }
        Behavior on scale { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
    }
    Glow {
        source: `${head.dir}/rim.png`
        tint: Qt.lighter(head.state, 1.25)
    }

    Part { source: `${head.dir}/back.png`; nudge: head.hair; turn: head.her.lean }
    Part { source: head.her.lidded ? `${head.dir}/eyes/sleepy-2.png` : head.part("eyes"); eye: true }
    Part {
        source: head.her.mouthMoves ? `${head.dir}/talk/${head.her.shownMouth}-${head.her.mouthTake}.png` : head.part("mouths")
        nudge: Milim.boil(head.frame, 2)
        turn: head.her.mouthMoves ? head.her.lean : head.her.swung
    }
    Part { source: `${head.dir}/front.png`; nudge: head.hair; turn: head.her.lean }
    Part {
        source: head.part("addons")
        scale: 0.9 + 0.1 * head.her.arrived
        opacity: Math.min(1, head.her.arrived)
    }
    Part { source: head.her.lidded ? `${head.dir}/through/sleepy-2.png` : head.part("through"); eye: true }
    Part { source: head.part("brows"); nudge: Milim.boil(head.frame, 1) }

    // One part of her, laid over the whole head; a missing one draws nothing. The features are drawn
    // leaning, so they only swing; the hair, a blink's lids and the talking mouth are drawn level.
    component Part: Image {
        property bool eye: false
        property var nudge: eye ? Milim.boil(head.frame, 0) : [0, 0, 0]
        property real turn: eye && head.her.lidded ? head.her.lean : head.her.swung

        anchors.fill: parent
        visible: source.toString() !== ""
        sourceSize: Qt.size(256, 256)
        fillMode: Image.PreserveAspectFit
        smooth: true
        mipmap: true
        asynchronous: false
        rotation: turn + nudge[2]
        transform: Translate {
            x: (nudge[0] + (eye && !head.her.lidded ? head.her.gaze : 0)) * width / 512
            y: nudge[1] * width / 512
        }
    }

    // A white mask in the state's colour, on a canvas 44 px wider than the drawings on every side.
    component Glow: Item {
        id: glow

        property string source: ""
        property color tint: "white"
        property real strength: 1

        anchors.centerIn: parent
        width: parent.width * 600 / 512
        height: width
        rotation: head.her.lean + head.hair[2]
        transform: Translate {
            x: head.hair[0] * head.width / 512
            y: head.hair[1] * head.width / 512
        }

        Behavior on tint { ColorAnimation { duration: 200 } }

        Repeater {
            model: glow.strength > 1 ? 2 : 1

            Image {
                required property int index

                anchors.fill: parent
                source: glow.source
                opacity: index === 0 ? 1 : glow.strength - 1
                sourceSize: Qt.size(300, 300)
                smooth: true
                mipmap: true
                asynchronous: false
                layer.enabled: true
                layer.textureSize: Qt.size(300, 300)
                layer.mipmap: true
                layer.smooth: true
                layer.effect: MultiEffect {
                    colorization: 1.0
                    colorizationColor: glow.tint
                }
            }
        }
    }
}
