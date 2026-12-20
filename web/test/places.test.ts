import { describe, expect, test } from "bun:test";
import {
  clampView,
  fallbackMapsUrl,
  fitView,
  formatDistance,
  howFar,
  inside,
  MAX_ZOOM,
  MIN_ZOOM,
  normalizePlaces,
  panBy,
  project,
  tiles,
  tileUrl,
  toScreen,
  unproject,
  zoomAt,
} from "../src/lib/places";

const sample = {
  kind: "places",
  title: "Coffee and a short walk",
  origin: { lat: 50.0875, lon: 14.4213, label: "Example Station" },
  places: [
    {
      name: "Example Roasters",
      lat: 50.0881,
      lon: 14.423,
      address: "Sample Street 4, Sometown",
      kind_label: "Cafe",
      note: "Quiet in the morning",
      price: "about 60 kr",
      hours: "Open until 22:00",
      url: "https://example.com/roasters",
      maps_url: "https://www.google.com/maps/search/?api=1&query=Example%20Roasters",
      distance_m: 140,
      walk_min: 2,
    },
    { name: "Riverside Garden", lat: 50.0838, lon: 14.413, kind_label: "Park", distance_m: 3460, walk_min: 52 },
  ],
};

describe("places object", () => {
  test("reads the full object", () => {
    const p = normalizePlaces(sample);
    expect(p.title).toBe("Coffee and a short walk");
    expect(p.origin).toEqual({ lat: 50.0875, lon: 14.4213, label: "Example Station" });
    expect(p.places).toHaveLength(2);
    expect(p.places[0]).toMatchObject({ name: "Example Roasters", kindLabel: "Cafe", url: "https://example.com/roasters", walkMin: 2, distanceM: 140 });
    expect(p.places[0].mapsUrl).toBe(sample.places[0].maps_url);
  });

  test("an old stored object still draws, with a maps link built here", () => {
    const p = normalizePlaces({ kind: "places", places: [{ name: "Example Roasters", lat: 50.0881, lon: 14.423, address: "Sample Street 4", kind_label: "Cafe" }] });
    expect(p.title).toBe("");
    expect(p.origin).toBeNull();
    expect(p.places[0].mapsUrl).toBe("https://www.google.com/maps/search/?api=1&query=Example%20Roasters%20Sample%20Street%204");
    expect(p.places[0].walkMin).toBeNull();
  });

  test("the fallback link uses the address, else the coordinates, else the name", () => {
    expect(fallbackMapsUrl("Kiosk", "", { lat: 50.0838, lon: 14.413 })).toBe("https://www.google.com/maps/search/?api=1&query=50.083800%2C14.413000");
    expect(fallbackMapsUrl("Bare Kiosk", "", null)).toBe("https://www.google.com/maps/search/?api=1&query=Bare%20Kiosk");
  });

  test("is defensive about types", () => {
    const p = normalizePlaces({
      origin: "nope",
      places: [null, 3, { name: "" }, { name: "Bare" }, { name: "Zero", lat: 0, lon: 0 }, { name: "Strings", lat: "50.1", lon: "14.4", walk_min: "4", url: "http://example.com", maps_url: "javascript:alert(1)" }],
    });
    expect(p.origin).toBeNull();
    expect(p.places.map((x) => x.name)).toEqual(["Bare", "Zero", "Strings"]);
    expect(p.places[0].at).toBeNull();
    expect(p.places[1].at).toBeNull();
    expect(p.places[2].at).toEqual({ lat: 50.1, lon: 14.4 });
    expect(p.places[2].walkMin).toBe(4);
    expect(p.places[2].url).toBe("");
    expect(p.places[2].mapsUrl.startsWith("https://www.google.com/maps/search/")).toBe(true);
    expect(normalizePlaces(null).places).toEqual([]);
    expect(normalizePlaces({ places: "x" }).places).toEqual([]);
  });

  test("how far: walking time up to 40 minutes, distance past it", () => {
    expect(howFar({ walkMin: 7, distanceM: 500 })).toBe("7 min walk");
    expect(howFar({ walkMin: 52, distanceM: 3460 })).toBe("3.5 km");
    expect(howFar({ walkMin: null, distanceM: 420 })).toBe("420 m");
    expect(howFar({ walkMin: 0, distanceM: 10 })).toBe("1 min walk");
    expect(howFar({ walkMin: null, distanceM: null })).toBe("");
    expect(formatDistance(2400)).toBe("2.4 km");
    expect(formatDistance(14600)).toBe("15 km");
  });
});

