import { describe, expect, test } from "bun:test";

import { bigSize, changed, exchanges, firstColour, pips, readPractice, readWords, shares, sideKeyOf, stepsSpell, verdictOf, withLive } from "../src/practice";
import { segments } from "../src/furigana";
import { beats, fit, runs, steps } from "../src/tone";
import { FakeCoach } from "./fakehub";

describe("reading the session", () => {
  test("a question about a word shows the word, one to say in Japanese shows the English", () => {
    const coach = new FakeCoach();
    coach.take("start", "");
    expect(readPractice(coach.view())?.session?.open).toEqual({
      id: "q0", ask: "mean", big: "天気", small: "", question: "A red one. 天気. Do you know what that means?", reading: "てんき", colour: "red", word: "",
      pitch: [{ moras: [["て", 1], ["ん", 0], ["き", 0]], drop: false }],
    });
    coach.take("answer", "weather");
    const now = readPractice(coach.view())?.session;
    expect(now?.open).toEqual({ id: "q1", ask: "say", big: "water, please", small: "", question: "A yellow one. How do you say water, please?", reading: "", colour: "yellow", word: "", pitch: null });
    expect(now?.was).toEqual({ line: "天気", meaning: "weather", right: true, before: "red", colour: "yellow", word: "", pitch: null });
    expect(now?.results).toEqual(["right"]);
    expect(now?.size).toBe(10);
    expect(now?.right).toBe(1);
  });

  test("the last result shows once it is over, and an answer that is no session reads as none", () => {
    const coach = new FakeCoach();
    coach.take("start", "");
    coach.take("answer", "a bus");
    coach.take("stop", "");
    const after = readPractice(coach.view());
    expect(after).toMatchObject({ on: false, session: null, last: { right: 0, missed: 1, moved: [] } });
    expect(after?.language).toEqual({ code: "ja", name: "Japanese", pitchStandard: "Tokyo", readingAid: "furigana" });
    expect(readPractice(null)).toBeNull();
    expect(readPractice({ on: true, session: { id: 2, status: "paused", item: { kind: "else" }, lines: "bad" } })?.session).toEqual({ id: 2, asking: false, right: 0, missed: 0, size: null, results: [], open: null, was: null, tone: null, lines: [] });
  });

  test("a line to say in Japanese never carries its word or its pitch while it is open, and has the pitch after", () => {
    const coach = new FakeCoach();
    coach.take("start", "");
    coach.take("answer", "weather");
    const view = coach.view();
    Object.assign(view.session!.item, { word: "水", pitch: [{ moras: [["み", 0]], drop: false }] });
    expect(readPractice(view)?.session?.open).toMatchObject({ word: "", pitch: null });
    coach.take("answer", "水をください");
    const now = readPractice(coach.view())?.session;
    expect(now?.was?.pitch?.[0].moras.map(([kana]) => kana).join("")).toBe("みずをください");
    expect(now?.open).toMatchObject({ word: "買う", colour: "green" });
  });

  test("the language an answer is expected in is passed on, and left out where the hub does not say", () => {
    const item = { id: "a", kind: "say", meaning: "dog", hear: "ja-JP" };
    const open = (more: object) => readPractice({ on: true, session: { id: 1, status: "asking", item: { ...item, ...more } } })?.session?.open;
    expect(open({})?.hear).toBe("ja-JP");
    expect(open({ hear: undefined })).not.toHaveProperty("hear");
  });

  test("a hub that sends no colour or a broken pitch shows neither", () => {
    const item = { id: "a", kind: "mean", line: "犬", colour: "blue", pitch: [{ moras: [] }] };
    expect(readPractice({ on: true, session: { id: 1, status: "asking", item } })?.session?.open).toEqual({ id: "a", ask: "mean", big: "犬", small: "", question: "", reading: "", colour: null, word: "", pitch: null });
  });
});

test("his answer stands with what came back on it, newest on top", () => {
  const coach = new FakeCoach();
  coach.take("start", "");
  coach.take("answer", "weather");
  coach.take("answer", "hint please");
  const said = exchanges(readPractice(coach.view())!.session!.lines);
  expect(said.map((x) => [x.mine, x.verdict])).toEqual([["hint please", "hint"], ["weather", "right"], ["", ""]]);
  expect(said[1].his).toContain("Just so.");
});

