import { expect, test } from "bun:test";

import { keyDown, ownsKey, spaceUp, targetOf } from "../src/practiceKeys";

const press = (key: string, extra: Partial<{ repeat: boolean; mod: boolean; tag: string; role: string | null; editable: boolean }> = {}) => ({
  key,
  repeat: extra.repeat ?? false,
  mod: extra.mod ?? false,
  target: { tag: extra.tag ?? "BODY", role: extra.role ?? null, editable: extra.editable ?? false },
});
const ready = { draft: "", phase: "ready" };

test("Enter answers or goes to the field, H asks a hint, Space opens a ready microphone", () => {
  expect(keyDown(press("Enter"), ready)).toBe("field");
  expect(keyDown(press("Enter"), { ...ready, draft: "ねこ" })).toBe("submit");
  expect(keyDown(press("h"), ready)).toBe("hint");
  expect(keyDown(press("H"), ready)).toBe("hint");
  expect(keyDown(press(" "), ready)).toBe("open");
  expect(keyDown(press(" "), { ...ready, phase: "refused" })).toBe("open");
  expect(keyDown(press(" "), { ...ready, phase: "listening" })).toBe("still");
  expect(keyDown(press("x"), ready)).toBeNull();
  expect(keyDown(press("Enter", { mod: true }), ready)).toBeNull();
});

test("a held key repeating sends no second hint, answer or microphone", () => {
  expect(keyDown(press("h", { repeat: true }), ready)).toBeNull();
  expect(keyDown(press("Enter", { repeat: true }), { ...ready, draft: "ねこ" })).toBeNull();
  expect(keyDown(press(" ", { repeat: true }), ready)).toBe("still");
});

test("Enter and Space stay with a focused button, role button or switch; a field keeps every key", () => {
  for (const target of [{ tag: "BUTTON" }, { tag: "DIV", role: "button" }, { tag: "DIV", role: "switch" }]) {
    expect(keyDown(press("Enter", target), { ...ready, draft: "ねこ" })).toBeNull();
    expect(keyDown(press(" ", target), ready)).toBeNull();
    expect(keyDown(press("h", target), ready)).toBe("hint");
  }
  for (const target of [{ tag: "INPUT" }, { tag: "TEXTAREA" }, { tag: "DIV", editable: true }]) {
    expect(keyDown(press("h", target), ready)).toBeNull();
    expect(keyDown(press(" ", target), ready)).toBeNull();
  }
  expect(ownsKey(null, " ")).toBe(false);
});

test("letting go of Space drops a microphone still opening and sends one that listens", () => {
  expect(spaceUp("asking")).toBe("cancel");
  expect(spaceUp("listening")).toBe("finish");
  expect(spaceUp("ready")).toBeNull();
  expect(spaceUp("refused")).toBeNull();
});

test("the element under a key is read from the DOM", () => {
  const el = { tagName: "div", isContentEditable: false, getAttribute: (n: string) => (n === "role" ? "switch" : null) };
  expect(targetOf(el as unknown as EventTarget)).toEqual({ tag: "DIV", role: "switch", editable: false });
  expect(targetOf(null)).toBeNull();
});
