// A reply's normal and expressive text in presence/cues.js, run in node: `node --test tests/presence/cues.test.mjs`.
import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const source = readFileSync(new URL("../../presence/cues.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const cues = new Function(`${source}; return { shown, markdown, voiceName, dropped };`)();

test("a reply shows its cues only when they are wanted and kept", () => {
    assert.equal(cues.shown("Done.", "[calm] Done.", false), "Done.");
    assert.equal(cues.shown("Done.", "[calm] Done.", true), "[calm] Done.");
    assert.equal(cues.shown("Done.", "", true), "Done.");
});

test("cues are set as code and ordinary brackets are left alone", () => {
    assert.equal(cues.markdown("See [1], sir. Off.", "[calm] See [1], sir. <soft>Off.</soft>"), "`[calm]` See [1], sir. `<soft>`Off.`</soft>`");
    assert.equal(cues.markdown("[a link](https://example.com)", "[a link](https://example.com)"), "[a link](https://example.com)");
});

test("cues that touch each other or code still read as written", () => {
    assert.equal(cues.markdown("Hi", "[happy][break] Hi"), "`[happy][break]` Hi");
    assert.equal(cues.markdown("Run `ls` now", "Run <soft>`ls`</soft> now"), "Run `<soft>`\u200b`ls`\u200b`</soft>` now");
});

test("the voice is named, and a backup voice that got no cues shows", () => {
    assert.equal(cues.voiceName({ engine: "fish", model: "s3-pro" }), "Fish s3-pro");
    assert.equal(cues.voiceName({ engine: "kokoro", model: "kokoro-82m" }), "Kokoro");
    assert.equal(cues.voiceName(null), "");
    assert.equal(cues.dropped("Done.", "[calm] Done.", { engine: "cartesia", cues: false }), true);
    assert.equal(cues.dropped("Done.", "[calm] Done.", { engine: "fish", cues: true }), false);
    assert.equal(cues.dropped("Done.", "Done.", { engine: "fish", cues: false }), false);
    assert.equal(cues.dropped("Done.", "[calm] Done.", null), false);
});
