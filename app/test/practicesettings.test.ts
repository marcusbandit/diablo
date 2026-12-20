import { expect, test } from "bun:test";

import { readPracticeSettings, toggleKind, withChange } from "../src/practiceSettings";
import { FakeCoach } from "./fakehub";

test("the practice settings read with their options, and a broken answer reads as safe defaults", () => {
  const s = readPracticeSettings(new FakeCoach().settings)!;
  expect(s.language).toEqual({ value: "ja", options: [{ value: "ja", name: "Japanese" }, { value: "es", name: "Spanish" }] });
  expect(s.level).toMatchObject({ value: 2, max: 5 });
  expect(s.level.samples).toHaveLength(6);
  expect(s.length).toEqual({ value: 10, options: [5, 10, 15, 20, 0] });
  expect(s.kinds.options.map((k) => k.value)).toEqual(["mean", "repeat", "say", "reply"]);
  expect([s.coach, s.mix]).toEqual([false, true]);
  expect(readPracticeSettings(null)).toBeNull();
  expect(readPracticeSettings({ level: { value: 9, max: 5 }, length: { value: -3, options: [5, "x", -1] } })).toMatchObject({ level: { value: 5, max: 5 }, length: { value: 0, options: [5] }, kinds: { value: [], options: [] } });
});

test("a change shows at once, and the hub keeps it", () => {
  const coach = new FakeCoach();
  const s = readPracticeSettings(coach.settings)!;
  expect(withChange(s, { level: 4, coach: true })).toMatchObject({ level: { value: 4 }, coach: true, mix: true });
  expect(readPracticeSettings(coach.setSettings({ length: 0, kinds: ["say"] }))).toMatchObject({ length: { value: 0 }, kinds: { value: ["say"] } });
});

test("question kinds toggle in their own order, and the last one cannot go", () => {
  const order = ["mean", "repeat", "say", "reply"];
  expect(toggleKind(["mean", "say"], "repeat", order)).toEqual(["mean", "repeat", "say"]);
  expect(toggleKind(["mean", "say"], "mean", order)).toEqual(["say"]);
  expect(toggleKind(["say"], "say", order)).toEqual(["say"]);
});
