// The orb's usage tally in presence/faceuse.js, run in node: `node --test tests/presence/faceuse.test.mjs`.
import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const source = readFileSync(new URL("../../presence/faceuse.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const use = new Function(`${source}; return { empty, shown, worn, credit, count, remember, isEmpty, merge };`)();

test("an assembled face shows eyes and a mouth, a whole mood only its face, a hidden orb nothing", () => {
    assert.deepEqual(use.shown(true, true, "wide", "rest", "listening"), { eyes: "wide", mouths: "rest", faces: "" });
    assert.deepEqual(use.shown(true, false, "neutral", "rest", "asleep"), { eyes: "", mouths: "", faces: "asleep" });
    assert.deepEqual(use.shown(false, true, "wide", "rest", "listening"), { eyes: "", mouths: "", faces: "" });
});

test("time goes to what was showing, and a new drawing counts once per time it comes up", () => {
    const t = use.empty();
    const a = use.shown(true, true, "wide", "rest", "listening");
    const b = use.shown(true, true, "wide", "open", "talking");
    use.count(t, "diablo", {}, a);
    use.credit(t, "diablo", a, 1500);
    use.count(t, "diablo", a, b);
    use.credit(t, "diablo", b, 250);
    assert.deepEqual(t.personas.diablo.eyes.wide, { ms: 1750, shows: 1 });
    assert.deepEqual(t.personas.diablo.mouths.rest, { ms: 1500, shows: 1 });
    assert.deepEqual(t.personas.diablo.mouths.open, { ms: 250, shows: 1 });
});

test("Milim's time is hers, and anything but milim counts as Diablo", () => {
    const t = use.empty();
    const a = use.shown(true, true, "happy", "ee", "talking");
    use.count(t, "milim", {}, a);
    use.credit(t, "milim", a, 400);
    use.credit(t, "", a, 100);
    assert.equal(t.personas.milim.eyes.happy.ms, 400);
    assert.equal(t.personas.diablo.eyes.happy.ms, 100);
});

test("merging adds to the saved total and keeps when the count began", () => {
    const saved = use.merge(use.empty(), { personas: { diablo: { eyes: { wide: { ms: 10, shows: 1 } } } } }, 100);
    const next = use.merge(saved, { personas: { diablo: { eyes: { wide: { ms: 5, shows: 2 } }, faces: { asleep: { ms: 7, shows: 1 } } } } }, 200);
    assert.deepEqual(next.personas.diablo.eyes.wide, { ms: 15, shows: 3 });
    assert.deepEqual(next.personas.diablo.faces.asleep, { ms: 7, shows: 1 });
    assert.equal(next.since, 100);
    assert.equal(next.updated, 200);
    assert.equal(use.isEmpty(use.empty()), true);
    assert.equal(use.merge(null, use.empty(), 5).since, 5);
});

test("a blink counts once for the closed eyes and the look it opens onto is not counted again", () => {
    const t = use.empty();
    let was = {};
    for (const eyes of ["wide", "closed", "wide", "closed", "wide", "thinking"]) {
        const now = use.shown(true, true, eyes, "rest", "thinking");
        use.count(t, "diablo", was, now);
        was = use.remember(was, now);
    }
    assert.equal(t.personas.diablo.eyes.wide.shows, 1);
    assert.equal(t.personas.diablo.eyes.closed.shows, 2);
    assert.equal(t.personas.diablo.eyes.thinking.shows, 1);
});

test("a gap longer than the orb could have seen is capped", () => {
    const t = use.empty();
    use.credit(t, "diablo", use.shown(true, true, "proud", "rest", "proud"), 8 * 3600 * 1000);
    assert.equal(t.personas.diablo.eyes.proud.ms, 70000);
});

test("a drawn face of Milim's is counted by itself, its talking mouth beside it, from the day they came", () => {
    const t = use.empty();
    const quiet = use.worn(true, "pout-1", "");
    const talks = use.worn(true, "pout-1", "open");
    use.count(t, "milim", {}, quiet);
    use.credit(t, "milim", quiet, 900);
    use.count(t, "milim", use.remember({}, quiet), talks);
    use.credit(t, "milim", talks, 100);
    assert.deepEqual(t.personas.milim, { eyes: {}, mouths: { open: { ms: 100, shows: 1 } }, faces: {}, drawn: { "pout-1": { ms: 1000, shows: 1 } } });
    assert.deepEqual(use.worn(false, "pout-1", "open"), use.shown(false));
    const saved = use.merge(use.merge(use.empty(), { personas: { diablo: { eyes: { wide: { ms: 1, shows: 1 } } } } }, 100), t, 200);
    assert.equal(saved.personas.milim.drawnSince, 200);
    assert.equal(saved.personas.diablo.drawnSince, undefined);
    assert.equal(use.merge(saved, t, 300).personas.milim.drawnSince, 200);
});

test("a tally from when only Milim had drawings keeps her date, and his start on their own", () => {
    const his = use.empty();
    use.count(his, "diablo", {}, use.worn(true, "calm", ""));
    const saved = use.merge({ since: 100, drawnSince: 150, personas: {} }, his, 300);
    assert.equal(saved.personas.diablo.drawnSince, 300);
    assert.equal(saved.drawnSince, 150);
    const hers = use.empty();
    use.count(hers, "milim", {}, use.worn(true, "pout-1", ""));
    assert.equal(use.merge(saved, hers, 400).personas.milim.drawnSince, 150);
});
