import { describe, expect, test } from "bun:test";

import { above, BACK, compactRoom, EARLY, heldAbove, MEASURED, tallest } from "../src/composer";

const LETTER = 9;
const ROOM = 180;
const widthOf = (text: string) => text.length * LETTER;
const type = (text: string, was = false) => {
  const forms: boolean[] = [];
  for (let n = 1; n <= text.length; n++) {
    was = above(was, text.slice(0, n), widthOf(text.slice(0, n)), ROOM);
    forms.push(was);
  }
  return forms;
};
const turns = (forms: boolean[]) => forms.filter((f, i) => i > 0 && f !== forms[i - 1]).length;

describe("where the text stands", () => {
  test("empty and one short line stay in the compact row", () => {
    expect(above(false, "", 0, ROOM)).toBe(false);
    expect(above(false, "Hello there", 99, ROOM)).toBe(false);
  });

  test("it moves up before the line would wrap, once, and stays up", () => {
    const forms = type("a".repeat(60));
    const at = forms.indexOf(true) + 1;
    expect(at * LETTER).toBeLessThanOrEqual(ROOM);
    expect(at * LETTER).toBeGreaterThan(ROOM - EARLY);
    expect(turns(forms)).toBe(1);
  });

  test("a line break moves it up however short, and taking it out brings it back", () => {
    expect(above(false, "a\n", 9, ROOM)).toBe(true);
    expect(above(false, "\n", 0, ROOM)).toBe(true);
    expect(above(true, "a", 9, ROOM)).toBe(false);
  });

  test("a letter typed and deleted at the boundary does not bounce it", () => {
    let was = false;
    const forms: boolean[] = [];
    const edge = Math.ceil((ROOM - EARLY) / LETTER) + 1;
    for (let n = 0; n < 10; n++) {
      const text = "a".repeat(edge - (n % 2));
      was = above(was, text, widthOf(text), ROOM);
      forms.push(was);
    }
    expect(forms.every(Boolean)).toBe(true);
    expect(above(true, "a", ROOM - EARLY - BACK + 1, ROOM)).toBe(true);
    expect(above(true, "a", ROOM - EARLY - BACK, ROOM)).toBe(false);
  });

  test("sending empties it and the compact row is back at once", () => {
    expect(above(true, "", 900, ROOM)).toBe(false);
  });

  test("long text needs no measuring, and an unknown width changes nothing", () => {
    expect(above(false, "a".repeat(MEASURED + 1), 0, ROOM)).toBe(true);
    expect(above(true, "abc", 0, 0)).toBe(true);
    expect(above(false, "abc", 0, 0)).toBe(false);
  });
});

describe("its measures", () => {
  test("the compact room is what the buttons leave, the same in both forms", () => {
    expect(compactRoom(340, 40, [34, 40, 40], 4, 6)).toBe(340 - 40 - 4 - 38 - 44 - 44 - 12);
  });

  test("the tallest text is whole lines, fewer on a low screen", () => {
    for (const height of [380, 700, 860, 910, 1400]) expect((tallest(height, 25, 7.5) - 15) % 25).toBe(0);
    expect(tallest(380, 25, 7.5)).toBe(3 * 25 + 15);
    expect(tallest(1400, 25, 7.5)).toBe(6 * 25 + 15);
  });
});

describe("the field above the controls", () => {
  const RISE = 46;
  const ASIDE = 12;
  // The holder in a column `width` wide, the field `high` tall, with the field's own ease done (moved back by RISE and ASIDE).
  const at = (width: number, high: number) => {
    const h = heldAbove(RISE, ASIDE);
    const [{ translateX }, { translateY }] = h.transform;
    const box = { left: h.marginLeft + translateX, top: h.marginTop + translateY, right: width + translateX, bottom: h.marginTop + h.paddingTop + high + translateY };
    const field = { left: box.left + h.paddingLeft - ASIDE, top: box.top + h.paddingTop - RISE, right: box.right - ASIDE, bottom: box.bottom - RISE };
    return { h, box, field };
  };

  test("a tap anywhere in the text lands inside the holder, so Android hands it to the field", () => {
    for (const high of [40, 90, 200]) {
      const { box, field } = at(360, high);
      expect(field).toEqual({ left: 0, top: 0, right: 360, bottom: high });
      expect(box.left).toBeLessThanOrEqual(field.left);
      expect(box.top).toBeLessThanOrEqual(field.top);
      expect(box.right).toBeGreaterThanOrEqual(field.right);
      expect(box.bottom).toBeGreaterThanOrEqual(field.bottom);
    }
  });

  test("it takes the same room as before, a row of controls under the text", () => {
    const { h } = at(360, 90);
    expect(h.marginTop + h.paddingTop + h.marginBottom).toBe(RISE);
    expect(h.marginLeft + h.paddingLeft).toBe(0);
  });
});