test("a word stands larger than a sentence", () => {
  expect(bigSize("天気")).toBeGreaterThan(bigSize("すみません、駅はどこですか"));
});

test("his words come by colour, with a reading for the kanji only", () => {
  const words = readWords(new FakeCoach().words());
  expect(words?.need).toBe(3);
  expect(words?.by.green.map((w) => [w.word, w.ruby])).toEqual([["ありがとう", []], ["水", [["水", "みず"]]], ["もちろん", []]]);
  expect(words?.by.red[0]).toEqual({ word: "駅", ruby: [["駅", "えき"]], meaning: "train station", days: 0 });
  expect(words && firstColour(words)).toBe("green");
});

test("a hub without the list reads as none, and an empty colour is skipped when it opens", () => {
  expect(readWords(null)).toBeNull();
  expect(readWords({ on: true })).toBeNull();
  const words = readWords({ green_days: 3, words: { yellow: [{ word: "水", reading: "みず", meaning: "water", days: 2 }, { meaning: "nothing" }], red: "bad" } });
  expect(words?.by).toEqual({ green: [], yellow: [{ word: "水", ruby: null, meaning: "water", days: 2 }], red: [], new: [] });
  expect(words && firstColour(words)).toBe("yellow");
});

test("the answer he is saying is a row until the hub has it, and then the same row", () => {
  const said = [{ id: 1, mine: false, text: "How do you say water, please?", verdict: "" }];
  const live = { id: "ears-1", text: "水を" };
  expect(exchanges(withLive(said, live))[0]).toEqual({ key: "ears-1", mine: "水を", verdict: "", his: "" });
  const stored = [...said, { id: 2, mine: true, text: "水をください", verdict: "right", clientId: "ears-1" }];
  expect(withLive(stored, live)).toBe(stored);
  expect(exchanges(stored)[0].key).toBe("ears-1");
});

test("the wide side pane redraws as the answer grows, gets its verdict and its reply, and when the voice changes", () => {
  const ask = { id: 1, mine: false, text: "How do you say water, please?", verdict: "" };
  const score = { right: 0, missed: 0 };
  const idle = { key: null, failed: false };
  const keyOf = (said: Parameters<typeof exchanges>[0], live: { id: string; text: string } | null) => sideKeyOf(exchanges(withLive(said, live)), score, idle);
  const first = keyOf([ask], { id: "ears-1", text: "水" });
  const grown = keyOf([ask], { id: "ears-1", text: "水を" });
  const judged = keyOf([ask, { id: 2, mine: true, text: "水を", verdict: "right", clientId: "ears-1" }], null);
  const answered = keyOf([ask, { id: 2, mine: true, text: "水を", verdict: "right", clientId: "ears-1" }, { id: 3, mine: false, text: "Good.", verdict: "" }], null);
  const voiced = keyOf([ask, { id: 2, mine: true, text: "水を", verdict: "right", clientId: "ears-1" }, { id: 3, mine: false, text: "Good.", verdict: "", persona: "milim" }], null);
  expect(new Set([first, grown, judged, answered, voiced]).size).toBe(5);
  expect(keyOf([ask], { id: "ears-1", text: "水" })).toBe(first);
  expect(sideKeyOf([], { right: 1, missed: 0 }, idle)).not.toBe(sideKeyOf([], score, idle));
  expect(sideKeyOf([], score, { key: "x", failed: false })).not.toBe(sideKeyOf([], score, idle));
});

test("a word is drawn with nothing over its kana", () => {
  const drawn = (word: string) => {
    const found = Object.values(readWords(new FakeCoach().words())!.by).flat().find((w) => w.word === word)!;
    return segments(found.word, found.ruby!).pieces;
  };
  expect(drawn("ちょっと待って")).toEqual([{ text: "ちょっと" }, { base: "待", ruby: "ま" }, { text: "って" }]);
  expect(drawn("行きましょう")).toEqual([{ base: "行", ruby: "い" }, { text: "きましょう" }]);
  expect(drawn("お疲れ様")).toEqual([{ text: "お" }, { base: "疲", ruby: "つか" }, { text: "れ" }, { base: "様", ruby: "さま" }]);
  expect(drawn("天気")).toEqual([{ base: "天気", ruby: "てんき" }]);
  expect(drawn("ありがとう")).toEqual([{ text: "ありがとう" }]);
});

