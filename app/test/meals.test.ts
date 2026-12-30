import { describe, expect, test } from "bun:test";

import { amount, canSave, editAct, itemsArg, keepAct, lineFood, lineOf, logItemsAct, logTextAct, PHOTO_RULES, readDraft, readMeals, readMealSync, readPhotoRules, scale, split, totals } from "../src/meals";
import { memoryDisk, memorySecrets } from "../src/engine/disk";
import { Engine } from "../src/engine/engine";
import { readChatLine } from "../src/engine/hub";
import { FakeHub, until } from "./fakehub";

const rice = { name: "Rice", grams: 200, kcal: 260, n: { protein_g: 5, carbs_g: 56, fat_g: 0.6 } };

describe("the hub's meals block", () => {
  test("is read with its day sums and meals, and odd values are dropped", () => {
    const m = readMeals([
      { kind: "stats" },
      {
        kind: "meals",
        day_start: 1000,
        now: 2000,
        today: { kcal: 650, meals: 2, nutrients: { protein_g: 20, fat_g: -1, junk: 3 }, with_nutrients: 1, without_nutrients: 1 },
        meals: [
          { id: 1, ts: 1500, what: "Pasta", kcal: 650, items: [{ name: "Pasta", grams: 250, kcal: 500, n: { protein_g: 18 } }, { name: "" }], nutrients: { protein_g: 20 }, estimated: true, photo: "a".repeat(24) },
          { id: 2, ts: 900, what: "Toast", kcal: null, items: [], nutrients: null },
          { id: "x" },
        ],
      },
    ]);
    expect(m?.today).toEqual({ kcal: 650, meals: 2, nutrients: { protein_g: 20 }, withNutrients: 1, withoutNutrients: 1 });
    expect(m?.meals.map((x) => x.id)).toEqual([1, 2]);
    expect(m?.meals[0].items).toEqual([{ name: "Pasta", grams: 250, kcal: 500, n: { protein_g: 18 } }]);
    expect(m?.meals[1]).toMatchObject({ kcal: null, nutrients: null, estimated: false, partial: false, photo: null, photos: [], day: null });
    expect(m?.meals[0].photos).toEqual(["a".repeat(24)]);
    expect(readMeals([{ kind: "stats" }])).toBeNull();
    expect(readMeals(null)).toBeNull();
  });

  test("a photo draft needs at least one food", () => {
    expect(readDraft({ what: "Rice", seen: "a bowl", photo: "p", items: [rice] })?.items).toHaveLength(1);
    expect(readDraft({ photo: "p", items: [] })).toBeNull();
    expect(readDraft({ items: [rice] })).toBeNull();
  });

  test("a draft and a meal keep every photo, and an older hub's single photo stands alone", () => {
    expect(readDraft({ photo: "a", photos: ["a", "b", "a", 3], items: [rice] })?.photos).toEqual(["a", "b"]);
    expect(readDraft({ photo: "a", items: [rice] })?.photos).toEqual(["a"]);
    const [meal] = readMeals([{ kind: "meals", meals: [{ id: 1, ts: 1, photo: "a", photos: ["a", "b"] }] }])!.meals;
    expect(meal.photos).toEqual(["a", "b"]);
  });

  test("the photo rules come from the hub, and an older hub takes six photos", () => {
    expect(readPhotoRules({ on: false, most: 3 })).toEqual({ on: false, most: 3 });
    expect(readPhotoRules(undefined)).toEqual(PHOTO_RULES);
    expect(readPhotoRules({ most: 0 })).toEqual({ on: true, most: 6 });
    expect(readPhotoRules({ on: true, most: 2.7 })).toEqual({ on: true, most: 2 });
  });
});

