import { readFileSync } from "node:fs";
import { test } from "node:test";
import assert from "node:assert/strict";

const source = readFileSync(new URL("../../presence/places.js", import.meta.url), "utf8").replace(/^\.pragma library\s*$/m, "");
const geo = new Function(`${source}; return { model, mapsUrl, meta, counter, step, worldX, worldY, lonOf, latOf, toScreen, points, fit, zoomAround, pan, reveal,
    slots, slot, tileUrl, tileZoom, clampZoom, credit, openLabel };`)();

const sample = {
    kind: "places", title: "Coffee near the station", origin: { lat: 50.0875, lon: 14.4213, label: "Example Station" },
    places: [
        { name: "Example Roasters", lat: 50.0881, lon: 14.423, address: "Sample Street 4, Sometown", kind_label: "Cafe", note: "Quiet in the morning",
            price: "about 60 kr", hours: "Open until 22:00", maps_url: "https://www.google.com/maps/search/?api=1&query=Example%20Roasters", distance_m: 140, walk_min: 2 },
        { name: "Riverside Garden", lat: 50.0838, lon: 14.413, kind_label: "Park", distance_m: 720, walk_min: 11 },
        { name: "Far Away Fair", lat: 50.2, lon: 14.6, distance_m: 18400, walk_min: 288 }
    ]
};

test("a place carries its number, its words and a link to Google Maps", () => {
    const m = geo.model(sample);
    assert.equal(m.title, "Coffee near the station");
    assert.deepEqual(m.origin, { lat: 50.0875, lon: 14.4213, label: "Example Station" });
    assert.equal(m.mapped, true);
    assert.deepEqual(m.places.map(p => p.n), [1, 2, 3]);
    const first = m.places[0];
    assert.equal(first.kind, "Cafe");
    assert.equal(first.walk, "2 min walk");
    assert.equal(first.maps, "https://www.google.com/maps/search/?api=1&query=Example%20Roasters");
    assert.equal(geo.meta(first), "2 min walk  ·  about 60 kr  ·  Open until 22:00");
    assert.equal(m.places[2].walk, "18 km", "too far to walk reads as a distance");
});

test("an old object with only names and coordinates still opens in Google Maps", () => {
    const m = geo.model({ kind: "places", places: [{ name: "Example Park", lat: 50.1, lon: 14.4 }, { name: "Sample Cafe", address: "Example Street 1, Sometown" },
        { name: "Nowhere Bar" }, { lat: 1, lon: 2 }, null, "x"] });
    assert.equal(m.title, "Places");
    assert.equal(m.origin, null);
    assert.equal(m.places.length, 3);
    assert.equal(m.places[0].maps, "https://www.google.com/maps/search/?api=1&query=50.100000,14.400000");
    assert.equal(m.places[1].maps, "https://www.google.com/maps/search/?api=1&query=Sample%20Cafe%20Example%20Street%201,%20Sometown");
    assert.equal(m.places[2].maps, "https://www.google.com/maps/search/?api=1&query=Nowhere%20Bar");
    assert.deepEqual(m.places.map(p => p.pinned), [true, false, false]);
    assert.equal(m.places[0].walk, "");
    const sequence = { length: 1, 0: { name: "Example Park" } };
    assert.equal(geo.model({ places: sequence }).places.length, 1, "a list handed through a QML property is still read");
});

test("only a Google Maps address over https is opened as given", () => {
    assert.equal(geo.mapsUrl({ name: "A", maps_url: "https://maps.google.com/?q=A" }), "https://maps.google.com/?q=A");
    for (const bad of ["http://www.google.com/maps?q=A", "https://evil.example.com/maps", "javascript:alert(1)", "https://google.com.example.com/x", "file:///etc/passwd"])
        assert.equal(geo.mapsUrl({ name: "A", maps_url: bad }), "https://www.google.com/maps/search/?api=1&query=A", bad);
});

test("no coordinates anywhere means no map", () => {
    assert.equal(geo.model({ kind: "places", places: [{ name: "A" }, { name: "B", lat: 0, lon: 0 }, { name: "C", lat: "x", lon: 2 }] }).mapped, false);
    assert.equal(geo.model({ kind: "places", places: [{ name: "A", lat: 91, lon: 2 }] }).mapped, false);
    assert.equal(geo.model(undefined).places.length, 0);
    assert.equal(geo.model({ origin: { lat: 50, lon: 14 }, places: [{ name: "A" }] }).mapped, false, "an origin alone draws no map");
});

test("the arrows go round", () => {
    assert.equal(geo.step(0, -1, 5), 4);
    assert.equal(geo.step(4, 1, 5), 0);
    assert.equal(geo.step(0, 1, 0), 0);
    assert.equal(geo.counter(1, 5), "2 of 5");
});

test("Web Mercator goes there and back", () => {
    assert.equal(geo.worldX(0), 0.5);
    assert.equal(geo.worldY(0), 0.5);
    assert.ok(Math.abs(geo.latOf(geo.worldY(50.0875)) - 50.0875) < 1e-9);
    assert.ok(Math.abs(geo.lonOf(geo.worldX(14.4213)) - 14.4213) < 1e-9);
    assert.ok(geo.worldY(60) < geo.worldY(50), "north is up");
});