describe("how he said a line", () => {
  const at = (index: number) => {
    const coach = new FakeCoach();
    coach.take("start", "");
    coach.at = index;
    return readPractice(coach.view())?.session;
  };

  test("a line to say again comes with his voice over its steps and the morae that went wrong", () => {
    const tone = at(6)?.tone;
    expect([tone?.kind, tone?.result, tone?.phrases[0].off]).toEqual(["fall", "", [2, 3]]);
    expect(tone?.phrases[0].his).toHaveLength(4);
    expect(tone?.before).toEqual([]);
  });

  test("a second try has the first one behind it", () => {
    const tone = at(7)?.tone;
    expect([tone?.result, tone?.before[0].length, tone?.phrases[0].off]).toEqual(["better", 4, []]);
  });

  test("a hub without it, or with a broken one, draws nothing", () => {
    expect(at(0)?.tone).toBeNull();
    const item = { id: "a", kind: "mean", line: "犬", tone: { phrases: [{ moras: [["い", 0], ["ぬ", 1]], his: [null, [[0.5, "x"], [0.5, 1]]], off: [1, 9, "a"] }] } };
    const tone = readPractice({ on: true, session: { id: 1, status: "asking", item } })?.session?.tone;
    expect(tone?.phrases[0]).toEqual({ moras: [["い", 0], ["ぬ", 1]], drop: false, his: [[], [[0.5, 1]]], held: [0, 0], off: [1] });
  });

  test("a mora without voice breaks the line, and the step down behind a word is drawn", () => {
    expect(runs([[[0.5, 0]], [], [[0.2, 1], [0.8, 1]]])).toEqual([[[0.5, 0]], [[2.2, 1], [2.8, 1]]]);
    expect(steps({ moras: [["い", 0], ["ぬ", 1]], drop: true })).toEqual([[0, 0], [1, 0], [1, 1], [2, 1], [2, 0], [2.5, 0]]);
  });

  test("a whole sentence goes on rows before its morae get narrow, and no kana is wider than its mora", () => {
    const phrase = (kana: string[]) => ({ moras: kana.map((one): [string, 0 | 1] => [one, 1]), drop: false });
    const short = fit([phrase(["い", "ぬ"])], 300, 18);
    expect(short).toEqual({ each: 64, kana: 20 });
    const whole = fit([phrase(["あ", "し", "た", "は"]), phrase(["きょ", "う", "と", "に"]), phrase(["い", "き", "ま", "す", "か"])], 300, 18);
    expect(whole).toEqual({ each: 34, kana: 16 });
    const long = fit([phrase(Array(15).fill("か"))], 300, 18);
    expect(long.each * 15).toBeLessThan(300);
    expect(long.kana).toBeLessThan(long.each);
  });

  test("how long each was held shows only when the length was off", () => {
    const phrase = { moras: [["ひ", 0], ["こ", 1], ["う", 0]] as [string, 0 | 1][], drop: false, his: [], held: [0.1, 0.1, 0.03], off: [2] };
    expect(beats("fall", phrase)).toEqual([]);
    expect(beats("short", phrase).map((share) => Math.round(share * 100))).toEqual([67, 67, 20]);
  });

  test("the words he last said wrong are listed, the newest first", () => {
    expect(readWords(new FakeCoach().words())?.off).toEqual([{ word: "友達", kind: "fall" }, { word: "先生", kind: "early" }]);
    expect(readWords({ words: {} })?.off).toEqual([]);
  });
});

