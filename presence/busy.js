.pragma library
// Whether Diablo is busy, the live line under the pill and which moons circle him. Pure, so
// tests/presence/busy.test.mjs runs the same code in node (it drops the pragma line above).
// Only his own running turns make him busy. Task cards are watched T3 threads and update_task
// work: they are not him, so they never make him busy and never lend him their words.

// The task states that are still running; busy.py also sends finished ones for the task list.
const ACTIVE = ["queued", "working", "waiting"];

// Busy while a turn of his runs, or an answer the ears hold back while the hub was busy a moment ago.
function isBusy(turns, earsBehind) {
    return (turns || []).length > 0 || !!earsBehind;
}

// How long the receipt stays after Marcus speaks to him mid-turn.
const RECEIPT_MS = 5000;

// The quiet line under the pill, from busy.py's turns line: for a moment after Marcus spoke to
// him mid-turn the receipt, else what the turn he works on does now and for how long. Empty
// while no turn of his runs. `words` holds the receipt and the time formats.
function liveLine(live, heard, turns, nowMs, words) {
    if (!(turns || []).length)
        return "";
    if (heard && nowMs - heard * 1000 >= 0 && nowMs - heard * 1000 < RECEIPT_MS)
        return words.receipt;
    if (!live || !live.text)
        return "";
    const seconds = Math.max(0, Math.floor(nowMs / 1000 - (live.since || 0)));
    return seconds < 1 ? live.text : `${live.text} · ${ago(seconds, words)}`;
}

// A duration in words: "40 s", "3 min", "1 h 5 min".
function ago(seconds, words) {
    if (seconds < 60)
        return words.seconds.replace("{s}", seconds);
    const minutes = Math.floor(seconds / 60);
    if (minutes < 60)
        return words.minutes.replace("{m}", minutes);
    return words.hoursMinutes.replace("{h}", Math.floor(minutes / 60)).replace("{m}", minutes % 60);
}

// What waits on Marcus: busy.py's needs line, the count on the orb.
function needsCount(needs) {
    return (needs || []).filter(n => n && n.id).length;
}

// One moon for each running turn, and for each live task card riding along while he is busy;
// none at all while he is not. A finished card is in the list but never a moon.
function moons(turns, tasks, earsBehind) {
    if (!isBusy(turns, earsBehind))
        return [];
    const out = [];
    for (const t of turns || []) {
        const id = `turn:${t.origin}:${t.since}`;
        if (!out.some(m => m.id === id))
            out.push({ id: id });
    }
    if (out.length === 0)
        out.push({ id: "ears" });
    for (const t of tasks || [])
        if (ACTIVE.includes(t.state))
            out.push({ id: `task:${t.id}`, waiting: t.state === "waiting" });
    return out;
}

function pillText(s) {
    if (s.moment)
        return s.moment;
    if (s.dictating)
        return "dictating";
    if (s.mood === "thinking")
        return s.step || "thinking";
    if (s.control && (s.mood === "listening" || s.mood === "asleep") && !s.busy)
        return "speech control";
    if (s.mood === "asleep")
        return s.busy ? "working" : "";
    if (s.mood === "listening" || s.mood === "waking" || s.mood === "speaking")
        return "";
    return s.mood === "untrained" ? "trouble" : s.mood || "";
}
