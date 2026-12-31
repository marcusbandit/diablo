import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const source = readFileSync(new URL("../../presence/markdown.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const { reply } = new Function(`${source}; return { reply };`)();

test("a reply with words, lists, tables, links and code stays as written", () => {
    for (const text of [
        "Done. **Bold** and *soft*, then [a link](https://example.com) and <https://example.com>.",
        "- one\n- two\n\n| a | b |\n|---|---|\n| `x` | 2 < 3 |",
        "Use `<div>` or `vec![1]` here.",
        "Before\n\n```html\n<img src=\"a.png\">\n```\n\nAfter",
        "![the chart](/tmp/chart.png)",
    ])
        assert.equal(reply(text), text);
});

test("a picture from the web is drawn as its link and a tag as its letters", () => {
    assert.equal(reply("![logo](https://example.com/a.png)"), "!\u2060[logo](https://example.com/a.png)");
    assert.equal(reply("![logo](//example.com/a.png)"), "!\u2060[logo](//example.com/a.png)");
    assert.equal(reply("![logo][one]\n\n[one]: https://example.com/a.png"), "!\u2060[logo][one]\n\n[one]: https://example.com/a.png");
    assert.equal(reply("<b>Hi</b>"), "<\u2060b>Hi<\u2060/b>");
});

test("a fenced block stays as written, in a list too, and text after it is read again", () => {
    assert.equal(reply("a\n```\n<b>\n```\n<b>"), "a\n```\n<b>\n```\n<\u2060b>");
    assert.equal(reply("~~~\n<b>\n~~~\n<b>"), "~~~\n<b>\n~~~\n<\u2060b>");
    assert.equal(reply("- a\n  ```sh\n  cat <file\n\n  ls\n  ```\n- <b>"), "- a\n  ```sh\n  cat <file\n\n  ls\n  ```\n- <\u2060b>");
});

test("where the code ends is unclear, everything is read as words", () => {
    for (const text of ["a ` b\n` <b> `", "\\` ` <b> `", "- ~~~\n~~~\n<b>", "- a\n  ```\n<b>\n  ```", "| a |\n|---|\n| b\n```\n<b>\n```",
        "Use `|` or ` here\n` <b> `", `${"`".repeat(33)} <b> ${"`".repeat(33)}`])
        assert.ok(reply(text).includes("<\u2060b>"), text);
    assert.equal(reply("| `a | <b>` |"), "| `a | <\u2060b>` |");
});

test("an address in angle brackets is kept only as a plain link", () => {
    assert.equal(reply("<ab:![x](https://example.com/a.png)>"), "<\u2060ab:!\u2060[x](https://example.com/a.png)>");
    assert.equal(reply("\\<ab:![x](https://example.com/a.png)>"), "\\<\u2060ab:!\u2060[x](https://example.com/a.png)>");
    assert.equal(reply("\\<https://example.com>"), "\\<\u2060https://example.com>");
});

test("a local picture is kept in a reply that names no addresses apart", () => {
    const named = "\n\n[a]: https://example.com/a.png";
    assert.equal(reply(`![a](/tmp/a.png)${named}`), `!\u2060[a](/tmp/a.png)${named}`);
    assert.equal(reply("![a](/tmp/a|b.png)"), "!\u2060[a](/tmp/a|b.png)");
});

test("control characters are left out", () => {
    for (const mark of ["\u0000", "\u0001", "\u000b", "\u001f", "\u007f"])
        assert.equal(reply(`![a](/x${mark}y)\n\tb`), "![a](/xy)\n\tb");
});

test("line endings are one kind and rules at the top stay rules", () => {
    assert.equal(reply("a\r\nb\rc"), "a\nb\nc");
    assert.equal(reply("---\na"), "\n---\na");
});
