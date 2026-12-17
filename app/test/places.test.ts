import { describe, expect, test } from "bun:test";

import { clampZoom, distanceWords, fit, keep, mapsUrl, metres, parsePlaces, reveal, tilesFor, toScreen, unit, worldSize, zoomAbout } from "../src/places";
import { placesBlock } from "./fakehub";

describe("a places block", () => {
  test("reads the hub's cleaned object", () => {
    const p = parsePlaces(placesBlock());
    expect(p.title).toBe("Coffee and a short walk");
    expect(p.origin?.label).toBe("Example Station");
    expect(p.places).toHaveLength(5);
    expect(p.places[0]).toMatchObject({ name: "Example Roasters", kind: "Cafe", price: "about 60 kr", walkMin: 2, site: "https://example.com/roasters" });
    expect(p.places[2].site).toBe("");
  });

  test("an old object still reads, with its link and walk made here", () => {
    const p = parsePlaces({ kind: "places", places: [{ name: "Old Bakery", lat: 50.1, lon: 14.4, address: "Example Road 1" }, { name: "", lat: 1, lon: 1 }, "x", { name: "Bare" }] });
    expect(p.places.map((x) => x.name)).toEqual(["Old Bakery", "Bare"]);
    expect(p.places[0].mapsUrl).toBe("https://www.google.com/maps/search/?api=1&query=Old%20Bakery%20Example%20Road%201");
    expect(p.places[1].mapsUrl).toBe("https://www.google.com/maps/search/?api=1&query=Bare");
    expect(p.places[1].point).toBeNull();
    expect(p.origin).toBeNull();
    expect(p.places[0].walkMin).toBeNull();
  });

  test("makes the walk from an origin when the hub did not", () => {
    const p = parsePlaces({ origin: { lat: 50.0875, lon: 14.4213 }, places: [{ name: "A", lat: 50.0881, lon: 14.423 }] });
    expect(p.places[0].distanceM).toBeGreaterThan(100);
    expect(p.places[0].walkMin).toBe(Math.max(1, Math.round(((p.places[0].distanceM ?? 0) * 1.25) / 80)));
  });

  test("ignores bad coordinates, an origin at 0 0 and a link that is not https", () => {
    const p = parsePlaces({ origin: { lat: 0, lon: 0 }, places: [{ name: "A", lat: 91, lon: 3 }, { name: "B", lat: "50.5", lon: "14.5", url: "http://x.example", maps_url: "javascript:1" }, { name: "C", lat: true, lon: 2 }] });
    expect(p.origin).toBeNull();
    expect(p.places.map((x) => x.point)).toEqual([null, { lat: 50.5, lon: 14.5 }, null]);
    expect(p.places[1].site).toBe("");
    expect(p.places[1].mapsUrl).toBe("https://www.google.com/maps/search/?api=1&query=50.500000,14.500000");
  });

  test("keeps twelve at most", () => {
    expect(parsePlaces({ places: Array.from({ length: 30 }, (_, i) => ({ name: `P${i}` })) }).places).toHaveLength(12);
    expect(parsePlaces(null).places).toEqual([]);
    expect(parsePlaces({ places: "no" }).places).toEqual([]);
  });

  test("says how far a place is", () => {
    expect(distanceWords({ walkMin: 7, distanceM: 520 })).toBe("7 min walk");
    expect(distanceWords({ walkMin: 55, distanceM: 3400 })).toBe("3.4 km");
    expect(distanceWords({ walkMin: null, distanceM: null })).toBe("");
  });

  test("builds the Google Maps link from the address, the coordinates or the name", () => {
    expect(mapsUrl("A & B", "", null)).toBe("https://www.google.com/maps/search/?api=1&query=A%20%26%20B");
    expect(mapsUrl("A", "", { lat: 1.5, lon: 2.25 })).toBe("https://www.google.com/maps/search/?api=1&query=1.500000,2.250000");
  });
});