describe("the upgrade's fields", () => {
  test("a hub without the new fields reads as before: no size, no results, no language, no colour it came from", () => {
    const now = readPractice({ on: true, session: { id: 1, status: "asking", item: { id: "a", kind: "mean", line: "犬" }, was: { line: "猫", meaning: "cat", right: true, colour: "yellow" } }, last: null });
    expect(now?.language).toBeNull();
    expect(now?.session).toMatchObject({ size: null, results: [] });
    expect(now?.session?.was?.before).toBeNull();
    expect(now?.session?.was && changed(now.session.was)).toBeNull();
    expect(readPractice({ on: false, session: null, last: { right: 2, missed: 1 } })?.last).toEqual({ right: 2, missed: 1, at: 0, seconds: 0, moved: [] });
  });

  test("a session ends with when, how long and every word that moved, and a move to the same colour is no move", () => {
    const last = readPractice({ on: false, session: null, last: { right: 7, missed: 3, at: 1700000000, seconds: 450, moved: [
      { word: "天気", reading: "てんき", meaning: "weather", from: "red", to: "yellow" },
      { word: "本", reading: "ほん", meaning: "book", from: "green", to: "green" },
      { word: "犬", from: "blue", to: "red" },
    ] } })?.last;
    expect(last).toEqual({ right: 7, missed: 3, at: 1700000000, seconds: 450, moved: [{ word: "天気", reading: "てんき", meaning: "weather", from: "red", to: "yellow" }] });
  });

  test("the fake coach ends with a recap of the words that moved", () => {
    const coach = new FakeCoach();
    coach.take("start", "");
    coach.take("answer", "weather");
    coach.take("stop", "");
    expect(readPractice(coach.view())?.last?.moved).toEqual([{ word: "天気", reading: "てんき", meaning: "weather", from: "red", to: "yellow" }]);
  });

  test("the pips are how each question went, the open one, and those still to come", () => {
    expect(pips({ results: ["right", "help", "missed"], size: 6, open: {} as never })).toEqual(["right", "help", "missed", "now", "later", "later"]);
    expect(pips({ results: ["right"], size: null, open: {} as never })).toEqual(["right", "now"]);
    expect(pips({ results: ["right", "right"], size: 2, open: null })).toEqual(["right", "right"]);
    expect(pips({ results: ["right", "right", "right"], size: 2, open: {} as never })).toEqual(["right", "right", "right", "now"]);
  });

  test("a hint answered right counts as with help", () => {
    const coach = new FakeCoach();
    coach.take("start", "");
    coach.take("answer", "hint please");
    coach.take("answer", "weather");
    coach.take("answer", "no idea");
    expect(readPractice(coach.view())?.session?.results).toEqual(["help", "missed"]);
  });

  test("the rule beside an answer: green right, yellow with help, red not right, none for what is no answer", () => {
    expect(["right", "hint", "close", "give up", "give_up", "wrong", "silence", ""].map(verdictOf)).toEqual(["right", "help", "help", "missed", "missed", "missed", null, null]);
  });

  test("a colour change shows only when the colour moved", () => {
    expect(changed({ before: "red", colour: "yellow" })).toEqual({ from: "red", to: "yellow" });
    expect(changed({ before: "yellow", colour: "yellow" })).toBeNull();
    expect(changed({ before: null, colour: "green" })).toBeNull();
  });

  test("furigana goes when the pitch steps already spell the reading", () => {
    const pitch = [{ moras: [["て", 1], ["ん", 0], ["き", 0]] as [string, 0 | 1][], drop: false }];
    expect(stepsSpell({ reading: "てんき", pitch })).toBe(true);
    expect(stepsSpell({ reading: "てんきです", pitch })).toBe(false);
    expect(stepsSpell({ reading: "", pitch })).toBe(false);
    expect(stepsSpell({ reading: "てんき", pitch: null })).toBe(false);
    expect(stepsSpell({ reading: "きのう、ほんを", pitch: [{ moras: [["き", 0], ["の", 1], ["う", 0]], drop: false }, { moras: [["ほ", 1], ["ん", 0], ["を", 0]], drop: false }] })).toBe(true);
  });
});

test("the word bar gives each colour room by its count, never less than a tap", () => {
  const w = shares([3, 8, 17, 120], 400, 48);
  expect(w.reduce((a, b) => a + b, 0)).toBeCloseTo(400);
  expect(Math.min(...w)).toBeGreaterThanOrEqual(48);
  expect(w[3]).toBeGreaterThan(w[2]);
  expect(shares([0, 0, 0, 0], 400, 48)).toEqual([100, 100, 100, 100]);
  expect(shares([1, 1], 60, 48)).toEqual([30, 30]);
});
