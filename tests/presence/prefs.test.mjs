// What the presence remembers about the central card, run in node: `node --test tests/presence/prefs.test.mjs`.
import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const source = readFileSync(new URL("../../presence/prefs.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const prefs = new Function(`${source}; return { read, write, mode, shownBig, news, hubDock };`)();

test("a settings file from before the card could move reads as it was", () => {
    assert.deepEqual(prefs.read({ follow: false }), { follow: false, expressive: false, window: false, place: null, dock: { screen: null, x: 1, y: 1 }, dockAt: 0 });
    assert.deepEqual(prefs.read({}), { follow: true, expressive: false, window: false, place: null, dock: null, dockAt: 0 });
});

test("the place and the mode come back as they were kept", () => {
    const kept = { follow: true, expressive: true, window: true, place: { screen: "DP-1", x: 0, y: 0.75 }, dock: { screen: "DP-1", x: 0.25, y: 1 }, dockAt: 1700000000.5 };
    assert.deepEqual(prefs.read(JSON.parse(prefs.write(kept))), kept);
    assert.deepEqual(prefs.read(JSON.parse(prefs.write({ ...kept, place: null }))), { ...kept, place: null });
});

test("a broken place means the middle", () => {
    for (const place of ["left", 4, {}, { screen: "DP-1" }, { screen: "DP-1", x: "0", y: 0 }, { x: 0, y: 0 }, { screen: "DP-1", x: null, y: 0 }])
        assert.equal(prefs.read({ panel: { place } }).place, null, JSON.stringify(place));
    for (const body of [null, "x", [], { panel: 3 }])
        assert.deepEqual(prefs.read(body), { follow: true, expressive: false, window: false, place: null, dock: null, dockAt: 0 });
});

test("the card floats or is a window, never both, and waits for the settings", () => {
    assert.equal(prefs.mode(true, true, false), "float");
    assert.equal(prefs.mode(true, true, true), "window");
    assert.equal(prefs.mode(false, true, true), "");
    assert.equal(prefs.mode(true, false, false), "");
});

test("a card shown big is not drawn beside the orb too", () => {
    assert.equal(prefs.shownBig("float", "now", { id: "a" }), "a");
    assert.equal(prefs.shownBig("float", "now", { id: "a", voiced: true }), "a");
    assert.equal(prefs.shownBig("window", "now", { id: "a" }), "a");
});

test("his words stay beside the orb when the big card shows something else or is a window", () => {
    assert.equal(prefs.shownBig("float", "tasks", { id: "a", voiced: true }), "");
    assert.equal(prefs.shownBig("window", "now", { id: "a", voiced: true }), "");
    assert.equal(prefs.shownBig("", "now", { id: "a" }), "");
    assert.equal(prefs.shownBig("float", "now", null), "");
});

test("a reminder shown big keeps its answers beside the orb", () => {
    assert.equal(prefs.shownBig("window", "now", { id: "a", question: "q1" }), "");
    assert.equal(prefs.shownBig("float", "now", { id: "a", question: "q1" }), "");
});

test("the window comes to him for something new, not when something is taken down", () => {
    const before = { open: true, view: "history", card: { id: "a" }, at: 5 };
    assert.equal(prefs.news(before, { ...before, card: null, at: 6 }), false);
    assert.equal(prefs.news(before, { ...before, at: 5 }), false);
    assert.equal(prefs.news(before, { ...before, at: 6 }), true);
    assert.equal(prefs.news(before, { open: true, view: "now", card: { id: "b" }, at: 6 }), true);
    assert.equal(prefs.news(before, { open: false, view: "history", card: { id: "a" }, at: 6 }), false);
});

test("the dock place comes back as kept, held inside the screen, and a broken one means the home corner", () => {
    assert.deepEqual(prefs.read({ dock: { screen: "DP-1", x: 0.4, y: 0.9 } }).dock, { screen: "DP-1", x: 0.4, y: 0.9 });
    assert.deepEqual(prefs.read({ dock: { x: 2, y: -1 } }).dock, { screen: null, x: 1, y: 0 });
    for (const dock of ["top", 3, {}, { x: 0.5 }, { x: "0", y: 0 }, { x: null, y: 0 }, { x: NaN, y: 0 }])
        assert.equal(prefs.read({ dock }).dock, null, JSON.stringify(dock));
    assert.equal(prefs.read({ dockAt: "x" }).dockAt, 0);
});

test("a change the assistants made is taken in once, a stale or known one never undoes his own", () => {
    const kept = { screen: "DP-1", x: 1, y: 1 };
    assert.deepEqual(prefs.hubDock({ mode: "dock", x: 0, y: 0.5, at: 10 }, 5, kept), { follow: false, dock: { screen: "DP-1", x: 0, y: 0.5 }, at: 10 });
    assert.deepEqual(prefs.hubDock({ mode: "follow", x: 0, y: 0.5, at: 10 }, 5, kept), { follow: true, dock: { screen: "DP-1", x: 0, y: 0.5 }, at: 10 });
    assert.equal(prefs.hubDock({ mode: "dock", x: 0, y: 0.5, at: 10 }, 10, kept), null);
    assert.equal(prefs.hubDock({ mode: "dock", x: 0, y: 0.5, at: 4 }, 10, kept), null);
    assert.equal(prefs.hubDock({ mode: "dock", x: 0, y: 0, at: 0 }, 0, null), null);
});

test("a hub dock without a place keeps the place there is, and one with a place on no screen yet names none", () => {
    assert.deepEqual(prefs.hubDock({ mode: "dock", at: 3 }, 0, { screen: "DP-1", x: 0.2, y: 0.3 }), { follow: false, dock: { screen: "DP-1", x: 0.2, y: 0.3 }, at: 3 });
    assert.deepEqual(prefs.hubDock({ mode: "dock", at: 3 }, 0, null), { follow: false, dock: null, at: 3 });
    assert.deepEqual(prefs.hubDock({ mode: "dock", x: 1, y: 0, at: 3 }, 0, null), { follow: false, dock: { screen: null, x: 1, y: 0 }, at: 3 });
});

test("a hub that says something else, or nothing, changes nothing", () => {
    for (const hub of [null, "dock", {}, { mode: "sideways", x: 0, y: 0, at: 9 }, { mode: "dock", x: 0, y: 0 }, { mode: "dock", x: 0, y: 0, at: "9" }])
        assert.equal(prefs.hubDock(hub, 0, null), null, JSON.stringify(hub));
});

test("following off from before docking stays in the bottom right corner it sat in", () => {
    assert.deepEqual(prefs.read({ follow: false }).dock, { screen: null, x: 1, y: 1 });
    assert.deepEqual(prefs.read({ follow: false, dock: { screen: "DP-1", x: 0, y: 0 } }).dock, { screen: "DP-1", x: 0, y: 0 });
    assert.equal(prefs.read({ follow: true }).dock, null);
});
