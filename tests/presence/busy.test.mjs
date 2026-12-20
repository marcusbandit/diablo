// Diablo's busy state in presence/busy.js, run in node: `node --test tests/presence/busy.test.mjs`.
import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const source = readFileSync(new URL("../../presence/busy.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const busy = new Function(`${source}; return { isBusy, liveLine, ago, needsCount, moons, pillText, RECEIPT_MS };`)();

const anibeam = { id: "thread-1", state: "working", title: "Split the app core into modules" };

test("a working task card alone never makes him busy or gives him moons", () => {
    assert.equal(busy.isBusy([], false), false);
    assert.deepEqual(busy.moons([], [anibeam], false), []);
});

const words = { receipt: "Got it, after this step", seconds: "{s} s", minutes: "{m} min", hoursMinutes: "{h} h {m} min" };

test("the live line is his own turn's step and how long it has run, never a task card's title", () => {
    const turn = { words: "checking mail", origin: "voice", since: 1 };
    const live = { text: "Reading your mail", since: 100 };
    assert.equal(busy.liveLine(live, 0, [], 140_000, words), "");
    assert.equal(busy.liveLine(live, 0, [turn], 100_400, words), "Reading your mail");
    assert.equal(busy.liveLine(live, 0, [turn], 140_000, words), "Reading your mail · 40 s");
    assert.equal(busy.liveLine(live, 0, [turn], 280_000, words), "Reading your mail · 3 min");
    assert.ok(!busy.liveLine(live, 0, [turn], 140_000, words).includes(anibeam.title));
    assert.equal(busy.ago(3900, words), "1 h 5 min");
});

test("speaking to him mid-turn shows the receipt for a moment, then the live line again", () => {
    const turns = [{ words: "checking mail" }, { words: "thinking" }];
    const live = { text: "Reading your mail", since: 100 };
    assert.equal(busy.liveLine(live, 130, turns, 131_000, words), "Got it, after this step");
    assert.equal(busy.liveLine(live, 130, turns, 130_000 + busy.RECEIPT_MS, words), "Reading your mail · 35 s");
});

test("the needs count skips anything without an id", () => {
    assert.equal(busy.needsCount(null), 0);
    assert.equal(busy.needsCount([{ id: "q1" }, { id: "t1" }, {}, null]), 2);
});

test("while a turn of his runs, the task cards ride along as moons", () => {
    const turn = { words: "thinking", origin: "voice", since: 1 };
    const moons = busy.moons([turn], [anibeam, { id: "thread-2", state: "waiting" }], false);
    assert.deepEqual(moons.map(m => m.id), ["turn:voice:1", "task:thread-1", "task:thread-2"]);
    assert.equal(moons[2].waiting, true);
});

test("an answer the ears hold back still counts as his own", () => {
    assert.equal(busy.isBusy([], true), true);
    assert.deepEqual(busy.moons([], [], true), [{ id: "ears" }]);
});

test("a finished task card in the feed is never a moon", () => {
    const turn = { words: "thinking", origin: "voice", since: 1 };
    const moons = busy.moons([turn], [anibeam, { id: "d", state: "done" }, { id: "f", state: "failed" }], false);
    assert.deepEqual(moons.map(m => m.id), ["turn:voice:1", "task:thread-1"]);
});

const pill = s => busy.pillText({ mood: "asleep", moment: "", dictating: false, control: false, step: "", busy: false, ...s });

test("listening and speaking show on his face, with no pill", () => {
    for (const mood of ["listening", "waking", "speaking"]) {
        assert.equal(pill({ mood }), "");
        assert.equal(pill({ mood, busy: true }), "");
    }
    assert.equal(pill({}), "");
});

test("thinking and working have a pill", () => {
    assert.equal(pill({ mood: "thinking" }), "thinking");
    assert.equal(pill({ mood: "thinking", step: "transcribing" }), "transcribing");
    assert.equal(pill({ busy: true }), "working");
});

test("what nothing else spells out keeps its pill", () => {
    assert.equal(pill({ moment: "sorry", mood: "speaking" }), "sorry");
    assert.equal(pill({ dictating: true, mood: "listening" }), "dictating");
    assert.equal(pill({ control: true, mood: "listening" }), "speech control");
    assert.equal(pill({ control: true }), "speech control");
    assert.equal(pill({ control: true, mood: "speaking" }), "");
    assert.equal(pill({ mood: "off" }), "off");
    assert.equal(pill({ mood: "untrained" }), "trouble");
});
