import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const source = readFileSync(new URL("../../presence/textpanel.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const tp = new Function(`${source}; return { CORNERS, read, change, news, width, across, nearest, held, drop, inset, isFull, monitor, status };`)();

const room = { w: 1920, h: 1040 };

test("beside the orb is the default, whatever the file holds", () => {
    for (const saved of [null, undefined, "x", [], {}, { mode: "float", corner: "bottom", at: "now" }])
        assert.deepEqual(tp.read(saved), { mode: "beside", corner: "top", at: 0, unsent: false });
    assert.deepEqual(tp.read({ mode: "panel", corner: "top-left", at: 4, unsent: true }), { mode: "panel", corner: "top-left", at: 4, unsent: true });
});

test("a choice keeps the rest, and the same choice again is no change, and a new one waits for the hub", () => {
    const kept = { mode: "panel", corner: "top-right", at: 7 };
    assert.deepEqual(tp.change(kept, { mode: "beside" }), { mode: "beside", corner: "top-right", at: 7, unsent: true });
    assert.equal(tp.change(kept, { corner: "top-right" }), null);
});

test("only a newer word from the hub is taken in", () => {
    const kept = { mode: "beside", corner: "top", at: 7 };
    assert.equal(tp.news(null, kept), null);
    assert.equal(tp.news({ mode: "panel", corner: "top", at: 7 }, kept), null);
    assert.equal(tp.news({ mode: "float", corner: "top", at: 9 }, kept), null);
    assert.deepEqual(tp.news({ mode: "panel", corner: "top-left", at: 9 }, kept), { mode: "panel", corner: "top-left", at: 9, unsent: false });
});

test("the three places are inside the room at every width, and each snaps to itself", () => {
    for (const w of [360, 1097, 1280, 1920, 3840]) {
        const at = { w, h: 900 };
        const wide = tp.width(at, 400, 12);
        assert.ok(wide <= 400 && wide <= w - 24);
        for (const corner of tp.CORNERS) {
            const x = tp.across(corner, at, wide, 12);
            assert.ok(x >= 11 && x + wide <= w - 11, `${corner} at ${w}`);
            if (w > 500)
                assert.equal(tp.nearest(x, at, wide, 12), corner);
        }
    }
});

test("let go anywhere it goes to the nearest of the three", () => {
    assert.equal(tp.nearest(0, room, 400, 12), "top-left");
    assert.equal(tp.nearest(380, room, 400, 12), "top-left");
    assert.equal(tp.nearest(390, room, 400, 12), "top");
    assert.equal(tp.nearest(1130, room, 400, 12), "top");
    assert.equal(tp.nearest(1140, room, 400, 12), "top-right");
    assert.deepEqual(tp.held({ x: -50, y: 2000 }, room, { w: 400, h: 40 }), { x: 0, y: 1000 });
});

test("a bar the compositor reserves moves the origin, never past what the window lost", () => {
    const screen = { w: 1920, h: 1080 };
    assert.deepEqual(tp.inset([0, 40, 0, 0], screen, room), { left: 0, top: 40 });
    assert.deepEqual(tp.inset([0, 90, 0, 0], screen, room), { left: 0, top: 40 });
    assert.deepEqual(tp.inset({ 0: 0, 1: 40, 2: 0, 3: 0, length: 4 }, screen, room), { left: 0, top: 40 });
    assert.deepEqual(tp.inset(undefined, screen, room), { left: 0, top: 0 });
});

test("something shown at the top centre pushes only the panel that is there down", () => {
    assert.equal(tp.drop("top", 12, { top: 0 }, 50), 62);
    assert.equal(tp.drop("top", 12, { top: 40 }, 50), 22);
    assert.equal(tp.drop("top", 12, { top: 60 }, 50), 12);
    assert.equal(tp.drop("top-left", 12, { top: 0 }, 212), 12);
});

test("a maximized window is not a fullscreen one", () => {
    const space = (...tops) => ({ hasFullscreen: true, toplevels: { values: tops } });
    assert.equal(tp.isFull(null), false);
    assert.equal(tp.isFull({ hasFullscreen: false }), false);
    assert.equal(tp.isFull(space()), true);
    assert.equal(tp.isFull(space({ wayland: { fullscreen: true } }, { wayland: { fullscreen: false } })), true);
    assert.equal(tp.isFull(space({ wayland: { fullscreen: false } })), false);
    assert.equal(tp.isFull(space({ wayland: null })), true);
});

test("the panel is on the monitor in use, and keeps off a fullscreen one while another is free", () => {
    assert.equal(tp.monitor("B", ["A", "B"], [], "A"), "B");
    assert.equal(tp.monitor("B", ["A", "B"], ["B"], "B"), "A");
    assert.equal(tp.monitor("B", ["A", "B", "C"], ["B"], "C"), "C");
    assert.equal(tp.monitor("B", ["A", "B"], ["A", "B"], "A"), "B");
    assert.equal(tp.monitor("", ["A", "B"], [], ""), "A");
    assert.equal(tp.monitor("gone", ["A"], [], "gone"), "A");
    assert.equal(tp.monitor("A", [], [], ""), "");
});

test("one line says what he does", () => {
    const words = { listening: "Listening", speaking: "Speaking" };
    const says = s => tp.status(s, words);
    assert.equal(says({ mood: "asleep", live: "", pill: "" }), "");
    assert.equal(says({ mood: "listening", live: "Reading mail", pill: "" }), "Listening");
    assert.equal(says({ mood: "speaking", live: "", pill: "" }), "Speaking");
    assert.equal(says({ mood: "listening", live: "", pill: "dictating" }), "Dictating");
    assert.equal(says({ mood: "thinking", live: "", pill: "thinking" }), "Thinking");
    assert.equal(says({ mood: "asleep", live: "Reading mail, 4 s", pill: "working" }), "Reading mail, 4 s");
});
