import { describe, expect, test } from "bun:test";

import { type Cut, Cuts, hasJapanese, place, Popup, readCuts, readDetail, splitPieces } from "../src/lookup";
import { segments } from "../src/furigana";
import { ownsField } from "../src/pages";
import { fakeWords } from "./fakehub";

const text = "昨日本を買いました";
const cut = (at: number, end: number, kind = "word") => ({ at, end, surface: text.slice(at, end), lemma: text.slice(at, end), reading: "", kind });

describe("reading the words the hub cut", () => {
  test("words that fit the text and follow each other are kept", () => {
    const out = readCuts([cut(0, 3), cut(3, 4, "particle"), cut(4, 9)], text);
    expect(out.map((c) => [c.surface, c.kind])).toEqual([["昨日本", "word"], ["を", "particle"], ["買いました", "word"]]);
  });

  test("a word that is out of place, overlaps, or does not match the text is dropped", () => {
    const wrong = { ...cut(0, 2), surface: "雨雨" };
    const out = readCuts([wrong, cut(3, 4), cut(2, 5), cut(4, 99), { at: 1.5, end: 3 }, "x", null, { ...cut(5, 6), kind: "mystery" }], text);
    expect(out.map((c) => c.surface)).toEqual(["を"]);
  });

  test("a hub that sends nothing usable gives no words", () => {
    expect(readCuts(null, text)).toEqual([]);
    expect(readCuts({}, text)).toEqual([]);
  });

  test("what is known of a word keeps meaning and pitch empty when the hub has none", () => {
    const c = readCuts([cut(0, 3)], text)[0];
    expect(readDetail({ meaning: "  ", pitch: null, reading: "きのうほん" }, c)).toEqual({ surface: "昨日本", reading: "きのうほん", lemma: "昨日本", meaning: null, pitch: null });
    expect(readDetail({ meaning: "book", pitch: [{ moras: [["ほ", 1], ["ん", 0]], drop: false }] }, c)).toMatchObject({ meaning: "book", pitch: [{ moras: [["ほ", 1], ["ん", 0]], drop: false }] });
    expect(readDetail(null, c).meaning).toBeNull();
    expect(readDetail({ meaning: "book" }, c)).not.toHaveProperty("practice");
    expect(readDetail({ practice: null }, c).practice).toBeNull();
    expect(readDetail({ practice: { colour: "red", days: 1.2, need: 3 } }, c).practice).toEqual({ colour: "red", days: 1, need: 3 });
    expect(readDetail({ practice: { colour: "blue" } }, c).practice).toBeNull();
  });

  test("Japanese script is told from the rest", () => {
    expect(hasJapanese("hello")).toBe(false);
    expect(hasJapanese("hello 本")).toBe(true);
    expect(hasJapanese("ありがとう")).toBe(true);
    expect(hasJapanese("カタカナ")).toBe(true);
  });
});

describe("words in a line of pieces", () => {
  const cuts = (t: string) => readCuts(fakeWords(t), t);

  test("plain text splits where the words are, and a particle is no word to open", () => {
    const t = "天気はいい";
    const groups = splitPieces([{ text: t }], cuts(t));
    expect(groups.map((g) => [g.cut?.surface ?? null, g.pieces])).toEqual([
      ["天気", [{ text: "天気" }]],
      [null, [{ text: "は" }]],
      ["いい", [{ text: "いい" }]],
    ]);
  });

  test("a reading over kanji stays whole with the word it starts in, and the kana after it joins the word", () => {
    const t = "買いました";
    const pieces = segments(t, [["買", "か"]]).pieces;
    const words: Cut[] = [{ at: 0, end: 5, surface: t, lemma: "買う", reading: "かいました", kind: "word" }];
    const groups = splitPieces(pieces, words);
    expect(groups).toHaveLength(1);
    expect(groups[0].cut?.lemma).toBe("買う");
    expect(groups[0].pieces).toEqual([{ base: "買", ruby: "か" }, { text: "いました" }]);
  });

  test("without words the pieces come back as they were, and the text is never changed", () => {
    const pieces = [{ text: "ab" }, { base: "天気", ruby: "てんき" }, { text: "です" }];
    expect(splitPieces(pieces, null)).toEqual([{ cut: null, pieces }]);
    const t = "昨日本を買いました";
    const joined = splitPieces([{ text: t }], readCuts([cut(0, 3), cut(3, 4, "particle"), cut(4, 9)], t))
      .flatMap((g) => g.pieces)
      .map((p) => ("text" in p ? p.text : p.base))
      .join("");
    expect(joined).toBe(t);
  });
});

