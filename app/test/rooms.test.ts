import { describe, expect, test } from "bun:test";

import { memoryDisk } from "../src/engine/disk";
import { Kept } from "../src/engine/kept";
import { alike } from "../src/same";

describe("what a screen picked from the engine", () => {
  test("counts as the same when its parts are the same", () => {
    const row = { id: 1 };
    expect(alike([row, 2], [row, 2])).toBe(true);
    expect(alike({ row, on: true }, { row, on: true })).toBe(true);
    expect(alike(Number.NaN, Number.NaN)).toBe(true);
  });

  test("counts as changed when any part is new", () => {
    expect(alike([{ id: 1 }], [{ id: 1 }])).toBe(false);
    expect(alike([1, 2], [1, 2, 3])).toBe(false);
    expect(alike({ a: 1 }, { b: 1 })).toBe(false);
    expect(alike({ a: undefined }, { b: undefined })).toBe(false);
    expect(alike(null, {})).toBe(false);
    expect(alike([], {})).toBe(false);
    expect(alike(new Map(), new Map())).toBe(false);
  });
});

describe("a room opened before the disk is read", () => {
  const disk = () => memoryDisk({ kept: JSON.stringify(["trip"]), "kept:trip": JSON.stringify({ to: "Sometown" }) });

  test("hears once when the last answer is there", async () => {
    const kept = new Kept(disk());
    const seen: unknown[] = [];
    kept.whenOpen(() => seen.push(kept.get("trip")));
    expect(seen).toEqual([]);
    await kept.open();
    expect(seen).toEqual([{ to: "Sometown" }]);
    kept.whenOpen(() => seen.push("late"));
    expect(seen).toHaveLength(2);
  });

  test("hears nothing once it is closed", async () => {
    const kept = new Kept(disk());
    let heard = 0;
    kept.whenOpen(() => heard++)();
    await kept.open();
    expect(heard).toBe(0);
  });
});
