// The type-over animation of his live words in presence/typeover.js, run in node:
// `node --test tests/presence/typeover.test.mjs`.
import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const source = readFileSync(new URL("../../presence/typeover.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const T = new Function(`${source}; return { tokens, glyph, matches, make, retarget, step, shown, busy, target, html, escape };`)();

const still = () => 0.5;

// Plays the state to the end, returning every frame's picture.
function play(state) {
    const frames = [T.shown(state, still)];
    for (let n = 0; n < 2000 && T.busy(state); n++) {
        T.step(state);
        frames.push(T.shown(state, still));
    }
    return frames;
}

function settle(state, text) {
    T.retarget(state, text);
    play(state);
    return state;
}

test("tokens put back together are the text", () => {
    for (const text of ["", "so  I said", " lead and trail ", "Hej, hvad så? 12:30", "こんにちは world"])
        assert.equal(T.tokens(text).join(""), text);
    assert.deepEqual(T.tokens("a  b"), ["a", "  ", "b"]);
    assert.equal(T.tokens("こんにちは").length, 5);
});

test("the same words match, a changed one does not", () => {
    const pairs = T.matches(["we", " ", "wrote", " ", "it"], ["we", " ", "right", " ", "it"]);
    assert.deepEqual(pairs, [[0, 0], [1, 1], [3, 3], [4, 4]]);
});

test("words match across an insert and a delete", () => {
    assert.deepEqual(T.matches(["a", "b", "c"], ["a", "x", "b", "c"]), [[0, 0], [1, 2], [2, 3]]);
    assert.deepEqual(T.matches(["a", "x", "b"], ["a", "b"]), [[0, 0], [2, 1]]);
});

test("new text is typed in and ends as exactly that text", () => {
    const state = T.make();
    T.retarget(state, "What about the language");
    const frames = play(state);
    assert.equal(frames.at(-1), "What about the language");
    assert.equal(T.busy(state), false);
    assert.equal(frames[0], "");
    // It grows, it does not jump: no frame is longer than the one after the typing reached it.
    assert.ok(frames.length > 20);
    assert.ok(frames.slice(1, 6).every(f => f.length <= 6));
});

test("growing text leaves the words already shown alone", () => {
    const state = settle(T.make(), "What about the");
    T.retarget(state, "What about the language they");
    const frames = play(state);
    for (const frame of frames)
        assert.ok(frame.startsWith("What about the"), frame);
    assert.equal(frames.at(-1), "What about the language they");
});

test("a fixed word is written over where it stands, the rest is not touched", () => {
    const state = settle(T.make(), "we wrote it down today");
    T.retarget(state, "we right it down today");
    const frames = play(state);
    assert.equal(frames.at(-1), "we right it down today");
    for (const frame of frames) {
        assert.ok(frame.startsWith("we "), frame);
        assert.ok(frame.endsWith(" it down today"), frame);
    }
    // It is never emptied and retyped: the old word is there until the caret reaches it.
    assert.equal(frames[0], "we wrote it down today");
    assert.ok(frames.some(f => f.startsWith("we wr") && f.endsWith("it down today")));
});

test("a longer word and a shorter word both end exactly right", () => {
    for (const [a, b] of [["so I said", "sorry I said"], ["sorry I said", "so I said"], ["a b c", "a c"], ["a c", "a b c"]]) {
        const state = settle(T.make(), a);
        T.retarget(state, b);
        assert.equal(play(state).at(-1), b, `${a} -> ${b}`);
    }
});

test("letters flicker behind the caret and are never random where it matters", () => {
    const state = settle(T.make(), "one two");
    T.retarget(state, "one six");
    let flickered = false;
    const seen = [];
    for (let n = 0; n < 50 && T.busy(state); n++) {
        T.step(state);
        seen.push(T.shown(state, () => 0.99));
    }
    for (const frame of seen)
        if (/one s[a-z]*z/.test(frame) || frame.includes("zzz"))
            flickered = true;
    assert.ok(flickered);
    assert.equal(seen.at(-1), "one six");
});

test("only letters flicker: spaces, marks and kana are typed as they are", () => {
    assert.equal(T.glyph(" ", () => 0.3), " ");
    assert.equal(T.glyph(",", () => 0.3), ",");
    assert.equal(T.glyph("\u3053", () => 0.3), "\u3053");
    assert.ok(/[A-Z]/.test(T.glyph("Q", () => 0.3)));
    assert.ok(/[0-9]/.test(T.glyph("7", () => 0.3)));
    assert.ok(/[a-z\u00df-\u00ff]/.test(T.glyph("\u00e6", () => 0.3)));
});

test("a new pass arriving mid-typing keeps going from what is on screen", () => {
    const state = T.make();
    T.retarget(state, "the quick brown fox");
    for (let n = 0; n < 10; n++)
        T.step(state);
    T.retarget(state, "the quick brown fox jumps");
    const frames = play(state);
    assert.equal(frames.at(-1), "the quick brown fox jumps");
});

test("a lot of new text at once catches up in well under a second", () => {
    const state = T.make();
    T.retarget(state, "word ".repeat(80).trim());
    const frames = play(state);
    assert.equal(frames.at(-1), "word ".repeat(80).trim());
    assert.ok(frames.length <= 44 + 18 + 4, `took ${frames.length} frames`);
});

test("the end result is always the target, whatever came before", () => {
    const texts = ["", "hello", "hello there", "hallo there you", "there you", "The core is Rust, like the other one's.", "", "æ ø å"];
    const state = T.make();
    for (const text of texts) {
        T.retarget(state, text);
        if (text.length % 2)
            for (let n = 0; n < 3; n++)
                T.step(state);
        assert.equal(T.target(state), text);
    }
    assert.equal(play(state).at(-1), "æ ø å");
});

test("a bubble at rest is plain text, and the markup only wraps what is still arriving", () => {
    const state = settle(T.make(), "so it goes <on> & on");
    assert.equal(T.html(state, "#d0d7dd", "#7fb3d4", still), "so it goes &lt;on&gt; &amp; on");
    T.retarget(state, "so it goes <on> & on and on");
    T.step(state);
    const live = T.html(state, "#d0d7dd", "#7fb3d4", still);
    assert.ok(live.startsWith("so it goes &lt;on&gt; &amp; on"));
    assert.match(live, /<font color="#[0-9a-f]{8}">/);
});

test("letters the caret has not reached are laid out but invisible, so lines break where they end up", () => {
    const state = T.retarget(T.make(), "alpha beta");
    T.step(state);
    const live = T.html(state, "#ffffff", "#7fb3d4", still);
    const plain = live.replace(/<[^>]+>/g, "");
    assert.equal(plain, "alpha beta");
    assert.match(live, /<font color="#00[0-9a-f]{6}">/);
});

test("the tint starts as the accent and ends as the text colour", () => {
    const state = T.retarget(T.make(), "a");
    for (let n = 0; n < 4; n++)
        T.step(state);
    const early = T.html(state, "#ffffff", "#0000ff", still);
    assert.match(early, /color="#[0-9a-f]{2}[0-9a-f]{2}[0-9a-f]{2}[0-9a-f]{2}"/);
    while (T.busy(state))
        T.step(state);
    assert.equal(T.html(state, "#ffffff", "#0000ff", still), "a");
});

test("html is the target text exactly once everything has settled", () => {
    const state = T.make();
    for (const text of ["", "one two", "one too three", "one too three, ok"]) {
        T.retarget(state, text);
        while (T.busy(state))
            T.step(state);
        assert.equal(T.html(state, "#ffffff", "#7fb3d4", still), T.escape(text));
    }
});
