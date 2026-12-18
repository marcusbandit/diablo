import { afterEach, describe, expect, test } from "bun:test";

import { Hub } from "../src/engine/hub";
import { readCuts, readDetail } from "../src/lookup";
import { encodeWav } from "../src/wav";
import { FakeHub } from "./fakehub";

describe("the hub calls of practice by voice and of the word popup", () => {
  const hubs: FakeHub[] = [];
  afterEach(() => hubs.splice(0).forEach((h) => h.stop()));
  const start = () => {
    const fake = new FakeHub();
    hubs.push(fake);
    return { fake, hub: new Hub(fake.base, "tok-known", fetch) };
  };

  test("starting and answering give back what the coach says, so it can be read aloud", async () => {
    const { hub } = start();
    const began = await hub.startPractice("diablo");
    expect(began.reply).toContain("天気");
    const right = await hub.answerPractice("weather", "q0", "c1", "phone");
    expect(right).toMatchObject({ other: false });
    expect(right.reply).toContain("Just so.");
    const chat = await hub.answerPractice("tokyo", "q1", "c2", "phone");
    expect(chat).toEqual({ other: true, reply: "", persona: null });
  });

  test("an answer he said goes with what heard it and how long that took, a typed one without", async () => {
    const { fake, hub } = start();
    await hub.startPractice("diablo");
    await hub.answerPractice("weather", "q0", "c1", "phone", { by: "local", ended: Date.now() - 900, wordsMs: 820 });
    await hub.answerPractice("weather", "q1", "c2", "phone", null);
    const [, said, typed] = fake.answeredBy as ({ by: string; words_ms: number; sent_ms: number } | null)[];
    expect(said).toMatchObject({ by: "local", words_ms: 820 });
    expect(said!.sent_ms).toBeGreaterThanOrEqual(900);
    expect(said!.sent_ms).toBeLessThan(5000);
    expect(typed).toBeNull();
  });

  test("a spoken answer goes to the hub as a wav for the phone, and comes back as words", async () => {
    const { fake, hub } = start();
    fake.sttSays = "weather";
    const text = await hub.transcribe(encodeWav([new Float32Array(1600).fill(0.1)]));
    expect(text).toBe("weather");
    expect(fake.sttHeard).toEqual([{ bytes: 44 + 3200, caller: "phone" }]);
  });

  test("the coach is played from the hub's speech", async () => {
    const { fake, hub } = start();
    const wav = await hub.speech("A red one.", "milim");
    expect(new Uint8Array(wav).slice(0, 4)).toEqual(new Uint8Array([82, 73, 70, 70]));
    expect(fake.spoken).toEqual(["A red one."]);
  });

  test("words of a text come back for each text, and one word comes back with what is known and what is not", async () => {
    const { fake, hub } = start();
    const text = "天気はいい";
    const found = await hub.japaneseWords([text, "hello"]);
    const cuts = readCuts(found?.[0], text);
    expect(cuts.some((c) => c.kind === "particle" && c.surface === "は")).toBe(true);
    expect(fake.wordsAsked).toEqual([[text, "hello"]]);
    const known = cuts.find((c) => c.surface === "天気")!;
    expect(readDetail(await hub.japaneseWord(known.surface, known.reading, known.lemma), known)).toMatchObject({ meaning: "weather", reading: "てんき", pitch: [{ moras: [["て", 1], ["ん", 0], ["き", 0]], drop: false }] });
    const bare = { at: 0, end: 1, surface: "猫", lemma: "猫", reading: "ねこ", kind: "word" as const };
    expect(readDetail(await hub.japaneseWord("猫", "ねこ", "猫"), bare)).toEqual({ surface: "猫", reading: "ねこ", lemma: "猫", meaning: null, pitch: null, practice: null });
    expect(readDetail(await hub.japaneseWord(known.surface, known.reading, known.lemma), known).practice).toEqual({ colour: "yellow", days: 2, need: 3 });
  });
});

test("the practice hub calls: settings read and change, a word is added, recordings come as wavs", async () => {
  const fake = new FakeHub();
  const hub = new Hub(fake.base, "tok-known", fetch);
  expect(await hub.practiceSettings()).toMatchObject({ level: { value: 2 }, coach: false });
  expect(await hub.setPracticeSettings({ coach: true, length: 0 })).toMatchObject({ coach: true, length: { value: 0 } });
  expect(await hub.addPracticeWord("猫", "ねこ", "cat")).toBe(true);
  expect(fake.coach.added).toEqual([{ word: "猫", reading: "ねこ", meaning: "cat" }]);
  expect((await hub.practiceClip("take", "t1")).byteLength).toBeGreaterThan(0);
  await hub.practiceClip("model", "m1", 2);
  expect(fake.clipsAsked).toEqual(["take t1", "model m1 2"]);
  fake.stop();
});
