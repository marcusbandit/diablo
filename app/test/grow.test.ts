import { describe, expect, test } from "bun:test";

import { type Grown, grow, parse, steady } from "../src/markdown";

const REPLY = [
  "## The shelf",
  "Three boards on the long wall, **220 cm** wide. The drawing is at [example.com/shelf](https://example.com/shelf).",
  "1. Cut the boards to 220 cm\n2. Sand them, twice\n\n   and wipe them\n3. Oil them",
  "- [x] Boards measured\n- [ ] Brackets bought",
  "| Part | Price |\n|---|---|\n| Oak board | 310 kr |\n| Brackets | 96 kr |",
  "```sh\nshelf plan --width 220\n\nshelf order\n```",
  "> The wall is plaster.\n>\n> ```\n> long anchors\n>\n> only\n> ```",
  "Say the word and I order the brackets with `shelf order`.",
  "~~~\nan open fence\n\nstill open",
].join("\n\n");

describe("a reply that grows", () => {
  test("reads the same as the whole of it at every length", () => {
    let grown: Grown | null = null;
    for (let end = 0; end <= REPLY.length; end++) {
      const text = REPLY.slice(0, end);
      grown = grow(grown, text);
      expect(grown.blocks).toEqual(parse(text));
    }
  });

  test("blocks that did not change are the same objects", () => {
    const one = grow(null, "First.\n\nSecond.\n\nThi");
    const two = grow(one, "First.\n\nSecond.\n\nThird and more");
    expect(two.blocks[0]).toBe(one.blocks[0]);
    expect(two.blocks[1]).toBe(one.blocks[1]);
    expect(two.blocks[2]).not.toBe(one.blocks[2]);
    const list = grow(null, "- one\n- two\n- thr");
    expect(grow(list, "- one\n- two\n- three").blocks[0]).toBe(list.blocks[0]);
  });

  test("a rewrite of what was settled is read again", () => {
    const one = grow(null, "First.\n\nSecond.\n\nThird");
    expect(grow(one, "Other.\n\nSecond.").blocks).toEqual(parse("Other.\n\nSecond."));
  });

  test("a long reply costs the open paragraph, not the whole", () => {
    const long = Array.from({ length: 400 }, (_, i) => `Paragraph ${i} with some **bold** words and a [link](https://example.com/${i}).`).join("\n\n");
    let grown = grow(null, long);
    const start = performance.now();
    for (let i = 0; i < 200; i++) grown = grow(grown, `${long}\n\n${"word ".repeat(i)}`);
    const each = (performance.now() - start) / 200;
    const whole = performance.now();
    parse(long);
    expect(each).toBeLessThan(performance.now() - whole + 1);
  });
});

describe("words still being written", () => {
  test("a table shows once it is one", () => {
    const table = "Free:\n| A | B |\n| --- | --- |\n| one | two |\n| three | four |\n\nDone.";
    for (let end = 0; end <= table.length; end++) {
      const seen = steady(table.slice(0, end));
      if (seen.includes("| A")) expect(seen).toContain("| --- | --- |");
    }
    expect(steady(table)).toBe(table);
  });


  test("marks that are not closed yet never show", () => {
    expect(steady("It is **220")).toBe("It is **220**");
    expect(steady("It is **")).toBe("It is ");
    expect(steady("It is **220*")).toBe("It is **220**");
    expect(steady("Run `shelf")).toBe("Run `shelf`");
    expect(steady("See [the drawing](https://exa")).toBe("See the drawing");
    expect(steady("Done **now**.")).toBe("Done **now**.");
    expect(steady("```sh\nls **")).toBe("```sh\nls **");
  });

  test("a finished reply is left as it is", () => {
    const done = REPLY.replace("~~~\nan open fence\n\nstill open", "Done.");
    expect(steady(done)).toBe(done);
  });
});
