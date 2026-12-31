import { afterEach, describe, expect, test } from "bun:test";

import { Hub } from "../src/engine/hub";
import { segments } from "../src/furigana";
import { type Cut, readDetail, splitPieces, untaught } from "../src/lookup";
import { inked, joined, readPaint, rubySpells } from "../src/paint";
import { exchanges, readExamples, readPractice, recording, sideKeyOf } from "../src/practice";
import { FakeCoach, FakeHub } from "./fakehub";

const session = (name: string) => {
  const coach = new FakeCoach();
  coach.show(name);
  return readPractice(coach.view())!.session!;
};
/** Each stretch of a text with its colour, a reading as base[reading]. */
const drawn = (text: string, raw: unknown) => {
  const paint = readPaint(raw, text)!;
  return inked(segments(text, paint.ruby).pieces, paint.marks).map((p) => ["base" in p ? `${p.base}[${p.ruby}]` : p.text, p.colour ?? null]);
};

describe("the colours of a text", () => {
  test("kanji, their reading and the kana of a word take its colour, a particle none", () => {
    expect(drawn("友達とお茶を飲みました", { ruby: [["友達", "ともだち"], ["茶", "ちゃ"], ["飲", "の"]], marks: [[0, 2, "green"], [3, 5, "new"], [6, 11, "red"]] })).toEqual([
      ["友達[ともだち]", "green"], ["と", null], ["お", "new"], ["茶[ちゃ]", "new"], ["を", null], ["飲[の]", "red"], ["みました", "red"],
    ]);
  });

  test("a mark that starts inside the kanji under one reading colours those kanji, and the reading with them", () => {
    const text = "毎朝水を";
    const [first] = inked(segments(text, [["毎朝水", "まいあさみず"]]).pieces, [{ at: 2, end: 3, colour: "red" }]);
    expect(first).toEqual({ base: "毎朝水", ruby: "まいあさみず", colour: "red", runs: [{ text: "毎朝" }, { text: "水", colour: "red" }] });
    const [shared] = inked(segments(text, [["毎朝水", "まいあさみず"]]).pieces, [{ at: 0, end: 2, colour: "green" }, { at: 2, end: 3, colour: "red" }]);
    expect(shared).toEqual({ base: "毎朝水", ruby: "まいあさみず", runs: [{ text: "毎朝", colour: "green" }, { text: "水", colour: "red" }] });
  });

  test("a mark that goes on past the kanji it starts in keeps its colour in the kana after", () => {
    expect(inked(segments("大飲みます", [["大飲", "おおの"]]).pieces, [{ at: 1, end: 5, colour: "yellow" }])).toEqual([
      { base: "大飲", ruby: "おおの", colour: "yellow", runs: [{ text: "大" }, { text: "飲", colour: "yellow" }] },
      { text: "みます", colour: "yellow" },
    ]);
  });

  test("places count code units, so a character outside the basic plane does not shift the colours", () => {
    expect(drawn("🍵 水", { ruby: [["水", "みず"]], marks: [[3, 4, "red"]] })).toEqual([["🍵 ", null], ["水[みず]", "red"]]);
  });

  test("the colours stay on their words when the text is cut into words to tap", () => {
    const text = "水が飲みたい";
    const pieces = inked(segments(text, [["水", "みず"], ["飲", "の"]]).pieces, [{ at: 0, end: 1, colour: "new" }, { at: 2, end: 6, colour: "green" }]);
    const cut = (at: number, end: number): Cut => ({ at, end, surface: text.slice(at, end), lemma: text.slice(at, end), reading: "", kind: "word" });
    expect(splitPieces(pieces, [cut(0, 1), cut(2, 4), cut(4, 6)]).map((g) => g.pieces)).toEqual([
      [{ base: "水", ruby: "みず", colour: "new" }], [{ text: "が" }], [{ base: "飲", ruby: "の", colour: "green" }, { text: "み", colour: "green" }], [{ text: "たい", colour: "green" }],
    ]);
  });

  test("marks that do not fit the text, overlap or name no colour are dropped", () => {
    expect(readPaint({ ruby: "x", marks: [[0, 2, "blue"], [1, 2, "red"], [1, 3, "green"], [3, 3, "red"], [2.5, 3, "red"], [2, 99, "red"], "x", [2, 3, "new"]] }, "天気だ")).toEqual({
      ruby: [], marks: [{ at: 1, end: 2, colour: "red" }, { at: 2, end: 3, colour: "new" }],
    });
    expect(readPaint(undefined, "水")).toBeUndefined();
    expect(readPaint(null, "水")).toBeNull();
    expect(readPaint({ ruby: [], marks: [] }, "")).toBeNull();
  });

  test("a reading its furigana spells is not said twice", () => {
    const paint = readPaint({ ruby: [["茶", "ちゃ"]], marks: [] }, "お茶");
    expect(rubySpells("お茶", paint, "おちゃ")).toBe(true);
    expect(rubySpells("お茶", { ruby: [], marks: [] }, "おちゃ")).toBe(false);
    expect(rubySpells("お茶", undefined, "おちゃ")).toBe(false);
  });

  test("two lines shown as one keep their colours and readings in place", () => {
    const water = { text: "水 means water.", paint: { ruby: [["水", "みず"]] as [string, string][], marks: [{ at: 0, end: 1, colour: "red" as const }] } };
    const both = joined({ text: "Good." }, water);
    expect(both).toEqual({ text: "Good. 水 means water.", paint: { ruby: [["水", "みず"]], marks: [{ at: 6, end: 7, colour: "red" }] } });
    expect(joined({ text: "" }, water)).toEqual(water);
    expect(joined({ text: "a" }, { text: "b" })).toEqual({ text: "a b" });
    expect(joined({ text: "a", paint: null }, { text: "b", paint: null }).paint).toBeNull();
  });
});

