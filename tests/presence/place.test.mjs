// The card placement in presence/place.js, run in node: `node --test tests/presence/place.test.mjs`.
import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const source = readFileSync(new URL("../../presence/place.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const place = new Function(`${source}; return { orbSpot, cardRect, statusSpot, statusWidth, g2Path, panelRect, panelRoom, columnsIn, listColumns, listFit, parsePoint, nearestRect, restSpot, panelPlace, bubbleSide, bubbleRect, makeRoom, covered, holePath, dockSpot, dockPlace, dockSide, dockAnchor, anchors, dockHome };`)();

const screen = { w: 2560, h: 1440 };
const card = { w: 300, h: 120 };

const face = { cx: 840, cy: 450, r: 25 };

test("the conversation opens beside his face, a small constant gap from it", () => {
    const r = place.cardRect(face, card, screen);
    assert.deepEqual(r, { x: 840 + 25 + 12, right: true });
});

test("nothing he is doing moves it: the status never enters the layout", () => {
    const busy = { ...face, side: 28, rows: { x: 873, y: 422, w: 170, h: 56 } };
    assert.deepEqual(place.cardRect(busy, card, screen), place.cardRect(face, card, screen));
});

test("near the right edge it opens on his left", () => {
    const r = place.cardRect({ ...face, cx: 2400 }, card, screen);
    assert.equal(r.right, false);
    assert.equal(r.x + card.w, 2400 - 25 - 12);
});

test("it never leaves the screen sideways", () => {
    for (const cx of [0, -50, 1280, 2540]) {
        const r = place.cardRect({ cx, r: 25 }, card, screen);
        assert.ok(r.x >= 12 && r.x + card.w <= screen.w - 12, JSON.stringify(r));
    }
});

test("an orb flipped left of the cursor puts it on his left", () => {
    const r = place.cardRect(face, card, screen, 12, 12, { x: true });
    assert.equal(r.right, false);
    assert.equal(place.cardRect(face, card, screen).right, true, "unflipped it reaches right, over the cursor");
});

test("with room on neither side it keeps off his face rather than flipping over it", () => {
    const r = place.cardRect({ cx: 350, r: 25 }, { w: 400 }, { w: 800, h: 900 });
    assert.equal(r.right, true);
});

const low = { w: 3413, h: 960 };
const head = { cx: 500, cy: 300, r: 58 };
const status = { w: 130, h: 70 };

test("the status is centred under his face", () => {
    const at = place.statusSpot(head, status, low, 12, 4);
    assert.equal(at.above, false);
    assert.equal(at.x + status.w / 2, head.cx);
    assert.equal(at.y, head.cy + head.r + 4);
});

test("at the bottom edge it goes above his face, still centred", () => {
    const at = place.statusSpot({ ...head, cy: 880 }, status, low, 12, 4);
    assert.equal(at.above, true);
    assert.equal(at.x + status.w / 2, head.cx);
    assert.equal(at.y + status.h, 880 - head.r - 4);
});

test("with the pointer below him it stands above, off the pointer", () => {
    assert.equal(place.statusSpot(head, status, low, 12, 4, true).above, true);
});

test("the status never reaches the bubbles on either side of him, wherever he is", () => {
    const disc = 2 * head.r;
    const most = place.statusWidth(disc, 12);
    for (const cx of [90, 500, 1700, low.w - 90]) {
        for (const cy of [62, 480, low.h - 62]) {
            const at = place.statusSpot({ cx, cy, r: head.r }, { w: most, h: 90 }, low, 12, 4);
            const bubbles = place.cardRect({ cx, r: head.r }, { w: 400 }, low);
            const clear = bubbles.right ? at.x + most <= bubbles.x : at.x >= bubbles.x + 400;
            assert.ok(clear, JSON.stringify({ cx, cy, at, bubbles, most }));
            assert.ok(at.y >= 12 && at.y + 90 <= low.h - 12, JSON.stringify({ cy, at }));
        }
    }
});

test("the orb tucks under the pointer: his face's left edge on the cursor", () => {
    const at = place.orbSpot({ x: 500, y: 300 }, { w: 66, h: 66 }, 66, 50, 26);
    assert.equal(at.x + 66 / 2 - 25, 500);
    assert.equal(at.y, 326);
});

test("flipped, his face's right edge is on the cursor and he sits above it", () => {
    const group = { w: 160, h: 66 };
    const at = place.orbSpot({ x: 500, y: 300 }, group, 66, 50, 26, { x: true, y: true });
    assert.equal(at.x + group.w - 66 / 2 + 25, 500);
    assert.equal(at.y + group.h, 274);
});

test("a G2 outline gives the tail corner a small radius and the rest the full one", () => {
    const path = place.g2Path(400, 120, 14, "tl", 0.5);
    assert.match(path, /^M 8\.9 0\.5 /, "starts where the small tail corner ends");
    assert.match(path, /^M \S+ \S+ L 371\.5 0\.5 /, "a full corner spans twice its radius at full smoothing");
    assert.equal((path.match(/ c /g) ?? []).length, 8, "four curved corners, two curves each");
    assert.ok(!/ a /.test(path), "full smoothing leaves no zero-length arc");
    assert.equal((place.g2Path(400, 120, 14, "", 0, 0.6).match(/ a /g) ?? []).length, 4, "partial smoothing keeps its arcs");
    assert.ok(!/NaN/.test(place.g2Path(400, 120, undefined, "tl", 0.5)), "no radius yet draws square corners");
    assert.match(place.g2Path(400, 120, 14, "tl", 0.5, 1, 0), /^M 0\.5 0\.5 /, "a zero share leaves the tail square");
    assert.ok(!/NaN|Infinity/.test(place.g2Path(10, 6, 14, "br", 0.5)), "a tiny card still gets a valid path");
});

test("the corner across from the sharp one is drawn rounder than the rest", () => {
    const plain = place.g2Path(400, 160, 14, "tl", 0.5);
    const rounded = place.g2Path(400, 160, 14, "tl", 0.5, 1, 0.3, "br");
    assert.notEqual(rounded, plain);
    assert.match(rounded, /L 399\.5 111\.9 /, "the right edge ends sooner, into a longer curve");
    assert.match(plain, /L 399\.5 131\.5 /);
    assert.match(rounded, /^M 8\.9 0\.5 /, "the sharp corner is as sharp as before");
});

test("the central card sits in the middle and fits the screen", () => {
    const p = place.panelRect(screen);
    assert.equal(p.x * 2 + p.w, screen.w);
    assert.equal(p.y * 2 + p.h, screen.h);
    assert.ok(p.w <= 1240 && p.h <= 900);
    const small = place.panelRect({ w: 800, h: 500 });
    assert.ok(small.w <= 776 && small.h <= 476);
});

test("a cursor written as x,y reads only when both halves are numbers", () => {
    assert.deepEqual(place.parsePoint("1200, 340"), { x: 1200, y: 340 });
    assert.deepEqual(place.parsePoint("-5,7.5\n"), { x: -5, y: 7.5 });
    assert.equal(place.parsePoint(",500"), null);
    assert.equal(place.parsePoint("500,"), null);
    assert.equal(place.parsePoint("foo"), null);
    assert.equal(place.parsePoint("1,2,3"), null);
    assert.equal(place.parsePoint("a,b"), null);
});

test("a point between monitors goes to the nearest one, not the first", () => {
    // a 2560x1440 monitor and a shorter 1920x1080 one beside it, tops aligned
    const rects = [{ x: 0, y: 0, w: 2560, h: 1440 }, { x: 2560, y: 0, w: 1920, h: 1080 }];
    assert.equal(place.nearestRect({ x: 100, y: 100 }, rects), 0, "inside the first");
    assert.equal(place.nearestRect({ x: 3000, y: 500 }, rects), 1, "inside the second");
    assert.equal(place.nearestRect({ x: 3000, y: 1300 }, rects), 1, "dead corner under the shorter monitor");
    assert.equal(place.nearestRect({ x: 2600, y: 1300 }, rects), 0, "past the first monitor edge but nearer it than the shorter one");
    assert.equal(place.nearestRect({ x: 5000, y: -50 }, rects), 1, "past the right edge");
    assert.equal(place.nearestRect({ x: 1, y: 1 }, []), -1, "no screens");
});

test("a moving pointer keeps him beside it, fullscreen or not", () => {
    assert.equal(place.restSpot(false, false, false), "follow");
    assert.equal(place.restSpot(false, false, true), "follow");
});

test("a resting pointer over a fullscreen window fades him away", () => {
    assert.equal(place.restSpot(true, false, true), "away");
});

test("a resting pointer over an ordinary window sends him to the corner", () => {
    assert.equal(place.restSpot(true, false, false), "corner");
});

test("while Marcus needs him he stays beside the resting pointer", () => {
    assert.equal(place.restSpot(true, true, true), "follow");
    assert.equal(place.restSpot(true, true, false), "follow");
});

test("the central card grows to what its content asks for, up to a share of the screen", () => {
    const usual = place.panelRect(screen);
    assert.deepEqual(place.panelRect(screen, 12, { w: 400, h: 300 }), usual);
    const grown = place.panelRect(screen, 12, { w: 1300, h: 900 });
    assert.equal(grown.w, 1300);
    assert.equal(grown.h, 900);
    assert.equal(grown.x * 2 + grown.w, screen.w);
    const room = place.panelRoom(screen);
    const huge = place.panelRect(screen, 12, { w: 9000, h: 9000 });
    assert.equal(huge.w, room.w);
    assert.equal(huge.h, room.h);
    assert.ok(room.h <= screen.h * 0.86 && room.w <= 2100);
});

test("columns are counted from the room they have", () => {
    assert.equal(place.columnsIn(916, 280, 24), 3);
    assert.equal(place.columnsIn(200, 280, 24), 1);
    assert.equal(place.columnsIn(1656, 280, 24), 5);
});

// A packing list: four sections of 4, 5, 9 and 4 items, 30 px a row under a 24 px heading.
const gaps = { pad: 14, block: 14 };
const heads = [24, 24, 24, 24];
const rows = [4, 5, 9, 4].map(n => Array(n).fill(30));

test("a list's whole sections go down the columns in order", () => {
    const r = place.listColumns(heads, rows, 3, 560, gaps);
    assert.equal(r.columns.length, 3);
    const order = r.columns.flat().map(p => p.section);
    assert.deepEqual(order, [0, 1, 2, 3]);
    assert.ok(r.columns.flat().every(p => p.from === 0 && p.to === rows[p.section].length));
    assert.equal(r.h, 2 * 14 + 24 + 4 * 30 + 14 + 2 * 14 + 24 + 5 * 30);
});

test("the tallest column is as short as whole sections allow", () => {
    const r = place.listColumns(heads, rows, 2, 9999, gaps);
    const heights = r.columns.map(c => c.reduce((h, p, i) => h + (i ? 14 : 0) + 28 + 24 + 30 * (p.to - p.from), 0));
    assert.equal(Math.max(...heights), r.h);
    assert.equal(r.h, 28 + 24 + 270 + 14 + 28 + 24 + 120);
});

test("one long section breaks between items when whole it would not fit", () => {
    const long = [Array(27).fill(30)];
    const r = place.listColumns([24], long, 3, 560, gaps);
    assert.equal(r.columns.length, 3);
    assert.deepEqual(r.columns.map(c => c[0].to - c[0].from), [9, 9, 9]);
    assert.deepEqual(r.columns.map(c => c[0].from), [0, 9, 18]);
    assert.equal(r.h, 28 + 24 + 9 * 30);
});

test("a list keeps the card's usual size when it fits there", () => {
    const r = place.listFit(heads, rows, 3, 5, 560, 1000, gaps);
    assert.equal(r.columns.length, 3);
    assert.ok(r.h <= 560);
});

test("a longer list goes wider before it goes taller, and only then scrolls", () => {
    const many = Array(10).fill(24);
    const big = Array(10).fill(0).map(() => Array(10).fill(30));
    const wider = place.listFit(many, big, 3, 5, 1100, 1100, gaps);
    assert.equal(wider.columns.length, 4);
    const taller = place.listFit(many, big, 3, 5, 560, 1100, gaps);
    assert.equal(taller.columns.length, 5);
    assert.ok(taller.h > 560 && taller.h <= 1100);
    const scrolls = place.listFit(many, big, 3, 3, 560, 700, gaps);
    assert.equal(scrolls.columns.length, 3);
    assert.ok(scrolls.h > 700);
});

test("an empty list lays out nothing", () => {
    assert.deepEqual(place.listColumns([], [], 3, 560, gaps), { columns: [], h: 0 });
    assert.deepEqual(place.listColumns([24], [[]], 3, 560, gaps), { columns: [], h: 0 });
});

test("a list takes one more column before it breaks a section", () => {
    const r = place.listFit(heads, rows, 3, 5, 370, 1000, gaps);
    assert.equal(r.columns.length, 4);
    assert.ok(r.columns.flat().every(p => p.from === 0 && p.to === rows[p.section].length));
    assert.ok(r.h <= 370);
});

test("a list that scrolls anyway keeps its sections whole", () => {
    const r = place.listFit(heads, rows, 2, 2, 100, 120, gaps);
    assert.ok(r.h > 120);
    assert.ok(r.columns.flat().every(p => p.from === 0 && p.to === rows[p.section].length));
});

test("a broken section never leaves one item alone at the foot of a column", () => {
    for (let h = 120; h < 700; h += 10) {
        for (let cols = 1; cols < 5; cols++) {
            const r = place.listColumns(heads, rows, cols, h, gaps, false);
            assert.ok(r.columns.length <= cols);
            assert.ok(r.columns.every(c => c.every((p, i) => i === 0 || p.to - p.from > 1 || rows[p.section].length - p.from <= 2)));
        }
    }
});

const desk = { w: 1920, h: 1080 };
const over = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
const bubble = (panel, h, on = desk) => {
    const side = place.bubbleSide(panel, on, 12, 12, 400);
    return { ...place.bubbleRect(panel, side, 12), y: panel.y, w: side.w, h };
};

test("his words stand on the left of the central card", () => {
    const panel = place.panelRect(screen, 12);
    const b = bubble(panel, 200, screen);
    assert.equal(b.right, false);
    assert.equal(b.x + b.w, panel.x - 12);
    assert.equal(b.w, 400);
});

test("with the card at the left edge his words go to its right", () => {
    const panel = place.panelRect(desk, 12, null, { x: 0, y: 0.5 });
    assert.equal(panel.x, 12);
    const b = bubble(panel, 200);
    assert.equal(b.right, true);
    assert.equal(b.x, panel.x + panel.w + 12);
});

test("his words are beside the card and never over it, wherever it is and whatever the monitor", () => {
    for (const on of [screen, desk, { w: 1280, h: 860 }, { w: 1200, h: 1920 }, { w: 5120, h: 1440 }]) {
        for (const want of [null, { w: 4000, h: 4000 }]) {
            for (const x of [0, 0.2, 0.5, 0.8, 1]) {
                for (const y of [0, 0.5, 1]) {
                    const panel = place.makeRoom(place.panelRect(on, 12, want, { x, y }), on, 12, 12);
                    const b = bubble(panel, 80, on), said = JSON.stringify({ on, want, x, y, panel, b });
                    assert.ok(!over(b, panel), said);
                    assert.ok(b.w >= 260 && b.x >= 12 && b.x + b.w <= on.w - 12, said);
                    assert.ok(panel.x >= 12 && panel.x + panel.w <= on.w - 12, said);
                }
            }
        }
    }
});

test("the card moves aside only when neither side has room", () => {
    const roomy = place.panelRect(desk, 12);
    assert.deepEqual(place.makeRoom(roomy, desk, 12, 12), roomy);
    const small = { w: 1280, h: 860 };
    assert.notEqual(place.makeRoom(place.panelRect(small, 12), small, 12, 12).x, place.panelRect(small, 12).x);
});

test("a card let go somewhere comes back there, and against an edge it stays against it", () => {
    const size = place.panelRect(desk, 12);
    for (const at of [{ x: 12, y: 12 }, { x: 300, y: 40 }, { x: 1920 - 12 - size.w, y: 1080 - 12 - size.h }]) {
        const kept = place.panelPlace({ ...size, ...at }, desk, 12);
        const back = place.panelRect(desk, 12, null, kept);
        assert.ok(Math.abs(back.x - at.x) <= 1 && Math.abs(back.y - at.y) <= 1, JSON.stringify({ at, back }));
    }
    const right = place.panelPlace({ ...size, x: 1920 - 12 - size.w, y: 12 }, desk, 12);
    const grown = place.panelRect(desk, 12, { w: 1500, h: 900 }, right);
    assert.equal(grown.x + grown.w, 1920 - 12);
    assert.equal(grown.y, 12);
});

test("a card can not be lost off screen", () => {
    const size = place.panelRect(desk, 12);
    for (const at of [{ x: -5000, y: -5000 }, { x: 9000, y: 9000 }, { x: -600, y: 400 }]) {
        const back = place.panelRect(desk, 12, null, place.panelPlace({ ...size, ...at }, desk, 12));
        assert.ok(back.x >= 12 && back.x + back.w <= desk.w - 12 && back.y >= 12 && back.y + back.h <= desk.h - 12, JSON.stringify(back));
    }
    for (const broken of [null, {}, { x: "left", y: NaN }])
        assert.deepEqual(place.panelRect(desk, 12, null, broken), size);
});

test("a page over the window hides under whatever covers the window", () => {
    const row = (address, more = {}) => ({ address, mapped: true, hidden: false, floating: false, pinned: false, fullscreen: 0,
        focusHistoryID: 1, workspace: { id: 1, name: "1" }, at: [100, 100], size: [400, 400], ...more });
    const mine = row("a");
    const seen = others => place.covered(mine, [mine, ...others], true, "");
    assert.equal(seen([]), false);
    assert.equal(seen([row("b", { at: [500, 100] })]), false);
    assert.equal(seen([row("b", { floating: true, at: [450, 450] })]), true);
    assert.equal(seen([row("b", { floating: true, at: [900, 900] })]), false);
    assert.equal(seen([row("b", { floating: true, workspace: { id: 2, name: "2" } })]), false);
    assert.equal(seen([row("b", { floating: true, pinned: true, workspace: { id: 2, name: "2" } })]), true);
    assert.equal(seen([row("b", { fullscreen: 2 })]), true);
    assert.equal(place.covered(mine, [mine], false, ""), true);
    assert.equal(place.covered(mine, [mine], true, "special:pad"), true);
    const scratch = { ...mine, workspace: { name: "special:pad", type: "special" } };
    assert.equal(place.covered(scratch, [scratch], false, "special:pad"), false);
    assert.equal(place.covered(scratch, [scratch], false, "special:other"), true);
    assert.equal(place.covered(scratch, [scratch], false, ""), true);
    const whole = { ...mine, fullscreen: 2 };
    assert.equal(place.covered(whole, [whole, row("b", { floating: true, at: [450, 450] })], true, ""), false);
    assert.equal(place.covered(whole, [whole, row("b", { floating: true, pinned: true, at: [450, 450] })], true, ""), true);
});

test("holePath cuts a rectangle out of a filled shape, and nothing for an empty one", () => {
    assert.equal(place.holePath({ x: 10, y: 20, width: 100, height: 50 }), " M 10 20 L 110 20 L 110 70 L 10 70 Z");
    assert.equal(place.holePath({ x: 0, y: 0, width: 0, height: 0 }), "");
    assert.equal(place.holePath(null), "");
});

const group = { w: 100, h: 90 };

test("the dock places are shares of the room the orb has, so a corner is a corner on any monitor", () => {
    const corners = { "top-left": [22, 22], "top-right": [2560 - 22 - 100, 22], "bottom-left": [22, 1440 - 22 - 90], "bottom-right": [2560 - 22 - 100, 1440 - 22 - 90] };
    for (const a of place.anchors()) {
        const spot = place.dockSpot(a, group, screen, 12);
        if (corners[a.name])
            assert.deepEqual([spot.x, spot.y], corners[a.name], a.name);
    }
    const small = place.dockSpot({ x: 1, y: 1 }, group, { w: 800, h: 600 }, 12);
    assert.deepEqual([small.x, small.y], [800 - 22 - 100, 600 - 22 - 90]);
    const middle = place.dockSpot({ x: 0.5, y: 0 }, group, screen, 12);
    assert.equal(middle.x, 22 + 0.5 * (2560 - 44 - 100));
});

test("a dock stays clear of what other layers reserve", () => {
    const inset = { left: 32, top: 10, right: 10, bottom: 10 };
    const home = place.dockSpot(place.dockHome(), group, screen, 12, inset);
    assert.deepEqual([home.x, home.y], [32 + 22, 1440 - 10 - 22 - 90]);
    const far = place.dockSpot({ x: 1, y: 0 }, group, screen, 12, inset);
    assert.deepEqual([far.x, far.y], [2560 - 10 - 22 - 100, 10 + 22]);
});

test("a dragged orb is dropped as the share it stands for, held inside the room", () => {
    const at = place.dockSpot({ x: 0.3, y: 0.7 }, group, screen, 12);
    const back = place.dockPlace(at, group, screen, 12);
    assert.ok(Math.abs(back.x - 0.3) < 1e-9 && Math.abs(back.y - 0.7) < 1e-9, JSON.stringify(back));
    assert.deepEqual(place.dockPlace({ x: -500, y: 99999 }, group, screen, 12), { x: 0, y: 1 });
    assert.deepEqual(place.dockPlace({ x: 5, y: 5 }, group, { w: 100, h: 90 }, 12), { x: 0, y: 0 });
});

test("the cards open toward the middle: the half he is not in", () => {
    assert.deepEqual(place.dockSide({ x: 1, y: 1 }), { x: true, y: true });
    assert.deepEqual(place.dockSide({ x: 0, y: 0 }), { x: false, y: false });
    assert.deepEqual(place.dockSide({ x: 0.5, y: 0.5 }), { x: false, y: false });
    const right = place.dockSpot({ x: 1, y: 0.5 }, group, screen, 12);
    const face = { cx: right.x + 50, r: 38 };
    const flip = place.dockSide({ x: 1, y: 0.5 });
    const rect = place.cardRect(face, { w: 360 }, screen, 12, 12, { x: flip.x });
    assert.equal(rect.right, false);
    assert.ok(rect.x + 360 <= face.cx - face.r);
    const left = place.dockSpot({ x: 0, y: 0.5 }, group, screen, 12);
    const onLeft = place.cardRect({ cx: left.x + 50, r: 38 }, { w: 360 }, screen, 12, 12, { x: place.dockSide({ x: 0, y: 0.5 }).x });
    assert.equal(onLeft.right, true);
});

test("an anchor is named only when the place is on it", () => {
    assert.equal(place.dockAnchor({ x: 1, y: 0 }), "top-right");
    assert.equal(place.dockAnchor({ x: 0.5, y: 1 }), "bottom");
    assert.equal(place.dockAnchor({ x: 0.3, y: 0.7 }), "");
    assert.equal(place.dockAnchor(place.dockHome()), "bottom-left");
    assert.equal(place.anchors().length, 8);
});
