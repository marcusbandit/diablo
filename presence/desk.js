.pragma library
// Working the computer by voice (voice/deskmode.py, control.json): when the input field stands in for the orb, what
// it says, and which cards still come up. Pure, so tests/presence/desk.test.mjs runs the same code in node.

var SAID_MS = 6000;
var DONE_MS = 1400;
var READ_S = 4;

function isLiveMode(desk) {
    return !!(desk && desk.live_mode);
}

function liveLabel(desk, live, nowMs) {
    if (desk && desk.muted)
        return "Muted";
    const msg = desk && desk.message;
    if (msg && msg.text && nowMs - (msg.at || 0) * 1000 < 12000)
        return msg.text;
    const queued = live && live.queued ? Number(live.queued) : 0;
    if (queued > 0)
        return `Listening · ${queued} queued`;
    return "Listening";
}

function on(desk, nowS) {
    return !!desk && (!!desk.held || nowS < (desk.until || 0));
}

// The field stays past the end of the mode while he is being answered or a card is up, so the orb never jumps in
// halfway through. An end written down, as when speech control goes off, counts at once.
function controlling(desk, nowS, was, busy) {
    if (on(desk, nowS))
        return true;
    return !!was && !!busy && !ended(desk);
}

function ended(desk) {
    return !!desk && desk.held === false && !desk.line && (desk.until || 0) <= (desk.at || 0);
}

// The words in the field: what he is saying, then his line while it is worked on, then nothing.
function words(desk, nowMs, thinking) {
    const line = desk && desk.line;
    if (!line || !line.text)
        return "";
    const age = nowMs - (line.at || 0) * 1000;
    if (line.state === "done")
        return age < DONE_MS ? line.text : "";
    return thinking || age < SAID_MS ? line.text : "";
}

// The live session's introduction (voice/live.py), one line at a time in the empty field.
var HINTS = {
    press: 'Say "open" and a button, like "open Sound"',
    scroll: 'Say "scroll down"',
    type: 'Say "type" and the words you want written',
    back: 'Say "not that" to undo the last press',
    stop: 'Say "stop" to halt now, "I\'m done" to end it',
};

function hint(step) {
    return Object.keys(HINTS).includes(step) ? HINTS[step] : "";
}

// What the live session has to say for itself. Everything else in the field is his own words or a name on screen.
var SAYS = { stuck: "Can't undo that", lost: "Can't find that", shut: "Can't type there", failed: "Couldn't finish that" };

// What stands in the field in place of a ring: the name of a control whose app does not say where it is, what it is
// scrolling to, or that something did not work.
function target(ring) {
    if (!ring || ring.box || (ring.ties || []).length)
        return null;
    if (ring.state === "seek" || ring.state === "notice")
        return { name: ring.name, state: "guess" };
    if (ring.state === "failed")
        return { name: ring.name || SAYS.failed, state: "hold" };
    return SAYS[ring.state] ? { name: SAYS[ring.state], state: "hold" } : ring;
}

// How far down the field goes for what banditshell's island shows there: a pill is one row, a notification or an
// opened island is a card.
function islandTakes(showing) {
    return !showing || showing === "hidden" ? 0 : showing === "compact" ? 50 : 212;
}

// A card that is up until he answers it: a question or approval, a call, a due reminder.
function waits(card) {
    return !!card.question || card.kind === "call" || card.kind === "reminder";
}

// The cards that come up at the cursor: what waits on him, held so nothing newer pushes it off (roll.js), and the newest of what he was answered since the mode
// began, gone READ_S after its last word was heard.
function cards(all, needs, since, nowS, liveMode) {
    if (liveMode)
        return [];
    const out = [];
    let newest = null;
    for (const card of all || []) {
        if (!card || card.kind === "words")
            continue;
        if (waits(card)) {
            out.push(Object.assign({}, card, { held: true }));
            continue;
        }
        if ((card.at || 0) < (since || 0) - 1)
            continue;
        if (card.kind === "reply" && card.spoken === "done" && card.until && nowS > card.until + READ_S && !(card.visuals || []).length)
            continue;
        if (!newest || (card.at || 0) >= (newest.at || 0))
            newest = card;
    }
    const asked = out.map(card => card.question).filter(id => id);
    for (const need of needs || []) {
        if (need && need.kind === "question" && (need.since || 0) >= (since || 0) - 1 && !asked.includes(need.id))
            out.push({ id: `need-${need.id}`, kind: "ask", title: need.title || "", lines: (need.text ? [need.text] : []).concat(need.lines || []),
                question: need.id, choices: need.choices || [], at: need.since || 0, ttl: 86400, held: true });
    }
    return newest ? out.concat([newest]) : out;
}

// Whether the cards move to where the cursor is now: something new came up, and nothing he is still to answer stands
// where he was shown it.
function moves(before, next) {
    const fresh = next.some(card => !before.includes(card.id));
    return fresh && !next.some(card => waits(card) && before.includes(card.id));
}
