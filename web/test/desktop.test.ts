import { expect, test } from "bun:test";
import { desktop, shortcutFrom, shortcutWords } from "../src/lib/desktop";

const press = (code: string, key: string, held: Partial<Record<"metaKey" | "ctrlKey" | "altKey" | "shiftKey", boolean>> = {}) => ({ code, key, metaKey: false, ctrlKey: false, altKey: false, shiftKey: false, ...held });

test("a browser has no app around it", () => {
  expect(desktop()).toBeNull();
});

test("the keys he presses are ones the app takes", () => {
  const all = [
    shortcutFrom(press("KeyD", "D", { ctrlKey: true, shiftKey: true }), false),
    shortcutFrom(press("KeyD", "∂", { altKey: true, metaKey: true }), true),
    shortcutFrom(press("Space", " ", { altKey: true, ctrlKey: true }), false),
    shortcutFrom(press("F9", "F9", { metaKey: true }), false),
    shortcutFrom(press("ArrowUp", "ArrowUp", { ctrlKey: true, shiftKey: true }), false),
  ];
  expect(all).toEqual(["Control+Shift+D", "Command+Alt+D", "Control+Alt+Space", "Super+F9", "Control+Shift+Up"]);
});

test("half a shortcut is not one yet", () => {
  expect(shortcutFrom(press("ControlLeft", "Control", { ctrlKey: true }), false)).toBeNull();
  expect(shortcutFrom(press("KeyD", "D", { shiftKey: true }), false)).toBeNull();
  expect(shortcutFrom(press("KeyD", "d"), false)).toBeNull();
  expect(shortcutFrom(press("KeyV", "v", { ctrlKey: true }), false)).toBeNull();
  expect(shortcutFrom(press("F4", "F4", { altKey: true }), false)).toBeNull();
});

test("each system writes them its own way", () => {
  expect(shortcutWords("Control+Shift+D", "darwin")).toEqual(["⌃", "⇧", "D"]);
  expect(shortcutWords("Super+Alt+D", "win32")).toEqual(["Win", "Alt", "D"]);
});
