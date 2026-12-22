import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const source = readFileSync(new URL("../../presence/visuals.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const shown = new Function(`${source}; return { compact, full, imageHeight, laid };`)();
const caps = readFileSync(new URL("../../presence/captions.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const cap = new Function(`${caps}; return { mine };`)();

test("a picture is drawn at the bubble's width with its caption, and opens in the viewer", () => {
    assert.deepEqual(shown.compact({ kind: "image", src: "file:///tmp/a.png", caption: "The plan" }),
        { shape: "image", src: "file:///tmp/a.png", caption: "The plan" });
    assert.equal(shown.compact({ kind: "image" }), null);
    assert.equal(shown.full({ kind: "image", src: "file:///tmp/a.png" }, "c-v0"), null);
});

test("a picture keeps its proportions and stops at the most it may take", () => {
    assert.equal(shown.imageHeight(800, 400, 360, 260), 180);
    assert.equal(shown.imageHeight(400, 1600, 360, 260), 260);
    assert.equal(shown.imageHeight(0, 0, 360, 260), 0);
});

test("a readout shows its first cells, a table its first rows and columns", () => {
    const readout = shown.compact({ kind: "readout", title: "Disk", cells: Array.from({ length: 8 }, (_, i) => ({ v: `${i}`, k: `k${i}` })) });
    assert.equal(readout.shape, "cells");
    assert.equal(readout.cells.length, 6);
    assert.equal(readout.more, true);
    const table = shown.compact({ kind: "table", head: ["a", "b", "c", "d", "e"], rows: Array.from({ length: 9 }, (_, i) => [`${i}`, "x"]) });
    assert.equal(table.shape, "table");
    assert.equal(table.columns, 4);
    assert.deepEqual(table.head, ["a", "b", "c", "d"]);
    assert.deepEqual(table.rows[0], ["0", "x", "", ""]);
    assert.equal(table.rows.length, 5);
    assert.equal(table.more, true);
});

test("a list shows its rows with their detail and value", () => {
    const list = shown.compact({ kind: "list", title: "Next", items: [{ title: "Milk", detail: "2 l", trailing: "12 kr" }] });
    assert.deepEqual(list, { shape: "rows", title: "Next", rows: [{ title: "Milk", detail: "2 l", trailing: "12 kr" }], more: false });
});

test("code and a diff show their head, the whole goes to the central card", () => {
    const code = shown.compact({ kind: "code", lang: "python", code: Array.from({ length: 20 }, (_, i) => `x = ${i}`).join("\n") });
    assert.equal(code.shape, "code");
    assert.equal(code.language, "python");
    assert.equal(code.code.split("\n").length, 12);
    assert.equal(code.more, true);
    assert.equal(shown.compact({ kind: "diff", diff: "+a\n-b\n" }).language, "diff");
    const long = shown.compact({ kind: "code", code: "a\n" + "x".repeat(20000) + "\nb" });
    assert.ok(long.code.length < 12 * 60 && long.more, "one endless line never fills the screen");
    const exact = shown.compact({ kind: "code", code: "a\nb" });
    assert.deepEqual([exact.code, exact.more], ["a\nb", false]);
    assert.equal(shown.full({ kind: "code", code: "a", cut: true }, "c").code[0].code, "a\n…", "what was cut says so");
    assert.deepEqual(shown.full({ kind: "list", items: [{ title: "a" }], cut: true }, "c").lines, ["a", "…"]);
    assert.deepEqual(shown.full({ kind: "diff", title: "Fix", diff: "+a" }, "c-v1"),
        { id: "c-v1", kind: "visual", title: "Fix", big: "", lines: [], code: [{ language: "diff", code: "+a" }] });
});

test("places are drawn as a map card, and as a row with their names among many", () => {
    const visual = { kind: "places", title: "Coffee", places: [{ name: "Café Example", lat: 1, lon: 2 }, { name: "Example Park" }] };
    assert.deepEqual(shown.compact(visual), { shape: "places", title: "Coffee", visual: visual });
    assert.equal(shown.compact({ kind: "places", places: [{ lat: 1, lon: 2 }] }).shape, "preview", "places without a name are only a row");
    const list = { kind: "list", title: "Next", items: [{ title: "Milk" }] };
    assert.deepEqual(shown.laid([list, list, visual])[2].shown, { shape: "preview", title: "Coffee", kind: "Places", detail: "Café Example, Example Park" });
    assert.deepEqual(shown.full(visual, "c-v0"), { id: "c-v0", kind: "visual", title: "Coffee", big: "", lines: [], places: visual });
    assert.deepEqual(shown.full({ ...visual, cut: true }, "c-v0").lines, [], "a map card never gets a cut line");
});

test("what only the central card shows well is a row to tap", () => {
    const page = shown.compact({ kind: "html", title: "Status board", page: "/state/pages/visual1.html" });
    assert.equal(page.title, "Status board");
    assert.deepEqual(shown.full({ kind: "html", title: "Status board", page: "/state/pages/visual1.html" }, "c-v2"),
        { id: "c-v2", kind: "visual", title: "Status board", big: "", lines: [], page: "/state/pages/visual1.html" });
    assert.equal(shown.compact({}), null);
});

test("every kind the hub draws opens as something in the central card", () => {
    const kinds = {
        readout: { cells: [{ v: "3", k: "left" }] }, list: { items: [{ title: "a" }] }, places: { places: [{ name: "P", address: "Example Street 1" }] },
        git: { commits: [{ text: "Fix it", rtime: "2h" }] }, artifact: { version: "1.2.0", facts: ["Signed"] },
        converter: { a: "100 EUR", b: "746 DKK", rate: "7.46" }, flight: { airline: "Example Air", legs: [{ flight: "EX 1", from: { code: "AAA" }, to: { code: "BBB" } }] },
        lights: { lamps: [{ name: "Desk", on: true }] }, todos: { todos: [{ text: "Call" }] }, table: { head: ["a"], rows: [["1"]] }
    };
    for (const [kind, more] of Object.entries(kinds)) {
        const card = shown.full({ kind, ...more }, "c-v0");
        assert.ok(card.lines.length || card.big || card.page || card.code || card.places, kind);
    }
});

test("his own words carry the pictures he sent", () => {
    const pictures = [{ kind: "image", src: "file:///tmp/p.png", caption: "" }];
    assert.deepEqual(cap.mine({ id: "u1", text: "What is this?", state: "final", visuals: pictures }, 100).visuals, pictures);
    assert.deepEqual(cap.mine({ id: "u1", text: "Hi", state: "live" }, 100).visuals, []);
});

test("one or two are drawn as they are, of more only the first and the rest are rows", () => {
    const picture = { kind: "image", src: "file:///tmp/my%20plan.png", caption: "" };
    const list = { kind: "list", title: "Next", items: [{ title: "Milk" }] };
    const shapes = visuals => shown.laid(visuals).map(e => [e.index, e.shown.shape]);
    assert.deepEqual(shapes([picture, list]), [[0, "image"], [1, "rows"]]);
    assert.deepEqual(shapes([list, {}, picture, list]), [[0, "rows"], [2, "preview"], [3, "preview"]]);
    assert.deepEqual(shown.laid([list, picture, list])[1].shown, { shape: "preview", title: "my plan.png", kind: "Picture", detail: "" });
    assert.deepEqual(shown.laid(undefined), []);
    const odd = { kind: "image", src: "https://example.com/100%.png", caption: "" };
    assert.equal(shown.laid([list, odd, list])[1].shown.title, "100%.png", "an address that is not encoded well still gets its name");
});

test("an artifact he keeps opens as itself, made or updated, and a finished build keeps its card", () => {
    const made = { kind: "artifact", title: "Tea timer", version: "v1", facts: ["Web page"], artifact: "0123456789ab", n: 1, type: "html" };
    for (const visual of [made, { ...made, version: "v2", n: 2 }])
        assert.deepEqual(shown.full(visual, "c-v0"), { id: "c-v0", kind: "visual", title: "Tea timer", big: "", lines: [], page: "artifact:0123456789ab" });
    assert.deepEqual(shown.compact(made), { shape: "preview", title: "Tea timer", kind: "Web page", detail: "v1" });
    const build = { kind: "artifact", title: "Example app", version: "1.2.0", facts: ["Signed"] };
    assert.deepEqual([shown.full(build, "c").big, shown.full(build, "c").page], ["1.2.0", undefined]);
    assert.equal(shown.compact(build).kind, "Build");
    assert.equal(shown.full({ ...made, artifact: "../settings" }, "c").page, undefined, "only an id names an artifact");
});
