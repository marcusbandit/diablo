import { afterEach, beforeEach, describe, expect, test } from "bun:test";

import { Hub, HubError } from "../src/engine/hub";
import { itemsArg, food, lineFood, lineOf } from "../src/meals";
import {
  blankForm, bodyOf, canKeep, eaten, formOf, gate, labelFrom, pick, type Product, readLabel, readModule, readProduct, readScan, rename, setBasis, setValue, startAmount, times, typedNumber,
} from "../src/products";
import { FakeHub } from "./fakehub";

const skyr: Product = {
  id: 1, code: "5700000000011", name: "Vanilla skyr", brand: "Example Dairy", basis: "g", serving: { amount: 150, unit: "g" }, pack: { amount: 450, unit: "g" },
  values: { kcal: 63, protein_g: 10.6, salt_g: 0 }, units: ["serving", "g", "pack"], missing: [], sourceTitle: "Open Food Facts", link: "https://example.com/p",
};
const bar: Product = { ...skyr, id: 2, code: null, name: "Oat bar", basis: "serving", serving: { amount: 40, unit: "g" }, pack: null, values: { kcal: 180 }, units: ["serving", "g"] };

describe("how much he had", () => {
  test("scales from per 100, per serving and by the pack", () => {
    expect(eaten(skyr, "1", "serving")).toEqual({ kcal: 95, n: { protein_g: 15.9, salt_g: 0 }, size: { amount: 150, unit: "g" } });
    expect(eaten(skyr, "200", "g")?.kcal).toBe(126);
    expect(eaten(skyr, "0,5", "pack")).toMatchObject({ kcal: 142, size: { amount: 225, unit: "g" } });
    expect(eaten(bar, "2", "serving")?.kcal).toBe(360);
    expect(eaten(bar, "20", "g")?.kcal).toBe(90);
    expect(times({ ...bar, serving: null }, 20, "g")).toBeNull();
    expect(times(skyr, 100, "ml")).toBeNull();
  });

  test("an unknown number stays unknown, and a nonsense amount is no amount", () => {
    const { kcal: _, ...rest } = skyr.values;
    expect(eaten({ ...skyr, values: rest }, "100", "g")).toMatchObject({ kcal: null, n: { protein_g: 10.6 } });
    for (const bad of ["", "0", "abc", "1.2.3", "9000"]) expect(eaten(skyr, bad, "g")).toBeNull();
    expect(eaten(skyr, "51", "serving")).toBeNull();
  });

  test("the amount starts on one serving or pack, else a serving's weight, else 100", () => {
    expect(startAmount(skyr, "serving")).toBe("1");
    expect(startAmount(skyr, "g")).toBe("150");
    expect(startAmount({ ...skyr, serving: null }, "g")).toBe("100");
  });
});

describe("what the hub answers", () => {
  test("a product, or why there is none", () => {
    const raw = { ...skyr, source_title: "Open Food Facts" };
    expect(readScan({ state: "found", product: raw, logged_at: 12 })).toEqual({ at: "product", product: skyr, loggedAt: 12 });
    expect(readScan({ state: "missing", code: "5700000000028", own: false })).toEqual({ at: "trouble", why: "missing", code: "5700000000028" });
    expect(readScan({ state: "missing", code: "2412345001501", own: true })).toMatchObject({ why: "own" });
    expect(readScan({ state: "no_code" })).toEqual({ at: "trouble", why: "no_code", code: null });
    expect(readScan({ state: "else" })).toBeNull();
    expect(readScan(null)).toBeNull();
  });

  test("a link that is not https is dropped", () => {
    expect(readProduct({ ...skyr, link: "javascript:alert(1)" })?.link).toBeNull();
  });

  test("the module, or that this hub has none", () => {
    expect(readModule({ components: [{ id: "products", enabled: true, on: false }] })).toEqual({ has: true, enabled: true, on: false });
    expect(readModule({ components: [] })).toEqual({ has: false, enabled: false, on: false });
    expect(readModule(null)).toBeNull();
  });
});

describe("one scan at a time", () => {
  test("a code the camera keeps reporting is taken once", () => {
    const door = gate();
    expect([0, 100, 200].map((t) => door.take("A", t))).toEqual([true, false, false]);
    expect(door.take("B", 300)).toBe(false);
  });

  test("the same package has to leave the picture before it counts again, another counts at once", () => {
    const door = gate();
    door.take("A", 0);
    door.open(10_000);
    expect(door.take("A", 10_100)).toBe(false);
    expect(door.take("A", 12_000)).toBe(false);
    expect(door.take("A", 14_000)).toBe(false);
    expect(door.take("B", 14_100)).toBe(true);
    door.open(20_000);
    expect(door.take("B", 23_000)).toBe(true);
  });
});

const label = (patch: object = {}, draft: object = {}) =>
  readLabel({
    state: "label", belongs: "ask", product: null, choices: [{ id: 1, name: "Vanilla skyr", brand: "Example Dairy" }, { id: "x" }],
    draft: { name: "", brand: "", basis: "g", serving: null, pack: null, values: { kcal: 402, fat_g: 9.4 }, doubts: ["fat_g", "basis"], code: null, photo: "file-1", ...draft }, ...patch,
  });
const form = (...args: Parameters<typeof label>) => {
  const got = label(...args);
  if (got?.at !== "label") throw new Error("no label");
  return got.form;
};

