.pragma library
// What the orb shows and for how long, per persona: each eye look, mouth shape, whole-mood face
// and each drawing of Diablo's or Milim's own head (headface.js), with the time it was on
// screen and how many times it came up. Pure, so tests/presence/faceuse.test.mjs runs the same code
// in node (it drops the pragma line above).
// shell.qml keeps the running total in face-usage.json; `diablo-ears faces` reads it.

const PARTS = ["eyes", "mouths", "faces", "drawn"];

function empty() {
    return { version: 1, since: 0, updated: 0, personas: {} };
}

// What is on screen this instant: eyes and a mouth on the assembled face, or one whole-mood face.
function shown(visible, assembled, eyes, mouth, face) {
    if (!visible)
        return { eyes: "", mouths: "", faces: "" };
    return assembled ? { eyes: eyes || "", mouths: mouth || "", faces: "" } : { eyes: "", mouths: "", faces: face || "" };
}

// What is on screen while one of their own heads is up: the drawing, and the mouth only while it talks.
function worn(visible, face, mouth) {
    return visible ? { eyes: "", mouths: mouth || "", faces: "", drawn: face || "" } : shown(false);
}

function who(persona) {
    return persona === "milim" ? "milim" : "diablo";
}

function slot(tally, persona, part, name) {
    const p = tally.personas[who(persona)] = tally.personas[who(persona)] || { eyes: {}, mouths: {}, faces: {} };
    p[part] = p[part] || {};
    return p[part][name] = p[part][name] || { ms: 0, shows: 0 };
}

// The longest stretch one credit may cover. shell.qml takes the tally every minute, so a longer
// gap is time the orb never saw (a suspend, a clock jump).
const MAX_CREDIT_MS = 70000;

// The time since the last change goes to what was showing then.
function credit(tally, persona, was, ms) {
    if (!(ms > 0) || !was)
        return;
    for (const part of PARTS) {
        if (was[part])
            slot(tally, persona, part, was[part]).ms += Math.round(Math.min(ms, MAX_CREDIT_MS));
    }
}

// A drawing that just came up, or came up under the other persona, counts as one more showing.
// A blink counts once for the closed eyes, and the look it opens back onto is not counted again.
function count(tally, persona, was, now) {
    const before = was || {};
    for (const part of PARTS) {
        const prev = part === "eyes" && before.eyes === "closed" ? before.open : before[part];
        if (now[part] && now[part] !== prev)
            slot(tally, persona, part, now[part]).shows += 1;
    }
}

// What was showing, carrying the last open look through a blink.
function remember(was, now) {
    return Object.assign({}, now, { open: now.eyes === "closed" ? (was || {}).open || "" : now.eyes });
}

function isEmpty(tally) {
    return Object.keys(tally.personas).length === 0;
}

// The saved total plus what came in since, stamped with when the count began and was last saved.
function merge(base, delta, now) {
    const out = (base && base.personas) ? JSON.parse(JSON.stringify(base)) : empty();
    out.version = 1;
    out.since = out.since || now;
    out.updated = now;
    // Only Milim had drawings when one date stood for both.
    if (out.drawnSince) {
        if (out.personas.milim)
            out.personas.milim.drawnSince = out.drawnSince;
        delete out.drawnSince;
    }
    for (const persona of Object.keys(delta.personas)) {
        for (const part of PARTS) {
            const names = delta.personas[persona][part] || {};
            for (const name of Object.keys(names)) {
                const s = slot(out, persona, part, name);
                s.ms += names[name].ms;
                s.shows += names[name].shows;
            }
        }
        if (Object.keys(delta.personas[persona].drawn || {}).length > 0)
            out.personas[persona].drawnSince = out.personas[persona].drawnSince || now;
    }
    return out;
}
