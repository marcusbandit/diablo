// The read-along clock in presence/captions.js, run in node: `node --test tests/presence/captions.test.mjs`.
import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const source = readFileSync(new URL("../../presence/captions.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const cap = new Function(`${source}; return { shownCount, wordAt, endsAt, pieces, acted, mine, among, practised, parts, tokens };`)();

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

test("his words are a card headed You whose one line grows", () => {
    const card = cap.mine({ id: "u1", text: "Turn the desk", state: "live" }, 100);
    assert.equal(card.title, "You");
    assert.equal(card.persona, "you");
    assert.equal(card.voiced, true);
    assert.equal(card.growing, true);
    assert.equal(card.at, 100);
    assert.deepEqual(card.said, [{ text: "Turn the desk", at: 0, words: [], growing: true }]);
    assert.equal(cap.shownCount(card.said, 0.5, 0.3), 1, "it is up at once, whatever the hub's clock says");
    assert.equal(cap.wordAt(card.said[0], 500, 0), -1, "no word of his is marked");
});

test("the full transcription takes the words' place in the same card", () => {
    const live = cap.mine({ id: "u1", text: "Turn the desk", state: "live" }, 100);
    const final = cap.mine({ id: "u1", text: "Turn the desk lamp off.", state: "final" }, 100);
    assert.equal(final.id, live.id);
    assert.equal(final.growing, false);
    assert.equal(final.said[0].text, "Turn the desk lamp off.");
});

test("no words, no card", () => {
    assert.equal(cap.mine(null, 100), null);
    assert.equal(cap.mine({ id: "u1", text: "", state: "live" }, 100), null);
});

test("his words sit under what was said before them and over what answers them", () => {
    const words = cap.mine({ id: "u1", text: "And Friday?", state: "live" }, 100);
    const ids = cards => cap.among(cards, words).map(c => c.id);
    assert.deepEqual(ids([]), ["words-u1"]);
    assert.deepEqual(ids([{ id: "old", at: 90 }]), ["old", "words-u1"]);
    assert.deepEqual(ids([{ id: "old", at: 90 }, { id: "answer", at: 104 }]), ["old", "words-u1", "answer"]);
    assert.deepEqual(ids([{ id: "call", kind: "call", at: 130 }, { id: "answer", at: 104 }]), ["call", "words-u1", "answer"]);
    assert.deepEqual(cap.among([{ id: "old", at: 90 }], null).map(c => c.id), ["old"]);
});

test("the practice card holds his words from the first one to what they came to", () => {
    const words = { id: "c2", section: "practice", state: "live", text: "I think it is" };
    const open = { id: "q1", last: null };
    assert.deepEqual(cap.practised(open, null), null);
    assert.deepEqual(cap.practised(open, words), { text: "I think it is", understood: "", mark: "", growing: true });
    assert.equal(cap.practised(open, Object.assign({}, words, { state: "final", text: "I think it is tea." })).growing, false);
    const judged = { id: "q1", last: { id: "q1", client_id: "c2", text: "I think it is tea.", understood: "It is tea", mark: "unheard" } };
    assert.deepEqual(cap.practised(judged, words), { text: "I think it is tea.", understood: "It is tea", mark: "unheard", growing: false });
    assert.equal(cap.practised(judged, Object.assign({}, words, { id: "c3" })).text, "I think it is");
});

test("words for the question before are not shown under the next, nor words of another talk", () => {
    const next = { id: "q2", last: { id: "q1", client_id: "c2", text: "Tea.", mark: "right" } };
    assert.equal(cap.practised(next, { id: "c2", section: "practice", state: "final", text: "Tea." }), null);
    assert.equal(cap.practised(next, { id: "c4", section: "diablo", state: "live", text: "And the lamp" }), null);
});

test("under an answered line come its word and the small words he is learning", () => {
    assert.deepEqual(cap.parts(null), []);
    assert.deepEqual(cap.parts({ word: { word: "雨", reading: "あめ", meaning: "rain" }, small: [{ word: "は", does: "the topic" }] }),
        [{ word: "雨  あめ", does: "rain" }, { word: "は", does: "the topic" }]);
    assert.deepEqual(cap.parts({ word: { word: "りんご", reading: "りんご", meaning: "apple" } }), [{ word: "りんご", does: "apple" }]);
});

test("a Japanese line is laid out and marked by its parts", () => {
    const parts = ["Try ", "川で", "泳ぐ ", "today."];
    const line = { text: parts.join(""), at: 10, words: [[0, 0.3], [0.3, 0.7], [0.7, 1.1], [1.1, 1.5]], parts: parts };
    const cut = cap.pieces(cap.acted(cap.tokens(line.text, line.parts), [], false), mono, 200);
    assert.deepEqual(cut.map(p => [p.text, p.word, !!p.tight]), [["Try", 0, false], ["川で", 1, true], ["泳ぐ", 2, false], ["today.", 3, true]]);
    assert.equal(cut[cap.wordAt(line, 10.5, 0)].text, "川で");
    assert.deepEqual(cap.tokens("Good evening, sir.", []), ["Good", "evening,", "sir."]);
});
