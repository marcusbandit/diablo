import { describe, expect, test } from "bun:test";
import { Glob } from "bun";

import { lifted, MENU_GAP, menuBottom, under } from "../src/dock";

const PAD = 10;
const BAR = 24;
const KEYBOARD = 336;
const at = (progress: number) => ({ height: -KEYBOARD * progress, progress });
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

test("every page with a composer has the layer its menus are drawn in", async () => {
  const pages: string[] = [];
  for (const dir of ["app", "src"]) {
    const root = `${import.meta.dir}/../${dir}`;
    for await (const file of new Glob("**/*.tsx").scan(root)) {
      const text = await Bun.file(`${root}/${file}`).text();
      if (!text.includes("<Composer ")) continue;
      pages.push(file);
      expect({ file, layer: text.includes("<MenuLayer ") }).toEqual({ file, layer: true });
    }
  }
  expect(pages.length).toBeGreaterThan(2);
});
