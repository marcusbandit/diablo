import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const load = (file, names) => new Function(readFileSync(new URL(`../../presence/${file}`, import.meta.url), "utf8").replace(/^\.pragma library$/m, "") + `\nreturn { ${names} };`)();
const Desk = load("desk.js", "on, isLiveMode, liveLabel, islandTakes, controlling, words, waits, cards, moves, hint, target");
const Place = load("place.js", "answerSpot");

test("the field is there while the mode is on, held or not yet run out", () => {
    assert.equal(Desk.on({ held: true, until: 0 }, 100), true);
    assert.equal(Desk.on({ until: 110 }, 100), true);
    assert.equal(Desk.on({ until: 90 }, 100), false);
    assert.equal(Desk.on({}, 100), false);
    assert.equal(Desk.on(null, 100), false);
});

test("it stays past the end while he is answered, and an end written down counts at once", () => {
    const ranOut = { until: 90, at: 60 };
    assert.equal(Desk.controlling(ranOut, 100, true, true), true);
    assert.equal(Desk.controlling(ranOut, 100, true, false), false);
    assert.equal(Desk.controlling(ranOut, 100, false, true), false);
    assert.equal(Desk.controlling({ held: false, until: 90, at: 90, line: null }, 100, true, true), false);
});

test("the words stay while they are worked on and go once done", () => {
    const desk = (state, ago) => ({ at: 100 - ago, line: { text: "open this", state, at: 100 - ago } });
    assert.equal(Desk.words(desk("live", 1), 100000, false), "open this");
    assert.equal(Desk.words(desk("said", 30), 100000, true), "open this");
    assert.equal(Desk.words(desk("said", 30), 100000, false), "");
    assert.equal(Desk.words(desk("done", 1), 100000, false), "open this");
    assert.equal(Desk.words(desk("done", 2), 100000, true), "");
    assert.equal(Desk.words({ line: null }, 100000, true), "");
});

test("only the newest answer since the mode began shows, and whatever waits on him", () => {
    const reply = (id, at, more) => ({ id, kind: "reply", at, ...more });
    const ids = cards => cards.map(c => c.id);
    assert.deepEqual(ids(Desk.cards([reply("old", 50), reply("a", 101), reply("b", 102), { id: "w", kind: "words", at: 103 }], [], 100, 110)), ["b"]);
    assert.deepEqual(ids(Desk.cards([{ id: "due", kind: "reminder", question: "q", at: 10 }, { id: "call", kind: "call", at: 5 }, reply("a", 101)], [], 100, 110)), ["due", "call", "a"]);
    assert.deepEqual(ids(Desk.cards([reply("a", 101, { spoken: "done", until: 105 })], [], 100, 108)), ["a"]);
    assert.deepEqual(ids(Desk.cards([reply("a", 101, { spoken: "done", until: 105 })], [], 100, 110)), []);
    assert.deepEqual(ids(Desk.cards([reply("a", 101, { spoken: "done", until: 105, visuals: [{}] })], [], 100, 110)), ["a"]);
});

test("a question asked in the mode gets a card with its choices, once", () => {
    const need = { id: "q1", kind: "question", title: "Send it?", text: "To Alex.", since: 105, choices: ["Yes", "No"], lines: ["Subject: Friday"] };
    const [card] = Desk.cards([], [need], 100, 110);
    assert.equal(card.question, "q1");
    assert.deepEqual(card.choices, ["Yes", "No"]);
    assert.equal(card.held, true);
    assert.deepEqual(card.lines, ["To Alex.", "Subject: Friday"]);
    assert.ok(Desk.waits(card));
    assert.equal(Desk.cards([{ id: "due", question: "q1", at: 104 }], [need], 100, 110).length, 1);
    assert.equal(Desk.cards([], [{ ...need, since: 50 }], 100, 110).length, 0);
    assert.equal(Desk.cards([], [{ ...need, kind: "task" }], 100, 110).length, 0);
});

test("the field goes below what the island shows in its place", () => {
    assert.equal(Desk.islandTakes("hidden"), 0);
    assert.equal(Desk.islandTakes(""), 0);
    assert.ok(Desk.islandTakes("compact") > 40);
    assert.ok(Desk.islandTakes("alert") > 190);
});

