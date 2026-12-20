import { S } from "./strings";

type R = Record<string, unknown>;
const rec = (v: unknown): R => (v && typeof v === "object" && !Array.isArray(v) ? (v as R) : {});
const str = (v: unknown) => (typeof v === "string" ? v.replace(/\s+/g, " ").trim() : typeof v === "number" ? String(v) : "");

export type Point = { lat: number; lon: number };
export type Origin = Point & { label: string };
export type Place = {
  name: string;
  point: Point | null;
  address: string;
  kind: string;
  note: string;
  price: string;
  hours: string;
  site: string;
  mapsUrl: string;
  distanceM: number | null;
  walkMin: number | null;
};
export type Places = { title: string; origin: Origin | null; places: Place[] };

export const MAX_PLACES = 12;
export const TILE = 256;
export const MIN_ZOOM = 3;
export const MAX_ZOOM = 17;
export const TILE_LEVEL = 16;

function coordinate(v: unknown, limit: number): number | null {
  if (typeof v === "boolean" || v == null || v === "") return null;
  const n = typeof v === "number" ? v : typeof v === "string" ? Number(v) : NaN;
  return Number.isFinite(n) && Math.abs(n) <= limit ? n : null;
}

/** A point from an object with lat and lon, or null; a pin at 0, 0 is a missing number. */
export function point(v: unknown): Point | null {
  const r = rec(v);
  const lat = coordinate(r.lat, 90);
  const lon = coordinate(r.lon, 180);
  if (lat == null || lon == null || (lat === 0 && lon === 0)) return null;
  return { lat, lon };
}

const GOOGLE = "https://www.google.com/maps/search/?api=1&query=";

/** Where Google Maps opens a place: name and address, else its coordinates, else its name. */
export function mapsUrl(name: string, address: string, at: Point | null): string {
  const query = address ? `${name} ${address}`.trim() : at ? `${at.lat.toFixed(6)},${at.lon.toFixed(6)}` : name;
  return GOOGLE + encodeURIComponent(query).replace(/%2C/g, ",");
}

const https = (v: unknown) => {
  const s = str(v);
  return s.startsWith("https://") ? s : "";
};

function whole(v: unknown): number | null {
  const n = typeof v === "number" ? v : NaN;
  return Number.isFinite(n) && n >= 0 ? n : null;
}

/** Straight line metres between two points. */
export function metres(a: Point, b: Point): number {
  const rad = Math.PI / 180;
  const h = Math.sin(((b.lat - a.lat) * rad) / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(((b.lon - a.lon) * rad) / 2) ** 2;
  return 2 * 6371000 * Math.asin(Math.min(1, Math.sqrt(h)));
}

/** The object as the app draws it. Older objects without the hub's cleaning still read: the link and the walk are made here. */
export function parsePlaces(b: unknown): Places {
  const r = rec(b);
  const o = point(r.origin);
  const origin = o ? { ...o, label: str(rec(r.origin).label) } : null;
  const given = Array.isArray(r.places) ? r.places : [];
  const places: Place[] = [];
  for (const raw of given) {
    const p = rec(raw);
    const name = str(p.name);
    if (!name) continue;
    const at = point(p);
    const address = str(p.address);
    let distanceM = whole(p.distance_m);
    let walkMin = whole(p.walk_min);
    if (distanceM == null && at && origin) {
      distanceM = Math.round(metres(origin, at) / 10) * 10;
    }
    if (walkMin == null && distanceM != null) walkMin = Math.max(1, Math.round((distanceM * 1.25) / 80));
    places.push({
      name,
      point: at,
      address,
      kind: str(p.kind_label),
      note: str(p.note),
      price: str(p.price),
      hours: str(p.hours),
      site: https(p.url),
      mapsUrl: https(p.maps_url) || mapsUrl(name, address, at),
      distanceM,
      walkMin,
    });
    if (places.length === MAX_PLACES) break;
  }
  return { title: str(r.title), origin, places };
}

/** How far a place is, as it reads: 7 min walk, or 2.4 km when it is too far to walk. Empty without an origin. */
export function distanceWords(p: Pick<Place, "walkMin" | "distanceM">): string {
  if (p.walkMin == null || p.distanceM == null) return "";
  return p.walkMin <= 40 ? S.places.walk(p.walkMin) : S.places.km((p.distanceM / 1000).toFixed(1));
}

export type View = { cx: number; cy: number; zoom: number };

/** A point as a position in the world square, 0 to 1 each way, in Web Mercator. */
export function unit(p: Point): { x: number; y: number } {
  const lat = Math.max(-85.05112878, Math.min(85.05112878, p.lat));
  const s = Math.sin((lat * Math.PI) / 180);
  return { x: (p.lon + 180) / 360, y: 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI) };
}

