.pragma library

var READ_S = 4;

function isLiveMode(desk) {
    return !!(desk && desk.live_mode);
}

var FAILS = { stuck: "Can't undo that", lost: "Can't find that", shut: "Can't type there", failed: "Couldn't do that" };

function status(desk, live, opts) {
    const o = opts || {};
    if (desk && desk.muted)
        return { text: "Muted", tone: "mute", queued: 0 };
    const ring = live && live.on ? live.ring : null;
    const state = ring ? ring.state || "" : "";
    const queued = live && live.on && live.queued ? Number(live.queued) || 0 : 0;
    const say = (text, tone) => ({ text, tone, queued });
    if (ring && (ring.ties || []).length)
        return say("Say a number", "pick");
    if (state === "hold")
        return say("Waiting for a yes", "hold");
    if (FAILS[state])
        return say(FAILS[state], "fail");
    if (state === "notice")
        return say("Rule saved", "ok");
    if (state === "pressed")
        return say("Done", "ok");
    if (state === "found")
        return say("Found it", "ok");
    if (state === "seek")
        return say("Scrolling", "work");
    if (state || queued > 0 || o.busy)
        return say("Working on it", "work");
    return say("Listening", o.hearing ? "hear" : "listen");
}

var READ_MIN_MS = 5000;
var READ_MAX_MS = 20000;

function readMs(text) {
    return Math.min(READ_MAX_MS, Math.max(READ_MIN_MS, 2500 + 60 * String(text || "").length));
}

function answer(desk, nowMs) {
    const msg = desk && desk.message;
    if (!msg || !msg.text)
        return null;
    return nowMs - (msg.at || 0) * 1000 < readMs(msg.text) ? { text: msg.text, at: msg.at || 0 } : null;
}

function on(desk, nowS) {
    return !!desk && (!!desk.held || nowS < (desk.until || 0));
}

function controlling(desk, nowS, was, busy) {
    if (on(desk, nowS))
        return true;
    return !!was && !!busy && !ended(desk);
}

function ended(desk) {
    return !!desk && desk.held === false && !desk.line && (desk.until || 0) <= (desk.at || 0);
}

var INTRO = {
    press: { title: "Press a button", say: ["open Sound"] },
    scroll: { title: "Scroll", say: ["scroll down"] },
    type: { title: "Type", say: ["type hello there"] },
    back: { title: "Undo", say: ["not that"] },
    stop: { title: "Halt or end", say: ["stop", "I'm done"] },
};
var INTRO_STEPS = ["press", "scroll", "type", "back", "stop"];

function intro(step) {
    if (!INTRO_STEPS.includes(step))
        return null;
    return { step, title: INTRO[step].title, say: INTRO[step].say.slice(), index: INTRO_STEPS.indexOf(step), count: INTRO_STEPS.length };
}

var NAMED = ["guess", "found", "pressed", "hold"];

function target(ring) {
    if (!ring || ring.box || (ring.ties || []).length || !ring.name || !NAMED.includes(ring.state))
        return null;
    return { name: ring.name, state: ring.state };
}

function islandTakes(showing) {
    return !showing || showing === "hidden" ? 0 : showing === "compact" ? 50 : 212;
}

function waits(card) {
    return !!card.question || card.kind === "call" || card.kind === "reminder";
}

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

function moves(before, next) {
    const fresh = next.some(card => !before.includes(card.id));
    return fresh && !next.some(card => waits(card) && before.includes(card.id));
}
