// The cards' accents stay readable on the surfaces they tint, and the same colours go everywhere.
// `node --test tests/presence/colour.test.mjs`.
import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const read = (path) => readFileSync(new URL(`../../${path}`, import.meta.url), "utf8");
const style = read("presence/Style.qml");
const grid = read("presence/ListGrid.qml");

const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
const ramp = [...style.match(/ramp: \[([^\]]*)\]/)[1].matchAll(/#[0-9a-f]{6}/gi)].map(([h]) => rgb(h));
const named = (name) => {
    const found = style.match(new RegExp(`property color ${name}: (?:"(#[0-9a-f]{6})"|ramp\\[(\\d+)\\])`, "i"));
    assert.ok(found, `Style.qml has no ${name}`);
    return found[1] ? rgb(found[1]) : ramp[Number(found[2])];
};
const accents = Object.fromEntries([...style.match(/accents: \(\{([^}]*)\}\)/)[1].matchAll(/(\w+): (\w+)/g)].map(([, k, v]) => [k, named(v)]));
const order = [...style.match(/accentOrder: \[([^\]]*)\]/)[1].matchAll(/"(\w+)"/g)].map(([, n]) => n);
const over = (under, top, a) => under.map((v, i) => v * (1 - a) + top[i] * a);
const light = (c) => c.map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)).reduce((l, v, i) => l + v * [0.2126, 0.7152, 0.0722][i], 0);
const contrast = (a, b) => {
    const [hi, lo] = [light(a), light(b)].sort((x, y) => y - x);
    return (hi + 0.05) / (lo + 0.05);
};
const surface = Number(grid.match(/tint\(grid\.style\.raised, block\.accent, ([\d.]+)\)/)[1]);
const faded = Number(grid.match(/opacity: check\.done \? ([\d.]+)/)[1]);

test("every accent is handed out, and the hub offers the same names", () => {
    assert.deepEqual([...order].sort(), Object.keys(accents).sort());
    const hub = [...read("hub/parts/desktop/onscreen.py").match(/^COLORS = \(([^)]*)\)/m)[1].matchAll(/"(\w+)"/g)].map(([, n]) => n);
    assert.deepEqual(hub.sort(), [...order].sort());
});

for (const [name, accent] of Object.entries(accents)) {
    test(`${name} headings and text read on their own surface`, () => {
        const under = over(named("raised"), accent, surface);
        assert.ok(contrast(accent, under) >= 4.5, `heading ${contrast(accent, under).toFixed(2)}`);
        assert.ok(contrast(named("text"), under) >= 7, `text ${contrast(named("text"), under).toFixed(2)}`);
        const done = over(under, named("text"), faded);
        assert.ok(contrast(done, under) >= 3, `ticked ${contrast(done, under).toFixed(2)}`);
        assert.ok(contrast(accent, named("base")) >= 4.5, `figure ${contrast(accent, named("base")).toFixed(2)}`);
    });
}

test("pages in a card take the desktop's accents", () => {
    const hexes = [...read("presence/webcard.py").match(/LOOK = """([\s\S]*?)"""/)[1].matchAll(/#[0-9a-f]{6}/gi)].map(([h]) => h.toLowerCase());
    assert.ok(hexes.length);
    for (const hex of hexes)
        assert.ok(style.toLowerCase().includes(`"${hex}"`), `${hex} is not in Style.qml`);
});
