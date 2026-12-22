import { describe, expect, test } from "bun:test";
import { parseRoute, routeHash } from "../src/lib/route";
import { pressed, sizeFor, until } from "../src/views/browser/touch";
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

const key = (name: string, held = {}) => ({ key: name, ctrlKey: false, metaKey: false, altKey: false, ...held });

test("the page gets the size of the room it is shown in", () => {
  expect(sizeFor(1500, 1000)).toEqual({ width: 1280, height: 770 });
  expect(sizeFor(400, 800)).toEqual({ width: 376, height: 570 });
  expect(sizeFor(0, 200)).toEqual({ width: 340, height: 420 });
});

test("what he types goes to the page and his own shortcuts do not", () => {
  expect(pressed(key("a"))).toEqual({ do: "type", text: "a" });
  expect(pressed(key("é"))).toEqual({ do: "type", text: "é" });
  expect(pressed(key("@", { altKey: true }))).toEqual({ do: "type", text: "@" });
  expect(pressed(key("Enter"))).toEqual({ do: "key", text: "Enter" });
  for (const mine of [key("r", { ctrlKey: true }), key("c", { metaKey: true }), key("F5"), key("Shift"), key("a", { isComposing: true })]) expect(pressed(mine)).toBeNull();
});

test("a card's date is read the ways it is printed", () => {
  for (const text of ["08/39", "0839", "8/39", "08/2039", "08 / 39", "08-39"]) expect(until(text)).toEqual({ month: 8, year: 2039 });
  for (const text of ["", "13/39", "00/39", "39"]) expect(until(text)).toBeNull();
});
