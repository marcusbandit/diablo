import { expect, test } from "bun:test";
import { painted } from "../src/lib/paint";

const cut = (text: string, paint: Parameters<typeof painted>[1]) => painted(text, paint).map((one) => [one.text, one.ruby, one.colour]);

test("every word takes its colour, the kanji with its reading and its ending", () => {
  expect(cut("猫が好きです", { ruby: [["猫", "ねこ"], ["好", "す"]], marks: [[0, 1, "red"], [2, 6, "green"]] })).toEqual([
    ["猫", "ねこ", "red"],
    ["が", "", ""],
    ["好", "す", "green"],
    ["きです", "", "green"],
  ]);
});

test("a word that starts inside a kanji compound colours it", () => {
  expect(cut("今日中に", { ruby: [["今日中", "きょうじゅう"]], marks: [[2, 3, "new"]] })).toEqual([["今日中", "きょうじゅう", "new"], ["に", "", ""]]);
});

test("a text of a hub that paints nothing is left alone", () => {
  expect(cut("猫です", null)).toEqual([["猫です", "", ""]]);
  expect(cut("猫です", { ruby: [["犬", "いぬ"]], marks: [] })).toEqual([["猫です", "", ""]]);
  expect(cut("", undefined)).toEqual([]);
});
