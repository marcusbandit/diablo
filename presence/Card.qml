import QtQuick
import QtQuick.Shapes
import QtMultimedia
import "place.js" as Place
import "cues.js" as Cues
import "practice.js" as Practice

// One thing Diablo shows: a title, an optional big figure, and a few short lines.
Rectangle {
    id: card

    required property var style
    required property var info   // {id, kind, title, big, lines, at, ttl, video?, page?, visuals?}
    readonly property string video: info.video ?? ""
    // An HTML page: this spot is kept free and the web view (webcard.py) is drawn over it.
    readonly property string page: info.page ?? ""
    readonly property alias pageSlot: pageSlot
    property string said: ""
    property bool unsent: false
    property var spoken: null              // his words as they come, for the practice card
    // A reply he says aloud follows his voice line by line (Captions.qml) instead of showing
    // its whole text at once; one that never got a line shows its text.
    readonly property bool voiced: card.info.voiced === true && (card.info.said ?? []).length > 0
    readonly property bool mine: card.info.kind === "words"
    property real lipsyncDelay: 0
    property var commands: null            // Commands.qml, for the code blocks he can run
    property var readings: null            // Furigana.qml, the readings over any kanji
    property var coach: null               // Coach.qml, the practice session as the hub sees it
    property bool labelled: false
    property int size: card.style.body
    // A card the pointer passes through has no way to be closed, and goes by itself.
    property bool closable: true
    // Replies with the expression cues their voice was sent, the same choice as in History.
    property bool expressive: false
    signal expressiveToggled(bool on)
    readonly property string spokenBy: card.expressive && card.voiced && !card.mine ? Cues.voiceName(card.info.voice) : ""
    property string sharp: ""
    property string round: ""
    readonly property bool tagged: card.labelled && !!card.info.item?.id
    signal dismiss(string id)
    signal act(string verb)
    signal close(string id)
    signal pick(string id, int index)
    signal openWhole(var whole)
    readonly property bool isCall: card.info.kind === "call"
    // Who says it, for a reply: its header and outline take a little of that persona's colour.
    readonly property string persona: card.info.persona ?? ""
    // What he shows, not says, takes a colour of its own: the one asked for, else its title's.
    readonly property color accent: card.persona !== "" ? card.style.quiet : card.style.accent(card.info.color, card.style.turnOf(card.info.title ?? ""))
    // The practice card wears the colour of the word it asks about, along its top, and its title is the language.
    readonly property bool practising: card.info.kind === "practice"
    readonly property string wordColour: card.practising ? card.info.practice?.colour ?? "" : ""
    readonly property color band: ({ green: card.style.ok, yellow: card.style.warn, red: card.style.fail, new: card.style.fresh })[card.wordColour] ?? "transparent"
    readonly property string title: card.practising ? Practice.title(card.info.practice?.language ?? card.coach?.language ?? null, card.info.title ?? "") : card.info.title ?? ""

    width: style.cardWidth
    implicitHeight: column.implicitHeight + 36
    height: implicitHeight
    // The rect draws nothing: the shape below is the card, so its corners can be G2 curves.
    color: "transparent"

    // Where the web view's page shows through: the card is drawn on the overlay layer, the page
    // on the layer under it, so the orb stays above both.
    readonly property rect hole: card.pageSlot.covered ? Qt.rect(column.x + pageSlot.x, column.y + pageSlot.y, pageSlot.width, pageSlot.height) : Qt.rect(0, 0, 0, 0)

    Shape {
        z: -1
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer

        ShapePath {
            fillColor: card.style.shade(Qt.rgba(0.06, 0.07, 0.08, 0.92), card.persona, 0.04)
            fillRule: ShapePath.OddEvenFill
            strokeWidth: -1

            PathSvg {
                path: Place.g2Path(card.width, card.height, card.style.radius, card.sharp, 0.5, undefined, undefined, card.round) + Place.holePath(card.hole)
            }
        }

        ShapePath {
            fillColor: "transparent"
            strokeWidth: 1
            strokeColor: card.tagged ? Qt.rgba(1, 0.302, 0.18, 0.7)
                : card.style.shade(hover.containsMouse ? card.style.faint : card.style.line, card.persona, 0.3)

            PathSvg {
                path: Place.g2Path(card.width, card.height, card.style.radius, card.sharp, 0.5, undefined, undefined, card.round)
            }
        }
    }

    // The band in the word's colour: the top of the card's own shape, so it follows the rounded corners.
    Item {
        z: -1
        visible: card.wordColour !== ""
        width: parent.width
        height: 5
        clip: true

        Shape {
            width: card.width
            height: card.height
            preferredRendererType: Shape.CurveRenderer

            ShapePath {
                fillColor: card.band
                strokeWidth: -1

                PathSvg {
                    path: Place.g2Path(card.width, card.height, card.style.radius, card.sharp, 0.5, undefined, undefined, card.round)
                }
            }
        }
    }

    DrawnTag {
        z: 2
        anchors.right: parent.right
        anchors.rightMargin: 16
        y: -height / 2
        visible: card.tagged
        style: card.style
        item: card.info.item ?? null
    }

    // Hovering keeps a card up; a click puts it away. It sits under the card's own controls.
    MouseArea {
        id: hover

        anchors.fill: parent
        hoverEnabled: true
        onClicked: if (!card.isCall && !card.info.question) card.dismiss(card.info.id)
    }

    // Its own way out: closes the card at once and stops a command it runs.
    Rectangle {
        id: closer

        z: 3
        visible: !card.isCall && card.closable
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.topMargin: 12
        anchors.rightMargin: 12
        width: 26
        height: 26
        radius: 13
        color: closeArea.containsMouse ? card.style.line : "transparent"

        Canvas {
            anchors.centerIn: parent
            width: 10
            height: 10
            property color ink: closeArea.containsMouse ? card.style.strong : card.style.quiet
            onInkChanged: requestPaint()
            onPaint: {
                const ctx = getContext("2d");
                ctx.reset();
                ctx.strokeStyle = ink;
                ctx.lineWidth = 1.6;
                ctx.lineCap = "round";
                ctx.beginPath();
                ctx.moveTo(1, 1);
                ctx.lineTo(9, 9);
                ctx.moveTo(9, 1);
                ctx.lineTo(1, 9);
                ctx.stroke();
            }
        }

        MouseArea {
            id: closeArea

            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: card.close(card.info.id)
        }
    }

    // On a spoken reply while the pointer is on it, and for as long as the cues are shown.
    Rectangle {
        id: cueChip

        z: 3
        visible: card.voiced && !card.mine && (card.expressive || hover.containsMouse || cueArea.containsMouse || closeArea.containsMouse)
        anchors.right: closer.left
        anchors.rightMargin: 8
        anchors.verticalCenter: closer.verticalCenter
        width: cueLabel.implicitWidth + 20
        height: 26
        radius: 13
        color: card.expressive ? card.style.line : cueArea.containsMouse ? card.style.raised : "transparent"
        border.width: 1
        border.color: card.style.line

        Text {
            id: cueLabel

            anchors.centerIn: parent
            text: "Voice cues"
            color: card.expressive ? card.style.speaking : card.style.text
            font.family: card.style.family
            font.pixelSize: card.style.caption - 1
        }

        MouseArea {
            id: cueArea

            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: card.expressiveToggled(!card.expressive)
        }
    }

    Column {
        id: column

        x: 20
        // A card with no title or figure starts below its close button.
        y: closer.visible && (card.info.title ?? "") === "" && (card.info.big ?? "") === "" ? 44 : 18
        width: parent.width - 40
        spacing: 6

        // A phone call through the desk: who, how long, and its buttons.
        CallControls {
            width: parent.width
            visible: card.isCall
            style: card.style
            call: card.info.call ?? null
            onAct: verb => card.act(verb)
        }

        Text {
            width: parent.width - (closer.visible ? 28 : 0) - (cueChip.visible ? cueChip.width + 8 : 0)
            textFormat: Text.PlainText
            text: card.title.toUpperCase() + (card.spokenBy ? "   " + (card.info.voice?.dropped ? "Cues not spoken" : card.spokenBy) : "")
            visible: text.length > 0
            color: card.practising ? card.style.text : card.style.shade(card.accent, card.persona, 0.7)
            font.family: card.style.family
            font.pixelSize: card.style.caption - 1
            font.letterSpacing: 0.8
            elide: Text.ElideRight
        }

        Text {
            width: parent.width - (closer.visible && (card.info.title ?? "") === "" ? 28 : 0)
            textFormat: Text.PlainText
            text: card.info.big ?? ""
            visible: text.length > 0
            color: card.persona !== "" ? card.style.strong : card.accent
            font.family: card.style.family
            font.pixelSize: card.style.display
            font.weight: Font.DemiBold
            elide: Text.ElideRight
        }

        Loader {
            width: parent.width
            active: card.info.kind === "practice"
            visible: active
            sourceComponent: PracticeCard {
                style: card.style
                readings: card.readings
                coach: card.coach
                info: card.info.practice ?? ({})
                spoken: card.spoken
            }
        }

        // A take Diablo acted out: plays once with its sound, a click on it plays it again.
        Item {
            width: parent.width
            height: card.video ? width : 0
            visible: card.video !== ""

            Rectangle {
                anchors.fill: parent
                radius: 8
                color: "#f2f1ee"
            }

            Video {
                id: player

                anchors.fill: parent
                source: card.video ? "file://" + encodeURI(card.video) : ""
                autoPlay: card.video !== ""
                loops: 1
                volume: 1.0
                fillMode: VideoOutput.PreserveAspectFit
            }

            Text {
                anchors.centerIn: parent
                visible: player.playbackState !== MediaPlayer.PlayingState && card.video !== ""
                text: "▶"
                color: "#0040ff"
                font.pixelSize: 40
                opacity: 0.8
            }

            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: {
                    player.stop();
                    player.play();
                }
            }
        }

        // Copy, save and open for a take; they run commands, so they load only for a video.
        Loader {
            active: card.video !== ""
            visible: active
            source: "CardActions.qml"
            onLoaded: {
                item.card = card;
                item.style = card.style;
            }
        }

        Ruby {
            width: parent.width
            visible: card.said !== ""
            text: card.said
            readings: card.readings
            color: card.style.quiet
            family: card.style.family
            size: card.style.caption
        }

        Rectangle {
            id: pageSlot

            property bool covered: false

            width: parent.width
            height: card.page !== "" ? 250 : 0
            visible: card.page !== ""
            radius: 8
            color: pageSlot.covered ? "transparent" : card.style.base
        }

        Captions {
            width: parent.width
            height: implicitHeight
            visible: card.voiced
            style: card.style
            practised: !card.mine
            arrival: card.mine ? card.style.listening : card.style.shade(card.style.strong, card.persona, 0.85)
            readings: card.info.growing ? null : card.readings
            lines: card.info.said ?? []
            until: card.info.until ?? 0
            delay: card.lipsyncDelay
            expressive: card.expressive
        }

        Repeater {
            model: card.voiced ? [] : (card.info.lines ?? [])

            Ruby {
                required property string modelData

                width: column.width
                text: modelData
                readings: card.readings
                practised: card.persona !== "" && !card.mine
                arrive: card.persona !== "" && !card.mine
                accent: card.style.shade(card.style.strong, card.persona, 0.85)
                style: card.style
                color: card.style.text
                family: card.style.family
                size: card.size
            }
        }

        Visuals {
            width: parent.width
            style: card.style
            items: card.info.visuals ?? []
            owner: card.info.id ?? ""
            onOpen: whole => card.openWhole(whole)
        }

        // The answers a due reminder takes (hub/parts/reminders/duereminders.py), each one a pick of its question.
        Flow {
            width: parent.width
            topPadding: 6
            spacing: 6
            visible: choices.count > 0

            Repeater {
                id: choices

                model: card.info.question ? (card.info.choices ?? []) : []

                Rectangle {
                    required property string modelData
                    required property int index

                    width: choiceLabel.implicitWidth + 26
                    height: 32
                    radius: 16
                    color: choiceArea.containsMouse ? card.style.line : card.style.raised
                    border.width: 1
                    border.color: card.style.line

                    Text {
                        id: choiceLabel

                        anchors.centerIn: parent
                        textFormat: Text.PlainText
                        text: modelData
                        color: card.style.text
                        font.family: card.style.family
                        font.pixelSize: card.style.caption
                    }

                    MouseArea {
                        id: choiceArea

                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: card.pick(card.info.id, index)
                    }
                }
            }
        }

        Text {
            visible: card.unsent
            width: parent.width
            text: "That did not go through."
            wrapMode: Text.WordWrap
            color: card.style.fail
            font.family: card.style.family
            font.pixelSize: card.style.caption
        }

        // A link the card offers, such as a mail's Open in Gmail.
        Rectangle {
            visible: (card.info.open?.url ?? "") !== ""
            width: openLabel.implicitWidth + 26
            height: visible ? 32 : 0
            radius: 16
            color: openArea.containsMouse ? card.style.line : card.style.raised
            border.width: 1
            border.color: card.style.line

            Text {
                id: openLabel

                anchors.centerIn: parent
                textFormat: Text.PlainText
                text: card.info.open?.label ?? ""
                color: card.style.text
                font.family: card.style.family
                font.pixelSize: card.style.caption
            }

            MouseArea {
                id: openArea

                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: {
                    Qt.openUrlExternally(card.info.open.url);
                    card.dismiss(card.info.id);
                }
            }
        }

        Repeater {
            model: card.info.code ?? []

            CodeBlock {
                required property var modelData

                width: column.width
                style: card.style
                block: modelData
                owner: card.info
                commands: card.commands
            }
        }
    }

}
