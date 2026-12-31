import QtQuick
import "cues.js" as Cues
import "markdown.js" as Markdown

// History: everything Marcus said to him on every channel, spoken or typed, and every reply,
// oldest at the top and newest at the bottom. Pages come from the hub (GET /v1/history, the
// same token busy.py uses); scrolling up loads older ones, and new lines come in while it is open.
Item {
    id: history

    required property var style
    property string hubUrl: ""
    property string hubToken: ""
    property var readings: null
    property var words: null
    property string liveId: ""
    property string landed: ""
    property bool active: false
    // Replies as they were written for the voice, with their expression cues and the voice that spoke.
    property bool expressive: false
    signal expressiveToggled(bool on)

    property string query: ""
    property string channel: ""
    property var channels: ({})
    property string persona: ""
    property var personas: ({})
    property bool more: true
    property bool loading: false
    property string error: ""
    property bool loaded: false
    property bool behind: false
    property bool polling: false
    property int generation: 0
    property int oldest: 0
    property int newest: 0

    readonly property var names: ({ voice: "Voice", telegram: "Telegram", desktop: "Desktop", phone: "Phone", fleet: "Fleet",
        api: "Web", schedule: "Reminders", system: "System" })
    readonly property var order: ["voice", "telegram", "desktop", "phone", "fleet", "api", "schedule", "system"]
    readonly property var people: ({ diablo: "Diablo", milim: "Milim" })
    readonly property var personaList: Object.keys(history.personas).length ? ["", "diablo", "milim"] : []
    readonly property var channelList: Object.keys(history.channels).filter(c => c !== "" && history.channels[c] > 0)
        .sort((a, b) => history.rank(a) - history.rank(b) || a.localeCompare(b))

    readonly property var saidAs: ({ all: "Spoken", cut: "Cut off", part: "Partly spoken", short: "Summary spoken", none: "Not spoken" })

    function rank(channel: string): int {
        const at = history.order.indexOf(channel);
        return at < 0 ? history.order.length : at;
    }

    function nameOf(channel: string): string {
        return history.names[channel] ?? (channel ? channel.charAt(0).toUpperCase() + channel.slice(1) : "Unknown");
    }

    function speaker(persona: string): string {
        return history.people[persona] ?? "Diablo";
    }

    function accentOf(persona: string): color {
        return history.style.speakerColor(persona === "milim" ? "milim" : "diablo");
    }

    function dayOf(ts: real): string {
        return Qt.formatDate(new Date(ts * 1000), "yyyy-MM-dd");
    }

    function dayTitle(ts: real): string {
        const date = new Date(ts * 1000);
        const today = new Date();
        const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
        if (history.dayOf(ts) === Qt.formatDate(today, "yyyy-MM-dd"))
            return "Today";
        if (history.dayOf(ts) === Qt.formatDate(yesterday, "yyyy-MM-dd"))
            return "Yesterday";
        return Qt.formatDate(date, date.getFullYear() === today.getFullYear() ? "dddd d MMMM" : "dddd d MMMM yyyy");
    }

    function escaped(text: string): string {
        return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    }

    // The text with every searched word lit, as rich text; plain text needs none of this. The
    // words are found in the raw text and each piece escaped after, so a match never splits an entity.
    function marked(text: string): string {
        const words = history.query.split(/\s+/).filter(w => w.length > 0)
            .map(w => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
        const lit = `<span style="background-color:${history.style.dictating}; color:${history.style.base};">`;
        const pieces = words.length ? text.split(new RegExp(`(${words.join("|")})`, "gi")) : [text];
        const html = pieces.map((piece, i) => i % 2 ? `${lit}${history.escaped(piece)}</span>` : history.escaped(piece)).join("");
        return `<div style="white-space: pre-wrap;">${html}</div>`;
    }

    function url(params: var): string {
        const parts = Object.keys(params).filter(k => params[k] !== "" && params[k] !== 0)
            .map(k => `${k}=${encodeURIComponent(params[k])}`);
        return `${history.hubUrl.replace(/\/+$/, "")}/v1/history?${parts.join("&")}`;
    }

    function fetch(params: var, done: var) {
        if (!history.hubUrl || !history.hubToken) {
            history.error = "No hub address or token in config.toml.";
            return;
        }
        const xhr = new XMLHttpRequest();
        const generation = history.generation;
        xhr.onreadystatechange = () => {
            if (xhr.readyState !== XMLHttpRequest.DONE || generation !== history.generation)
                return;
            let reply = null;
            try {
                reply = JSON.parse(xhr.responseText);
            } catch (e) {}
            if (xhr.status === 200 && reply) {
                history.error = "";
                done(reply);
            } else {
                history.error = xhr.status === 0 ? "The hub cannot be reached." : `The hub answered ${xhr.status}.`;
                history.loading = false;
                history.polling = false;
                if (history.loaded && params.before > 0)
                    history.behind = true;
            }
        };
        xhr.open("GET", history.url(params));
        xhr.setRequestHeader("X-Diablo-Token", history.hubToken);
        xhr.send();
    }

    function row(m: var): var {
        return { mid: m.id, ts: m.ts, role: m.role ?? "", body: m.text ?? "", channel: m.channel ?? "", spoken: !!m.spoken,
            persona: m.persona ?? "", aloud: m.aloud ?? "", acted: m.expressive ?? "", voice: Cues.voiceName(m.voice),
            dropped: Cues.dropped(m.text ?? "", m.expressive ?? "", m.voice), day: history.dayOf(m.ts),
            sought: history.query !== "" };
    }

    function showsWords(w: var): bool {
        return !!w && !!w.text && w.section !== "practice" && w.id !== history.landed && history.loaded && !history.query
            && (!history.channel || history.channel === "voice") && (!history.persona || history.persona === w.persona);
    }

    function takeWords() {
        const w = history.words;
        if (history.liveId && (!history.showsWords(w) || w.id !== history.liveId)) {
            rows.remove(0);
            history.liveId = "";
        }
        if (!history.showsWords(w))
            return;
        if (history.liveId) {
            rows.setProperty(0, "body", w.text);
        } else {
            rows.insert(0, history.row({ id: 0, ts: w.since, role: "user", text: w.text, channel: "voice", spoken: true, persona: w.persona }));
            history.liveId = w.id;
        }
        if (w.state === "final")
            soon.restart();
    }

    function land(m: var): bool {
        if (!history.liveId || m.client_id !== history.liveId || m.role !== "user")
            return false;
        const row = history.row(m);
        for (const key in row)
            rows.setProperty(0, key, row[key]);
        history.landed = history.liveId;
        history.liveId = "";
        return true;
    }

    onWordsChanged: history.takeWords()

    Timer {
        id: soon

        interval: 250
        onTriggered: history.newer()
    }

    // From the newest again: the search or the channel changed, or the page was opened.
    function reload() {
        history.generation++;
        rows.clear();
        history.liveId = "";
        history.oldest = 0;
        history.newest = 0;
        history.more = true;
        history.loading = false;
        history.polling = false;
        history.behind = false;
        history.loaded = false;
        history.older();
    }

    function older() {
        if (history.loading || !history.more)
            return;
        history.loading = true;
        history.behind = false;
        history.fetch({ before: history.oldest, q: history.query, channel: history.channel, persona: history.persona }, reply => {
            const got = reply.messages ?? [];
            for (let i = got.length - 1; i >= 0; i--) {
                if (got[i].role === "user" && history.words?.id && got[i].client_id === history.words.id)
                    history.landed = history.words.id;
                rows.append(history.row(got[i]));
            }
            if (got.length) {
                history.oldest = got[0].id;
                history.newest = Math.max(history.newest, got[got.length - 1].id);
            }
            history.more = !!reply.more;
            history.channels = reply.channels ?? {};
            history.personas = reply.personas ?? {};
            history.loading = false;
            if (!history.loaded) {
                history.loaded = true;
                history.takeWords();
            }
        });
    }

    // New lines while it is open go in at the bottom, asked for by the newest id shown.
    function newer() {
        if (history.loading || history.polling || !history.loaded)
            return;
        history.polling = true;
        history.fetch({ after: history.newest, q: history.query, channel: history.channel, persona: history.persona }, reply => {
            history.polling = false;
            const got = (reply.messages ?? []).filter(m => m.id > history.newest);
            if (!got.length)
                return;
            const atBottom = list.atYEnd;
            const counts = Object.assign({}, history.channels);
            const people = Object.assign({}, history.personas);
            for (const m of got) {
                if (!history.land(m))
                    rows.insert(history.liveId ? 1 : 0, history.row(m));
                counts[m.channel] = (counts[m.channel] ?? 0) + 1;
                if (m.persona && Object.keys(people).length)
                    people[m.persona] = (people[m.persona] ?? 0) + 1;
            }
            history.channels = counts;
            history.personas = people;
            history.newest = got[got.length - 1].id;
            if (history.oldest === 0)
                history.oldest = got[0].id;
            if (atBottom)
                list.positionViewAtBeginning();
            if (reply.more)
                Qt.callLater(history.newer);
        });
    }

    // The ears say which voice spoke a reply, and how much of it was played, only once it is said, after the
    // reply is shown here: the rows of the last minutes not known as spoken are asked for again.
    function voices() {
        const since = Date.now() / 1000 - 300;
        let first = 0;
        for (let i = 0; i < Math.min(rows.count, 20); i++) {
            const one = rows.get(i);
            if (one.ts >= since && one.role === "assistant" && (!one.voice || one.aloud !== "all"))
                first = one.mid;
        }
        if (!first || !history.loaded)
            return;
        history.fetch({ after: first - 1, q: history.query, channel: history.channel, persona: history.persona }, reply => {
            for (const m of reply.messages ?? []) {
                const at = Cues.voiceName(m.voice) || m.aloud ? history.rowOf(m.id) : -1;
                if (at < 0)
                    continue;
                const now = history.row(m);
                rows.setProperty(at, "voice", now.voice);
                rows.setProperty(at, "dropped", now.dropped);
                rows.setProperty(at, "aloud", now.aloud);
            }
        });
    }

    function rowOf(mid: var): int {
        for (let i = 0; i < Math.min(rows.count, 60); i++)
            if (rows.get(i).mid === mid)
                return i;
        return -1;
    }

    function searchFor(text: string) {
        search.text = text;
        history.query = text.trim();
        history.reload();
    }

    function key(event: var) {
        const page = list.height * 0.9;
        const keys = { [Qt.Key_Up]: -wheel.notch, [Qt.Key_Down]: wheel.notch, [Qt.Key_PageUp]: -page, [Qt.Key_PageDown]: page };
        if (event.key in keys && !(event.modifiers & Qt.ControlModifier)) {
            wheel.scrollBy(keys[event.key]);
            event.accepted = true;
        } else if (event.key === Qt.Key_Home) {
            wheel.scrollTo(wheel.top);
            event.accepted = true;
        } else if (event.key === Qt.Key_End) {
            wheel.scrollTo(wheel.bottom);
            event.accepted = true;
        }
    }

    function reloadSoon() {
        if (history.active)
            Qt.callLater(history.reload);
    }

    onActiveChanged: history.reloadSoon()
    onHubUrlChanged: history.reloadSoon()
    onHubTokenChanged: history.reloadSoon()
    onChannelChanged: history.reloadSoon()
    onPersonaChanged: history.reloadSoon()

    Timer {
        id: typing

        interval: 280
        onTriggered: if (history.query !== search.text.trim()) {
            history.query = search.text.trim();
            history.reload();
        }
    }

    // Every 4 s while open: new lines, and a page that failed to load asked for again.
    Timer {
        interval: 4000
        repeat: true
        running: history.active
        onTriggered: {
            if (!history.loaded) {
                if (!history.loading)
                    history.reload();
                return;
            }
            if (history.behind)
                history.older();
            history.newer();
            history.voices();
        }
    }

    ListModel {
        id: rows
    }

    // The search field, a chip per persona, and one chip per channel.
    Item {
        id: bar

        width: parent.width
        readonly property bool slim: bar.width < 760
        height: bar.slim ? 54 + chips.implicitHeight : Math.max(44, chips.implicitHeight)

        Rectangle {
            id: field

            width: bar.slim ? parent.width : Math.min(340, parent.width * 0.34)
            height: 44
            radius: 22
            color: search.activeFocus ? history.style.base : (fieldMouse.containsMouse ? history.style.raised : "transparent")
            border.width: 1
            border.color: search.activeFocus ? history.style.quiet : history.style.line

            MouseArea {
                id: fieldMouse

                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.IBeamCursor
                onClicked: search.forceActiveFocus()
            }

            TextInput {
                id: search

                x: 16
                width: parent.width - 32 - (clear.visible ? 22 : 0)
                anchors.verticalCenter: parent.verticalCenter
                color: history.style.strong
                selectionColor: history.style.line
                font.family: history.style.family
                font.pixelSize: history.style.body
                clip: true
                onTextChanged: typing.restart()
                Keys.onEscapePressed: event => {
                    if (search.text.length) {
                        search.text = "";
                        event.accepted = true;
                    } else {
                        event.accepted = false;
                    }
                }

                Text {
                    visible: !search.text.length
                    text: "Search"
                    color: history.style.quiet
                    font: search.font
                }
            }

            Text {
                id: clear

                visible: search.text.length > 0
                anchors.right: parent.right
                anchors.rightMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                text: "✕"
                color: clearMouse.containsMouse ? history.style.strong : history.style.quiet
                font.pixelSize: 15

                MouseArea {
                    id: clearMouse

                    anchors.fill: parent
                    anchors.margins: -6
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: search.text = ""
                }
            }
        }

        Flow {
            id: chips

            x: bar.slim ? 0 : field.width + 12
            y: bar.slim ? 54 : 2
            width: parent.width - x
            spacing: 6

            Rectangle {
                width: cueText.implicitWidth + 28
                height: 40
                radius: 20
                color: history.expressive ? history.style.line : (cueMouse.containsMouse ? history.style.raised : "transparent")
                border.width: 1
                border.color: history.expressive ? history.style.speaking : history.style.line

                Text {
                    id: cueText

                    anchors.centerIn: parent
                    text: "Voice cues"
                    color: history.expressive ? history.style.speaking : history.style.text
                    font.family: history.style.family
                    font.pixelSize: history.style.body
                }

                MouseArea {
                    id: cueMouse

                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: history.expressiveToggled(!history.expressive)
                }
            }

            Item {
                width: 13
                height: 40

                Rectangle {
                    anchors.centerIn: parent
                    width: 1
                    height: 24
                    color: history.style.line
                }
            }

            Repeater {
                model: history.personaList

                Rectangle {
                    id: who

                    required property string modelData
                    readonly property bool chosen: history.persona === modelData
                    readonly property int count: modelData ? (history.personas[modelData] ?? 0)
                        : Object.values(history.personas).reduce((a, b) => a + b, 0)

                    implicitWidth: whoText.implicitWidth + 28
                    height: 40
                    radius: 20
                    color: who.chosen ? history.style.line : (whoMouse.containsMouse ? history.style.raised : "transparent")
                    border.width: 1
                    border.color: history.style.line

                    Text {
                        id: whoText

                        anchors.centerIn: parent
                        textFormat: Text.StyledText
                        text: (who.modelData ? history.escaped(history.speaker(who.modelData)) : "Everyone")
                            + (whoMouse.containsMouse || who.chosen ? `&nbsp;&nbsp;<font color="${history.style.quiet}">${who.count}</font>` : "")
                        color: who.modelData && who.chosen ? history.accentOf(who.modelData) : who.chosen ? history.style.strong : history.style.text
                        font.family: history.style.family
                        font.pixelSize: history.style.body
                    }

                    MouseArea {
                        id: whoMouse

                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: history.persona = who.modelData
                    }
                }
            }

            Item {
                visible: history.personaList.length > 0
                width: 13
                height: 40

                Rectangle {
                    anchors.centerIn: parent
                    width: 1
                    height: 24
                    color: history.style.line
                }
            }

            Repeater {
                model: [""].concat(history.channelList)

                Rectangle {
                    id: chip

                    required property string modelData
                    readonly property bool chosen: history.channel === modelData
                    readonly property int count: modelData ? (history.channels[modelData] ?? 0)
                        : Object.values(history.channels).reduce((a, b) => a + b, 0)

                    implicitWidth: chipText.implicitWidth + 28
                    height: 40
                    radius: 20
                    color: chip.chosen ? history.style.line : (chipMouse.containsMouse ? history.style.raised : "transparent")
                    border.width: 1
                    border.color: history.style.line

                    Text {
                        id: chipText

                        anchors.centerIn: parent
                        textFormat: Text.StyledText
                        text: (chip.modelData ? history.escaped(history.nameOf(chip.modelData)) : "All")
                            + (chipMouse.containsMouse || chip.chosen ? `&nbsp;&nbsp;<font color="${history.style.quiet}">${chip.count}</font>` : "")
                        color: chip.chosen ? history.style.strong : history.style.text
                        font.family: history.style.family
                        font.pixelSize: history.style.body
                    }

                    MouseArea {
                        id: chipMouse

                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: history.channel = chip.modelData
                    }
                }
            }
        }
    }

    ListView {
        id: list

        y: bar.height + 14
        width: parent.width
        height: parent.height - y
        clip: true
        model: rows
        verticalLayoutDirection: ListView.BottomToTop
        interactive: false
        cacheBuffer: 600
        boundsBehavior: Flickable.StopAtBounds

        WheelStep {
            id: wheel

            flick: list
        }

        delegate: Item {
            id: line

            required property int index
            required property int mid
            required property real ts
            required property string role
            required property string body
            required property string channel
            required property bool spoken
            required property string aloud
            required property string persona
            required property string day
            required property string acted
            required property string voice
            required property bool dropped
            required property bool sought
            readonly property bool cued: history.expressive && line.acted !== "" && line.acted !== line.body
            readonly property string shown: Cues.shown(line.body, line.acted, history.expressive)
            readonly property bool mine: line.role === "user"
            readonly property bool firstOfDay: line.index === rows.count - 1 || rows.get(line.index + 1).day !== line.day
            property bool selecting: false
            readonly property bool ruled: rubyBody.lit && !history.query && !line.selecting && !line.cued
            readonly property real bodyHeight: line.ruled ? rubyBody.implicitHeight : message.implicitHeight
            readonly property bool long: line.bodyHeight > 330
            property bool open: false

            width: list.width
            height: content.implicitHeight + 6

            Component.onCompleted: if (line.index === rows.count - 1)
                history.older()

            Column {
                id: content

                width: parent.width
                spacing: 0

                Item {
                    width: parent.width
                    height: line.firstOfDay ? 44 : 0
                    visible: line.firstOfDay

                    Rectangle {
                        anchors.verticalCenter: dayText.verticalCenter
                        width: dayText.x - 14
                        height: 1
                        color: history.style.line
                    }

                    Rectangle {
                        anchors.verticalCenter: dayText.verticalCenter
                        x: dayText.x + dayText.width + 14
                        width: parent.width - x
                        height: 1
                        color: history.style.line
                    }

                    Text {
                        id: dayText

                        anchors.horizontalCenter: parent.horizontalCenter
                        y: 14
                        textFormat: Text.PlainText
                        text: history.dayTitle(line.ts)
                        color: history.style.quiet
                        font.family: history.style.family
                        font.pixelSize: history.style.caption
                        font.letterSpacing: 1
                        font.capitalization: Font.AllUppercase
                    }
                }

                Rectangle {
                    id: card

                    width: parent.width
                    height: cardColumn.implicitHeight + 20
                    radius: 10
                    color: hover.hovered ? history.style.raised : "transparent"

                    HoverHandler {
                        id: hover

                        onHoveredChanged: if (!hovered && !message.selectedText) line.selecting = false
                    }

                    Rectangle {
                        x: 0
                        y: 10
                        width: 3
                        height: parent.height - 20
                        radius: 1.5
                        color: !line.mine ? history.accentOf(line.persona) : line.spoken ? history.style.listening : history.style.faint
                    }

                    Column {
                        id: cardColumn

                        x: 16
                        y: 10
                        width: parent.width - 30
                        spacing: 4

                        Item {
                            width: parent.width
                            height: 26

                            Row {
                                spacing: 8
                                anchors.verticalCenter: parent.verticalCenter

                                Text {
                                    textFormat: Text.PlainText
                                    text: line.mine ? "You" : history.speaker(line.persona)
                                    color: line.mine ? history.style.strong : history.accentOf(line.persona)
                                    font.family: history.style.family
                                    font.pixelSize: history.style.body
                                    font.weight: Font.DemiBold
                                }

                                Rectangle {
                                    visible: line.mine
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: howText.implicitWidth + 16
                                    height: 22
                                    radius: 11
                                    color: "transparent"
                                    border.width: 1
                                    border.color: line.spoken ? history.style.listening : history.style.faint

                                    Text {
                                        id: howText

                                        anchors.centerIn: parent
                                        textFormat: Text.PlainText
                                        text: line.spoken ? "spoken" : "typed"
                                        color: line.spoken ? history.style.listening : history.style.quiet
                                        font.family: history.style.family
                                        font.pixelSize: history.style.caption
                                    }
                                }

                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    textFormat: Text.PlainText
                                    text: history.nameOf(line.channel)
                                    color: history.style.quiet
                                    font.family: history.style.family
                                    font.pixelSize: history.style.caption + 1
                                }

                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    visible: !line.mine && text !== ""
                                    textFormat: Text.PlainText
                                    text: history.saidAs[line.aloud] ?? ""
                                    color: history.style.quiet
                                    font.family: history.style.family
                                    font.pixelSize: history.style.caption + 1
                                }

                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    visible: history.expressive && text !== ""
                                    textFormat: Text.PlainText
                                    text: line.voice
                                    color: history.style.speaking
                                    font.family: history.style.family
                                    font.pixelSize: history.style.caption + 1
                                }

                                Text {
                                    anchors.verticalCenter: parent.verticalCenter
                                    visible: history.expressive && line.dropped
                                    text: "Cues not spoken"
                                    color: history.style.trouble
                                    font.family: history.style.family
                                    font.pixelSize: history.style.caption + 1
                                }
                            }

                            Text {
                                anchors.right: parent.right
                                anchors.verticalCenter: parent.verticalCenter
                                textFormat: Text.PlainText
                                text: hover.hovered ? Qt.formatDateTime(new Date(line.ts * 1000), "dddd d MMMM yyyy, HH:mm:ss")
                                    : Qt.formatTime(new Date(line.ts * 1000), "HH:mm")
                                color: hover.hovered ? history.style.text : history.style.quiet
                                font.family: history.style.family
                                font.pixelSize: history.style.caption + 1
                            }
                        }

                        Item {
                            width: parent.width
                            height: line.long && !line.open ? 300 : line.bodyHeight
                            clip: true

                            Ruby {
                                id: rubyBody

                                width: parent.width
                                visible: line.ruled
                                plain: false
                                markdown: !line.mine
                                text: line.body
                                readings: history.readings
                                practised: !line.mine
                                style: history.style
                                color: line.mine ? history.style.strong : history.style.text
                                linkColor: history.style.listening
                                family: history.style.family
                                size: 19

                                TapHandler {
                                    acceptedButtons: Qt.LeftButton
                                    onLongPressed: line.selecting = true
                                }
                            }

                            TextEdit {
                                id: message

                                width: parent.width
                                visible: !line.ruled
                                readOnly: true
                                selectByMouse: true
                                wrapMode: TextEdit.Wrap
                                textFormat: line.sought ? TextEdit.RichText : line.mine ? TextEdit.PlainText : TextEdit.MarkdownText
                                text: line.sought ? history.marked(line.shown) : line.mine ? line.body
                                    : Markdown.reply(line.cued ? Cues.markdown(line.body, line.acted) : line.body)
                                color: line.mine ? history.style.strong : history.style.text
                                selectionColor: history.style.line
                                selectedTextColor: history.style.strong
                                font.family: history.style.family
                                font.pixelSize: 19
                            }
                        }

                        Rectangle {
                            visible: line.long
                            width: moreText.implicitWidth + 28
                            height: 34
                            radius: 17
                            color: moreMouse.containsMouse ? history.style.line : "transparent"
                            border.width: 1
                            border.color: history.style.line

                            Text {
                                id: moreText

                                anchors.centerIn: parent
                                textFormat: Text.PlainText
                                text: line.open ? "Show less" : "Show all"
                                color: history.style.text
                                font.family: history.style.family
                                font.pixelSize: history.style.caption + 1
                            }

                            MouseArea {
                                id: moreMouse

                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: line.open = !line.open
                            }
                        }
                    }
                }
            }
        }
    }

    // Where in the history the view is, along the right edge.
    Rectangle {
        readonly property real share: list.visibleArea.heightRatio

        visible: share < 1 && rows.count > 0
        x: parent.width - 4
        y: list.y + list.visibleArea.yPosition * list.height
        width: 4
        height: Math.max(24, share * list.height)
        radius: 2
        color: history.style.faint
        opacity: 0.6
    }

    Text {
        anchors.centerIn: list
        visible: rows.count === 0 && (history.loaded || history.error !== "")
        textFormat: Text.PlainText
        text: history.error || (history.query || history.channel || history.persona ? "Nothing matches." : "Nothing said yet.")
        color: history.error ? history.style.trouble : history.style.quiet
        font.family: history.style.family
        font.pixelSize: 20
    }
}