describe("the map's maths", () => {
  const w = 360;
  const h = 240;

  test("the world square puts the equator and the date line where they belong", () => {
    expect(unit({ lat: 0, lon: 0 })).toEqual({ x: 0.5, y: 0.5 });
    expect(unit({ lat: 0, lon: -180 }).x).toBe(0);
    expect(unit({ lat: 60, lon: 0 }).y).toBeLessThan(0.5);
  });

  test("a fitted view shows every point inside the padding", () => {
    const points = parsePlaces(placesBlock()).places.map((p) => p.point!);
    const v = fit(points, w, h, 44);
    for (const p of points) {
      const s = toScreen(p, v, w, h);
      expect(s.x).toBeGreaterThanOrEqual(43);
      expect(s.x).toBeLessThanOrEqual(w - 43);
      expect(s.y).toBeGreaterThanOrEqual(43);
      expect(s.y).toBeLessThanOrEqual(h - 43);
    }
  });

  test("one point is shown close but not past the street level, and no points give the world", () => {
    expect(fit([{ lat: 50, lon: 14 }], w, h, 44).zoom).toBe(16);
    expect(fit([], w, h, 44).zoom).toBe(3);
  });

  test("revealing a point moves the view only when it is out of the inset", () => {
    const v = fit([{ lat: 50, lon: 14 }, { lat: 50.01, lon: 14.01 }], w, h, 44);
    const inside = { lat: 50.005, lon: 14.005 };
    expect(reveal(v, inside, w, h, 40)).toBe(v);
    const out = { lat: 50.1, lon: 14.1 };
    const moved = reveal(v, out, w, h, 40);
    const s = toScreen(out, moved, w, h);
    expect(s.x).toBeCloseTo(w - 40, 3);
    expect(s.y).toBeCloseTo(40, 3);
  });

  test("zooming about a pixel keeps that pixel's place on the map", () => {
    const v = { cx: 0.52, cy: 0.33, zoom: 12 };
    const zoomed = zoomAbout(v, 1, 90, 60, w, h);
    const world = (view: typeof v) => ({ x: view.cx + (90 - w / 2) / worldSize(view.zoom), y: view.cy + (60 - h / 2) / worldSize(view.zoom) });
    expect(world(zoomed).x).toBeCloseTo(world(v).x, 9);
    expect(world(zoomed).y).toBeCloseTo(world(v).y, 9);
    expect(zoomAbout(v, 99, 0, 0, w, h).zoom).toBe(17);
    expect(clampZoom(-4)).toBe(3);
    expect(keep({ cx: 1.4, cy: -0.2, zoom: 5 })).toEqual({ cx: 1, cy: 0, zoom: 5 });
  });

  test("the tiles cover the viewport with a ring, wrap sideways and stay in the world", () => {
    const v = { cx: 0.5, cy: 0.5, zoom: 3 };
    const tiles = tilesFor(v, w, h);
    expect(tiles.length).toBeGreaterThan(0);
    const covered = (x: number, y: number) => tiles.some((t) => x >= t.left && x <= t.left + t.size && y >= t.top && y <= t.top + t.size);
    for (const [x, y] of [[0, 0], [w, 0], [0, h], [w, h], [w / 2, h / 2]]) expect(covered(x, y)).toBe(true);
    expect(tiles.every((t) => /^https:\/\/server\.arcgisonline\.com\/ArcGIS\/rest\/services\/Canvas\/World_Dark_Gray_Base\/MapServer\/tile\/3\/[0-7]\/[0-7]$/.test(t.url))).toBe(true);
    const edge = tilesFor({ cx: 0.001, cy: 0.5, zoom: 4 }, w, h);
    expect(edge.some((t) => t.key.includes("/-1/"))).toBe(true);
    expect(edge.filter((t) => t.key.includes("/-1/"))[0].url.endsWith("/15")).toBe(true);
    expect(tilesFor({ cx: 0.5, cy: 0.0, zoom: 4 }, w, h).every((t) => !t.key.endsWith("/-1"))).toBe(true);
    expect(tilesFor(v, 0, 0)).toEqual([]);
  });

  test("past level 16 the tiles stay at 16 and are scaled", () => {
    const tiles = tilesFor({ cx: 0.5, cy: 0.5, zoom: 17 }, w, h);
    expect(tiles.every((t) => t.key.startsWith("16/"))).toBe(true);
    expect(tiles[0].size).toBeCloseTo(512, 6);
  });

  test("a tile sits where the point under it should", () => {
    const v = { cx: 0.5123, cy: 0.3456, zoom: 13.4 };
    const tiles = tilesFor(v, w, h);
    const p = { lat: 50.0875, lon: 14.4213 };
    const s = toScreen(p, { ...v, cx: unit(p).x, cy: unit(p).y }, w, h);
    expect(s).toEqual({ x: w / 2, y: h / 2 });
    expect(tiles[0].size).toBeCloseTo(256 * 2 ** (13.4 - 13), 6);
  });

  test("a metre is a metre", () => {
    expect(metres({ lat: 50, lon: 14 }, { lat: 50, lon: 14 })).toBe(0);
    expect(metres({ lat: 0, lon: 0 }, { lat: 0, lon: 1 })).toBeGreaterThan(111000);
    expect(metres({ lat: 0, lon: 0 }, { lat: 0, lon: 1 })).toBeLessThan(111400);
  });
});
