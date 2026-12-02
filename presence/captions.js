.pragma library
// The clock math of the read-along captions (Captions.qml). Pure, so
// tests/presence/captions.test.mjs runs the same code in node (it drops the pragma line above).
// A line is {text, at, words: [[start, end], ...]}: `at` on the wall clock, when its first word is
// heard, and every word's time in seconds from it (voice/captions.py writes them).

// How many lines are up: each comes in `lead` seconds before its first word.
function shownCount(lines, clock, lead) {
    let n = 0;
    for (const line of lines || []) {
        if ((line.at ?? 0) - lead <= clock)
            n += 1;
    }
    return n;
}

// The word being said in a line at `clock`, or -1 before its first word, after its last word has
// ended, and once he stopped following the reply (`until`, a cut or the end).
function wordAt(line, clock, until) {
    if (!line || (until > 0 && clock >= until))
        return -1;
    const t = clock - (line.at ?? 0);
    const words = line.words || [];
    let found = -1;
    for (let i = 0; i < words.length; i++) {
        if (t >= words[i][0])
            found = i;
    }
    if (found === words.length - 1 && found >= 0 && t > words[found][1])
        return -1;
    return found;
}

// When the last word of the reply ends, on the wall clock; the clock stops ticking after it.
function endsAt(lines) {
    const last = (lines || []).length ? lines[lines.length - 1] : null;
    if (!last)
        return 0;
    const words = last.words || [];
    return (last.at ?? 0) + (words.length ? words[words.length - 1][1] : 0);
}
