.pragma library
// The clock math of the read-along captions (Captions.qml). Pure, so
// tests/presence/captions.test.mjs runs the same code in node (it drops the pragma line above).
// A line is {text, at, words: [[start, end], ...], parts}: `at` on the wall clock, when its first word is
// heard, and every word's time in seconds from it (voice/captions.py writes them). `parts` are the words of
// a line with Japanese in it, which has no spaces to find them by, each with the space after it.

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

// The words of a line, one for each of its times: its parts, where one with no space after it is `tight`, or
// what stands between its spaces.
function tokens(text, parts) {
    if (!(parts || []).length)
        return String(text ?? "").split(" ").filter(t => t.length > 0);
    return parts.map(part => ({ text: part.replace(/ +$/, ""), tight: !part.endsWith(" ") }));
}

// A line's words with its expression cues between them, [{text, word, cue}]. A cue has word -1, so the
// mark never lands on it. `tight` has no space after it: an opening <soft>, and what a closing one
// follows. Without `shown`, or on a line with no cues, only the words.
function acted(tokens, cues, shown) {
    const out = [];
    const at = i => shown ? (cues || []).filter(c => c[0] === i).map(c => ({ text: c[1], word: -1, cue: true })) : [];
    (tokens || []).forEach((token, i) => out.push(...at(i), Object.assign({ text: token.text ?? token, word: i, cue: false }, token.tight ? { tight: true } : {})));
    out.push(...at((tokens || []).length));
    return out.map((item, i) => item.cue && /^<[^/]/.test(item.text) || out[i + 1]?.cue && out[i + 1].text.startsWith("</")
        ? Object.assign({}, item, { tight: true }) : item);
}

// A line's words as the pieces the caption lays out, [{text, word, first, last, cue}], `word` the index of
// the word each piece belongs to. A word wider than the line, a long link or path, is cut into
// pieces that each fit, cut between characters and never inside one, so it breaks across rows
// instead of running past the card. `measure`
// gives a string's width in pixels.
function pieces(tokens, measure, width) {
    const out = [];
    (tokens || []).forEach((given, index) => {
        const token = given.text ?? given;
        const word = given.word ?? index;
        const extra = Object.assign({}, given.cue ? { cue: true } : {}, given.tight ? { tight: true } : {});
        if (width <= 0 || measure(token) <= width) {
            out.push(Object.assign({ text: token, word: word, first: true, last: true }, extra));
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
            out.push(Object.assign({ text: chars.slice(start, start + lo).join(""), word: word, first: start === 0, last: start + lo === chars.length }, extra));
            start += lo;
        }
    });
    return out;
}

function mine(words, at) {
    if (!words || !words.text)
        return null;
    return { id: `words-${words.id}`, kind: "words", persona: "you", title: "You", big: "", voiced: true,
        to: words.persona || "", section: words.section || "",
        growing: words.state !== "final", lines: [words.text], at: at, ttl: 86400,
        said: [{ text: words.text, at: 0, words: [], growing: true }], visuals: words.visuals || [] };
}

function among(cards, words) {
    if (!words)
        return cards;
    const later = cards.findIndex(c => c.kind !== "call" && (c.at ?? 0) > words.at);
    return later < 0 ? cards.concat([words]) : cards.slice(0, later).concat([words], cards.slice(later));
}

// His words on the practice card, {text, understood, mark, growing}: the ones coming in, until that very line has been
// judged, and after that what it came to while its question is still the open one.
function practised(info, spoken) {
    const last = info?.last ?? null;
    if (spoken?.text && spoken.section === "practice" && (!last || spoken.id !== last.client_id))
        return { text: spoken.text, understood: "", mark: "", growing: spoken.state !== "final" };
    return last?.text && last.id === info.id ? { text: last.text, understood: last.understood ?? "", mark: last.mark ?? "", growing: false } : null;
}

// What stands under the line he is done with: the word it was for with its reading and meaning, then the small words
// he is still learning with what they do.
function parts(was) {
    const word = was?.word ?? null;
    const read = word && word.reading && word.reading !== word.word ? `${word.word}  ${word.reading}` : word?.word;
    return (word ? [{ word: read, does: word.meaning }] : []).concat(was?.small ?? []);
}
