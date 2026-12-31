// The practice card's own logic, presence/practice.js, run in node: `node --test tests/presence/practice.test.mjs`.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const source = readFileSync(new URL("../../presence/practice.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const practice = new Function(`${source}; return { WORDS, fill, title, targetName, colourName, moved, pips, pipTip, hasPips, moraIndex, moraPaths, moraTip, known, painted, lesson };`)();

test("the title and the target line come from the language's profile, and read as before without one", () => {
  assert.equal(practice.title({ name: "Spanish" }, "Japanese"), "Spanish");
  assert.equal(practice.title(null, "Japanese"), "Japanese");
  assert.equal(practice.title(null, ""), practice.WORDS.title);
  assert.equal(practice.targetName({ name: "Japanese", pitch_standard: "Tokyo" }), "Tokyo pitch");
  assert.equal(practice.targetName({ name: "Spanish", pitch_standard: null }), "Target pitch");
  assert.equal(practice.targetName(null), practice.WORDS.targetBefore);
});

test("only a colour that moved gets a change chip", () => {
  assert.deepEqual(practice.moved({ before: "red", colour: "yellow" }), { from: "red", to: "yellow" });
  assert.equal(practice.moved({ before: "green", colour: "green" }), null);
  assert.equal(practice.moved({ before: "", colour: "green" }), null);
  assert.equal(practice.moved({ colour: "green" }), null);
  assert.equal(practice.moved(null), null);
  assert.equal(practice.colourName("new"), "New");
});

test("a pip for every question: how each went, the one asked now, and the ones to come", () => {
  const got = practice.pips(["right", "help", "missed"], 6, true, 20);
  assert.equal(got.cut, 0);
  assert.deepEqual(got.pips.map(p => p.state), ["right", "help", "missed", "now", "later", "later"]);
  assert.deepEqual(got.pips.map(p => p.n), [1, 2, 3, 4, 5, 6]);
  assert.deepEqual(practice.pips(["right"], null, true, 20).pips.map(p => p.state), ["right", "now"]);
  assert.deepEqual(practice.pips(["right", "odd"], 0, false, 20).pips.map(p => p.state), ["right"]);
  assert.equal(practice.pipTip({ n: 4, state: "help" }), "Question 4, with help");
  assert.ok(practice.hasPips([]));
  assert.ok(!practice.hasPips(undefined));
});

test("a long session shows its newest pips and counts the ones left out", () => {
  const got = practice.pips(Array(30).fill("right"), null, true, 10);
  assert.equal(got.cut, 21);
  assert.equal(got.pips.length, 10);
  assert.equal(got.pips[0].n, 22);
  assert.equal(got.pips[9].state, "now");
});

test("a kana is counted across the phrases, and plays the target and then his take", () => {
  const phrases = [{ moras: [["あ", 0], ["し", 1], ["た", 1]] }, { moras: [["あ", 1], ["め", 0]] }];
  assert.equal(practice.moraIndex(phrases, 0, 2), 2);
  assert.equal(practice.moraIndex(phrases, 1, 1), 4);
  assert.deepEqual(practice.moraPaths({ model: "m 1", take: "t1" }, 4), ["/v1/coach/model/m%201?mora=4", "/v1/coach/take/t1?mora=4"]);
  assert.deepEqual(practice.moraPaths({ model: "m1", take: "" }, 0), ["/v1/coach/model/m1?mora=0"]);
  assert.deepEqual(practice.moraPaths({}, 0), []);
  assert.equal(practice.moraTip({ model: "m1", take: "t1" }, "し"), "Play し, the target then yours");
  assert.equal(practice.moraTip({ model: "m1" }, "し"), "Play し");
});

test("his words with a colour are underlined, longest first, and lone kana are left out", () => {
  const got = practice.known({ words: { green: [{ word: "天気", meaning: "weather" }, { word: "ね", meaning: "right?" }], yellow: [{ word: "雨", meaning: "rain" }],
    red: [{ word: "日本語", meaning: "Japanese" }], new: [{ word: "犬", meaning: "dog" }] } });
  assert.deepEqual(got.map(w => w.word), ["日本語", "天気", "雨"]);
  assert.deepEqual(got[1], { word: "天気", colour: "green", meaning: "weather" });
  assert.deepEqual(practice.known(null), []);
});

test("the card's words carry no dashes", () => {
  const all = JSON.stringify(practice.WORDS);
  assert.ok(!/[\u2013\u2014]/.test(all));
});

test("a header with no room left still shows one pip, never the whole session", () => {
  assert.equal(practice.pips(Array(12).fill("right"), null, true, 0).pips.length, 1);
});

test("a practice word of two kana is not underlined inside longer words", () => {
  const got = practice.known({ words: { green: [{ word: "いい", meaning: "good" }, { word: "ありがとう", meaning: "thanks" }] } });
  assert.deepEqual(got.map(w => w.word), ["ありがとう"]);
});

test("a drawing of the hub is only used on the text it was made of", () => {
  const paint = { ruby: [["水", "みず"]], marks: [[0, 1, "new"]] };
  assert.deepEqual(practice.painted(paint, "水", "水", false), paint);
  assert.deepEqual(practice.painted(paint, "水", "水", true), { ruby: [], marks: [[0, 1, "new"]] });
  assert.equal(practice.painted(paint, "水", "お水", false), null);
  assert.equal(practice.painted(null, "水", "水", false), null);
  assert.equal(practice.painted(paint, "", "", false), null);
});

test("a new word shows two examples, one he has met shows one, the rest once it is opened", () => {
  const examples = [{ sentence: "水をください" }, { sentence: "水はいりません" }, { sentence: "水が好きです" }, { sentence: "" }];
  const card = { word: "水", new: true, tip: "me zoo", examples };
  const fresh = practice.lesson({ card }, "水", false);
  assert.deepEqual([fresh.taught, fresh.apart, fresh.tip, fresh.examples.length, fresh.more], [true, false, "me zoo", 2, 1]);
  const met = practice.lesson({ card: { ...card, new: false } }, "水を飲みます", false);
  assert.deepEqual([met.taught, met.apart, met.examples.length, met.more], [false, true, 1, 2]);
  assert.equal(practice.lesson({ card: { ...card, new: false } }, "水", true).examples.length, 3);
  for (const was of [null, {}, { card: null }, { card: { word: "" } }])
    assert.equal(practice.lesson(was, "水", false), null);
});
