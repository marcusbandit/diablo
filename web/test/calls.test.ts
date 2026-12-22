import { describe, expect, test } from "bun:test";
import { parseRoute, routeHash } from "../src/lib/route";
import { euros } from "../src/views/calls/Calls";
import { WORDS } from "../src/views/calls/words";
import { WORDS as TALK } from "../src/views/talk/words";

describe("phone calls", () => {
  test("the page has its own address", () => {
    expect(parseRoute("#/calls")).toEqual({ view: "part", id: "calls" });
    expect(routeHash({ view: "part", id: "calls" })).toBe("#/calls");
  });

  test("a price a minute keeps the part that is under a cent", () => {
    expect([0, 0.03, 0.092, 0.8, 5].map(euros)).toEqual(["€0.00", "€0.03", "€0.092", "€0.80", "€5.00"]);
  });

  test("every phone company he can pick has its steps", () => {
    for (const id of ["zadarma", "mifon", "other"]) expect(WORDS.steps[id]!.length).toBeGreaterThan(0);
    const links = Object.values(WORDS.steps).flat().flatMap((step) => step[1] ?? []);
    expect(links.every((link) => link.startsWith("https://"))).toBe(true);
  });

  test("a call is hung up and a meeting is left", () => {
    expect(TALK.hang_up.call).not.toBe(TALK.hang_up.meeting);
  });

  test("the meetings page has its own address", () => {
    expect(parseRoute("#/meetings")).toEqual({ view: "part", id: "meetings" });
  });
});
