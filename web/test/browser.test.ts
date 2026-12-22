import { describe, expect, test } from "bun:test";
import { parseRoute, routeHash } from "../src/lib/route";
import { WORDS } from "../src/views/browser/words";

describe("his own browser", () => {
  test("the page has its own address", () => {
    expect(parseRoute("#/browser")).toEqual({ view: "part", id: "browser" });
    expect(routeHash({ view: "part", id: "browser" })).toBe("#/browser");
  });

  test("the line the preview marks is the one he answers with", () => {
    const [, hours] = WORDS.rows[WORDS.row]!;
    expect(WORDS.answer).toContain(hours!);
  });
});
