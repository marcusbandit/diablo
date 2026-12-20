import { afterEach, describe, expect, test } from "bun:test";

import { HubError, Hub } from "../src/engine/hub";
import { hasKanji, MAX_TEXTS, Readings, segments, walk, type Pair } from "../src/furigana";
import { FakeHub } from "./fakehub";

describe("segments", () => {
  test("text with no kanji is one plain piece", () => {
    expect(segments("Lights off, sir.", [], 0)).toEqual({ pieces: [{ text: "Lights off, sir." }], cursor: 0 });
    expect(segments("ありがとう", [], 0).pieces).toEqual([{ text: "ありがとう" }]);
  });

  test("bases become ruby in order and the kana between stays plain", () => {
    const pairs: Pair[] = [
      ["今日", "きょう"],
      ["天気", "てんき"],
    ];
    expect(segments("今日はいい天気ですね。", pairs, 0)).toEqual({
      pieces: [{ base: "今日", ruby: "きょう" }, { text: "はいい" }, { base: "天気", ruby: "てんき" }, { text: "ですね。" }],
      cursor: 2,
    });
  });

  test("okurigana after a kanji base stays plain", () => {
    expect(segments("食べました", [["食", "た"]], 0).pieces).toEqual([{ base: "食", ruby: "た" }, { text: "べました" }]);
  });

  test("a whole word base with kana in it is taken whole", () => {
    expect(segments("お疲れ様です", [["お疲れ様", "おつかれさま"]], 0).pieces).toEqual([{ base: "お疲れ様", ruby: "おつかれさま" }, { text: "です" }]);
  });

  test("a kanji whose pair was skipped looks ahead for a later pair", () => {
    const pairs: Pair[] = [
      ["雨", "あめ"],
      ["天気", "てんき"],
    ];
    expect(segments("天気", pairs, 0)).toEqual({ pieces: [{ base: "天気", ruby: "てんき" }], cursor: 2 });
  });

  test("a kanji with no pair left is drawn plain", () => {
    expect(segments("天気と雨", [["天気", "てんき"]], 0)).toEqual({ pieces: [{ base: "天気", ruby: "てんき" }, { text: "と雨" }], cursor: 1 });
  });

  test("the cursor carries into the next piece of the same message", () => {
    const pairs: Pair[] = [
      ["今日", "きょう"],
      ["行", "い"],
    ];
    const first = segments("今日は", pairs, 0);
    expect(first.cursor).toBe(1);
    const second = segments("すぐに行きます", pairs, first.cursor);
    expect(second.pieces).toEqual([{ text: "すぐに" }, { base: "行", ruby: "い" }, { text: "きます" }]);
    expect(second.cursor).toBe(2);
  });

  test("an empty base is never matched", () => {
    expect(segments("今日", [["", "x"]], 0).pieces).toEqual([{ text: "今日" }]);
  });

  test("kanji are told apart from kana, latin and the iteration mark counts", () => {
    expect(hasKanji("hello")).toBe(false);
    expect(hasKanji("ひらがな カタカナ")).toBe(false);
    expect(hasKanji("人々")).toBe(true);
    expect(hasKanji("々")).toBe(true);
    expect(hasKanji("㐀")).toBe(true);
  });
});

describe("walk over a message's spans", () => {
  test("code spans get no ruby and keep the cursor where it was", () => {
    const pairs: Pair[] = [
      ["天気", "てんき"],
      ["天気", "てんき"],
      ["今日", "きょう"],
    ];
    const out = walk([[{ text: "天気" }, { text: "天気", code: true }], [{ text: "Plain words" }], [{ text: "今日" }]], pairs);
    expect(out[0][0]).toEqual([{ base: "天気", ruby: "てんき" }]);
    expect(out[0][1]).toBeNull();
    expect(out[1][0]).toBeNull();
    expect(out[2][0]).toEqual([{ base: "今日", ruby: "きょう" }]);
  });

  test("with no readings nothing changes", () => {
    expect(walk([[{ text: "今日" }]], null)).toEqual([[null]]);
  });
});

function clock() {
  const timers: { at: number; run: () => void }[] = [];
  const c = {
    t: 0,
    now: () => c.t,
    later: (run: () => void, ms: number) => void timers.push({ at: c.t + ms, run }),
    async advance(ms: number) {
      c.t += ms;
      for (;;) {
        const due = timers.filter((x) => x.at <= c.t);
        if (!due.length) break;
        for (const d of due) timers.splice(timers.indexOf(d), 1);
        for (const d of due) d.run();
        await Promise.resolve();
        await new Promise((r) => setTimeout(r, 0));
      }
    },
  };
  return c;
}

