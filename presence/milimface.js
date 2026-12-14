.pragma library
// Which of Marcus's 35 drawings Milim wears (assets/faces/milim). Her glow says whether she listens,
// thinks or talks, so her face shows a feeling the whole time: the one of the sentence she is saying,
// of what she just heard, or of the moment she is in. Pure, so tests/presence/milimface.test.mjs runs
// the same code in node. The table is assets/faces/milim/moments.json, and the app's MilimRig.kt
// follows the same rules from the same table.

function start() {
    return { face: "", key: "", line: "", state: "", at: 0, turnAt: 0, spoke: -1e15, down: -1, round: 0, worn: {} };
}

const ROTATES = ["listening", "thinking", "presenting", "trouble"];

// What she should be wearing now: a key that changes when the reason does, and the faces that fit.
// `urgent` may cut a face short; everything else waits until that one has been up long enough to read.
// null keeps the face she has.
function want(s, now, table, sig, on) {
    const felt = sig.felt || {};
    const fresh = !!table.feelings[felt.feeling] && now - felt.at < table.timing.react;
    if (table.moments[sig.moment])
        return { key: "moment:" + sig.moment, pool: table.moments[sig.moment], urgent: true };
    if (sig.state === "speaking") {
        const said = sig.said || {};
        // Between two answers, or while a line's feelings are still being read, she keeps the one she is in.
        const keeps = on && s.key.startsWith("say:") ? s.key.slice(4) : "";
        const feeling = [said.feeling, fresh && felt.why === "reply" ? felt.feeling : "", keeps].find(f => table.feelings[f]) || "plain";
        return { key: "say:" + feeling, pool: table.feelings[feeling], line: said.line || "", urgent: !s.key.startsWith("say:") };
    }
    const awake = sig.state === "listening" || sig.state === "thinking";
    if (awake && fresh && felt.at > s.spoke)
        return { key: (felt.why === "reply" ? "say:" : "heard:") + felt.feeling, pool: table.feelings[felt.feeling], line: felt.why === "reply" ? s.line : "", urgent: true };
    if (now - s.spoke < table.timing.after)
        return null;
    if (ROTATES.includes(sig.state))
        return { key: sig.state, pool: table.states[sig.state], rotates: true };
    return winding(s, now, table);
}

// Winding down once nothing is left to do: heavy lids, a yawn, one eye, asleep.
function winding(s, now, table) {
    let left = s.down < 0 ? Infinity : now - s.down;
    for (const [face, ms] of table.timing.wind) {
        if (left < ms)
            return { key: "wind:" + face, pool: [face], until: ms - left };
        left -= ms;
    }
    return { key: "asleep", pool: table.states.asleep };
}

// The face of a pool that was up the longest time ago, so every one of them gets its turn. Never the
// same one twice in a row when there is another.
function pick(s, pool, rand) {
    const others = pool.length > 1 ? pool.filter(f => f !== s.face) : pool;
    const least = Math.min(...others.map(f => s.worn[f] || 0));
    const due = others.filter(f => (s.worn[f] || 0) === least);
    return due[Math.min(due.length - 1, Math.floor(rand() * due.length))];
}

function wear(s, now, face, table, rand) {
    const [least, most] = table.timing.rotate;
    if (face !== s.face)
        s.at = now;
    s.face = face;
    s.turnAt = now + least + rand() * (most - least);
    s.worn[face] = ++s.round;
}

// Diablo came on: whatever she was saying then is over, also when she comes back an hour later.
function leave(s) {
    s.state = "";
}

// Moves her on to `now` and returns the milliseconds until she may next change by herself, or
// Infinity. `sig` is { state, moment, said: { feeling, line }, felt: { feeling, at, why } }.
function step(s, now, table, sig, rand) {
    const t = table.timing;
    const up = sig.state !== "asleep" || !!table.moments[sig.moment];
    if (sig.state === "speaking" || s.state === "speaking")
        s.spoke = now;
    const on = sig.state === "speaking" && s.state === "speaking";
    s.state = sig.state;
    const w = want(s, now, table, sig, on);
    if (up)
        s.down = -1;
    else if (s.down < 0 && s.key !== "" && s.key !== "asleep" && w !== null)
        return s.down = now, step(s, now, table, sig, rand);
    if (w === null)
        return Math.max(1, s.spoke + t.after - now);
    const held = s.at + t.hold - now;
    if (s.face !== "" && w.key !== s.key && !w.urgent && held > 0)
        return held;
    const anew = w.line && w.line !== s.line && now - s.at >= t.again;
    if (w.key !== s.key || anew || (w.rotates && now >= s.turnAt)) {
        const stays = w.rotates && w.key !== s.key && ROTATES.includes(s.key) && w.pool.includes(s.face) && now < s.turnAt;
        s.key = w.key;
        if (!stays)
            wear(s, now, pick(s, w.pool, rand), table, rand);
    }
    if (w.line)
        s.line = w.line;
    const felt = sig.felt || {};
    const react = felt.at + t.react - now;
    return Math.max(1, Math.min(w.rotates ? s.turnAt - now : Infinity, w.until || Infinity, react > 0 ? react : Infinity));
}

// Her mouth `at` seconds into a measured line: the shape for the sound, or "" for the mouth Marcus drew
// on her face, which shows before the first sound, in every pause long enough to see and after the last.
function mouth(cues, at, duration, pause) {
    if (at < 0 || at > duration)
        return "";
    let now = -1;
    for (let i = 0; i < cues.length && cues[i][0] <= at; i++)
        now = i;
    const shape = now < 0 ? "rest" : cues[now][1];
    if (shape !== "rest")
        return shape;
    const from = now < 0 ? 0 : cues[now][0];
    const next = cues.slice(now + 1).find(c => c[1] !== "rest");
    return (next ? next[0] : Infinity) - from >= pause / 1000 ? "" : "rest";
}

// The feeling of a line `at` seconds into it, from its track [[seconds, feeling], ...], and which
// stretch of it that is.
function saying(track, at) {
    let now = -1;
    for (let i = 0; i < (track || []).length && track[i][0] <= at; i++)
        now = i;
    return now < 0 ? { feeling: (track || [])[0]?.[1] || "", part: 0 } : { feeling: track[now][1], part: now };
}

// Where a part sits while the line boils: his drawings are one take each, so instead of swapping takes
// each part shivers by a hair with the horns' frame. In pixels of the 512 px drawing, and degrees.
const BOIL = [[0, 0, 0], [2.2, -1.4, 0.5], [-1.8, 1.6, -0.6], [1.2, 2, 0.3]];

function boil(frame, part) {
    return BOIL[(frame + part) % BOIL.length];
}
