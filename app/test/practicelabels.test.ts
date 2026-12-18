import { expect, test } from "bun:test";

import { askAbout, askLabel, roomTitle, targetLabel } from "../src/practiceLabels";

const spanish = { code: "es", name: "Spanish", pitchStandard: null, readingAid: "" };
const japanese = { code: "ja", name: "Japanese", pitchStandard: "Tokyo", readingAid: "furigana" };

test("the labels name the profile's language, and read as today for a hub that does not say", () => {
  expect([roomTitle(spanish), askLabel("say", spanish), askLabel("reply", spanish), askAbout(spanish), targetLabel(spanish)]).toEqual(["Spanish", "Say in Spanish", "Answer in Spanish", "Ask about Spanish", "Target"]);
  expect([roomTitle(null), askLabel("say", null), askAbout(null), targetLabel(null)]).toEqual(["Japanese", "Say in Japanese", "Ask about Japanese", "Tokyo target"]);
  expect(targetLabel(japanese)).toBe("Tokyo target");
  expect(askLabel("mean", spanish)).toBe("What does this mean?");
});
