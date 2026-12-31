// The furigana logic in presence/furigana.js, run in node: `node --test tests/presence/furigana.test.mjs`.
import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const source = readFileSync(new URL("../../presence/furigana.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const furi = new Function(`${source}; return { isKanji, hasKanji, segments, plan, take, spans, layout, joined };`)();

const flat = units => units.map(u => u.pieces.map(p => p.ruby ? `${p.text}(${p.ruby})` : p.text).join(""));

test("kanji are told from kana, Latin and punctuation", () => {
    assert.ok(furi.isKanji("天"));
    assert.ok(furi.isKanji("々"));
    assert.ok(!furi.isKanji("て"));
    assert.ok(!furi.isKanji("カ"));
    assert.ok(!furi.isKanji("。"));
    assert.ok(!furi.isKanji("a"));
    assert.ok(furi.hasKanji("Lights off, 電気"));
    assert.ok(!furi.hasKanji("ありがとう"));
    assert.ok(!furi.hasKanji("Lights off"));
});

test("pairs become ruby pieces where their bases stand", () => {
    const got = furi.segments("今日はいい天気ですね", [["今日", "きょう"], ["天気", "てんき"]], 0);
    assert.deepEqual(got.pieces, [{ base: "今日", ruby: "きょう" }, { text: "はいい" }, { base: "天気", ruby: "てんき" }, { text: "ですね" }]);
    assert.equal(got.cursor, 2);
});

test("a whole word base with kana in it is used where it starts", () => {
    const got = furi.segments("お疲れ様です", [["お疲れ様", "おつかれさま"]], 0);
    assert.deepEqual(got.pieces, [{ base: "お疲れ様", ruby: "おつかれさま" }, { text: "です" }]);
});

test("a kanji whose pair is further on skips the pairs it passes", () => {
    const got = furi.segments("天気", [["今日", "きょう"], ["天気", "てんき"]], 0);
    assert.deepEqual(got.pieces, [{ base: "天気", ruby: "てんき" }]);
    assert.equal(got.cursor, 2);
});

test("a kanji with no pair stays plain", () => {
    const got = furi.segments("東 and 西", [["西", "にし"]], 0);
    assert.deepEqual(got.pieces, [{ text: "東 and " }, { base: "西", ruby: "にし" }]);
});

test("the cursor carries from one piece of a message to the next", () => {
    const pairs = [["食", "た"], ["食", "しょく"]];
    const first = furi.segments("食べた", pairs, 0);
    const second = furi.segments("食事", pairs, first.cursor);
    assert.deepEqual(first.pieces[0], { base: "食", ruby: "た" });
    assert.deepEqual(second.pieces[0], { base: "食", ruby: "しょく" });
});

test("only texts with kanji, each once, are asked for, forty at a time", () => {
    const got = furi.plan(["天気", "天気", "hello", "ありがとう", "雨", "雪"], { "雨": [] }, { "雪": true });
    assert.deepEqual(got.send, ["天気"]);
    const many = Array.from({ length: 45 }, (_, i) => `漢${i}`);
    const big = furi.plan(many, {}, {});
    assert.equal(big.send.length, 40);
    assert.equal(big.rest.length, 5);
    assert.deepEqual(furi.plan(["字".repeat(8001)], {}, {}).skip.length, 1);
});

test("an answer keeps its readings, a hub without a reader or too old gets left alone", () => {
    const ok = furi.take(["天気", "雨"], 200, { ok: true, ruby: [[["天気", "てんき"]], [["雨", ""], "bad"]] });
    assert.deepEqual(ok.readings, { "天気": [["天気", "てんき"]], "雨": [] });
    assert.equal(ok.quietMs, 0);
    const none = furi.take(["天気"], 200, { ok: false, ruby: [[]] });
    assert.deepEqual(none.readings, {});
    assert.ok(none.quietMs > 60000);
    const old = furi.take(["天気"], 404, null);
    assert.deepEqual(old.readings, {});
    const down = furi.take(["天気"], 0, null);
    assert.deepEqual(down.readings, {});
    assert.ok(down.quietMs > 0);
});

test("Japanese wraps per character, a ruby base whole, with closing punctuation held to it", () => {
    const [units] = furi.layout("今日はいい天気ですね。", [["今日", "きょう"], ["天気", "てんき"]], false);
    assert.deepEqual(flat(units), ["今日(きょう)", "は", "い", "い", "天気(てんき)", "で", "す", "ね。"]);
});

test("Latin wraps per word, the space kept with the word before it", () => {
    const [units] = furi.layout("Good 天気, sir.", [["天気", "てんき"]], false);
    assert.deepEqual(flat(units), ["Good ", "天気(てんき), ", "sir."]);
    assert.deepEqual(units.map(u => u.word), [0, 1, 2]);
});

test("an opening bracket stays with what follows it", () => {
    const [units] = furi.layout("「大丈夫」", [["大丈夫", "だいじょうぶ"]], false);
    assert.deepEqual(flat(units), ["「大丈夫(だいじょうぶ)」"]);
});

test("each line of a plain text is its own paragraph and pairs run on across them", () => {
    const rows = furi.layout("今日\n天気", [["今日", "きょう"], ["天気", "てんき"]], false);
    assert.deepEqual(rows.map(flat), [["今日(きょう)"], ["天気(てんき)"]]);
});

test("Markdown keeps bold, links and lists, with ruby inside them", () => {
    const rows = furi.layout("**今日**は [天気](https://example.com)\n\n- 雨です", [["今日", "きょう"], ["天気", "てんき"], ["雨", "あめ"]], true);
    assert.equal(rows.length, 3);
    assert.deepEqual(rows[0][0].pieces[0], { text: "今日", ruby: "きょう", open: false, bold: true, italic: false, code: false, link: "", hit: -1, ink: "" });
    assert.equal(rows[0].find(u => u.pieces[0].ruby === "てんき").pieces[0].link, "https://example.com");
    assert.deepEqual(rows[1], []);
    assert.deepEqual(flat(rows[2]), ["• ", "雨(あめ)", "で", "す"]);
});

test("soft line breaks in Markdown join into one paragraph", () => {
    assert.deepEqual(furi.spans("one\ntwo\n\nthree", true).map(p => p.map(s => s.text).join("")), ["one two", "", "three"]);
});

test("a reading may reach over plain text on both sides, never over another reading or past the edge", () => {
    const [units] = furi.layout("の勉強、今日天気", [["勉強", "べんきょう"], ["今日", "きょう"], ["天気", "てんき"]], false);
    const open = units.flatMap(u => u.pieces).filter(p => p.ruby).map(p => [p.text, p.open]);
    assert.deepEqual(open, [["勉強", true], ["今日", false], ["天気", false]]);
});

test("the mark counts the parts of a line that has no spaces", () => {
    const parts = ["Try ", "川で", "泳ぐと、", "楽しい。"];
    const [units] = furi.layout(parts.join(""), [["川", "かわ"], ["泳", "およ"], ["楽", "たの"]], false, parts);
    const said = [0, 1, 2, 3].map(word => units.filter(u => u.word === word).flatMap(u => u.pieces.map(p => p.text)).join(""));
    assert.deepEqual(said, parts);
    assert.equal(units.find(u => u.pieces[0].text === "泳").pieces[0].ruby, "およ");
});

test("a line kept whole breaks only between its words", () => {
  const parts = ["京都は", "明日", "雨が", "降ります"];
  const pairs = [["京都", "きょうと"], ["明日", "あした"], ["雨", "あめ"], ["降", "ふ"]];
  assert.deepEqual(flat(furi.layout("京都は明日雨が降ります", pairs, false, parts, true)[0]),
    ["京都(きょうと)は", "明日(あした)", "雨(あめ)が", "降(ふ)ります"]);
  assert.equal(furi.layout("京都は明日雨が降ります", pairs, false, parts, false)[0].length, 9);
});

test("without readings the words are joined inside, so the plain text breaks only between them", () => {
  assert.equal(furi.joined("雨が降る", ["雨が", "降る"]), "雨\u2060が降\u2060る");
  assert.equal(furi.joined("雨が降る", ["雨が", "降"]), "雨が降る");
  assert.equal(furi.joined("雨が降る", []), "雨が降る");
});

test("his practice words are marked where they stand and held together", () => {
  const known = [{ word: "日本語", colour: "red" }, { word: "天気", colour: "green" }, { word: "雨", colour: "yellow" }];
  const units = furi.layout("天気は雨。日本語と雨", [["天気", "てんき"], ["雨", "あめ"], ["日本語", "にほんご"]], false, null, false, known)[0];
  const hits = units.flatMap(u => u.pieces.filter(p => p.hit >= 0).map(p => [p.text, p.hit]));
  assert.deepEqual(hits, [["天気", 1], ["雨", 2], ["日本語", 0], ["雨", 2]]);
  const plain = furi.layout("いい天気", [["天", "てん"], ["気", "き"]], false, null, false, known)[0];
  assert.deepEqual(flat(plain), ["い", "い", "天(てん)気(き)"]);
  assert.ok(plain[2].pieces.every(p => p.hit === 1));
  assert.ok(furi.layout("天気", [["天気", "てんき"]], false, null, false, null)[0][0].pieces.every(p => p.hit === -1));
});


test("every word takes the colour the hub gave it, kanji, reading and ending alike", () => {
  const inks = (text, pairs, marks, markdown) => furi.layout(text, pairs, markdown, null, false, null, marks).flat()
    .flatMap(u => u.pieces).filter(p => p.ink).map(p => [p.text, p.ruby, p.ink]);
  assert.deepEqual(inks("猫が好きです", [["猫", "ねこ"], ["好", "す"]], [[0, 1, "red"], [2, 6, "green"]]),
    [["猫", "ねこ", "red"], ["好", "す", "green"], ["き", "", "green"], ["で", "", "green"], ["す", "", "green"]]);
  assert.deepEqual(inks("今日中に", [["今日中", "きょうじゅう"]], [[2, 3, "new"]]), [["今日中", "きょうじゅう", "new"]]);
  assert.deepEqual(inks("Say it.\n水 now", [["水", "みず"]], [[8, 9, "yellow"]]), [["水", "みず", "yellow"]]);
  assert.deepEqual(inks("😀猫", [["猫", "ねこ"]], [[2, 3, "new"]]), [["猫", "ねこ", "new"]]);
  assert.deepEqual(inks("**猫**", [["猫", "ねこ"]], [[2, 3, "new"]], true), []);
  assert.deepEqual(inks("猫", [["猫", "ねこ"]], undefined), []);
});