export const clampZoom = (z: number) => Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, z));

/** Pixels of the world square at a zoom. */
export const worldSize = (zoom: number) => TILE * 2 ** zoom;

/** Where a point sits in a w by h viewport that shows the view. */
export function toScreen(p: Point, v: View, w: number, h: number): { x: number; y: number } {
  const u = unit(p);
  const size = worldSize(v.zoom);
  return { x: (u.x - v.cx) * size + w / 2, y: (u.y - v.cy) * size + h / 2 };
}

/** The view that shows every point, centred, with padding in pixels on each side; one point is shown close. */
export function fit(points: Point[], w: number, h: number, pad: number, mostZoom = 16): View {
  if (!points.length || w <= 0 || h <= 0) return { cx: 0.5, cy: 0.5, zoom: MIN_ZOOM };
  const us = points.map(unit);
  const xs = us.map((u) => u.x);
  const ys = us.map((u) => u.y);
  const x0 = Math.min(...xs);
  const x1 = Math.max(...xs);
  const y0 = Math.min(...ys);
  const y1 = Math.max(...ys);
  const spanX = Math.max(x1 - x0, 1e-9);
  const spanY = Math.max(y1 - y0, 1e-9);
  const zoomX = Math.log2(Math.max(1, w - pad * 2) / (TILE * spanX));
  const zoomY = Math.log2(Math.max(1, h - pad * 2) / (TILE * spanY));
  return { cx: (x0 + x1) / 2, cy: (y0 + y1) / 2, zoom: clampZoom(Math.min(zoomX, zoomY, mostZoom)) };
}

/** The view moved the fewest pixels so a point sits inside the viewport with an inset; the same view when it already does. */
export function reveal(v: View, p: Point, w: number, h: number, inset: number): View {
  const s = toScreen(p, v, w, h);
  const dx = s.x < inset ? s.x - inset : s.x > w - inset ? s.x - (w - inset) : 0;
  const dy = s.y < inset ? s.y - inset : s.y > h - inset ? s.y - (h - inset) : 0;
  if (!dx && !dy) return v;
  const size = worldSize(v.zoom);
  return { ...v, cx: v.cx + dx / size, cy: v.cy + dy / size };
}

/** The view zoomed by a number of steps about a pixel of the viewport, which stays where it is. */
export function zoomAbout(v: View, steps: number, px: number, py: number, w: number, h: number): View {
  const zoom = clampZoom(v.zoom + steps);
  const before = worldSize(v.zoom);
  const after = worldSize(zoom);
  const ux = v.cx + (px - w / 2) / before;
  const uy = v.cy + (py - h / 2) / before;
  return { cx: ux - (px - w / 2) / after, cy: uy - (py - h / 2) / after, zoom };
}

/** Keeps the view's centre inside the world square. */
export function keep(v: View): View {
  return { ...v, cx: Math.max(0, Math.min(1, v.cx)), cy: Math.max(0, Math.min(1, v.cy)) };
}

export type Tile = { key: string; url: string; left: number; top: number; size: number };

export const attribution = "© Esri © OpenStreetMap";

const SOURCE = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile";

/** The dark tiles that cover a viewport, with an extra ring around it so a drag never shows a gap. Real tiles stop at level 16; closer views scale it. */
export function tilesFor(v: View, w: number, h: number, ring = 1): Tile[] {
  if (w <= 0 || h <= 0) return [];
  const level = Math.max(MIN_ZOOM, Math.min(TILE_LEVEL, Math.round(v.zoom)));
  const n = 2 ** level;
  const size = TILE * 2 ** (v.zoom - level);
  const first = { x: Math.floor(v.cx * n - w / 2 / size) - ring, y: Math.floor(v.cy * n - h / 2 / size) - ring };
  const last = { x: Math.floor(v.cx * n + w / 2 / size) + ring, y: Math.floor(v.cy * n + h / 2 / size) + ring };
  const out: Tile[] = [];
  for (let y = first.y; y <= last.y; y++) {
    if (y < 0 || y >= n) continue;
    for (let x = first.x; x <= last.x; x++) {
      const wrapped = ((x % n) + n) % n;
      out.push({
        key: `${level}/${x}/${y}`,
        url: `${SOURCE}/${level}/${y}/${wrapped}`,
        left: (x / n - v.cx) * TILE * 2 ** v.zoom + w / 2,
        top: (y / n - v.cy) * TILE * 2 ** v.zoom + h / 2,
        size,
      });
    }
  }
  return out;
}