describe("a label he checks", () => {
  test("asks which product it is of only when the hub cannot tell", () => {
    expect(form().ask).toEqual([{ id: 1, name: "Vanilla skyr", brand: "Example Dairy" }]);
    expect(form({ belongs: "scan" }).ask).toBeNull();
    expect(form({ belongs: "ask", choices: [] }).ask).toEqual([]);
    expect(label({ state: "code", code: "5700000000011" })).toEqual({ at: "code", code: "5700000000011" });
  });

  test("goes to the product he picks, or to a new one by the name he types", () => {
    const picked = pick(form(), { id: 1, name: "Vanilla skyr", brand: "Example Dairy" });
    expect(bodyOf(picked)).toMatchObject({ id: 1, name: "Vanilla skyr" });
    const renamed = rename(picked, "Rye crackers");
    expect(bodyOf(renamed)).not.toHaveProperty("id");
    expect(bodyOf(renamed)).toMatchObject({ name: "Rye crackers", brand: "" });
  });

  test("one from a product's page is that product's, unless it names another", () => {
    expect(labelFrom(form(), bar)).toMatchObject({ id: 2, name: "Oat bar", ask: null });
    const other = labelFrom(form({ belongs: "name" }, { name: "Rye crackers" }), bar);
    expect(other).toMatchObject({ id: null, name: "Rye crackers", ask: [{ id: 2, name: "Oat bar" }] });
    const several = labelFrom(form({ belongs: "ask" }, { name: "Vanilla skyr" }), bar);
    expect(several).toMatchObject({ id: null, name: "Vanilla skyr", ask: [{ id: 2 }, { id: 1 }] });
    expect(labelFrom(form(), null).ask).toHaveLength(1);
  });

  test("an unread number is empty and left out, and zero is a number", () => {
    const f = form();
    expect(f.values).toMatchObject({ kcal: "402", fat_g: "9.4", salt_g: "" });
    expect(bodyOf(setValue(f, "salt_g", "0,0")).values).toEqual({ kcal: 402, fat_g: 9.4, salt_g: 0 });
    expect(bodyOf(f)).toMatchObject({ basis: "g", serving: null, photo: "file-1" });
  });

  test("a doubt goes when he corrects it", () => {
    expect(setValue(form(), "fat_g", "9").doubts).toEqual(["basis"]);
    const ml = setBasis(form(), "ml");
    expect(ml).toMatchObject({ doubts: ["fat_g"], servingUnit: "ml", packUnit: "ml" });
  });

  test("is kept with a name, a number and nothing that is no number", () => {
    const f = { ...form(), name: "Rye crackers" };
    expect(canKeep(f)).toBe(true);
    expect(canKeep(form())).toBe(false);
    expect(canKeep(setValue(f, "fat_g", "1.2.3"))).toBe(false);
    expect(canKeep({ ...blankForm("5700000000028"), name: "Rye crackers" })).toBe(false);
    expect(bodyOf(formOf(skyr))).toMatchObject({ id: 1, code: "5700000000011", serving: { amount: 150, unit: "g" }, values: { kcal: 63, protein_g: 10.6, salt_g: 0 } });
  });

  test("numbers take a comma or a point", () => {
    expect(["0,5", "12.", ".5", "0", "", "1,2,3", "-1"].map(typedNumber)).toEqual([0.5, 12, 0.5, 0, null, null, null]);
  });
});

describe("a product in the food log", () => {
  test("keeps its unit and its numbers when its entry is opened", () => {
    const juice = food({ name: "Orange juice", grams: 200, kcal: 86, n: { sugar_g: 17.8 }, unit: "ml", product: 3 })!;
    expect(juice).toMatchObject({ unit: "ml", product: 3 });
    expect(lineFood({ ...lineOf(juice), grams: "100" })).toMatchObject({ kcal: 43, unit: "ml", product: 3 });
    expect(itemsArg([lineOf(juice)])[0]).toMatchObject({ base: { product: 3, unit: "ml" } });
  });
});

describe("against a hub", () => {
  let fake: FakeHub;
  let hub: Hub;
  beforeEach(async () => {
    fake = new FakeHub();
    fake.tokens.add("t");
    hub = new Hub(fake.base, "t", fetch);
  });
  afterEach(() => fake.stop());

  test("the same log sent twice is one meal, and a second scan says it was logged", async () => {
    const before = fake.meals.length;
    const first = readScan(await hub.scanProduct("5700000000011", "ean13"));
    expect(first).toMatchObject({ at: "product", loggedAt: null });
    await hub.logProduct(1, 1, "serving", "k1");
    await hub.logProduct(1, 1, "serving", "k1");
    expect(fake.meals.length).toBe(before + 1);
    const again = readScan(await hub.scanProduct("5700000000011", "ean13"));
    expect(again?.at === "product" && again.loggedAt).toBeGreaterThan(0);
  });

  test("a label he saves is found by its code from then on", async () => {
    expect(readScan(await hub.scanProduct("5700000000042", "ean13"))).toMatchObject({ why: "missing" });
    const got = readLabel(await hub.productLabel("file-1", "5700000000042"));
    if (got?.at !== "label") throw new Error("no label");
    expect(got.form.ask).toBeNull();
    await hub.saveProduct(bodyOf({ ...got.form, name: "Rye crackers" }));
    expect(readScan(await hub.scanProduct("5700000000042", "ean13"))).toMatchObject({ at: "product", product: { name: "Rye crackers" } });
  });

  test("a hub that refuses says so", async () => {
    await expect(hub.logProduct(1, 1, "ml", "k2")).rejects.toBeInstanceOf(HubError);
    fake.products.on = false;
    await expect(hub.scanProduct("5700000000011", "ean13")).rejects.toMatchObject({ status: 404 });
  });
});
