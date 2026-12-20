import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const source = readFileSync(new URL("../../presence/roll.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const roll = new Function(`${source}; return { merge, markOf, age, LINGER_MS, roundStart, keeps, faded, closing, stack, corners, indent, sentAway };`)();

const words = (id, at) => ({ id, at, kind: "words" });
const reply = (id, at, more = {}) => ({ id, at, kind: "reply", persona: "diablo", ...more });
const ids = entries => entries.map(e => e.id);
const state = entries => entries.map(e => e.id + (e.live ? "*" : ""));

test("Diablo and Milim: sharp towards the orb, rounder across from it", () => {
    assert.deepEqual(roll.corners(false, true), { sharp: "tl", round: "br" });
    assert.deepEqual(roll.corners(false, false), { sharp: "tr", round: "bl" });
});

test("his own words mirror that, on either side of the orb", () => {
    assert.deepEqual(roll.corners(true, true), { sharp: "tr", round: "bl" });
    assert.deepEqual(roll.corners(true, false), { sharp: "tl", round: "br" });
});

test("staggered like texting: replies by his face, his own words across from it", () => {
    assert.deepEqual([roll.indent(false, true, 48), roll.indent(true, true, 48)], [0, 48]);
    assert.deepEqual([roll.indent(false, false, 48), roll.indent(true, false, 48)], [48, 0]);
});

test("four rounds roll on: new at the bottom, the ones before it stay in order", () => {
    let entries = [];
    let desk = [];
    for (let n = 0; n < 4; n++) {
        desk = [words(`w${n}`, 10 * n), reply(`r${n}`, 10 * n + 1)];
        entries = roll.merge(entries, desk);
        assert.equal(ids(entries).at(-1), `r${n}`);
    }
    assert.deepEqual(state(entries), ["w0", "r0", "w1", "r1", "w2", "r2", "w3*", "r3*"]);
});

test("a card that only ran out of time stays as history, a taken one does not", () => {
    const first = roll.merge([], [reply("a", 1), reply("b", 2)]);
    assert.deepEqual(state(roll.merge(first, [])), ["a", "b"]);
    assert.deepEqual(state(roll.merge(first, [], card => card.id === "a")), ["b"]);
});

test("a call or a reminder leaves when it is over", () => {
    const first = roll.merge([], [{ id: "call", at: 1, kind: "call" }, { id: "q", at: 2, kind: "reminder" }, reply("a", 3)]);
    assert.deepEqual(state(roll.merge(first, [])), ["a"]);
});

test("a practice card leaves when practice ends or waits", () => {
    const first = roll.merge([], [reply("a", 1), { id: "p", at: 2, kind: "practice" }]);
    assert.deepEqual(state(roll.merge(first, [])), ["a"]);
});

test("a card shown again under the same id after it went to history comes in at the bottom", () => {
    let entries = roll.merge([], [reply("a", 1), reply("b", 2)]);
    entries = roll.merge(entries, [reply("b", 2)]);
    entries = roll.merge(entries, [reply("b", 2), reply("a", 9)]);
    assert.deepEqual(state(entries), ["b*", "a*"]);
});

test("history keeps no buttons and nothing still growing", () => {
    const first = roll.merge([], [reply("a", 1, { question: "q1", choices: ["Yes"], growing: true })]);
    const card = roll.merge(first, [])[0].card;
    assert.equal(card.question, undefined);
    assert.equal(card.choices, undefined);
    assert.equal(card.growing, false);
});

test("a card that grows or comes back keeps its place", () => {
    let entries = roll.merge([], [reply("a", 1), words("w", 2), reply("b", 3)]);
    entries = roll.merge(entries, [reply("b", 3)]);
    entries = roll.merge(entries, [reply("a", 1, { big: "more" }), reply("b", 3)]);
    assert.deepEqual(state(entries), ["a*", "w", "b*"]);
    assert.equal(entries[0].card.big, "more");
});

test("his words that arrive after the reply still stand before it", () => {
    let entries = roll.merge([], [reply("r", 5)]);
    entries = roll.merge(entries, [words("w", 4), reply("r", 5)]);
    assert.deepEqual(ids(entries), ["w", "r"]);
});

test("a bubble that made room does not come back while it is still on the desk", () => {
    assert.deepEqual(roll.merge([], [reply("a", 1), reply("b", 2)], null, { a: 1 }).map(e => e.id), ["b"]);
    assert.deepEqual(roll.merge([], [reply("a", 9)], null, { a: 1 }).map(e => e.id), ["a"], "shown anew it does");
});

test("what he said stays with the reply to it: that round is kept and not dimmed", () => {
    let entries = roll.merge([], [words("w0", 1), reply("r0", 2), words("w1", 3), reply("r1", 4)]);
    entries = roll.merge(entries, [reply("r1", 4)]);
    assert.equal(roll.roundStart(entries), 2);
    assert.deepEqual(entries.map((e, i) => roll.keeps(entries, i)), [false, false, true, true]);
    assert.deepEqual(entries.map((e, i) => roll.faded(entries, i)), [true, true, false, false]);
});

test("a reply still being said is kept when he talks over it", () => {
    const entries = roll.merge([], [reply("r", 1, { spoken: "speaking" }), words("w", 2)]);
    assert.equal(roll.keeps(entries, 0), true);
});

test("when the talk is over the history closes and only what asks for something stays", () => {
    let entries = roll.merge([], [{ id: "q", at: 0, kind: "reminder" }, words("w", 1), reply("r", 2)]);
    assert.equal(roll.closing(entries), entries, "a reply is still up");
    entries = roll.merge(entries, [{ id: "q", at: 0, kind: "reminder" }]);
    assert.deepEqual(state(roll.closing(entries)), ["q*"]);
});

const at = (heights, more = {}) => roll.stack(heights.map(h => ({ h })), { faceY: 700, screenH: 1440, edge: 12, gap: 10, most: 900, count: 10, ...more });

test("the newest hangs level with his face and the older ones rise from there", () => {
    const got = at([100, 80, 120]);
    assert.deepEqual(got.y, [700 - 10 - 80 - 10 - 100, 700 - 10 - 80, 700]);
    assert.equal(got.bottom, 820);
});

test("a new bubble comes in at the bottom and the others move up by its height", () => {
    const before = at([100, 80]), after = at([100, 80, 120]);
    assert.equal(before.y[1], 700);
    assert.equal(after.y[1], 700 - 10 - 80);
    assert.equal(before.y[0] - after.y[0], 90);
});

test("with the pointer below him, or no room under his face, the stack stands above it", () => {
    assert.equal(at([100, 120], { over: true }).bottom, 700);
    assert.equal(at([100, 120], { faceY: 1400 }).bottom, 1400);
});

test("the oldest make room first, and the newest never does", () => {
    const got = at([300, 300, 300, 300], { most: 650 });
    assert.deepEqual(got.y.map(y => y !== null), [false, false, true, true]);
    assert.deepEqual(at([2000], { most: 100 }).y.map(y => y !== null), [true]);
    assert.deepEqual(at([10, 10, 10], { count: 2 }).y.map(y => y !== null), [false, true, true]);
});

test("the round being talked about is kept past the usual height, while it fits the screen", () => {
    const items = [{ h: 200 }, { h: 500, keep: true }, { h: 500, keep: true }];
    const o = { faceY: 700, screenH: 1440, edge: 12, gap: 10, most: 900, count: 10 };
    assert.deepEqual(roll.stack(items, o).y.map(y => y !== null), [false, true, true]);
    assert.deepEqual(roll.stack(items, { ...o, screenH: 960 }).y.map(y => y !== null), [false, false, true]);
});

test("a reminder is never the one that makes room, however tall the round is", () => {
    const items = [{ h: 200, keep: true, pinned: true }, { h: 500, keep: true }, { h: 700, keep: true }];
    const got = roll.stack(items, { faceY: 480, screenH: 960, edge: 12, gap: 10, most: 624, count: 10 });
    assert.deepEqual(got.y.map(y => y !== null), [true, false, true]);
});

test("the stack is on the screen wherever he is, on a monitor wide and low", () => {
    for (const faceY of [20, 62, 480, 900, 950]) {
        for (const over of [false, true]) {
            const got = at([120, 90, 150, 90, 150], { faceY, over, screenH: 960, most: 624 });
            const shown = got.y.filter(y => y !== null);
            assert.ok(shown[0] >= 12 && got.bottom <= 948, JSON.stringify({ faceY, over, got }));
            assert.equal(got.top, shown[0]);
        }
    }
});

test("sent away, that one's replies leave the conversation and the old words with them", () => {
    const away = { milim: 50 };
    assert.equal(roll.sentAway(reply("m", 40, { persona: "milim" }), away, true), true);
    assert.equal(roll.sentAway(reply("d", 40), away, true), false);
    assert.equal(roll.sentAway(reply("m", 60, { persona: "milim" }), away, true), false, "said after");
    assert.equal(roll.sentAway({ ...words("w", 40), to: "milim" }, away, false), true);
    assert.equal(roll.sentAway({ ...words("w", 40), to: "diablo" }, away, false), false, "said to the other one");
    assert.equal(roll.sentAway({ ...words("w", 40), to: "milim" }, away, true), false);
});

const live = card => ({ id: card.id, at: card.at, card, live: true });
const past = card => ({ id: card.id, at: card.at, card, live: false });
const linger = [3000, 2000, 1000];

function run(entries, ms, held) {
    let got = roll.age({}, entries, 500, held, linger);
    for (let t = 500; t <= ms; t += 500)
        got = roll.age(got.ages, entries, 500, held, linger);
    return got;
}

test("older bubbles run out on their own, the oldest first, and the newest never does", () => {
    const entries = [past(reply("a", 1)), past(reply("b", 2)), past(reply("c", 3)), past(reply("d", 4))];
    assert.deepEqual(run(entries, 500).spent, []);
    assert.deepEqual(run(entries, 1000).spent, ["a"]);
    assert.deepEqual(run(entries, 2000).spent, ["a", "b"]);
    assert.deepEqual(run(entries, 60000).spent, ["a", "b", "c"]);
});

test("the real timings leave an older line 20 to 40 seconds, longest just above the newest", () => {
    assert.ok(roll.LINGER_MS.every(ms => ms >= 20000 && ms <= 40000));
    assert.deepEqual([...roll.LINGER_MS].sort((a, b) => b - a), roll.LINGER_MS);
});

test("what waits on him stays as long as it is pending", () => {
    const waiting = [
        live({ id: "call", at: 1, kind: "call" }),
        live({ id: "remind", at: 2, kind: "reminder" }),
        live({ id: "cut-off", at: 2.5, kind: "cut-off" }),
        live({ id: "coach", at: 3, kind: "practice" }),
        live(reply("ask", 4, { question: "q1", choices: ["Yes", "No"] })),
        live(reply("run", 5, { code: [{ text: "ls", run: true }] })),
        live(reply("typing", 6, { growing: true })),
        live(reply("saying", 7, { spoken: "speaking" })),
        live(reply("busy", 8)),
    ];
    const entries = [...waiting, live(reply("new", 9))];
    assert.deepEqual(run(entries, 60000, card => card.id === "busy").spent, []);
});

test("in coach mode the old replies leave while the practice card stays", () => {
    const entries = [past(words("w", 1)), live({ id: "coach", at: 2, kind: "practice" }), past(reply("r1", 3)), past(reply("r2", 4))];
    assert.deepEqual(run(entries, 60000).spent, ["w", "r1", "r2"]);
});

test("what he said stays while the reply to it is still coming", () => {
    const entries = [past(reply("old", 1)), live(words("w", 2)), live(reply("r", 3, { spoken: "speaking" }))];
    assert.deepEqual(run(entries, 60000).spent, ["old"]);
});

test("what he said stays while he is still being thought about", () => {
    const entries = [past(words("w", 1)), live(reply("ack", 2))];
    assert.deepEqual(run(entries, 60000).spent, ["w"]);
    let got = roll.age({}, entries, 500, null, linger, true);
    got = roll.age(got.ages, entries, 60000, null, linger, true);
    assert.deepEqual(got.spent, []);
});

test("a bubble that changes starts its wait again, one that only went into history does not", () => {
    const first = [live(reply("a", 1, { growing: false })), live(reply("b", 2))];
    let got = run(first, 1500);
    got = roll.age(got.ages, [past(reply("a", 1, { growing: false })), first[1]], 500, null, linger);
    assert.equal(got.ages.a.t, 2000);
    got = roll.age(got.ages, [live(reply("a", 1, { big: "more" })), first[1]], 500, null, linger);
    assert.equal(got.ages.a.t, 0);
});

test("a bubble that faded away stays away until it says something new", () => {
    const card = reply("a", 1);
    const gone = { a: roll.markOf(card) };
    assert.deepEqual(ids(roll.merge([], [card, reply("b", 2)], null, gone)), ["b"]);
    assert.deepEqual(ids(roll.merge([], [reply("a", 1, { big: "more" }), reply("b", 2)], null, gone)), ["a", "b"]);
});

test("a question held for his pick is not pushed off by a longer answer", () => {
    const entries = roll.merge([], [{ id: "q", kind: "ask", at: 1, held: true }, { id: "a", kind: "reply", at: 2 }], null, null);
    assert.equal(roll.keeps(entries, 0), true);
    const items = entries.map((e, i) => ({ h: 600, keep: roll.keeps(entries, i), pinned: e.card.held === true }));
    const got = roll.stack(items, { faceY: 300, over: false, screenH: 1080, most: 702, count: 4, gap: 8, edge: 12 });
    assert.ok(got.y.every(y => y !== null));
});
