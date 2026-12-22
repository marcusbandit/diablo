.pragma library

// How his voice is laid over the pitch of a line (hub/parts/practice/accent_lesson.py, drawing()). Heights run from 0, the low step, to
// 1, the high one; app/src/tone.ts draws the same.

const LABELS = { "no fall": "Voice stayed up", "fall": "Fell by mistake", "early": "Fell too soon", "late": "Fell too late", "short": "Held too short",
    "long": "Held too long", "stress": "Beat pushed too hard" };
const RESULTS = { better: "All right now", right: "All right now", closer: "Closer than before" };

function label(tone) {
    return RESULTS[tone?.result] ?? LABELS[tone?.kind] ?? "";
}

// The runs of his voice over a phrase, each [[x in morae, height], ...]: a mora without voice in it breaks the line.
function runs(his) {
    const out = [];
    let run = [];
    (his ?? []).forEach((points, at) => {
        if (!points.length) {
            if (run.length)
                out.push(run);
            run = [];
        }
        for (const [place, height] of points)
            run.push([at + place, height]);
    });
    return run.length ? [...out, run] : out;
}

// The corners of the target, [[x in morae, height], ...], with the step down behind a phrase that falls at its end.
function steps(phrase) {
    const out = [];
    phrase.moras.forEach(([, high], at) => out.push([at, high], [at + 1, high]));
    return phrase.drop ? [...out, [phrase.moras.length, 0], [phrase.moras.length + 0.5, 0]] : out;
}

// How long each mora was held beside the one in the middle, when the length is what was off.
function beats(tone, phrase) {
    if (tone.kind !== "short" && tone.kind !== "long")
        return [];
    const held = phrase.held ?? [];
    const plain = held.filter((_, at) => !phrase.off.includes(at)).sort((a, b) => a - b);
    const usual = plain[Math.floor(plain.length / 2)] || 1;
    return held.map(time => Math.min(1, time / usual / 1.5));
}

// How wide a mora is drawn in the room there is, and how tall its kana: phrases that do not fit beside each other go on
// rows of their own before their morae get narrow.
function fit(phrases, room, gap) {
    if (!phrases.length)
        return { each: 1, kana: 1 };
    const spans = phrases.map(one => one.moras.length + (one.drop ? 0.5 : 0));
    const beside = (room - 1 - gap * (spans.length - 1)) / spans.reduce((sum, one) => sum + one, 0);
    const each = Math.max(1, beside >= 34 ? Math.min(64, beside) : Math.min(34, (room - 1) / Math.max(...spans)));
    const longest = Math.max(...phrases.map(one => Math.max(...one.moras.map(([kana]) => kana.length))));
    return { each, kana: Math.max(1, Math.min(20, (each - 2) / longest)) };
}
