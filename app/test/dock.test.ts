import { describe, expect, test } from "bun:test";

import { lifted, MENU_GAP, menuBottom, under } from "../src/dock";

const PAD = 10;
const BAR = 24;
const KEYBOARD = 336;
const at = (progress: number) => ({ height: -KEYBOARD * progress, progress });
/** The top of the composer's pill, up from the bottom of the page, as the page lays it out. */
const pillTop = (keys: { height: number; progress: number }, pill: number) => lifted(keys) + under(keys, BAR, PAD) + pill;

describe("a menu over the composer", () => {
  test("sits just above the pill at every moment of the keyboard, for a short and a long draft", () => {
    for (const progress of [0, 0.01, 0.25, 0.5, 0.75, 0.99, 1]) {
      for (const pill of [52, 76, 172]) {
        expect(menuBottom(at(progress), BAR, PAD, pill) - pillTop(at(progress), pill)).toBeCloseTo(MENU_GAP);
      }
    }
  });

  test("keeps nothing of the keyboard once it has closed", () => {
    expect(menuBottom(at(0), BAR, PAD, 76)).toBe(PAD + BAR + 76 + MENU_GAP);
  });

  test("leaves the navigation bar's room out while the keyboard covers it", () => {
    expect(menuBottom(at(1), BAR, PAD, 52)).toBe(KEYBOARD + PAD + 52 + MENU_GAP);
  });
});
