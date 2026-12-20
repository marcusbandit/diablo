.pragma library
// His words, typed in and typed over (Captions.qml). Pure, so tests/presence/typeover.test.mjs runs the
// same code in node (it drops the pragma line above).
//
// The ears write his words down again and again, and each pass can fix the one before it. A pass
// that replaced the text would redraw the whole bubble. Here the new text is compared with what
// the bubble is saying, token by token, and only the tokens that differ are touched: new ones are
// typed in at the end, a changed one is written over where it stands, a dropped one is wiped.
// One caret does it all, left to right, like holding Insert and typing over the old word. The
// letters just ahead of the caret flicker through other letters before they settle.
//
// Typed in or written over, a letter does not pop: it comes up out of nothing in a tint and
// settles into the text colour over the next FADE letters, so the caret leaves a soft edge behind
// it instead of a hard one. A text that is only ever laid out once (a reply) is typed in the same
// way, which is how it gets its soft wipe from the left.

const SPAN = 2;        // how many letters flicker behind the caret before one settles
const FADE = 18;       // how many letters behind the caret a letter takes to reach its full colour
const HOLD = 4;        // frames a flickering letter keeps its stand-in before it changes, about 65 ms
const BASE = 1;        // letters the caret moves per frame, about 60 a second
const CATCH_UP = 44;   // frames a backlog may take at most, about 0.7 s
const WHOLE = 250000;  // past this many token pairs the comparison keeps only the shared ends

const CJK = "\\u3005-\\u3007\\u3040-\\u30ff\\u3400-\\u9fff\\uff66-\\uff9f";
const TOKEN = new RegExp(`\\s+|[${CJK}]|[^\\s${CJK}]+`, "g");

const LOWER = "abcdefghijklmnopqrstuvwxyz";
const UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
const DIGIT = "0123456789";

// Text as the pieces it is compared by: words, runs of spaces, and each kana or kanji alone, since
// Japanese has no spaces to cut it by. Joined again they are the text exactly.
function tokens(text) {
    return String(text ?? "").match(TOKEN) ?? [];
}

// For a letter that is part of a word, another letter of the same kind, so a flickering word keeps
// about its width. Anything else (spaces, marks, kana) is never swapped for noise.
function glyph(ch, rnd) {
    const pick = pool => pool[Math.floor(rnd() * pool.length)];
    if (ch >= "a" && ch <= "z" || ch >= "\u00df" && ch <= "\u00ff" && ch !== "\u00f7")
        return pick(LOWER);
    if (ch >= "A" && ch <= "Z" || ch >= "\u00c0" && ch <= "\u00de" && ch !== "\u00d7")
        return pick(UPPER);
    if (ch >= "0" && ch <= "9")
        return pick(DIGIT);
    return ch;
}

// Which tokens of `a` and `b` are the same one, as [[i, j], ...] in order.
function matches(a, b) {
    let lo = 0;
    while (lo < a.length && lo < b.length && a[lo] === b[lo])
        lo += 1;
    let ha = a.length;
    let hb = b.length;
    while (ha > lo && hb > lo && a[ha - 1] === b[hb - 1]) {
        ha -= 1;
        hb -= 1;
    }
    const out = [];
    for (let i = 0; i < lo; i++)
        out.push([i, i]);
    const n = ha - lo;
    const m = hb - lo;
    if (n > 0 && m > 0 && n * m <= WHOLE) {
        const width = m + 1;
        const table = new Uint16Array((n + 1) * width);
        for (let i = n - 1; i >= 0; i--) {
            for (let j = m - 1; j >= 0; j--) {
                table[i * width + j] = a[lo + i] === b[lo + j] ? table[(i + 1) * width + j + 1] + 1
                    : Math.max(table[(i + 1) * width + j], table[i * width + j + 1]);
            }
        }
        let i = 0;
        let j = 0;
        while (i < n && j < m) {
            if (a[lo + i] === b[lo + j]) {
                out.push([lo + i, lo + j]);
                i += 1;
                j += 1;
            } else if (table[(i + 1) * width + j] >= table[i * width + j + 1]) {
                i += 1;
            } else {
                j += 1;
            }
        }
    }
    for (let k = 0; k < a.length - ha; k++)
        out.push([ha + k, hb + k]);
    return out;
}

function reach(cell) {
    return Math.max(Array.from(cell.from).length, Array.from(cell.goal).length);
}

// The cell as it looks with the caret `cell.k` letters in: ahead of the caret the old letters, in
// the last SPAN letters behind it a flicker, and before that the new letters.
function look(cell, rnd) {
    const from = Array.from(cell.from);
    const goal = Array.from(cell.goal);
    const caret = cell.k;
    // The stand-in letters are drawn once per HOLD frames, so a flickering letter ripples
    // rather than buzzes.
    const slot = Math.floor((cell.t ?? 0) / HOLD);
    if (cell.slot !== slot) {
        cell.slot = slot;
        cell.noise = [];
    }
    const noise = i => cell.noise[i] ?? (cell.noise[i] = rnd());
    let out = "";
    for (let i = 0; i < Math.max(from.length, goal.length); i++) {
        if (i >= caret)
            out += from[i] ?? "";
        else if (i < goal.length)
            out += cell.from !== "" && i >= caret - SPAN ? glyph(goal[i], () => noise(i)) : goal[i];
    }
    return out;
}