describe("map maths", () => {
  test("projection round trips", () => {
    const at = { lat: 50.0875, lon: 14.4213 };
    const p = project(at);
    const back = unproject(p.x, p.y);
    expect(back.lat).toBeCloseTo(at.lat, 6);
    expect(back.lon).toBeCloseTo(at.lon, 6);
    expect(project({ lat: 0, lon: 0 })).toEqual({ x: 0.5, y: 0.5 });
  });

  test("fit keeps every point inside the padded view", () => {
    const points = [
      { lat: 50.0881, lon: 14.423 },
      { lat: 50.0795, lon: 14.4295 },
      { lat: 50.0911, lon: 14.4262 },
      { lat: 50.0838, lon: 14.413 },
    ];
    const view = fitView(points, 440, 340, 48);
    expect(Number.isInteger(view.zoom)).toBe(true);
    for (const at of points) expect(inside(view, at, 440, 340, 48)).toBe(true);
    const closer = { ...view, zoom: view.zoom + 1 };
    expect(points.every((at) => inside(closer, at, 440, 340, 48))).toBe(false);
  });

  test("one point fits at the closest street zoom, none at the world", () => {
    expect(fitView([{ lat: 50.0881, lon: 14.423 }], 400, 240).zoom).toBe(16);
    expect(fitView([], 400, 240).zoom).toBe(MIN_ZOOM);
  });

  test("zoom stays within its limits and keeps the point under the cursor", () => {
    const view = { x: 0.54, y: 0.34, zoom: 14 };
    expect(zoomAt({ ...view, zoom: MAX_ZOOM }, 1, 0, 0, 400, 300).zoom).toBe(MAX_ZOOM);
    expect(zoomAt({ ...view, zoom: MIN_ZOOM }, -1, 0, 0, 400, 300).zoom).toBe(MIN_ZOOM);
    const at = unproject(view.x + 100 / (256 * 2 ** 14), view.y + 50 / (256 * 2 ** 14));
    const before = toScreen(view, at, 400, 300);
    const after = toScreen(zoomAt(view, 1, before.left, before.top, 400, 300), at, 400, 300);
    expect(after.left).toBeCloseTo(before.left, 6);
    expect(after.top).toBeCloseTo(before.top, 6);
  });

  test("panning moves the map with the pointer and never past the poles", () => {
    const view = { x: 0.5, y: 0.5, zoom: 10 };
    const at = unproject(0.5, 0.5);
    const moved = panBy(view, 30, -20, 300);
    const s = toScreen(moved, at, 400, 300);
    expect(s.left).toBeCloseTo(230, 6);
    expect(s.top).toBeCloseTo(130, 6);
    expect(clampView({ x: 1.25, y: -1, zoom: 3 }, 300)).toEqual({ x: 0.25, y: 150 / 2048, zoom: 3 });
  });

  test("tiles cover the view, wrap sideways and scale past level 16", () => {
    const view = { x: 0.5, y: 0.5, zoom: 3 };
    const set = tiles(view, 600, 400);
    for (const t of set) {
      expect(t.x).toBeGreaterThanOrEqual(0);
      expect(t.x).toBeLessThan(8);
      expect(t.size).toBe(256);
    }
    expect(set.some((t) => t.left <= 0) && set.some((t) => t.left + t.size >= 600)).toBe(true);
    const edge = tiles({ x: 0.001, y: 0.5, zoom: 3 }, 600, 400);
    expect(edge.some((t) => t.x === 7)).toBe(true);
    const close = tiles({ x: 0.54, y: 0.34, zoom: 17 }, 400, 300);
    expect(close.every((t) => t.z === 16 && t.size === 512)).toBe(true);
  });

  test("tile urls go to the dark base map in z/y/x order", () => {
    expect(tileUrl({ z: 12, x: 2211, y: 1388 })).toBe("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/12/1388/2211");
  });
});
