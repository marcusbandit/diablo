// The read-along clock in presence/captions.js, run in node: `node --test tests/presence/captions.test.mjs`.
import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const source = readFileSync(new URL("../../presence/captions.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const cap = new Function(`${source}; return { shownCount, wordAt, endsAt, pieces, acted };`)();

const lines = [
    { text: "Good evening, sir.", at: 100, words: [[0, 0.3], [0.3, 0.6], [0.6, 1.0]] },
    { text: "The kettle is on.", at: 101.2, words: [[0, 0.1], [0.1, 0.4], [0.4, 0.5], [0.5, 0.8]] },
];

test("a line comes up just before its first word, not before", () => {
    assert.equal(cap.shownCount(lines, 99.6, 0.3), 0);
    assert.equal(cap.shownCount(lines, 99.75, 0.3), 1);
    assert.equal(cap.shownCount(lines, 100.85, 0.3), 1);
    assert.equal(cap.shownCount(lines, 100.95, 0.3), 2);
});

test("the mark follows the word being said", () => {
    assert.equal(cap.wordAt(lines[0], 99.9, 0), -1);
    assert.equal(cap.wordAt(lines[0], 100.0, 0), 0);
    assert.equal(cap.wordAt(lines[0], 100.45, 0), 1);
    assert.equal(cap.wordAt(lines[0], 100.9, 0), 2);
});

test("nothing is marked once the last word has ended or he was cut off", () => {
    assert.equal(cap.wordAt(lines[0], 101.05, 0), -1);
    assert.equal(cap.wordAt(lines[1], 101.3, 101.25), -1);
    assert.equal(cap.wordAt(lines[1], 101.3, 0), 0);
});

test("the reply ends with the last word of its last line", () => {
    assert.equal(cap.endsAt(lines), 102.0);
    assert.equal(cap.endsAt([]), 0);
});

const mono = text => text.length * 10;

test("words that fit stay whole, one piece each", () => {
    assert.deepEqual(cap.pieces(["the", "link"], mono, 100), [
        { text: "the", word: 0, first: true, last: true },
        { text: "link", word: 1, first: true, last: true },
    ]);
});

test("a word wider than the line is cut into pieces that fit, all of the same word", () => {
    const parts = cap.pieces(["the", "example.com/some/long/path"], mono, 100);
    assert.deepEqual(parts.map(p => p.text), ["the", "example.co", "m/some/lon", "g/path"]);
    assert.deepEqual(parts.map(p => p.word), [0, 1, 1, 1]);
    assert.deepEqual(parts.map(p => p.first), [true, true, false, false]);
    assert.deepEqual(parts.map(p => p.last), [true, false, false, true]);
    assert.ok(parts.every(p => mono(p.text) <= 100));
});

test("a line with no width yet is left whole, and a narrow one still moves forward", () => {
    assert.deepEqual(cap.pieces(["abcdef"], mono, 0), [{ text: "abcdef", word: 0, first: true, last: true }]);
    assert.deepEqual(cap.pieces(["abc"], mono, 5).map(p => p.text), ["a", "b", "c"]);
});

test("a cut never lands inside a character made of two code units", () => {
    const wide = text => Array.from(text).length * 10;
    const parts = cap.pieces(["ab\u{1F600}cd\u{1F600}ef"], wide, 30);
    assert.deepEqual(parts.map(p => p.text), ["ab\u{1F600}", "cd\u{1F600}", "ef"]);
});

test("cues sit between the words and never hold the mark", () => {
    const tokens = ["Good", "evening,", "sir."];
    const cues = [[0, "[calm]"], [2, "[break]"], [3, "</soft>"]];
    assert.deepEqual(cap.acted(tokens, cues, true).map(t => [t.text, t.word]),
        [["[calm]", -1], ["Good", 0], ["evening,", 1], ["[break]", -1], ["sir.", 2], ["</soft>", -1]]);
    assert.deepEqual(cap.acted(tokens, cues, false).map(t => t.text), tokens);
    assert.deepEqual(cap.acted(tokens, undefined, true).map(t => t.word), [0, 1, 2]);
    const pair = cap.acted(tokens, [[1, "<soft>"], [2, "</soft>"]], true);
    assert.deepEqual(pair.map(t => !!t.tight), [false, true, true, false, false]);
    const cut = cap.pieces(cap.acted(tokens, cues, true), t => t.length * 10, 200);
    assert.deepEqual(cut.map(p => [p.word, !!p.cue]), [[-1, true], [0, false], [1, false], [-1, true], [2, false], [-1, true]]);
});
