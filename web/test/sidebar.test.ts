import { describe, expect, test } from "bun:test";
import type { PartScreen, UsageReport, UsageService } from "@diablo/hub";
import { GROUPS, groupOf, grouped, HOME } from "../src/views/sidebar/groups";
import { parseOpen } from "../src/views/sidebar/prefs";
import { spentToday, spentWords } from "../src/views/sidebar/spend";
import { readdirSync } from "node:fs";

const screen = (id: string, place = 100): PartScreen => ({ id, title: id, icon: "page", hint: "", words: "", place });

describe("sidebar groups", () => {
  test("every page the app can draw is placed in a group by name", () => {
    const ids = readdirSync(new URL("../src/views/parts", import.meta.url)).filter((f) => f.endsWith(".tsx")).map((f) => f.slice(0, -4));
    expect(ids.length).toBeGreaterThan(5);
    const placed = new Set(grouped(ids.map((id) => screen(id))).flatMap((g) => g.items.map((s) => s.id)));
    expect([...placed].sort()).toEqual([...ids].sort());
    for (const id of ids) expect(Object.keys(HOME)).toContain(id);
  });

  test("a page keeps the hub's order inside its group, and no page is lost", () => {
    const all = ["calls", "schedules", "skills", "browser", "chats", "connections", "meetings"].map((id, i) => screen(id, i));
    const groups = grouped(all);
    expect(groups.map((g) => g.id)).toEqual(["work", "talk", "setup"]);
    expect(groups.find((g) => g.id === "work")!.items.map((s) => s.id)).toEqual(["schedules", "browser"]);
    expect(groups.find((g) => g.id === "talk")!.items.map((s) => s.id)).toEqual(["calls", "chats", "meetings"]);
    expect(groups.flatMap((g) => g.items).map((s) => s.id).sort()).toEqual(all.map((s) => s.id).sort());
  });

  test("a page the table does not know goes in the first group", () => {
    const groups = grouped([screen("somethingnew")]);
    expect(groups).toHaveLength(1);
    expect(groups[0].id).toBe(GROUPS[0].id);
  });

  test("a group with no pages is left out", () => {
    expect(grouped([screen("skills")]).map((g) => g.id)).toEqual(["setup"]);
    expect(grouped([])).toEqual([]);
  });

  test("a page that stands on its own has no group", () => {
    expect(groupOf(undefined)).toBeNull();
  });

  test("the saved list of open groups survives bad data", () => {
    expect(parseOpen('["work","talk"]')).toEqual(["work", "talk"]);
    expect(parseOpen("")).toEqual([]);
    expect(parseOpen("{")).toEqual([]);
    expect(parseOpen('{"a":1}')).toEqual([]);
    expect(parseOpen('["work",3,null]')).toEqual(["work"]);
  });
});

const service = (cost: number | null): UsageService => ({ today: { calls: 1, units: 1, cost } }) as UsageService;
const report = (...costs: (number | null)[]): UsageReport => ({ services: costs.map(service), free: [], generated: 0 });

describe("sidebar spend", () => {
  test("today's spend adds the priced services and skips the rest", () => {
    expect(spentToday(report(0.4, null, 0.12))).toBeCloseTo(0.52);
    expect(spentToday(report(null, null))).toBeNull();
    expect(spentToday(report())).toBeNull();
  });

  test("the amount is short and keeps cents only while they matter", () => {
    expect(spentWords(0)).toBe("$0");
    expect(spentWords(0.004)).toBe("<$0.01");
    expect(spentWords(0.42)).toBe("$0.42");
    expect(spentWords(9.996)).toBe("$10.0");
    expect(spentWords(99.96)).toBe("$100");
    expect(spentWords(12.34)).toBe("$12.3");
    expect(spentWords(123.4)).toBe("$123");
  });
});
