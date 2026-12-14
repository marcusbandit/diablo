import QtQuick
import QtQuick.Effects
import QtQuick.Shapes
import "faceuse.js" as FaceUse
import "milimface.js" as Milim

// Diablo himself: his hand-drawn face (assets/faces, four frames a mood, boiling like a
// cartoon) on a small dark disc, tinted and haloed by what he is doing. Every animation runs
// only while it is needed, so a resting face costs next to nothing.
// While Milim is on, her own head (MilimHead.qml) takes the place of the disc, horns and rings.
Item {
    id: orb

    required property var style
    property string mood: "asleep"     // the ears' state: asleep, listening, thinking, speaking, off...
    property bool control: false        // speech control is on
    property bool dictating: false
    property bool thinkingBehind: false // an answer still thinking in the background
    property string moment: ""          // a short feeling after something: delighted, sorry, relieved
    property bool presenting: false     // only showing a card: he holds it out, pleased with it
    property string cardSide: ""        // where the card he holds is: "left" or "right", he looks at it
    property bool hovered: false
    // Who is on, Diablo or Milim: his horns take that persona's colour (ears.json `persona`).
    property string persona: "diablo"
    property var mouthTrack: ({ start: 0, duration: 0, cues: [] })
    // Seconds the mouth runs behind the sound, tuned by eye (voice/lipsync.py); negative leads it.
    property real mouthDelay: 0
    // Where his drawings are: shell.qml and the offscreen preview (presence/preview) set it.
    property string facesDir: ""
    // Milim's own face: Marcus's 35 drawings and when each is worn, { faces, moments } from
    // assets/faces/milim. Without it she wears Diablo's eyes. `felt` is what she feels about the
    // line she heard or is about to say, { feeling, at, why } from the ears.
    property var milim: null
    property var felt: null

    // While a measured track plays, the talking face is drawn in two parts: the head without
    // its mouth, and one of Marcus's mouth drawings for the sound being said this instant.
    readonly property bool lipSync: (orb.face === "talking" || orb.inWindow) && (orb.played.cues ?? []).length > 0
    // The track being played. A delay moves the mouth out past the sound, so the track is kept
    // until its delayed end even after mouth.stopped() clears mouthTrack, and the mouth plays
    // from the delayed start even before the mood turns to speaking.
    property var played: ({ start: 0, duration: 0, cues: [] })
    property real closeAt: Infinity
    property bool inWindow: false
    onMouthTrackChanged: {
        if ((orb.mouthTrack.cues ?? []).length > 0) {
            orb.played = orb.mouthTrack;
            orb.closeAt = Infinity;
        } else {
            orb.closeAt = Date.now() / 1000 + Math.max(0, orb.mouthDelay);
        }
        orb.schedule();
    }
    onMouthDelayChanged: orb.schedule()
    function schedule() {
        const now = Date.now() / 1000;
        const open = orb.played.start + Math.min(0, orb.mouthDelay);
        const close = Math.min(orb.closeAt, orb.played.start + orb.played.duration + Math.max(0, orb.mouthDelay));
        windowClock.stop();
        if ((orb.played.cues ?? []).length === 0 || now >= close) {
            orb.inWindow = false;
            if (orb.closeAt !== Infinity && now >= orb.closeAt)
                orb.played = { start: 0, duration: 0, cues: [] };
            return;
        }
        orb.inWindow = now >= open;
        windowClock.interval = Math.max(1, Math.ceil(((orb.inWindow ? close : open) - now) * 1000));
        windowClock.start();
    }
    Timer {
        id: windowClock

        onTriggered: orb.schedule()
    }
    property string mouthShape: "rest"
    property int mouthTake: 1
    property string eyeLook: "neutral"
    onLipSyncChanged: eyeLook = "neutral"
    property bool blinking: false
    onFaceChanged: {
        orb.glance = "";
        orb.glideMouth(false);
    }

    // He acts in every awake state, not only while a measured line plays: the face is drawn from
    // the horns, his eyes and his mouth, with blinks and small glances. Each state picks the eyes
    // and the mouth it rests on; a state left out here keeps its whole hand-drawn mood (asleep,
    // resting, the wink).
    readonly property var acts: ({
        "listening": { eyes: "wide", mouth: "rest", glances: ["expectant", "glance-left", "glance-right"] },
        "expectant": { eyes: "expectant", mouth: "rest", glances: ["wide"] },
        "thinking": { eyes: "thinking", mouth: "rest", glances: ["glance-left", "glance-right", "judging"] },
        "working": { eyes: "thinking", mouth: "rest", glances: ["glance-left", "glance-right"] },
        "talking": { eyes: "neutral", mouth: "rest", glances: ["happy", "relaxed"] },
        "proud": { eyes: "proud", mouth: "rest", glances: ["happy"] },
        "delighted": { eyes: "happy", mouth: "open", glances: [] },
        "relieved": { eyes: "relieved", mouth: "rest", glances: [] },
        "sorry": { eyes: "sorry", mouth: "rest", glances: [] },
        "surprised": { eyes: "surprised", mouth: "oo", glances: [] },
        "confused": { eyes: "confused", mouth: "mid", glances: ["glance-left", "glance-right"] },
        "annoyed": { eyes: "annoyed", mouth: "rest", glances: ["judging"] },
        "smug": { eyes: "judging", mouth: "rest", glances: [] },
        "sly": { eyes: "judging", mouth: "rest", glances: ["glance-left"] },
        "worried": { eyes: "worried", mouth: "rest", glances: ["glance-left", "glance-right"] },
    })
    readonly property var act: orb.acts[orb.face] ?? null
    readonly property bool assembled: orb.drawn !== null || orb.lipSync || orb.act !== null

    // Her drawing up now (milimface.js picks it), or null while Diablo is on.
    readonly property bool hers: orb.persona === "milim" && !!orb.milim?.faces && !!orb.milim?.moments
    readonly property var drawn: orb.hers ? orb.milim.faces[orb.worn] ?? null : null
    property string worn: ""
    property var wearing: Milim.start()
    // The stretch of her line she is in, { feeling, line }, always written whole: a new stretch with the
    // feeling of the last one would pick her a face twice.
    property var saying: ({ feeling: "", line: "" })
    // Only the mouth moves while she talks: the shape for the sound, or "" for the one on her drawing.
    property bool pausing: false
    readonly property bool mouthMoves: orb.babbling || (orb.lipSync && !orb.pausing)
    // Her last sentence is still on her face, so she is not put away yet; shell.qml keeps her size too.
    property bool kept: false
    readonly property bool lingering: orb.hers && orb.kept
    readonly property bool lit: orb.awake || orb.hovered || orb.lingering
    readonly property var signal: ({
        state: orb.mood === "speaking" ? "speaking"
            : orb.mood === "listening" || orb.mood === "waking" || orb.dictating ? "listening"
            : orb.mood === "thinking" ? "thinking"
            : orb.mood === "off" || orb.mood === "untrained" ? "trouble"
            : orb.control ? "listening"
            : orb.thinkingBehind ? "thinking"
            : orb.presenting ? "presenting"
            : "asleep",
        moment: orb.moment,
        said: orb.saying,
        felt: orb.felt ? { feeling: orb.felt.feeling, at: (orb.felt.at ?? 0) * 1000, why: orb.felt.why } : null
    })
    // Kept between two answers said back to back, and gone once she stops, so it never colours a later line.
    onMoodChanged: if (orb.mood !== "speaking") orb.hush()
    function hush() {
        if (orb.saying.line !== "")
            orb.saying = { feeling: "", line: "" };
    }
    onSignalChanged: orb.dress()
    onHersChanged: orb.dress()
    onMilimChanged: orb.dress()
    function dress() {
        wardrobe.stop();
        if (!orb.hers) {
            Milim.leave(orb.wearing);
            orb.hush();
            return;
        }
        const now = Date.now();
        const wait = Milim.step(orb.wearing, now, orb.milim.moments, orb.signal, Math.random);
        orb.kept = now - orb.wearing.spoke < orb.milim.moments.timing.after;
        if (orb.wearing.face !== orb.worn) {
            const lean = orb.lean;
            const was = orb.worn;
            orb.worn = orb.wearing.face;
            if (was !== "" && orb.visible) {
                swing.from = lean - orb.drawn.tilt;
                swing.restart();
                blink.restart();
                arrival.restart();
            }
        }
        if (isFinite(wait)) {
            wardrobe.interval = Math.max(16, Math.ceil(wait));
            wardrobe.start();
        }
    }
    Timer {
        id: wardrobe

        onTriggered: orb.dress()
    }
    // Her head leans with the drawing, and swings over from the last one. The features are drawn
    // leaning already, so at rest only her hair, the lids of a blink and the talking mouth turn.
    property real swung: 0
    readonly property real lean: (orb.drawn?.tilt ?? 0) + orb.swung
    NumberAnimation {
        id: swing

        target: orb
        property: "swung"
        to: 0
        duration: 260
        easing.type: Easing.OutCubic
    }
    // Sparkles, blush, the sweat drop and the marks pop in with a new face.
    property real arrived: 1
    NumberAnimation {
        id: arrival

        target: orb
        property: "arrived"
        from: 0
        to: 1
        duration: 280
        easing.type: Easing.OutBack
    }
    readonly property bool lidded: orb.blinking && orb.drawn !== null && orb.drawn.blinks
    // Holding out a card she looks at it.
    property real gaze: orb.hers && orb.signal.state === "presenting" ? (orb.cardSide === "left" ? -9 : orb.cardSide === "right" ? 9 : 0) : 0
    Behavior on gaze { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
    // A glance away from the resting look, for a moment; holding a card he mostly looks at it.
    property string glance: ""
    // Speech with no measured track (a canned line, the aligner still loading) still moves the
    // mouth: a shape every tenth of a second from the open ones.
    readonly property bool babbling: orb.face === "talking" && !orb.lipSync
    readonly property string shownEyes: orb.blinking ? "closed"
        : orb.lipSync ? orb.eyeLook
        : orb.glance !== "" ? orb.glance
        : (orb.act?.eyes ?? "neutral")
    readonly property bool mouthFollows: !orb.lipSync && !orb.babbling
    property real mouthShift: 0
    onGlanceChanged: orb.glideMouth(true)
    onMouthFollowsChanged: orb.glideMouth(false)
    function glideMouth(animate) {
        const follows = !orb.lipSync && !orb.babbling;
        const to = !follows ? 0 : orb.glance === "glance-left" ? -0.025 : orb.glance === "glance-right" ? 0.025 : 0;
        mouthGlide.stop();
        if (animate && follows) {
            mouthGlide.to = to;
            mouthGlide.start();
        } else {
            orb.mouthShift = to;
        }
    }
    NumberAnimation {
        id: mouthGlide

        target: orb
        property: "mouthShift"
        duration: 220
        easing.type: Easing.OutCubic
    }
    readonly property string shownMouth: orb.lipSync || orb.babbling ? orb.mouthShape : (orb.act?.mouth ?? "rest")

    readonly property bool awake: mood !== "asleep" || control || dictating || thinkingBehind || moment !== "" || presenting

    // Which drawing: what he feels just now wins, then what he is doing.
    readonly property string face: moment !== "" ? moment
        : dictating ? "listening"
        : mood === "listening" ? (control ? "expectant" : "listening")
        : mood === "waking" ? "surprised"
        : mood === "thinking" ? "thinking"
        : mood === "speaking" ? "talking"
        : mood === "untrained" ? "worried"
        : mood === "off" ? "resting"
        : thinkingBehind ? "working"
        : presenting ? "proud"
        : control ? "expectant"
        : "asleep"

    // What he is doing, one colour each: grey asleep, blue listening, orange thinking, green
    // speaking, red trouble. A short feeling keeps the colour of what he is doing, a card held out
    // keeps the resting grey, and speech control is listening with a halo, never a hue of its own,
    // so no state ever borrows a persona's colour (Style.diablo, Style.milim).
    readonly property color hue: moment === "sorry" ? style.alarm
        : dictating ? style.dictating
        : mood === "listening" ? style.listening
        : mood === "thinking" || mood === "waking" ? style.thinking
        : mood === "speaking" ? style.speaking
        : mood === "off" || mood === "untrained" ? style.alarm
        : thinkingBehind ? style.thinking
        : control ? style.listening
        : style.asleep
    // Who: the horns, drawn over his face in the persona's colour while he is awake.
    readonly property color hornHue: style.speakerColor(persona === "milim" ? "milim" : "diablo")
    readonly property bool hornsShown: orb.assembled && orb.lit && orb.drawn === null

    // What he shows and for how long, per persona, for shell.qml to keep (faceuse.js).
    readonly property var showing: orb.drawn !== null
        ? FaceUse.worn(orb.visible, orb.worn, orb.mouthMoves ? orb.shownMouth : "")
        : FaceUse.shown(orb.visible, orb.assembled, orb.shownEyes, orb.shownMouth, orb.face)
    property var usage: FaceUse.empty()
    property var usageWas: ({})
    property string usagePersona: ""
    property real usageAt: 0
    onShowingChanged: orb.noteUsage(true)
    onPersonaChanged: orb.noteUsage(true)
    function noteUsage(change) {
        const now = Date.now();
        if (orb.usageAt > 0)
            FaceUse.credit(orb.usage, orb.usagePersona, orb.usageWas, now - orb.usageAt);
        if (change) {
            FaceUse.count(orb.usage, orb.persona, orb.usagePersona === orb.persona ? orb.usageWas : {}, orb.showing);
            orb.usageWas = FaceUse.remember(orb.usageWas, orb.showing);
            orb.usagePersona = orb.persona;
        }
        orb.usageAt = now;
    }
    function takeUsage() {
        orb.noteUsage(false);
        const out = orb.usage;
        orb.usage = FaceUse.empty();
        return out;
    }

    // How wide the head is drawn while awake, before `scale`: Diablo's disc, or her hair from one
    // pigtail to the other. shell.qml lays the pill and the cards out around it.
    readonly property real reach: orb.drawn !== null ? 81 : 56

    implicitWidth: 72
    implicitHeight: 72

    // The phone's resting bob (Bubble.kt's Head): 2.5 px on screen up and down on a sine, once
    // every 3.4 seconds, whatever scale shell.qml draws him at. Only what is drawn moves; the
    // orb's own place, which the cards and the cursor offset are measured from, stays put.
    // Asleep for 30 seconds he holds still where he is. A clock, not an animation, moves him: a
    // sine 2.5 px high moves under a fifth of a pixel per tick at 30 a second, and the scene is
    // not redrawn at the monitor's rate the whole time he is awake.
    readonly property real bobPeriod: 3.4
    property real bobT: 0
    property real bobWas: 0
    readonly property real bobAt: Math.sin(orb.bobT * 2 * Math.PI / orb.bobPeriod)
    readonly property real bob: orb.bobAt * 2.5 / Math.max(orb.scale, 0.01)
    property bool still: false
    onAwakeChanged: {
        orb.still = false;
        if (orb.awake)
            stillClock.stop();
        else
            stillClock.restart();
    }
    Timer {
        id: stillClock

        interval: 30000
        onTriggered: orb.still = true
    }
    Timer {
        interval: 33
        repeat: true
        running: orb.visible && !orb.still
        onRunningChanged: orb.bobWas = Date.now()
        onTriggered: {
            const now = Date.now();
            orb.bobT = (orb.bobT + Math.min(now - orb.bobWas, 200) / 1000) % orb.bobPeriod;
            orb.bobWas = now;
        }
    }

    // A soft glow that breathes while he listens and quickens while he speaks: his colour at the
    // middle, fading out to nothing at its edge.
    Shape {
        anchors.centerIn: parent
        anchors.verticalCenterOffset: orb.bob
        width: 60
        height: 60
        preferredRendererType: Shape.CurveRenderer
        visible: orb.drawn === null
        opacity: orb.awake ? 1 : 0

        ShapePath {
            strokeWidth: -1
            fillGradient: RadialGradient {
                centerX: 30; centerY: 30; centerRadius: 30
                focalX: 30; focalY: 30
                GradientStop { position: 0.0; color: Qt.rgba(orb.hue.r, orb.hue.g, orb.hue.b, 0.4) }
                GradientStop { position: 0.6; color: Qt.rgba(orb.hue.r, orb.hue.g, orb.hue.b, 0.22) }
                GradientStop { position: 1.0; color: Qt.rgba(orb.hue.r, orb.hue.g, orb.hue.b, 0) }
            }
            PathAngleArc { centerX: 30; centerY: 30; radiusX: 30; radiusY: 30; startAngle: 0; sweepAngle: 360 }
        }

        Behavior on opacity { NumberAnimation { duration: 200 } }

        SequentialAnimation on scale {
            running: orb.mood === "listening" || orb.mood === "speaking"
            loops: Animation.Infinite
            alwaysRunToEnd: true
            NumberAnimation { to: orb.mood === "speaking" ? 1.22 : 1.15; duration: orb.mood === "speaking" ? 260 : 900; easing.type: Easing.InOutSine }
            NumberAnimation { to: 1.0; duration: orb.mood === "speaking" ? 260 : 900; easing.type: Easing.InOutSine }
        }
    }

    // The disc his face sits on.
    Rectangle {
        id: disc

        visible: orb.drawn === null
        anchors.centerIn: parent
        anchors.verticalCenterOffset: orb.bob
        width: orb.lit ? 56 : 46
        height: width
        radius: width / 2
        color: Qt.rgba(0.06, 0.07, 0.08, orb.lit ? 0.94 : 0.7)
        // A whole-mood drawing (asleep, resting, the wink) carries its horns inside it, so its
        // rim stays the disc's own border, drawn under the face, as before.
        border.width: orb.hornsShown ? 0 : 1
        border.color: Qt.rgba(orb.hue.r, orb.hue.g, orb.hue.b, orb.awake ? 0.7 : 0.35)

        Behavior on width { NumberAnimation { duration: 220; easing.type: Easing.OutBack } }

        // His face: four hand-drawn frames a mood, shown in shuffled order.
        Image {
            id: face

            readonly property int frames: 4
            property int frame: 1

            anchors.centerIn: parent
            // Drawn larger than the disc, so his horns poke out past its rim like a silhouette;
            // the eyes and mouth still sit well inside it.
            width: parent.width * 1.7
            height: width
            // The repo's own faces, next to presence/: the drawings the apps use.
            // horns alone; the eyes and the mouth are drawn on top as their own layers
            source: orb.drawn !== null ? "" : orb.assembled
                ? `file://${orb.facesDir}/horns/${face.frame}.png`
                : `file://${orb.facesDir}/${orb.face}/${face.frame}.png`
            sourceSize: Qt.size(160, 160)
            fillMode: Image.PreserveAspectFit
            smooth: true
            mipmap: true
            asynchronous: false
            opacity: orb.lit ? 1 : 0.85
            onStatusChanged: {
                if (face.status === Image.Error && face.frame !== 1)
                    face.frame = 1;
            }

            layer.enabled: true
            // drawn at the drawings' own size, so a scaled up orb (the tuner's) stays sharp
            layer.textureSize: Qt.size(160, 160)
            layer.mipmap: true
            layer.smooth: true
            layer.effect: MultiEffect {
                colorization: 1.0
                colorizationColor: Qt.lighter(orb.hue, orb.awake ? 1.25 : 1.7)
            }

            Behavior on opacity { NumberAnimation { duration: 200 } }

            Image {
                anchors.fill: parent
                visible: orb.assembled && orb.drawn === null
                // the eyes boil with the horns: same frame number, four takes each
                source: visible ? `file://${orb.facesDir}/eyes/${orb.shownEyes}/${face.frame}.png` : ""
                sourceSize: Qt.size(160, 160)
                fillMode: Image.PreserveAspectFit
                smooth: true
                mipmap: true
                asynchronous: false
            }

            Image {
                anchors.fill: parent
                visible: orb.assembled && orb.drawn === null
                source: visible ? `file://${orb.facesDir}/mouths/${orb.shownMouth}/${orb.mouthTake}.png` : ""
                sourceSize: Qt.size(160, 160)
                fillMode: Image.PreserveAspectFit
                smooth: true
                mipmap: true
                asynchronous: false
                transform: Translate {
                    x: orb.mouthShift * face.width
                }
            }

            // Plays the track against the wall clock, the same clock the voice stamped it with,
            // once for every frame drawn, so a new shape lands on the first frame it belongs to.
            FrameAnimation {
                running: orb.lipSync && orb.visible
                onTriggered: {
                    const t = Date.now() / 1000 - orb.played.start - orb.mouthDelay;
                    let next = "rest";
                    for (const cue of orb.played.cues) {
                        if (cue[0] > t)
                            break;
                        next = cue[1];
                    }
                    if (t < 0 || t > orb.played.duration)
                        next = "rest";
                    if (orb.hers) {
                        const said = Milim.saying(orb.played.feelings, t);
                        const line = `${orb.played.start}/${said.part}`;
                        if (line !== orb.saying.line || said.feeling !== orb.saying.feeling)
                            orb.saying = { feeling: said.feeling, line: line };
                        orb.pausing = Milim.mouth(orb.played.cues, t, orb.played.duration, orb.milim.moments.timing.pause) === "";
                    }
                    let look = "neutral";
                    for (const cue of (orb.played.eyes ?? [])) {
                        if (cue[0] > t)
                            break;
                        look = cue[1];
                    }
                    const speaking = t >= 0 && t <= orb.played.duration;
                    if (!speaking)
                        look = "neutral";
                    if (look !== orb.eyeLook) {
                        orb.eyeLook = look;
                        // a new look while he speaks lands with a blink half the time, the way
                        // people re-set their face; the settle back between sentences does not
                        if (speaking && Math.random() < 0.5)
                            blink.start();
                    }
                    if (next !== orb.mouthShape) {
                        // a new take with every new shape keeps the line boiling while he talks
                        let take = 1 + Math.floor(Math.random() * 2);
                        if (take >= orb.mouthTake)
                            take += 1;
                        orb.mouthTake = take;
                        orb.mouthShape = next;
                    }
                }
            }

            // Blinks: every 2 to 6 seconds while the face is assembled, 130 ms with the eyes shut.
            Timer {
                id: blinkClock

                interval: 2000 + Math.random() * 4000
                repeat: true
                running: orb.assembled && orb.visible
                onTriggered: {
                    blinkClock.interval = 2000 + Math.random() * 4000;
                    blink.start();
                }
            }

            Timer {
                id: blink

                interval: 130
                onRunningChanged: orb.blinking = blink.running
            }

            // Glances: every few seconds the eyes leave the resting look for a moment. Holding
            // out a card he looks at it most of the time, then back at Marcus.
            Timer {
                id: glanceClock

                interval: 1800 + Math.random() * 3200
                repeat: true
                running: orb.assembled && orb.drawn === null && !orb.lipSync && orb.visible
                onTriggered: {
                    glanceClock.interval = 1800 + Math.random() * 3200;
                    const toCard = orb.cardSide !== "" && orb.face === "proud";
                    const options = toCard ? [`glance-${orb.cardSide}`] : (orb.act?.glances ?? []);
                    if (options.length === 0 || (!toCard && Math.random() < 0.35))
                        return;
                    orb.glance = options[Math.floor(Math.random() * options.length)];
                    glanceBack.interval = toCard ? 1400 + Math.random() * 1600 : 500 + Math.random() * 600;
                    glanceBack.restart();
                }
            }

            Timer {
                id: glanceBack

                onTriggered: orb.glance = ""
            }

            Timer {
                interval: 95 + Math.random() * 50
                repeat: true
                running: orb.babbling && orb.visible
                onTriggered: {
                    const shapes = ["open", "mid", "ee", "oo", "l", "rest", "mid", "open"];
                    let next = shapes[Math.floor(Math.random() * shapes.length)];
                    if (next === orb.mouthShape)
                        next = "mid";
                    orb.mouthTake = 1 + Math.floor(Math.random() * 3);
                    orb.mouthShape = next;
                }
            }

            // The boil: a new frame every 250 ms while he is awake, slower while he sleeps.
            Timer {
                interval: orb.awake ? 250 : 700
                repeat: true
                running: orb.visible
                onTriggered: {
                    let next = 1 + Math.floor(Math.random() * (face.frames - 1));
                    if (next >= face.frame)
                        next += 1;
                    face.frame = next;
                }
            }
        }

        // His horns again, over the face and in the persona's colour: who is on.
        Image {
            anchors.fill: face
            visible: orb.hornsShown
            source: orb.hornsShown ? `file://${orb.facesDir}/horns/${face.frame}.png` : ""
            sourceSize: Qt.size(160, 160)
            fillMode: Image.PreserveAspectFit
            smooth: true
            mipmap: true
            asynchronous: false
            opacity: face.opacity

            layer.enabled: true
            layer.textureSize: Qt.size(160, 160)
            layer.mipmap: true
            layer.smooth: true
            layer.effect: MultiEffect {
                colorization: 1.0
                colorizationColor: Qt.lighter(orb.hornHue, 1.1)
            }
        }
    }

    // His rings in the colour of what he is doing: the rim of the disc, and the halo speech
    // control and dictation keep around him. Both stop a hair short of the horns, a thin gap
    // cut out of the rings only, so the horns read as their own shape on top of his head.
    Item {
        id: rings

        visible: orb.drawn === null
        anchors.centerIn: parent
        anchors.verticalCenterOffset: orb.bob
        // Above the face only while the gap is cut; otherwise behind it, so nothing crosses horns.
        z: orb.hornsShown ? 0 : -1
        width: disc.width * 1.7
        height: width

        Rectangle {
            anchors.centerIn: parent
            width: disc.width
            height: width
            radius: width / 2
            color: "transparent"
            visible: orb.hornsShown
            border.width: 3
            border.color: orb.hue

            Behavior on border.color { ColorAnimation { duration: 200 } }
        }

        Rectangle {
            anchors.centerIn: parent
            width: 70
            height: 70
            radius: width / 2
            color: "transparent"
            border.width: 2
            border.color: orb.hue
            opacity: orb.control || orb.dictating ? 0.6 : 0
            scale: orb.control || orb.dictating ? 1 : 0.85

            Behavior on opacity { NumberAnimation { duration: 220 } }
            Behavior on scale { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
            Behavior on border.color { ColorAnimation { duration: 200 } }
        }

        layer.enabled: orb.hornsShown
        layer.textureSize: Qt.size(286, 286)
        layer.smooth: true
        layer.effect: MultiEffect {
            maskEnabled: true
            maskInverted: true
            maskSource: hornGap
            maskThresholdMin: 0.3
            maskSpreadAtMin: 0.2
        }
    }

    // The gap's shape: the horns grown by a couple of pixels, as a mask for the rings alone.
    Item {
        id: hornGap

        anchors.fill: rings
        visible: false
        layer.enabled: orb.hornsShown
        layer.textureSize: Qt.size(286, 286)

        Repeater {
            model: orb.hornsShown ? 16 : 0

            Image {
                required property int index

                width: hornGap.width
                height: hornGap.height
                x: Math.cos(index * Math.PI / 8) * 3.5
                y: Math.sin(index * Math.PI / 8) * 3.5
                source: `file://${orb.facesDir}/horns/${face.frame}.png`
                sourceSize: Qt.size(160, 160)
                fillMode: Image.PreserveAspectFit
                smooth: true
            }
        }
    }

    // Milim: her own head, painted whole in place of the disc, the horns and the rings.
    MilimHead {
        anchors.centerIn: parent
        anchors.verticalCenterOffset: orb.bob
        width: disc.width * 1.7
        height: width
        visible: orb.drawn !== null
        her: orb
        frame: face.frame
    }

    // What he works on in the background, one moon each: {id, waiting}. Left unset, one moon
    // stands for thinkingBehind, as the preview and the tuner use it.
    property var moons: null
    readonly property int mostMoons: 8
    readonly property var shownMoons: (orb.moons ?? (orb.thinkingBehind ? [{ id: "behind" }] : [])).slice(0, orb.mostMoons)
    onShownMoonsChanged: orb.syncMoons()
    Component.onCompleted: {
        orb.syncMoons();
        orb.noteUsage(true);
        if (!orb.awake)
            stillClock.start();
    }

    // The moons as a model, so one that ends fades out where it was and a new one fades in,
    // while the rest glide to even spacing.
    ListModel {
        id: moonList
    }
    function syncMoons() {
        const wanted = orb.shownMoons.map(m => String(m.id));
        const known = [];
        for (let i = 0; i < moonList.count; i++)
            known.push(moonList.get(i).key);
        orb.moonsStaying = wanted.length;
        let slot = 0;
        for (let i = 0; i < moonList.count; i++) {
            const at = wanted.indexOf(known[i]);
            moonList.setProperty(i, "leaving", at < 0);
            if (at >= 0) {
                moonList.setProperty(i, "waiting", !!orb.shownMoons[at].waiting);
                moonList.setProperty(i, "slot", slot++);
            }
        }
        for (const m of orb.shownMoons) {
            if (!known.includes(String(m.id)))
                moonList.append({ key: String(m.id), waiting: !!m.waiting, leaving: false, slot: slot++ });
        }
    }
    function dropMoon(key) {
        for (let i = 0; i < moonList.count; i++) {
            if (moonList.get(i).key === key && moonList.get(i).leaving) {
                moonList.remove(i);
                return;
            }
        }
    }
    property int moonsStaying: 0

    // Working in the background: the moons circle him while he is free to talk.
    Item {
        id: moon

        anchors.fill: parent
        anchors.topMargin: orb.bob
        anchors.bottomMargin: -orb.bob
        readonly property real reach: orb.drawn !== null ? 52 : 32
        visible: moonList.count > 0 && orb.mood !== "thinking"

        // Not the `on rotation` form: that one starts itself and keeps the whole scene rendering
        // at the monitor's rate (10% of a core) even while the moon is hidden.
        RotationAnimation {
            target: moon
            property: "rotation"
            running: moon.visible
            from: 0
            to: 360
            duration: 2600
            loops: Animation.Infinite
        }

        Repeater {
            model: moonList

            Rectangle {
                id: dot

                required property string key
                required property bool waiting
                required property bool leaving
                required property int slot

                // one that is leaving stays where it was while it fades
                readonly property real target: orb.moonsStaying > 0 ? dot.slot * 2 * Math.PI / orb.moonsStaying : 0
                property real angle: 0
                property bool born: false
                onTargetChanged: if (!dot.leaving) dot.angle = dot.target

                width: 6
                height: 6
                radius: 3
                color: dot.waiting ? orb.style.listening : orb.style.thinking
                x: moon.width / 2 - 3 + moon.reach * Math.cos(dot.angle)
                y: moon.height / 2 - 3 + moon.reach * Math.sin(dot.angle)
                opacity: dot.born && !dot.leaving ? 1 : 0
                scale: dot.born && !dot.leaving ? 1 : 0.4
                Component.onCompleted: {
                    dot.angle = dot.target;
                    dot.born = true;
                }
                // Dropped by the clock, not by the fade ending: one that leaves before it was
                // ever seen never changes its opacity, and would stay in the list for good.
                onLeavingChanged: dot.leaving ? gone.restart() : gone.stop()

                Timer {
                    id: gone

                    interval: 320
                    onTriggered: orb.dropMoon(dot.key)
                }

                Behavior on angle { enabled: dot.born; NumberAnimation { duration: 450; easing.type: Easing.InOutCubic } }
                Behavior on opacity { NumberAnimation { duration: 300 } }
                Behavior on scale { NumberAnimation { duration: 300; easing.type: Easing.OutCubic } }
                Behavior on color { ColorAnimation { duration: 200 } }
            }
        }
    }
}