describe("a session as the hub paints and teaches it", () => {
  test("a word he just met comes with its lesson", () => {
    const { was, open } = session("new-taught");
    expect(was?.card).toMatchObject({ word: "水", reading: "みず", meaning: "water", colour: "red", first: true, pitch: null, audio: "/v1/coach/say?text=%E6%B0%B4", slow: "/v1/coach/say?text=%E6%B0%B4&slow=1" });
    expect(was?.card?.tip).toContain("me zoo");
    expect(was?.card?.examples.map((x) => x.meaning)).toEqual(["please give me water", "I don't need water", "I want to drink water", "may I drink this water"]);
    expect(was?.card?.tipPaint?.marks).toEqual([{ at: 0, end: 1, colour: "red" }]);
    expect(was?.card?.examples[0].paint?.marks[0]).toEqual({ at: 0, end: 1, colour: "red" });
    expect(open?.paint?.marks).toEqual([{ at: 0, end: 5, colour: "new" }]);
  });

  test("a word he has met before has its examples and is no lesson", () => {
    const { was } = session("after-known");
    expect(was?.card?.first).toBe(false);
    expect(was?.card?.examples).toHaveLength(4);
  });

  test("every colour in what was said lies on Japanese, also where two lines became one", () => {
    const { lines } = session("after-known");
    const said = exchanges([...lines, { id: 99, mine: false, text: "猫", verdict: "", paint: { ruby: [["猫", "ねこ"]], marks: [{ at: 0, end: 1, colour: "red" }] } }]);
    const marked = said.flatMap((x) => (x.hisPaint?.marks ?? []).map((m) => x.his.slice(m.at, m.end)));
    expect(marked).toContain("好きです");
    expect(said[0].his.endsWith("猫") && said[0].hisPaint?.marks.at(-1)?.end).toBe(said[0].his.length);
    for (const word of marked) expect(word).toMatch(/^[ぁ-ヿ一-鿿]+$/);
    const plain = said.map((x) => ({ ...x, hisPaint: null }));
    expect(sideKeyOf(said, null, { key: null, failed: false })).not.toBe(sideKeyOf(plain, null, { key: null, failed: false }));
  });

  test("a hub that sends none of it reads as before", () => {
    const old = readPractice({ on: true, session: { id: 1, status: "asking", item: { id: "a", kind: "mean", line: "犬" }, was: { line: "猫", meaning: "cat", right: true }, lines: [{ id: 1, role: "assistant", text: "猫" }] } })!.session!;
    for (const [at, field] of [[old.open, "paint"], [old.was, "paint"], [old.was, "card"], [old.lines[0], "paint"], [exchanges(old.lines)[0], "hisPaint"]] as const) expect(at).not.toHaveProperty(field);
    const cut: Cut = { at: 0, end: 1, surface: "猫", lemma: "猫", reading: "ねこ", kind: "word" };
    expect(readDetail({ meaning: "cat" }, cut)).not.toHaveProperty("taught");
  });
});

describe("nothing answers the open question", () => {
  test("a word asked for its meaning comes without it, and so does the card before it", () => {
    const { open, was } = session("new-asked");
    expect(open).toMatchObject({ ask: "mean", big: "水", small: "" });
    expect(was).toBeNull();
    expect(JSON.stringify(open)).not.toContain("water");
  });

  test("a word to say in Japanese shows its English and no paint, even where a hub sent the line", () => {
    expect(session("say").open).toMatchObject({ ask: "say", big: "water", reading: "", pitch: null });
    const item = { id: "a", kind: "say", line: "水", meaning: "water", paint: { ruby: [["水", "みず"]], marks: [[0, 1, "red"]] } };
    const open = readPractice({ on: true, session: { id: 1, status: "asking", item } })?.session?.open;
    expect(JSON.stringify(open)).not.toMatch(/水|みず/);
  });

  test("an example without its English stays without it", async () => {
    const examples = readExamples((await Bun.file(`${import.meta.dir}/samples/examples-while-asked.json`).json()).examples);
    expect(examples).toHaveLength(4);
    expect(examples.map((x) => x.meaning)).toEqual(["", "", "", ""]);
  });

  test("a word kept from an earlier look keeps no examples", () => {
    const cut: Cut = { at: 0, end: 1, surface: "水", lemma: "水", reading: "みず", kind: "word" };
    const detail = readDetail({ meaning: "water", examples: [{ sentence: "水をください", meaning: "please give me water" }], audio: "/v1/coach/say?text=a", slow: "" }, cut);
    expect(detail.taught?.examples).toHaveLength(1);
    expect(untaught(detail)).toEqual({ surface: "水", reading: "みず", lemma: "水", meaning: "water", pitch: null });
  });
});

describe("the recordings of words and examples", () => {
  const hubs: FakeHub[] = [];
  afterEach(() => hubs.splice(0).forEach((h) => h.stop()));

  test("a path is asked of the hub as it was given, both speeds", async () => {
    const fake = new FakeHub();
    hubs.push(fake);
    const hub = new Hub(fake.base, "tok-known", fetch);
    const card = session("new-taught").was!.card!;
    for (const path of [card.audio, card.examples[0].slow]) expect((await hub.recording(path)).byteLength).toBeGreaterThan(0);
    expect(fake.clipsAsked).toEqual(["say 水", "say 水をください slow"]);
  });

  test("anything but a path on the hub is no recording, since the token would go with it", () => {
    expect(["@example.com/v1/x", "https://example.com/a.wav", "//example.com/a", "/other", "/v1/a b", "", null, 3].map(recording)).toEqual(Array(8).fill(""));
  });
});
