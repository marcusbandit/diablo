import QtQuick
import QtQuick.Effects
import "headface.js" as HeadFace

// The drawn head of whoever is on, Milim's (assets/faces/milim, cut by design/brand/faces/milim.py) or
// Diablo's (assets/faces/diablo, cut by diablo.py), from back to front: the glow around the outline, the
// hair behind with the horns and the skin, the eyes and the mouth, the hair in front, what floats around
// the head, the eyes again faintly where hair covers them, and the eyebrows over everything. Which
// drawing it is, and what moves, Orb.qml decides.
Item {
    id: head

    required property var wearer
    required property int frame

    // What she or he is doing is the colour around the head. Resting is a lighter grey than the pill's,
    // so the outline stays.
    readonly property color state: Qt.colorEqual(head.wearer.hue, head.wearer.style.asleep) ? "#a5aeb8" : head.wearer.hue
    readonly property bool live: head.wearer.mood === "listening" || head.wearer.mood === "speaking"
    readonly property bool halo: head.wearer.control || head.wearer.dictating
    readonly property var hair: HeadFace.boil(head.frame, 3)

    // A blink borrows the eyes of the face that has them shut.
    readonly property var gazing: head.wearer.lidded ? head.wearer.lids : head.wearer.drawn

    // A picture every face of this head shares.
    function whole(name) {
        return head.wearer.who !== "" ? `file://${head.wearer.facesDir}/${head.wearer.who}/${name}.png` : "";
    }

    function part(name, face = head.wearer.drawn) {
        return face?.[name] ? `file://${head.wearer.facesDir}/${face.who}/${name}/${face[name]}.png` : "";
    }

    // A deep haze with a bright rim inside it: the rim reads on a dark desktop, the haze on a white one.
    Glow {
        id: haze

        source: head.whole("haze")
        tint: Qt.hsva(head.state.hsvHue, Math.min(1, head.state.hsvSaturation * 1.7), head.state.hsvValue * 0.8, 1)
        strength: 1.33

        // It breathes while listening and quickens while speaking. The rim keeps to the outline.
        SequentialAnimation on opacity {
            running: head.live && head.visible
            loops: Animation.Infinite
            alwaysRunToEnd: true
            NumberAnimation { to: 0.6; duration: head.wearer.mood === "speaking" ? 260 : 900; easing.type: Easing.InOutSine }
            NumberAnimation { to: 1; duration: head.wearer.mood === "speaking" ? 260 : 900; easing.type: Easing.InOutSine }
        }
    }
    // Speech control and dictation: a thin line around the head, further out.
    Glow {
        source: head.whole("halo")
        tint: head.state
        opacity: head.halo ? 0.8 : 0
        scale: head.halo ? 1 : 0.9

        Behavior on opacity { NumberAnimation { duration: 220 } }
        Behavior on scale { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
    }
    Glow {
        source: head.whole("rim")
        tint: Qt.lighter(head.state, 1.25)
    }

    Part { source: head.whole("back"); nudge: head.hair; turn: head.wearer.lean }
    Part { source: head.part("eyes", head.gazing); eye: true }
    Part {
        source: head.wearer.mouthMoves ? head.whole(`talk/${head.wearer.shownMouth}-${head.wearer.mouthTake}`) : head.part("mouths")
        nudge: HeadFace.boil(head.frame, 2)
        turn: head.wearer.mouthMoves ? head.wearer.lean : head.wearer.swung
    }
    Part { source: head.whole("front"); nudge: head.hair; turn: head.wearer.lean }
    Part {
        source: head.part("addons")
        scale: 0.9 + 0.1 * head.wearer.arrived
        opacity: Math.min(1, head.wearer.arrived)
    }
    Part { source: head.part("through", head.gazing); eye: true }
    Part { source: head.part("brows"); nudge: HeadFace.boil(head.frame, 1) }

    // One part, laid over the whole head; a missing one draws nothing. The features are drawn
    // leaning, so they only swing; the hair, a blink's lids and the talking mouth are drawn level.
    component Part: Image {
        property bool eye: false
        property var nudge: eye ? HeadFace.boil(head.frame, 0) : [0, 0, 0]
        property real turn: eye && head.wearer.lidded ? head.wearer.lean : head.wearer.swung

        anchors.fill: parent
        visible: source.toString() !== ""
        sourceSize: Qt.size(256, 256)
        fillMode: Image.PreserveAspectFit
        smooth: true
        mipmap: true
        asynchronous: false
        rotation: turn + nudge[2]
        transform: Translate {
            x: (nudge[0] + (eye && !head.wearer.lidded ? head.wearer.gaze : 0)) * width / 512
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
        rotation: head.wearer.lean + head.hair[2]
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
