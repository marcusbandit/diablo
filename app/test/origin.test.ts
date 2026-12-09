import { describe, expect, test } from "bun:test";

import { glyphs, originOf } from "../src/origin";
import { ORIGINS } from "./fakehub";

describe("where a line came from", () => {
  test("a line from before the hub kept one has no origin", () => {
    expect(originOf(null)).toBeNull();
    expect(originOf({ section: "diablo" })).toBeNull();
    expect(originOf({ origin: { client: 3 } })).toBeNull();
  });

  test("the stored record reads back, with bad rows left out", () => {
    const o = originOf({ origin: { ...ORIGINS.phone, rows: [...ORIGINS.phone.rows, { label: 1 }] } });
    expect(o?.title).toBe("Phone app on Test Fold");
    expect(o?.rows.length).toBe(3);
    expect(o?.attached[0].label).toBe("Location");
  });

  test("the badge shows the device, then how it came", () => {
    const g = (k: keyof typeof ORIGINS) => glyphs(originOf({ origin: ORIGINS[k] })!);
    expect(g("phone")).toEqual(["phone"]);
    expect(g("assist")).toEqual(["phone", "mic"]);
    expect(g("ears")).toEqual(["desktop", "mic"]);
    expect(g("launcher")).toEqual(["laptop", "search"]);
    expect(glyphs({ ...ORIGINS.phone, client: "web", kind: "" })).toEqual(["globe"]);
    expect(glyphs({ ...ORIGINS.phone, client: "telegram", kind: "phone", input: "voice note" })).toEqual(["plane", "mic"]);
    expect(glyphs({ ...ORIGINS.phone, client: "odd", kind: "", input: "typed" })).toEqual(["dot"]);
  });
});