describe("correcting the foods", () => {
  test("a weight change keeps the numbers per gram", () => {
    expect(scale(rice, 300)).toEqual({ name: "Rice", grams: 300, kcal: 390, n: { protein_g: 7.5, carbs_g: 84, fat_g: 0.9 } });
    const line = { ...lineOf(rice), grams: "100" };
    expect(lineFood(line).kcal).toBe(130);
  });

  test("a renamed or new food is unknown until the hub estimates it", () => {
    expect(lineFood({ ...lineOf(rice), name: "Couscous" }).kcal).toBeNull();
    expect(lineFood({ ...lineOf(rice), name: " rice " }).kcal).toBe(260);
    expect(lineFood({ ...lineOf(null), name: "Apple", grams: "180" })).toEqual({ name: "Apple", grams: 180, kcal: null, n: null });
  });

  test("a food without a weight keeps its numbers until it gets one or another name", () => {
    const pasta = { name: "Tomato pasta", grams: null, kcal: 640, n: { protein_g: 21 } };
    expect(lineFood(lineOf(pasta))).toEqual(pasta);
    expect(lineFood({ ...lineOf(pasta), grams: "300" }).kcal).toBeNull();
    expect(lineFood({ ...lineOf(pasta), name: "Pesto pasta" }).kcal).toBeNull();
  });

  test("totals add what is known and count what is not", () => {
    const t = totals([rice, scale(rice, 100), { name: "Apple", grams: 180, kcal: null, n: null }]);
    expect(t).toEqual({ kcal: 390, n: { protein_g: 7.5, carbs_g: 84, fat_g: 0.9 }, unknown: 1 });
  });

  test("only named lines go to the hub, each with the food it started as", () => {
    const lines = [{ ...lineOf(rice), grams: "250" }, { ...lineOf(null), name: "Apple", grams: "x" }, lineOf(null)];
    expect(itemsArg(lines)).toEqual([{ name: "Rice", grams: 250, base: rice }, { name: "Apple", grams: null }]);
    expect(canSave([lineOf(null)])).toBe(false);
    expect(logItemsAct(lines, " Lunch ", ["p", "q"], "c1")).toEqual({ module: "meals", action: "log", args: { items: itemsArg(lines), what: "Lunch", client_id: "c1", chats: true, photo: "p", photos: ["p", "q"] } });
    expect(logItemsAct(lines, "Lunch", [], "c1").args).not.toHaveProperty("photo");
    expect(editAct(4, lines, "").args).toEqual({ id: 4, items: itemsArg(lines), what: "" });
  });
});

describe("words in the meal log that are no food", () => {
  test("come back as a line for the app to send, and nothing is logged", async () => {
    const hub = new FakeHub();
    const engine = new Engine({
      disk: memoryDisk(),
      secrets: memorySecrets("tok-known"),
      fetch: (input, init) => fetch(input, init),
      hubs: [hub.base],
      learnHubs: false,
      deviceName: "Test phone",
      source: "phone",
      pollMs: 60_000,
      retryMs: 40,
      streamRetryMs: 40,
      pingS: 5,
      speakMs: 60,
    });
    try {
      await engine.start();
      await until(() => engine.state.link === "online");
      const before = hub.meals.length;
      const out = await engine.act(logTextAct("Let's have a chat", "meal-1"), "meals");
      expect(out).toEqual({ message: "", panel: null, chat: { text: "Let's have a chat", section: "meals", agent: "milim", where: ["Meal log field"] } });
      expect(hub.meals.length).toBe(before);
      const meal = await engine.act(logTextAct("Two eggs and toast", "meal-2"), "meals");
      expect(meal).toMatchObject({ chat: null });
      expect(hub.meals.length).toBe(before + 1);
    } finally {
      await engine.stop();
      hub.stop();
    }
  });

  test("a line the hub sent itself, or an odd answer, is not sent again", () => {
    expect(readChatLine({ text: "Let's have a chat", section: "meals", agent: "milim", where: [], sent: true })).toBeNull();
    expect(readChatLine({ text: " " })).toBeNull();
    expect(readChatLine(undefined)).toBeNull();
    expect(readChatLine({ text: "Hi", agent: "someone", where: "x" })).toEqual({ text: "Hi", section: "diablo", agent: null, where: [] });
  });
});

describe("showing the day", () => {
  test("the macro split is by energy", () => {
    const s = split({ protein_g: 25, carbs_g: 25, fat_g: 0 });
    expect(s).toEqual({ protein_g: 0.5, carbs_g: 0.5, fat_g: 0 });
    expect(split({})).toBeNull();
  });

  test("amounts read short", () => {
    expect([amount(123.4), amount(2.44), amount(0), amount(undefined)]).toEqual(["123", "2.4", "0", ""]);
  });
});

describe("meals from Google Health", () => {
  test("carry the app they came from and the entry they may repeat", () => {
    const m = readMeals([{ kind: "meals", meals: [{ id: 1, ts: 1, what: "Soup", app: "Google Health", twin: 2 }, { id: 2, ts: 1, what: "Soup", app: "", twin: null }] }]);
    expect(m?.meals.map((x) => [x.app, x.twin])).toEqual([["Google Health", 2], [null, null]]);
    expect(keepAct(1)).toEqual({ module: "meals", action: "keep", args: { id: 1 } });
  });

  test("the counts are read, and an answer without them is none", () => {
    expect(readMealSync({ logged: 12, written: 10, waiting: 2, read: 3, maybe_twice: 1, held: null })).toEqual({ logged: 12, written: 10, waiting: 2, read: 3, maybeTwice: 1 });
    expect(readMealSync({ detail: "no" })).toBeNull();
  });
});
