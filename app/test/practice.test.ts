import { describe, expect, test } from "bun:test";

import { bigSize, exchanges, firstColour, readPractice, readWords, withLive } from "../src/practice";
import { segments } from "../src/furigana";
import { FakeCoach } from "./fakehub";

describe("reading the session", () => {
  test("a question about a word shows the word, one to say in Japanese shows the English", () => {
    const coach = new FakeCoach();
    coach.take("start", "");
    expect(readPractice(coach.view())?.session?.open).toEqual({ id: "q0", ask: "mean", big: "天気", small: "" });
    coach.take("answer", "weather");
    const now = readPractice(coach.view())?.session;
    expect(now?.open).toEqual({ id: "q1", ask: "say", big: "water, please", small: "" });
    expect(now?.right).toBe(1);
  });

  test("the last result shows once it is over, and an answer that is no session reads as none", () => {
    const coach = new FakeCoach();
    coach.take("start", "");
    coach.take("answer", "a bus");
    coach.take("stop", "");
    expect(readPractice(coach.view())).toEqual({ on: false, session: null, last: { right: 0, missed: 1 } });
    expect(readPractice(null)).toBeNull();
    expect(readPractice({ on: true, session: { id: 2, status: "paused", item: { kind: "else" }, lines: "bad" } })?.session).toEqual({ id: 2, asking: false, right: 0, missed: 0, open: null, lines: [] });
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
