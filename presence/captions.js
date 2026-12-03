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

// A line's words as the pieces the caption lays out, [{text, word, first, last}], `word` the index of
// the word each piece belongs to. A word wider than the line, a long link or path, is cut into
// pieces that each fit, cut between characters and never inside one, so it breaks across rows
// instead of running past the card. `measure`
// gives a string's width in pixels.
function pieces(tokens, measure, width) {
    const out = [];
    (tokens || []).forEach((token, word) => {
        if (width <= 0 || measure(token) <= width) {
            out.push({ text: token, word: word, first: true, last: true });
            return;
        }
        const chars = Array.from(token);
        let start = 0;
        while (start < chars.length) {
            let lo = 1;
            let hi = chars.length - start;
            while (lo < hi) {
                const mid = Math.ceil((lo + hi) / 2);
                if (measure(chars.slice(start, start + mid).join("")) <= width)
                    lo = mid;
                else
                    hi = mid - 1;
            }
            out.push({ text: chars.slice(start, start + lo).join(""), word: word, first: start === 0, last: start + lo === chars.length });
            start += lo;
        }
    });
    return out;
}