function settled(cell) {
    return cell.k >= reach(cell) + FADE;
}

// A state that shows nothing yet.
function make() {
    return { cells: [], target: "", pace: BASE };
}

// What the bubble says now.
function shown(state, rnd) {
    return state.cells.map(cell => settled(cell) ? cell.goal : look(cell, rnd ?? Math.random)).join("");
}

// What the bubble is working towards, which is the last text it was given.
function target(state) {
    return state.target;
}

// Whether anything is still moving.
function busy(state) {
    return state.cells.some(cell => !settled(cell));
}

// Points the state at new text. Tokens that are still there stay as they are, mid-flicker or not.
// A run of tokens that changed is written over, one for one, from what is on screen now; a longer
// new run adds tokens at the end of it, a shorter one wipes the extra ones.
function retarget(state, text) {
    const next = tokens(text);
    const old = state.cells;
    const same = matches(old.map(cell => cell.goal), next);
    const cells = [];
    let i = 0;
    let j = 0;
    const run = (stopOld, stopNew) => {
        const gone = old.slice(i, stopOld);
        const came = next.slice(j, stopNew);
        for (let n = 0; n < Math.max(gone.length, came.length); n++) {
            const cell = gone[n];
            const goal = came[n] ?? "";
            const from = cell ? shown({ cells: [cell] }, () => 0.5) : "";
            if (cell && cell.goal === goal && settled(cell))
                cells.push(cell);
            else
                cells.push({ from: from, goal: goal, k: 0 });
        }
        i = stopOld;
        j = stopNew;
    };
    for (const [a, b] of same) {
        run(a, b);
        cells.push(old[a]);
        i += 1;
        j += 1;
    }
    run(old.length, next.length);
    state.cells = cells.filter(cell => cell.goal !== "" || cell.from !== "");
    state.target = String(text ?? "");
    // The caret's speed for this pass, set once so a backlog is cleared in a steady run.
    const waiting = state.cells.reduce((sum, cell) => sum + Math.max(0, reach(cell) - cell.k), 0);
    state.pace = Math.max(BASE, Math.ceil(waiting / CATCH_UP));
    return state;
}

// One frame. The caret moves as many letters as the pass's pace allows, and every cell it has
// passed keeps flickering until its last letters settle. Returns whether the picture changed.
function step(state) {
    let left = state.pace ?? BASE;
    let changed = false;
    for (const cell of state.cells) {
        if (settled(cell))
            continue;
        const end = reach(cell);
        cell.t = (cell.t ?? 0) + 1;
        if (cell.k < end) {
            if (left <= 0)
                break;
            const move = Math.min(left, end - cell.k);
            cell.k += move;
            left -= move;
        } else {
            cell.k += 1;
        }
        changed = true;
    }
    state.cells = state.cells.filter(cell => !settled(cell) || cell.goal !== "");
    return changed;
}

function escape(text) {
    return String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/\n/g, "<br/>");
}

function channels(colour) {
    const hex = String(colour).replace("#", "").slice(-6);
    return [0, 2, 4].map(at => parseInt(hex.slice(at, at + 2), 16));
}

function ease(x) {
    return 1 - (1 - x) * (1 - x);
}

// The letter's look as [alpha, tint], both in sixteenths: how far it has come up and how much of
// the tint it still carries. A letter the caret has not reached is there for the layout only
// (alpha 0), so the lines break where they will finally break and nothing jumps as it fills in.
function level(behind) {
    if (behind < 0)
        return [0, 16];
    const x = Math.min(1, behind / FADE);
    return [Math.round(ease(Math.min(1, x * 2.2)) * 16), Math.round((1 - ease(x)) * 16)];
}

// The state as StyledText, for a Text whose colour is `base`, the arriving letters tinted `accent`.
// Settled stretches carry no markup at all, so a bubble at rest is plain text.
function html(state, base, accent, rnd) {
    const noise = rnd ?? Math.random;
    const from = channels(accent);
    const to = channels(base);
    let out = "";
    let run = "";
    let key = "";
    const flush = () => {
        if (run === "")
            return;
        if (key === "") {
            out += run;
        } else {
            const [alpha, tint] = key.split(",").map(Number);
            const mix = from.map((c, n) => Math.round(c + (to[n] - c) * (1 - tint / 16)));
            const hex = [Math.round(alpha / 16 * 255)].concat(mix).map(v => v.toString(16).padStart(2, "0")).join("");
            out += `<font color="#${hex}">${run}</font>`;
        }
        run = "";
    };
    for (const cell of state.cells) {
        if (settled(cell)) {
            if (key !== "") {
                flush();
                key = "";
            }
            run += escape(cell.goal);
            continue;
        }
        const goal = Array.from(cell.goal);
        const shownNow = Array.from(look(cell, noise));
        // An insert is laid out whole, hidden past the caret; a rewrite is what it is on the way.
        const letters = cell.from === "" ? goal : shownNow;
        for (let i = 0; i < letters.length; i++) {
            // A rewrite shows the old letters, dimmed, until the caret gets to them.
            let next = cell.from !== "" && i >= cell.k ? "9,16" : level(cell.k - i - 1).join(",");
            if (next === "16,0")
                next = "";
            if (next !== key) {
                flush();
                key = next;
            }
            run += escape(letters[i]);
        }
    }
    flush();
    return out;
}
