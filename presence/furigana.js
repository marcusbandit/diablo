.pragma library
// Furigana for the cards, the central card and History (Ruby.qml, Furigana.qml). Pure, so
// tests/presence/furigana.test.mjs runs the same code in node (it drops the pragma line above).
// The hub reads a text's kanji on POST /v1/furigana and answers [base, reading] pairs in the
// order the bases occur; this lines them up with the text and cuts it into pieces that wrap.

const LIMIT = 40;
const LONGEST = 8000;
const NO_START = "、。，．・：；？！ー」』）〕］｝〉》】ぁぃぅぇぉっゃゅょゎゕゖァィゥェォッャュョヮヵヶ々〻…‥゛゜ゝゞヽヾ,.;:!?)]}%'\"";
const NO_END = "「『（〔［｛〈《【([{";

function isKanji(ch) {
    const c = String(ch ?? "").charCodeAt(0);
    return (c >= 0x3400 && c <= 0x4dbf) || (c >= 0x4e00 && c <= 0x9fff) || (c >= 0xf900 && c <= 0xfaff) || c === 0x3005;
}

function hasKanji(text) {
    const s = String(text ?? "");
    for (let i = 0; i < s.length; i++) {
        if (isKanji(s[i]))
            return true;
    }
    return false;
}

function isWide(ch) {
    const c = ch.charCodeAt(0);
    return (c >= 0x2e80 && c <= 0x9fff) || (c >= 0xac00 && c <= 0xd7af) || (c >= 0xf900 && c <= 0xfaff) || (c >= 0xfe30 && c <= 0xfe4f)
        || (c >= 0xff00 && c <= 0xffef);
}

function clean(pairs) {
    return Array.from(pairs || []).filter(p => p && typeof p !== "string" && typeof p[0] === "string" && p[0] !== ""
        && typeof p[1] === "string" && p[1] !== "");
}

// The text as plain and ruby pieces, [{text}, {base, ruby}], using the pairs from `cursor` on, and
// the cursor after them, so a message drawn in several pieces consumes its pairs in order.
function segments(text, pairs, cursor) {
    const s = String(text ?? "");
    const list = pairs || [];
    const out = [];
    let at = cursor || 0;
    let plain = "";
    let i = 0;
    while (i < s.length) {
        let hit = -1;
        if (at < list.length && s.startsWith(list[at][0], i))
            hit = at;
        else if (isKanji(s[i])) {
            for (let k = at; k < list.length; k++) {
                if (s.startsWith(list[k][0], i)) {
                    hit = k;
                    break;
                }
            }
        }
        if (hit < 0) {
            plain += s[i];
            i += 1;
            continue;
        }
        if (plain !== "") {
            out.push({ text: plain });
            plain = "";
        }
        out.push({ base: list[hit][0], ruby: list[hit][1] });
        i += list[hit][0].length;
        at = hit + 1;
    }
    if (plain !== "")
        out.push({ text: plain });
    return { pieces: out, cursor: at };
}

// Which of the queued texts to ask the hub for now: each once, only with a kanji in it, none it
// already answered or is answering, at most LIMIT a request. `skip` are too long to ask about.
function plan(queue, known, pending) {
    const send = [];
    const rest = [];
    const skip = [];
    const seen = {};
    for (const text of queue || []) {
        if (seen[text] || Object.prototype.hasOwnProperty.call(known || {}, text) || (pending || {})[text])
            continue;
        seen[text] = true;
        if (!hasKanji(text))
            continue;
        if (text.length > LONGEST)
            skip.push(text);
        else if (send.length < LIMIT)
            send.push(text);
        else
            rest.push(text);
    }
    return { send: send, rest: rest, skip: skip };
}

// What a hub answer means: the readings to keep, by text, and how long to leave the hub alone.
// A hub with no reader or too old for furigana gets no more asks for a while and a failed request
// for less; neither keeps anything, so the texts are asked again later.
function take(texts, status, reply) {
    const readings = {};
    if (status === 200 && reply && reply.ok === true) {
        texts.forEach((text, i) => readings[text] = clean((reply.ruby || [])[i]));
        return { readings: readings, quietMs: 0 };
    }
    if ((status === 200 && reply) || status === 404)
        return { readings: readings, quietMs: 600000 };
    return { readings: readings, quietMs: 30000 };
}