describe("where the popup goes", () => {
  const screen = { w: 400, h: 800 };
  const popup = { w: 300, h: 200 };

  test("it opens under the tap, centred on it", () => {
    expect(place({ x: 200, y: 100 }, popup, screen)).toEqual({ left: 50, top: 114 });
  });

  test("near the right edge it stays on the screen", () => {
    expect(place({ x: 395, y: 100 }, popup, screen).left).toBe(88);
    expect(place({ x: 2, y: 100 }, popup, screen).left).toBe(12);
  });

  test("near the bottom it opens over the tap, and when neither fits it stays inside", () => {
    expect(place({ x: 200, y: 700 }, popup, screen).top).toBe(486);
    const tall = place({ x: 200, y: 150 }, { w: 300, h: 290 }, { w: 400, h: 300 });
    expect(tall.top).toBeGreaterThanOrEqual(12);
    expect(tall.top).toBe(12);
  });

  test("at a narrow and a wide screen it is always inside", () => {
    for (const w of [360, 412, 600, 900, 1280]) {
      for (const x of [0, w / 2, w]) {
        const at = place({ x, y: 400 }, { w: Math.min(300, w - 24), h: 180 }, { w, h: 800 });
        expect(at.left).toBeGreaterThanOrEqual(12);
        expect(at.left + Math.min(300, w - 24)).toBeLessThanOrEqual(w - 12);
      }
    }
  });
});

describe("asking the hub for words", () => {
  const later = (run: () => void) => setTimeout(run, 0);

  test("texts with Japanese are asked once, in a batch, and texts without are not asked at all", async () => {
    const asked: string[][] = [];
    const all = new Cuts(async (texts) => (asked.push(texts), texts.map((t) => fakeWords(t))), 0, { now: Date.now, later });
    all.want("天気はいい");
    all.want("天気はいい");
    all.want("hello");
    all.want("本");
    await new Promise((r) => setTimeout(r, 30));
    expect(asked).toEqual([["天気はいい", "本"]]);
    expect(all.get("天気はいい")?.map((c) => c.surface)).toEqual(["天気", "は", "いい"]);
    expect(all.get("hello")).toEqual([]);
    expect(all.version).toBe(1);
  });

  test("a text the hub left out of its answer is not kept as having no words", async () => {
    const short = new Cuts(async (texts) => texts.slice(0, 1).map((t) => fakeWords(t)), 0, { now: () => 0, later });
    short.want("天気");
    short.want("本");
    await new Promise((r) => setTimeout(r, 30));
    expect(short.get("天気")?.length).toBeGreaterThan(0);
    expect(short.get("本")).toBeUndefined();
  });

  test("a hub that cannot cut words is not asked again for a while, and an error is tried later", async () => {
    let calls = 0;
    let now = 0;
    const none = new Cuts(async () => (calls++, null), 0, { now: () => now, later });
    none.want("本");
    await new Promise((r) => setTimeout(r, 30));
    expect(calls).toBe(1);
    expect(none.get("本")).toBeUndefined();
    now = 1000;
    await new Promise((r) => setTimeout(r, 30));
    expect(calls).toBe(1);
  });

  test("opening a word and closing it again", () => {
    const popup = new Popup();
    let told = 0;
    popup.subscribe(() => told++);
    expect(popup.get()).toBeNull();
    popup.open(readCuts([cut(0, 3)], text)[0], { x: 1, y: 2 });
    const first = popup.get()!.n;
    popup.open(readCuts([cut(4, 9)], text)[0], { x: 3, y: 4 });
    expect(popup.get()!.n).toBe(first + 1);
    expect(popup.close()).toBe(true);
    expect(popup.close()).toBe(false);
    expect(popup.get()).toBeNull();
    expect(told).toBe(3);
  });
});

describe("the page layout", () => {
  test("the Japanese page carries the one field, so the right half shows no second one", () => {
    expect(ownsField("/practice")).toBe(true);
    for (const path of ["/", "/talk", "/meals", "/workout", "/calendar", "/voice"]) expect(ownsField(path)).toBe(false);
  });
});
