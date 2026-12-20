// The drawing of how he said a line, presence/tone.js, run in node: `node --test tests/presence/tone.test.mjs`.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const source = readFileSync(new URL("../../presence/tone.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const { label, runs, steps, beats, fit } = new Function(`${source}; return { label, runs, steps, beats, fit };`)();

test("the heading is what came of the second try, else what went wrong", () => {
  assert.equal(label({ kind: "early", result: "" }), "Fell too soon");
  assert.equal(label({ kind: "", result: "better" }), "All right now");
  assert.equal(label({ kind: "early", result: "same" }), "Fell too soon");
  assert.equal(label(null), "");
});

test("a mora without voice in it breaks his line", () => {
  assert.deepEqual(runs([[[0.5, 0]], [], [[0.2, 1], [0.8, 1]]]), [[[0.5, 0]], [[2.2, 1], [2.8, 1]]]);
  assert.deepEqual(runs(null), []);
});

test("a fall behind the last mora is drawn after it", () => {
  assert.deepEqual(steps({ moras: [["い", 0], ["ぬ", 1]], drop: true }), [[0, 0], [1, 0], [1, 1], [2, 1], [2, 0], [2.5, 0]]);
  assert.deepEqual(steps({ moras: [["み", 0], ["ず", 1]], drop: false }), [[0, 0], [1, 0], [1, 1], [2, 1]]);
});

test("bars stand only where the length was off, beside the mora in the middle", () => {
  const phrase = { held: [0.1, 0.05, 0.1, 0.3], off: [1] };
  assert.deepEqual(beats({ kind: "early" }, phrase), []);
  const [plain, short, , long] = beats({ kind: "short" }, phrase);
  assert.ok(Math.abs(plain - 2 / 3) < 1e-9 && Math.abs(short - 1 / 3) < 1e-9 && long === 1);
});

test("a whole sentence goes on rows before its morae get narrow, and no kana is wider than its mora", () => {
  const phrase = kana => ({ moras: kana.map(one => [one, 1]), drop: false });
  assert.deepEqual(fit([phrase(["い", "ぬ"])], 300, 18), { each: 64, kana: 20 });
  assert.deepEqual(fit([phrase(["あ", "し", "た", "は"]), phrase(["きょ", "う", "と", "に"]), phrase(["い", "き", "ま", "す", "か"])], 300, 18), { each: 34, kana: 16 });
  assert.ok(fit([phrase(Array(15).fill("か"))], 300, 18).each * 15 < 300);
});
