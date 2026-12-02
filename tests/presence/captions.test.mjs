// The read-along clock in presence/captions.js, run in node: `node --test tests/presence/captions.test.mjs`.
import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const source = readFileSync(new URL("../../presence/captions.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const cap = new Function(`${source}; return { shownCount, wordAt, endsAt };`)();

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
