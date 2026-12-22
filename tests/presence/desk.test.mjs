import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const load = (file, names) => new Function(readFileSync(new URL(`../../presence/${file}`, import.meta.url), "utf8").replace(/^\.pragma library$/m, "") + `\nreturn { ${names} };`)();
const Desk = load("desk.js", "on, isLiveMode, status, answer, readMs, islandTakes, controlling, waits, cards, moves, intro, target");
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

test("the introduction has a short step for every step of it, and nothing for anything else", () => {
    const live = readFileSync(new URL("../../voice/modules/live/live.py", import.meta.url), "utf8");
    const steps = [...live.match(/STEPS = \(([^)]*)\)/)[1].matchAll(/"(\w+)"/g)].map(found => found[1]);
    assert.ok(steps.length >= 3);
    steps.forEach((step, i) => {
        const got = Desk.intro(step);
        assert.ok(got && got.title.length > 2 && got.title.length <= 24, step);
        assert.ok(got.say.length >= 1 && got.say.every(said => said.length <= 24), step);
        assert.equal(got.index, i, step);
        assert.equal(got.count, steps.length, step);
    });
    assert.match(Desk.intro("type").title, /type/i);
    assert.equal(Desk.intro(null), null);
    assert.equal(Desk.intro("toString"), null);
});

test("the field names a control on screen only when there is no place for a ring, and never quotes his words", () => {
    assert.equal(Desk.target(null), null);
    assert.equal(Desk.target({ box: [1, 2, 3, 4], name: "Sound", state: "guess" }), null);
    assert.equal(Desk.target({ box: null, name: "", state: "tie", ties: [[1, 2, 3, 4]] }), null);
    assert.deepEqual({ ...Desk.target({ box: null, name: "Sound", state: "pressed" }) }, { name: "Sound", state: "pressed" });
    assert.equal(Desk.target({ box: null, name: "Send", state: "hold" }).state, "hold");
    for (const state of ["seek", "notice", "failed", "stuck", "lost", "shut"])
        assert.equal(Desk.target({ box: null, name: "scroll down to the printers please", state }), null, state);
});

test("the field says a short status and nothing he or they said", () => {
    const on = ring => ({ on: true, ring });
    const st = (desk, live, opts) => { const got = Desk.status(desk, live, opts); return `${got.tone}:${got.text}`; };
    const words = "Rule: when I clap go fullscreen";
    assert.equal(st({ live_mode: true }, {}), "listen:Listening");
    assert.equal(st({ live_mode: true, hearing: true }, {}, { hearing: true }), "hear:Listening");
    assert.equal(st({ live_mode: true, muted: true }, on({ state: "hold" })), "mute:Muted");
    assert.equal(st({}, on({ box: [1, 2, 3, 4], state: "guess" })), "work:Working on it");
    assert.equal(st({}, on({ box: [1, 2, 3, 4], state: "pressed" })), "ok:Done");
    assert.equal(st({}, on({ box: [1, 2, 3, 4], state: "hold" })), "hold:Waiting for a yes");
    assert.equal(st({}, on({ state: "tie", ties: [[1, 2, 3, 4]] })), "pick:Say a number");
    assert.equal(st({}, on({ name: "printers", state: "seek" })), "work:Scrolling");
    assert.equal(st({}, on({ box: [1, 2, 3, 4], name: "Printers", state: "found" })), "ok:Found it");
    assert.equal(st({}, on({ name: words, state: "notice" })), "ok:Rule saved");
    assert.equal(st({}, on({ name: "no video playing in the browser", state: "failed" })), "fail:Couldn't do that");
    assert.match(st({}, on({ state: "stuck" })), /^fail:.*undo/);
    assert.match(st({}, on({ state: "lost" })), /^fail:.*find/);
    assert.match(st({}, on({ state: "shut" })), /^fail:.*type/);
    assert.equal(st({}, { on: true, queued: 2 }), "work:Working on it");
    assert.equal(Desk.status({}, { on: true, queued: 2 }).queued, 2);
    assert.equal(st({}, { on: false, ring: { state: "hold", box: [1, 2, 3, 4] } }), "listen:Listening");
    assert.equal(st({}, null, { busy: true }), "work:Working on it");
    assert.equal(st({ live_mode: true, message: { text: "It is 14 degrees", at: 99 } }, {}), "listen:Listening");
});

test("an answer in live mode is a card that goes once it has been read", () => {
    const desk = (text, at) => ({ live_mode: true, message: { text, at } });
    assert.equal(Desk.answer({}, 100000), null);
    assert.equal(Desk.answer(desk("It is fourteen degrees and dry.", 99), 100000).text, "It is fourteen degrees and dry.");
    assert.equal(Desk.answer(desk("It is fourteen degrees and dry.", 80), 100000), null);
    const long = "word ".repeat(80);
    assert.ok(Desk.readMs(long) > Desk.readMs("short"));
    assert.ok(Desk.readMs(long) <= 20000 && Desk.readMs("") >= 5000);
});

test("live mode keeps the hub's cards away", () => {
    assert.equal(Desk.isLiveMode({ live_mode: true, held: true }), true);
    assert.equal(Desk.isLiveMode({ held: true }), false);
    assert.deepEqual(Desk.cards([{ id: "a", kind: "reply", at: 101 }], [], 100, 110, true), []);
});