describe("the readings cache", () => {
  test("a burst of texts goes out as one request, only those with kanji", async () => {
    const calls: string[][] = [];
    const c = clock();
    const r = new Readings(async (texts) => (calls.push(texts), texts.map((t) => (t.includes("今日") ? [["今日", "きょう"] as Pair] : []))), 50, 30_000, c);
    r.want("今日は");
    r.want("Lights off");
    r.want("今日も");
    r.want("今日は");
    expect(r.get("Lights off")).toEqual([]);
    expect(r.get("今日は")).toBeUndefined();
    expect(r.pending("今日は")).toBe(true);
    await c.advance(50);
    expect(calls).toEqual([["今日は", "今日も"]]);
    expect(r.get("今日は")).toEqual([["今日", "きょう"]]);
    expect(r.available).toBe(true);
    r.want("今日は");
    await c.advance(100);
    expect(calls.length).toBe(1);
  });

  test("more than the hub takes at once is split into batches", async () => {
    const calls: string[][] = [];
    const c = clock();
    const r = new Readings(async (texts) => (calls.push(texts), texts.map(() => [])), 50, 30_000, c);
    for (let i = 0; i < MAX_TEXTS + 5; i++) r.want(`漢字${i}`);
    await c.advance(50);
    expect(calls.map((b) => b.length)).toEqual([MAX_TEXTS, 5]);
  });

  test("listeners hear once the readings land", async () => {
    const c = clock();
    const r = new Readings(async (texts) => texts.map(() => [["雨", "あめ"] as Pair]), 50, 30_000, c);
    let heard = 0;
    const off = r.subscribe(() => heard++);
    r.want("雨");
    await c.advance(50);
    expect(heard).toBe(1);
    off();
    r.want("雨だ");
    await c.advance(50);
    expect(heard).toBe(1);
  });

  test("a hub that cannot be reached is asked again later, not at once", async () => {
    const c = clock();
    let fail = true;
    let asked = 0;
    const r = new Readings(
      async (texts) => {
        asked++;
        if (fail) throw new HubError(0, "no hub answers");
        return texts.map(() => [["雨", "あめ"] as Pair]);
      },
      50,
      30_000,
      c,
    );
    r.want("雨");
    await c.advance(50);
    expect(asked).toBe(1);
    expect(r.get("雨")).toBeUndefined();
    await c.advance(10_000);
    expect(asked).toBe(1);
    fail = false;
    await c.advance(20_000);
    expect(asked).toBe(2);
    expect(r.get("雨")).toEqual([["雨", "あめ"]]);
  });

  test("a hub with no reader marks readings unavailable and is asked again ten minutes later", async () => {
    const c = clock();
    let asked = 0;
    let reader = false;
    const r = new Readings(async (texts) => (asked++, reader ? texts.map(() => [["雨", "あめ"] as [string, string]]) : null), 50, 30_000, c);
    r.want("雨");
    await c.advance(50);
    expect(r.available).toBe(false);
    expect(r.get("雨")).toBeUndefined();
    r.want("雨");
    await c.advance(60_000);
    expect(asked).toBe(1);
    reader = true;
    await c.advance(600_000);
    expect(asked).toBe(2);
    expect(r.available).toBe(true);
    expect(r.get("雨")).toEqual([["雨", "あめ"]]);
  });

  test("only the newest readings are kept", async () => {
    const c = clock();
    const r = new Readings(async (texts) => texts.map(() => []), 50, 30_000, c);
    for (let k = 0; k < 401; k++) r.want(`雨${k}`);
    await c.advance(50);
    expect(r.get("雨0")).toBeUndefined();
    expect(r.get("雨400")).toEqual([]);
  });

  test("text past the hub's limit is never sent", async () => {
    const c = clock();
    let asked = 0;
    const r = new Readings(async (texts) => (asked++, texts.map(() => [])), 50, 30_000, c);
    r.want("雨".repeat(8001));
    await c.advance(50);
    expect(asked).toBe(0);
  });
});

describe("the hub's furigana and settings", () => {
  const hubs: FakeHub[] = [];
  afterEach(() => hubs.splice(0).forEach((h) => h.stop()));
  const start = () => {
    const fake = new FakeHub();
    hubs.push(fake);
    return { fake, hub: new Hub(fake.base, "tok-known", fetch) };
  };

  test("readings come back per text", async () => {
    const { hub } = start();
    expect(await hub.furigana(["今日はいい天気ですね", "Lights off"])).toEqual([
      [
        ["今日", "きょう"],
        ["天気", "てんき"],
      ],
      [],
    ]);
  });

  test("an older hub with no route and a hub with no reader give no readings", async () => {
    const { fake, hub } = start();
    fake.readerMissing = true;
    expect(await hub.furigana(["今日"])).toBeNull();
    fake.furiganaMissing = true;
    expect(await hub.furigana(["今日"])).toBeNull();
  });

  test("the Japanese coach setting reads null until set, then what was written", async () => {
    const { hub } = start();
    expect(await hub.setting("japanese.coach")).toBeNull();
    await hub.setSetting("japanese.coach", "on");
    expect(await hub.setting("japanese.coach")).toBe("on");
    await hub.setSetting("japanese.coach", "off");
    expect(await hub.setting("japanese.coach")).toBe("off");
  });
});
