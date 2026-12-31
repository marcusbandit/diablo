.pragma library

// The practice card's own logic and every word it shows (presence/PracticeCard.qml, ToneGraph.qml), so the wording
// lives in one place. `node --test tests/presence/practice.test.mjs`.

// The words of the practice card. {x} is filled in where it stands.
const WORDS = {
    title: "Japanese",                   // the card's title when the hub names no language
    colours: { green: "Green", yellow: "Yellow", red: "Red", new: "New" },
    moved: "{from} to {to}",             // what a colour change chip says, read aloud by a screen reader
    pip: { right: "right", help: "with help", missed: "missed", now: "asked now", later: "still to come" },
    pipTip: "Question {n}, {state}",
    pipMore: "+{n}",
    yourVoice: "Your pitch",
    target: "Target pitch",                    // the target line when the language has no pitch standard
    targetOf: "{standard} pitch",       // the target line of a language whose pitch follows one standard
    targetBefore: "Tokyo pitch",         // until the hub names the language
    playYours: "Play yours",
    playTarget: "Play model",
    playMora: "Play {kana}",
    playMoraBoth: "Play {kana}, the target then yours",
    play: "Play",
    slower: "Slower",
    slowly: "0.7×",                      // the pace of the slower recording (hub/parts/practice/aloud.py)
    more: "+{n}"                         // the examples of a word that stay folded away
};

function fill(text, values) {
    return String(text).replace(/\{(\w+)\}/g, (all, key) => values && values[key] !== undefined ? String(values[key]) : all);
}

// The card's title: the language practised, from its profile, or the title the card came with.
function title(language, fallback) {
    return language && language.name ? String(language.name) : (fallback || WORDS.title);
}

// What the target line on the pitch graph is called: the language's pitch standard when it has one, plain Target
// when it has none, and today's wording until the hub says which language it is.
function targetName(language) {
    if (!language)
        return WORDS.targetBefore;
    return language.pitch_standard ? fill(WORDS.targetOf, { standard: language.pitch_standard }) : WORDS.target;
}

function colourName(colour) {
    return WORDS.colours[colour] || (colour ? colour.charAt(0).toUpperCase() + colour.slice(1) : "");
}

// The colour change of the line he answered last, {from, to}, or null when its colour stayed or either end is unknown.
function moved(was) {
    const from = was && was.before || "";
    const to = was && was.colour || "";
    return from && to && from !== to ? { from: from, to: to } : null;
}

// One pip per question of the session: the ones answered with how they went, the one asked now, and the ones still
// to come when the session has a size. At most `most` show: the oldest go first, counted in `cut`.
// results: ["right" | "help" | "missed"], size: int or null, open: whether a question is asked now.
function pips(results, size, open, most) {
    const done = (results || []).filter(r => r === "right" || r === "help" || r === "missed");
    const all = done.map(r => ({ state: r }));
    if (open)
        all.push({ state: "now" });
    const planned = Number(size) > 0 ? Number(size) : 0;
    while (planned && all.length < planned)
        all.push({ state: "later" });
    all.forEach((pip, i) => pip.n = i + 1);
    const room = Math.max(1, most === null || most === undefined ? all.length : most);
    const cut = Math.max(0, all.length - room);
    return { cut: cut, pips: all.slice(cut) };
}

function pipTip(pip) {
    return fill(WORDS.pipTip, { n: pip.n, state: WORDS.pip[pip.state] || "" });
}

// Whether there is anything to draw pips from: the hub sends results once it knows them.
function hasPips(results) {
    return Array.isArray(results);
}

// The kana of a drawing counted across all its phrases, the way the hub cuts the audio (?mora=i).
function moraIndex(phrases, phrase, mora) {
    let at = 0;
    for (let p = 0; p < phrase && p < (phrases || []).length; p++)
        at += ((phrases[p] || {}).moras || []).length;
    return at + mora;
}

// The paths to play for one kana: the target's, then his own when there is a take of it.
function moraPaths(tone, index) {
    const out = [];
    if (tone && tone.model)
        out.push(`/v1/coach/model/${encodeURIComponent(tone.model)}?mora=${index}`);
    if (tone && tone.take)
        out.push(`/v1/coach/take/${encodeURIComponent(tone.take)}?mora=${index}`);
    return out;
}

function moraTip(tone, kana) {
    return fill(tone && tone.model && tone.take ? WORDS.playMoraBoth : WORDS.playMora, { kana: kana });
}

// His practice words from GET /v1/coach/words as Ruby.qml underlines them: the ones with a colour, longest first so a
// longer word wins over one inside it. A word of kana only needs three or more of them: a shorter one is inside too many other words (いい in いいえ).
function known(listing) {
    const out = [];
    const words = listing && listing.words || {};
    for (const colour of ["green", "yellow", "red"]) {
        for (const row of words[colour] || []) {
            const word = String(row && row.word || "");
            if (!word || (word.length < 3 && !/[\u3400-\u9fff\uf900-\ufaff]/.test(word)))
                continue;
            out.push({ word: word, colour: colour, meaning: String(row.meaning || "") });
        }
    }
    return out.sort((a, b) => b.word.length - a.word.length);
}

// The hub's drawing of a text ({ruby, marks}) when it is of the very text the card shows, else null: its places are
// counted in that text. `spelled` leaves out the readings, for a line whose reading stands beside it.
function painted(paint, of, text, spelled) {
    if (!paint || !text || of !== text)
        return null;
    return { ruby: spelled ? [] : paint.ruby || [], marks: paint.marks || [] };
}

// What the card of the word he just answered shows, or null. A word he met for the first time shows two of
// its examples, any other one, and the rest stay folded until `open`. `apart` is whether the line held more than the word.
function lesson(was, line, open) {
    const card = was && was.card;
    if (!card || !card.word)
        return null;
    const examples = (card.examples || []).filter(e => e && e.sentence);
    const shown = open ? examples : examples.slice(0, card.new ? 2 : 1);
    return { word: card, taught: !!card.new, apart: card.word !== line, tip: card.tip || "", examples: shown, more: examples.length - shown.length };
}