test("a new card comes to the cursor, unless one he must answer already stands somewhere", () => {
    const ask = { id: "q", question: "q" }, a = { id: "a" }, b = { id: "b" };
    assert.equal(Desk.moves([], [a]), true);
    assert.equal(Desk.moves(["a"], [a]), false);
    assert.equal(Desk.moves(["a"], [b]), true);
    assert.equal(Desk.moves(["q"], [ask, a]), false);
    assert.equal(Desk.moves(["a"], [ask]), true);
});

test("an answer opens beside the cursor, on the side and the height with room", () => {
    const screen = { w: 5120, h: 1440 };
    const at = (x, y) => Place.answerSpot({ x, y }, 500, screen, 12);
    assert.deepEqual(at(1000, 300), { x: 1020, y: 308, right: true, over: false });
    assert.deepEqual(at(5000, 300), { x: 4480, y: 308, right: false, over: false });
    assert.equal(at(1000, 1400).over, true);
    assert.equal(at(0, 0).x, 20);
    assert.ok(Place.answerSpot({ x: 300, y: 10 }, 500, { w: 600, h: 400 }, 12).x >= 12);
});

test("the introduction has a short line for every step of it, and nothing for anything else", () => {
    const live = readFileSync(new URL("../../voice/live.py", import.meta.url), "utf8");
    const steps = [...live.match(/STEPS = \(([^)]*)\)/)[1].matchAll(/"(\w+)"/g)].map(found => found[1]);
    assert.ok(steps.length >= 3);
    for (const step of steps)
        assert.ok(Desk.hint(step).length > 5 && Desk.hint(step).length <= 48, step);
    assert.equal(Desk.hint(null), "");
    assert.equal(Desk.hint("toString"), "");
});

test("the field names a target only when there is no place for a ring", () => {
    assert.equal(Desk.target(null), null);
    assert.equal(Desk.target({ box: [1, 2, 3, 4], name: "Sound", state: "guess" }), null);
    assert.equal(Desk.target({ box: null, name: "", state: "tie", ties: [[1, 2, 3, 4]] }), null);
    assert.equal(Desk.target({ box: null, name: "Sound", state: "pressed" }).name, "Sound");
    assert.equal(Desk.target({ box: null, name: "", state: "stuck" }).state, "hold");
    assert.match(Desk.target({ box: null, name: "", state: "lost" }).name, /find/);
    assert.match(Desk.target({ box: null, name: "", state: "shut" }).name, /type/);
    assert.match(Desk.hint("type"), /type/);
    assert.deepEqual({ ...Desk.target({ box: null, name: "printers", state: "seek" }) }, { name: "printers", state: "guess" });
    assert.deepEqual({ ...Desk.target({ box: null, name: "no video playing", state: "failed" }) }, { name: "no video playing", state: "hold" });
    assert.match(Desk.target({ box: null, name: "", state: "failed" }).name, /finish/i);
    assert.deepEqual({ ...Desk.target({ box: null, name: "Rule: clap -> fullscreen", state: "notice" }) }, { name: "Rule: clap -> fullscreen", state: "guess" });
});

test("live mode hides Diablo cards and formats listening, muted, queued, and silent messages", () => {
    assert.equal(Desk.isLiveMode({ live_mode: true, held: true }), true);
    assert.equal(Desk.isLiveMode({ held: true }), false);
    assert.equal(Desk.liveLabel({ live_mode: true, muted: false }, {}, 100000), "Listening");
    assert.equal(Desk.liveLabel({ live_mode: true, muted: true }, {}, 100000), "Muted");
    assert.equal(Desk.liveLabel({ live_mode: true, muted: false }, { queued: 3 }, 100000), "Listening · 3 queued");
    assert.equal(Desk.liveLabel({ live_mode: true, muted: false, message: { text: "Background task done", at: 95 } }, {}, 100000), "Background task done");
    assert.equal(Desk.liveLabel({ live_mode: true, muted: false, message: { text: "Old message", at: 80 } }, {}, 100000), "Listening");
    assert.deepEqual(Desk.cards([{ id: "a", kind: "reply", at: 101 }], [], 100, 110, true), []);
});
