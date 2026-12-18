import { expect, test } from "bun:test";

import { readWords } from "../src/practice";
import { colourMap, colourOfCut, glanceOf } from "../src/practiceWords";
import { FakeCoach } from "./fakehub";

test("a word met in chat takes its learned colour by surface or dictionary form, and a new word none", () => {
  const map = colourMap(readWords(new FakeCoach().words()));
  expect(colourOfCut(map, { surface: "天気", lemma: "天気" })).toBe("yellow");
  expect(colourOfCut(map, { surface: "駅", lemma: "駅" })).toBe("red");
  expect(colourOfCut(map, { surface: "安くない", lemma: "安い" })).toBe("yellow");
  expect(colourOfCut(map, { surface: "犬", lemma: "犬" })).toBe("red");
  expect(colourOfCut(map, { surface: "猫", lemma: "猫" })).toBeNull();
  expect(colourMap(null).size).toBe(0);
});

test("the drawer's glance counts red and yellow, and says nothing when there are none", () => {
  expect(glanceOf(readWords(new FakeCoach().words()))).toEqual({ red: 17, yellow: 8 });
  expect(glanceOf(null)).toBeNull();
  expect(glanceOf({ need: 3, off: [], by: { green: [{ word: "水", ruby: null, meaning: "water", days: 3 }], yellow: [], red: [], new: [] } })).toBeNull();
});