test("the map fits every pin and the origin, and one place gets a street view", () => {
    const m = geo.model(sample);
    const two = { ...sample, places: sample.places.slice(0, 2) };
    const view = geo.fit(geo.points(geo.model(two)), 360, 225, 34);
    for (const p of geo.points(geo.model(two))) {
        const at = geo.toScreen({ ...view, w: 360, h: 225 }, p.lat, p.lon);
        assert.ok(at.x >= 34 && at.x <= 326 && at.y >= 34 && at.y <= 191, JSON.stringify(at));
    }
    assert.equal(Math.floor(view.zoom), view.zoom, "tiles rest at a whole zoom");
    assert.ok(view.zoom <= 16);
    assert.equal(geo.fit(geo.points(geo.model({ places: [{ name: "A", lat: 50, lon: 14 }] })), 360, 225, 34).zoom, 16);
    assert.equal(geo.fit([], 360, 225, 34), null);
    assert.ok(geo.points(m).length === 4);
});

test("zooming keeps the point under the pointer where it is", () => {
    const view = { cx: 0.55, cy: 0.33, zoom: 14, w: 400, h: 300 };
    const under = geo.toScreen(view, 50.09, 14.43);
    const next = geo.zoomAround(view, 15, under.x, under.y);
    const after = geo.toScreen({ ...view, ...next, zoom: 15 }, 50.09, 14.43);
    assert.ok(Math.abs(after.x - under.x) < 1e-6 && Math.abs(after.y - under.y) < 1e-6);
    assert.equal(geo.clampZoom(25), 17);
    assert.equal(geo.clampZoom(-3), 2);
});

test("a drag moves the map with the pointer", () => {
    const view = { cx: 0.55, cy: 0.33, zoom: 14, w: 400, h: 300 };
    const before = geo.toScreen(view, 50.09, 14.43);
    const after = geo.toScreen({ ...view, ...geo.pan(view, 30, -20) }, 50.09, 14.43);
    assert.ok(Math.abs(after.x - before.x - 30) < 1e-6 && Math.abs(after.y - before.y + 20) < 1e-6);
});

test("a chosen pin off the map is brought just inside, one already in view stays", () => {
    const view = { cx: geo.worldX(14.42), cy: geo.worldY(50.08), zoom: 16, w: 400, h: 300 };
    assert.equal(geo.reveal(view, 50.08, 14.42, 30), null);
    const moved = geo.reveal(view, 50.09, 14.42, 30);
    const at = geo.toScreen({ ...view, ...moved }, 50.09, 14.42);
    assert.ok(Math.abs(at.y - 30) < 1e-6 && Math.abs(at.x - 200) < 1e-6, JSON.stringify(at));
});

test("tiles come from one fixed host on the open web, at most level 16", () => {
    assert.equal(geo.tileUrl(14, 8852, 5549), "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/14/5549/8852");
    assert.equal(geo.tileZoom(17), 16);
    assert.equal(geo.tileZoom(14.4), 14);
    assert.equal(geo.credit(), "© Esri © OpenStreetMap");
    assert.equal(geo.openLabel(), "Open in Google Maps");
});

test("the tile slots cover the view, each tile once, and a tile keeps its slot while the map moves", () => {
    const covered = view => {
        const { cols, rows } = geo.slots(view.w, view.h);
        const shown = Array.from({ length: cols * rows }, (_, i) => geo.slot(view, i, cols, rows)).filter(s => s.shown);
        assert.equal(new Set(shown.map(s => s.url)).size, shown.length);
        for (const [x, y] of [[0, 0], [view.w - 1, 0], [0, view.h - 1], [view.w - 1, view.h - 1], [view.w / 2, view.h / 2]])
            assert.ok(shown.some(s => x >= s.x && x < s.x + s.size && y >= s.y && y < s.y + s.size), `${x},${y} at ${view.zoom}`);
        return { cols, rows, shown };
    };
    for (const zoom of [3, 14, 14.49, 14.51, 16, 17])
        covered({ cx: 0.5401, cy: 0.3301, zoom, w: 740, h: 560 });
    const view = { cx: 0.5401, cy: 0.3301, zoom: 14, w: 360, h: 225 };
    const { cols, rows } = geo.slots(view.w, view.h);
    const where = v => Object.fromEntries(Array.from({ length: cols * rows }, (_, i) => [geo.slot(v, i, cols, rows).url, i]).filter(([u]) => u));
    const a = where(view), b = where({ ...view, ...geo.pan(view, 140, 60) });
    for (const url of Object.keys(a).filter(u => u in b))
        assert.equal(a[url], b[url], url);
    const top = { cx: 0.5, cy: 0.001, zoom: 3, w: 400, h: 300 };
    const edge = geo.slots(top.w, top.h);
    const above = Array.from({ length: edge.cols * edge.rows }, (_, i) => geo.slot(top, i, edge.cols, edge.rows)).filter(s => s.shown && s.y + s.size <= top.h / 2);
    assert.deepEqual(above, [], "nothing is drawn above the top of the world");
});