// Markdown as paragraphs of styled spans, [[{text, bold, italic, code, link}]], for the few marks a
// reply uses: headings, lists, quotes, fenced code, bold, italic, code and links. An empty
// paragraph is the gap between blocks.
function spans(text, markdown) {
    const lines = String(text ?? "").split("\n");
    if (!markdown)
        return lines.map(line => [{ text: line }]);
    const out = [];
    let fenced = false;
    let joined = null;
    const close = () => {
        if (joined !== null)
            out.push(inline(joined));
        joined = null;
    };
    for (const raw of lines) {
        if (/^\s*```/.test(raw)) {
            close();
            fenced = !fenced;
            continue;
        }
        if (fenced) {
            out.push([{ text: raw, code: true }]);
            continue;
        }
        const line = raw.replace(/\s+$/, "");
        if (line.trim() === "") {
            close();
            if (out.length && out[out.length - 1].length)
                out.push([]);
            continue;
        }
        const heading = line.match(/^\s*#{1,6}\s+(.*)$/);
        const item = line.match(/^(\s*)[-*+]\s+(.*)$/);
        const numbered = line.match(/^\s*\d+[.)]\s+/);
        const quote = line.match(/^\s*>\s?(.*)$/);
        if (heading) {
            close();
            out.push(inline(heading[1]).map(s => Object.assign(s, { bold: true })));
        } else if (item) {
            close();
            out.push([{ text: item[1] + "• " }].concat(inline(item[2])));
        } else if (numbered) {
            close();
            out.push(inline(line.trim()));
        } else if (quote) {
            close();
            out.push(inline(quote[1]).map(s => Object.assign(s, { italic: true })));
        } else {
            joined = joined === null ? line.trim() : joined + " " + line.trim();
        }
    }
    close();
    while (out.length && !out[out.length - 1].length)
        out.pop();
    return out;
}

function inline(text) {
    const out = [];
    const marks = /\*\*(.+?)\*\*|__(.+?)__|\*(\S.*?)\*|`([^`]+)`|\[([^\]]+)\]\(([^)\s]+)\)/g;
    let last = 0;
    let m;
    while ((m = marks.exec(text)) !== null) {
        if (m.index > last)
            out.push({ text: text.slice(last, m.index) });
        if (m[1] !== undefined || m[2] !== undefined)
            out.push({ text: m[1] ?? m[2], bold: true });
        else if (m[3] !== undefined)
            out.push({ text: m[3], italic: true });
        else if (m[4] !== undefined)
            out.push({ text: m[4], code: true });
        else
            out.push({ text: m[5], link: m[6] });
        last = m.index + m[0].length;
    }
    if (last < text.length)
        out.push({ text: text.slice(last) });
    return out;
}

function style(span) {
    return { bold: !!span.bold, italic: !!span.italic, code: !!span.code, link: span.link ?? "" };
}

function sameStyle(a, b) {
    return a.bold === b.bold && a.italic === b.italic && a.code === b.code && a.link === b.link;
}

// The text laid out for Ruby.qml: paragraphs of units, a unit being what may not be broken across
// rows: a word of Latin text with the spaces after it, or one Japanese character or ruby base,
// with the punctuation that may not start a row and the bracket that may not end one held to it.
// Each unit is {word, pieces: [{text, ruby, open, bold, italic, code, link}]}, `word` the index of
// the word it starts in, the way the read-along captions count words: `parts`, which joined are the text, or
// else what stands between its spaces. `open` is whether a reading wider than its base may reach over the plain
// text on both sides of it. With `whole` the characters of one of `parts` are held together, so a row breaks only
// between words. `known` are his practice words, [{word, colour, meaning}] longest first (practice.js, known): a piece
// inside one carries its index as `hit`, and the word is held together too. `marks` are the colours the hub gave the
// words of a practice text, [[at, end, colour]] in the characters of `text`: a piece carries its own as `ink`.
function layout(text, pairs, markdown, parts, whole, known, marks) {
    const list = clean(pairs);
    let cursor = 0;
    let word = -1;
    let gap = true;
    const ends = [];
    for (const part of parts || [])
        ends.push((ends.length ? ends[ends.length - 1] : 0) + part.length);
    let place = 0;
    let start = 0;
    return spans(text, markdown).map(paragraph => {
        const atoms = [];
        for (const span of paragraph) {
            const cut = segments(span.text, list, cursor);
            cursor = cut.cursor;
            const look = style(span);
            for (const piece of cut.pieces) {
                if (piece.base !== undefined) {
                    atoms.push({ text: piece.base, ruby: piece.ruby, look: look, kind: "wide" });
                    continue;
                }
                for (let i = 0; i < piece.text.length; i++) {
                    let ch = piece.text[i];
                    const c = ch.charCodeAt(0);
                    if (c >= 0xd800 && c <= 0xdbff && i + 1 < piece.text.length) {
                        ch += piece.text[i + 1];
                        i += 1;
                    }
                    atoms.push({ text: ch, ruby: "", look: look, kind: ch === " " ? "space" : isWide(ch) ? "wide" : "latin" });
                }
            }
        }
        atoms.forEach((atom, k) => atom.open = k > 0 && k < atoms.length - 1 && atoms[k - 1].ruby === "" && atoms[k + 1].ruby === "");
        hits(atoms, known);
        start = inked(atoms, markdown ? [] : marks, start) + 1;
        const units = [];
        let prev = null;
        for (const atom of atoms) {
            if (ends.length) {
                while (word < ends.length - 1 && place >= (word < 0 ? 0 : ends[word]))
                    word += 1;
                place += atom.text.length;
            } else if (atom.kind === "space")
                gap = true;
            else if (gap) {
                word += 1;
                gap = false;
            }
            atom.word = word;
            const unit = units.length ? units[units.length - 1] : null;
            const held = unit && prev && prev.kind !== "space" && (
                (atom.kind === "latin" && prev.kind === "latin")
                || (atom.ruby === "" && NO_START.indexOf(atom.text) >= 0)
                || NO_END.indexOf(prev.text) >= 0
                || (whole && ends.length > 0 && atom.word === prev.word)
                || (atom.hit >= 0 && atom.hit === prev.hit && atom.from === prev.from));
            if (atom.kind === "space" && unit)
                add(unit, atom);
            else if (held)
                add(unit, atom);
            else if (atom.kind !== "space")
                units.push({ word: Math.max(0, word), pieces: [piece(atom)] });
            prev = atom;
        }
        return units;
    });
}

function piece(atom) {
    return { text: atom.text, ruby: atom.ruby, open: atom.ruby !== "" && atom.open, bold: atom.look.bold, italic: atom.look.italic, code: atom.look.code,
        link: atom.look.link, hit: atom.hit >= 0 ? atom.hit : -1, ink: atom.ink || "" };
}

function add(unit, atom) {
    const last = unit.pieces[unit.pieces.length - 1];
    if (atom.ruby === "" && last.ruby === "" && sameStyle(last, atom.look) && last.hit === (atom.hit >= 0 ? atom.hit : -1)
        && last.ink === (atom.ink || ""))
        last.text += atom.text;
    else
        unit.pieces.push(piece(atom));
}

// Gives the atoms of a paragraph that starts at `start` the colour of the first mark they touch, and says where it
// ends. A ruby base is one atom, so a mark that starts or ends inside it colours the whole base with its reading.
function inked(atoms, marks, start) {
    let at = start;
    for (const atom of atoms) {
        const end = at + atom.text.length;
        const mark = (marks || []).find(m => m[0] < end && at < m[1]);
        atom.ink = mark ? String(mark[2]) : "";
        at = end;
    }
    return at;
}

// Marks the atoms of a paragraph that stand inside one of his practice words: `hit` is the word's index in `known`
// and `from` where that stretch starts, so two of the same word side by side stay apart. Longer words are looked
// for first and a character belongs to one word at most. A ruby base only partly inside a word is not marked.
function hits(atoms, known) {
    atoms.forEach(atom => atom.hit = -1);
    if (!known || !known.length || !atoms.length)
        return;
    const starts = [];
    let text = "";
    for (const atom of atoms) {
        starts.push(text.length);
        text += atom.text;
    }
    const taken = new Array(text.length).fill(false);
    known.forEach((entry, index) => {
        const word = String(entry && entry.word || "");
        if (!word)
            return;
        for (let at = text.indexOf(word); at >= 0; at = text.indexOf(word, at + 1)) {
            const end = at + word.length;
            let free = true;
            for (let c = at; c < end && free; c++)
                free = !taken[c];
            const inside = atoms.map((atom, k) => k).filter(k => starts[k] >= at && starts[k] + atoms[k].text.length <= end);
            const covered = inside.reduce((sum, k) => sum + atoms[k].text.length, 0);
            if (!free || covered !== word.length)
                continue;
            for (let c = at; c < end; c++)
                taken[c] = true;
            for (const k of inside) {
                atoms[k].hit = index;
                atoms[k].from = at;
            }
        }
    });
}

// A line held together inside each of its words: a word joiner between every two characters of a word, so the line
// breaks only where one word ends and the next starts. `parts` joined are the text; when they are not, the text
// stays as it is.
function joined(text, parts) {
    text = String(text || "");
    if (!parts || !parts.length || parts.join("") !== text)
        return text;
    return parts.map(part => Array.from(part).join("\u2060")).join("");
}
