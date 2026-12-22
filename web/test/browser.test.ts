import { describe, expect, test } from "bun:test";
import { parseRoute, routeHash } from "../src/lib/route";
import { newer, pressed, sizeFor, TouchLine, until } from "../src/views/browser/touch";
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

test("a tap waits for the scrolling before it, which goes out as one", async () => {
  const sent: unknown[] = [];
  let open = () => {};
  const line = new TouchLine(async (what) => {
    sent.push(what);
    if (sent.length === 1) await new Promise<void>((resolve) => (open = resolve));
  });
  for (let i = 0; i < 6; i++) line.push({ do: "scroll", x: 0.5, y: i / 10, dx: 0, dy: 50 });
  line.push({ do: "tap", x: 0.1, y: 0.2 });
  line.push({ do: "scroll", x: 0.5, y: 0.5, dx: 0, dy: 7 });
  await Promise.resolve();
  open();
  await line.finish(1000);
  expect(sent).toEqual([
    { do: "scroll", x: 0.5, y: 0, dx: 0, dy: 50 },
    { do: "scroll", x: 0.5, y: 0.5, dx: 0, dy: 250 },
    { do: "tap", x: 0.1, y: 0.2 },
    { do: "scroll", x: 0.5, y: 0.5, dx: 0, dy: 7 },
  ]);
});

test("leaving does not wait for a hub that does not answer, and drops what is left", async () => {
  const sent: string[] = [];
  let fail = () => {};
  const line = new TouchLine(async (what) => {
    sent.push(what.do);
    await new Promise<void>((_, reject) => (fail = () => reject(new Error("gone"))));
  });
  line.push({ do: "back" });
  line.push({ do: "reload" });
  await line.finish(20);
  fail();
  await new Promise((resolve) => setTimeout(resolve, 5));
  expect(sent).toEqual(["back"]);
});

test("an older look at the page does not replace a newer one", () => {
  expect(newer({ hold: "a", n: 5 }, { hold: "a", n: 4 }).n).toBe(5);
  expect(newer({ hold: "a", n: 5 }, { hold: "b", n: 1 }).hold).toBe("b");
  expect(newer(null, { hold: "a", n: 1 }).n).toBe(1);
});
