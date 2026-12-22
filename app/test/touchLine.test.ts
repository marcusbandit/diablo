import { expect, test } from "bun:test";

import { newer, TouchLine } from "../src/touchLine";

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
