import { expect, test } from "bun:test";

import { readWords } from "../src/practice";
import { colourMap, colourOfCut, glanceOf, standingOf, wordsLoader } from "../src/practiceWords";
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

test("a word card takes its standing from his list as it is now, not from when the word was first opened", () => {
  const coach = new FakeCoach();
  const words = readWords(coach.words())!;
  expect(standingOf(words, { surface: "天気", lemma: "天気" })).toEqual({ colour: "yellow", days: expect.any(Number), need: words.need });
  expect(standingOf(words, { surface: "安くない", lemma: "安い" })?.colour).toBe("yellow");
  // Practised up to green since: the next card says green.
  const later = { ...words, by: { ...words.by, yellow: words.by.yellow.filter((w) => w.word !== "天気"), green: [...words.by.green, { word: "天気", ruby: null, meaning: "weather", days: 3 }] } };
  expect(standingOf(later, { surface: "天気", lemma: "天気" })).toEqual({ colour: "green", days: 3, need: words.need });
  // Added on another device: the list has it as new, so the card stops offering to add it.
  const added = { ...words, by: { ...words.by, new: [...words.by.new, { word: "猫", ruby: null, meaning: "cat", days: 0 }] } };
  expect(standingOf(words, { surface: "猫", lemma: "猫" })).toBeNull();
  expect(standingOf(added, { surface: "猫", lemma: "猫" })).toEqual({ colour: "new", days: 0, need: words.need });
  expect(standingOf(null, { surface: "天気", lemma: "天気" })).toBeNull();
});

test("a word load that fails is tried again, and a reconnect reads the list afresh", async () => {
  const answers: unknown[] = [null, new FakeCoach().words(), new FakeCoach().words()];
  let asked = 0;
  const got: unknown[] = [];
  const loader = wordsLoader(async () => answers[asked++], (w) => got.push(w));
  const settle = () => new Promise((r) => setTimeout(r, 0));
  loader.load("3");
  await settle();
  expect(got).toHaveLength(0);
  loader.load("3");
  await settle();
  expect([asked, got.length]).toEqual([2, 1]);
  loader.load("3");
  await settle();
  expect(asked).toBe(2);
  loader.forget();
  loader.load("3");
  await settle();
  expect([asked, got.length]).toEqual([3, 2]);
  const failing = wordsLoader(() => Promise.reject(new Error("down")), () => {});
  failing.load("1");
  await settle();
  failing.load("1");
});
