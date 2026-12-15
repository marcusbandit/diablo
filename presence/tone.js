.pragma library

// How his voice is laid over the pitch of a line (hub/accent_lesson.py, drawing()). Heights run from 0, the low step, to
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
