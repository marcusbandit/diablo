export type LatLon = { lat: number; lon: number };

export type Place = {
  name: string;
  at: LatLon | null;
  address: string;
  kindLabel: string;
  note: string;
  price: string;
  hours: string;
  url: string;
  mapsUrl: string;
  distanceM: number | null;
  walkMin: number | null;
};

export type Origin = LatLon & { label: string };

export type Places = { title: string; origin: Origin | null; places: Place[] };

export type View = { x: number; y: number; zoom: number };

export type Tile = { key: string; z: number; x: number; y: number; left: number; top: number; size: number };

export const TILE = 256;
export const MIN_ZOOM = 3;
export const MAX_ZOOM = 17;
export const TILE_LEVEL = 16;
export const FIT_MAX_ZOOM = 16;
export const MAX_LAT = 85.05112878;

function text(value: unknown): string {
  if (typeof value === "string") return value.trim();
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  return "";
}

export function number(value: unknown): number | null {
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value === "string" && value.trim() !== "") {
    const n = Number(value.trim());
    return Number.isFinite(n) ? n : null;
  }
  return null;
}

export function latLon(lat: unknown, lon: unknown): LatLon | null {
  const a = number(lat);
  const b = number(lon);
  if (a === null || b === null) return null;
  if (Math.abs(a) > 90 || Math.abs(b) > 180) return null;
  if (a === 0 && b === 0) return null;
  return { lat: a, lon: b };
}

function https(value: unknown): string {
  const s = text(value);
  return /^https:\/\/[^\s]+$/i.test(s) ? s : "";
}

export function fallbackMapsUrl(name: string, address: string, at: LatLon | null): string {
  const query = address ? `${name} ${address}`.trim() : at ? `${at.lat.toFixed(6)},${at.lon.toFixed(6)}` : name;
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(query)}`;
}

function mapsUrl(value: unknown, name: string, address: string, at: LatLon | null): string {
  const given = https(value);
  if (given && /^https:\/\/(www\.)?google\.[a-z.]+\/maps|^https:\/\/maps\.google\.[a-z.]+\/|^https:\/\/maps\.app\.goo\.gl\//i.test(given)) return given;
  return fallbackMapsUrl(name, address, at);
}

function record(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : null;
}

export function normalizePlaces(block: unknown): Places {
  const b = record(block) ?? {};
  const o = record(b.origin);
  const at = o ? latLon(o.lat, o.lon) : null;
  const origin = at ? { ...at, label: text(o?.label) } : null;
  const list = Array.isArray(b.places) ? b.places : [];
  const places: Place[] = [];
  for (const item of list) {
    const p = record(item);
    if (!p) continue;
    const name = text(p.name);
    if (!name) continue;
    const pos = latLon(p.lat, p.lon);
    const address = text(p.address);
    const distance = number(p.distance_m);
    const walk = number(p.walk_min);
    places.push({
      name,
      at: pos,
      address,
      kindLabel: text(p.kind_label),
      note: text(p.note),
      price: text(p.price),
      hours: text(p.hours),
      url: https(p.url),
      mapsUrl: mapsUrl(p.maps_url, name, address, pos),
      distanceM: distance !== null && distance >= 0 ? distance : null,
      walkMin: walk !== null && walk >= 0 ? walk : null,
    });
  }
  return { title: text(b.title), origin, places };
}

export function formatDistance(meters: number): string {
  if (meters < 1000) return `${Math.max(10, Math.round(meters / 10) * 10)} m`;
  const km = meters / 1000;
  return `${km < 10 ? km.toFixed(1) : Math.round(km)} km`;
}

export function howFar(place: Pick<Place, "walkMin" | "distanceM">): string {
  if (place.walkMin !== null && place.walkMin <= 40) return `${Math.max(1, Math.round(place.walkMin))} min walk`;
  if (place.distanceM !== null) return formatDistance(place.distanceM);
  return "";
}

export function project(at: LatLon): { x: number; y: number } {
  const lat = Math.max(-MAX_LAT, Math.min(MAX_LAT, at.lat));
  const s = Math.sin((lat * Math.PI) / 180);
  return {
    x: (at.lon + 180) / 360,
    y: 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI),
  };
}

export function unproject(x: number, y: number): LatLon {
  const n = Math.PI - 2 * Math.PI * y;
  return {
    lat: (180 / Math.PI) * Math.atan(Math.sinh(n)),
    lon: x * 360 - 180,
  };
}

export function worldSize(zoom: number): number {
  return TILE * 2 ** zoom;
}

export function clampZoom(zoom: number): number {
  return Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, Math.round(zoom)));
}

export function clampView(view: View, height: number): View {
  const zoom = clampZoom(view.zoom);
  const size = worldSize(zoom);
  const half = Math.min(0.5, height / 2 / size);
  const x = ((view.x % 1) + 1) % 1;
  const y = Math.max(half, Math.min(1 - half, view.y));
  return { x, y, zoom };
}

export function fitView(points: LatLon[], width: number, height: number, padding = 48, maxZoom = FIT_MAX_ZOOM): View {
  if (!points.length) return { x: 0.5, y: 0.5, zoom: MIN_ZOOM };
  const xy = points.map(project);
  const minX = Math.min(...xy.map((p) => p.x));
  const maxX = Math.max(...xy.map((p) => p.x));
  const minY = Math.min(...xy.map((p) => p.y));
  const maxY = Math.max(...xy.map((p) => p.y));
  const w = Math.max(1, width - 2 * padding);
  const h = Math.max(1, height - 2 * padding);
  let zoom = maxZoom;
  while (zoom > MIN_ZOOM && ((maxX - minX) * worldSize(zoom) > w || (maxY - minY) * worldSize(zoom) > h)) zoom -= 1;
  return clampView({ x: (minX + maxX) / 2, y: (minY + maxY) / 2, zoom }, height);
}

export function toScreen(view: View, at: LatLon, width: number, height: number): { left: number; top: number } {
  const p = project(at);
  const size = worldSize(view.zoom);
  let dx = (p.x - view.x) * size;
  if (dx > size / 2) dx -= size;
  if (dx < -size / 2) dx += size;
  return { left: width / 2 + dx, top: height / 2 + (p.y - view.y) * size };
}

export function panBy(view: View, dx: number, dy: number, height: number): View {
  const size = worldSize(view.zoom);
  return clampView({ x: view.x - dx / size, y: view.y - dy / size, zoom: view.zoom }, height);
}

export function zoomAt(view: View, delta: number, px: number, py: number, width: number, height: number): View {
  const zoom = clampZoom(view.zoom + delta);
  if (zoom === view.zoom) return view;
  const before = worldSize(view.zoom);
  const after = worldSize(zoom);
  const ox = px - width / 2;
  const oy = py - height / 2;
  const fx = view.x + ox / before;
  const fy = view.y + oy / before;
  return clampView({ x: fx - ox / after, y: fy - oy / after, zoom }, height);
}

export function inside(view: View, at: LatLon, width: number, height: number, margin: number): boolean {
  const { left, top } = toScreen(view, at, width, height);
  return left >= margin && left <= width - margin && top >= margin && top <= height - margin;
}

export function tiles(view: View, width: number, height: number): Tile[] {
  const z = Math.max(MIN_ZOOM, Math.min(TILE_LEVEL, Math.round(view.zoom)));
  const step = TILE * 2 ** (view.zoom - z);
  const count = 2 ** z;
  const size = worldSize(view.zoom);
  const left = Math.round(view.x * size - width / 2);
  const top = Math.round(view.y * size - height / 2);
  const x0 = Math.floor(left / step);
  const x1 = Math.floor((left + width - 1) / step);
  const y0 = Math.max(0, Math.floor(top / step));
  const y1 = Math.min(count - 1, Math.floor((top + height - 1) / step));
  const out: Tile[] = [];
  for (let ty = y0; ty <= y1; ty++) {
    for (let tx = x0; tx <= x1; tx++) {
      const wx = ((tx % count) + count) % count;
      out.push({ key: `${z}/${tx}/${ty}`, z, x: wx, y: ty, left: tx * step - left, top: ty * step - top, size: step });
    }
  }
  return out;
}

export function tileUrl(tile: Pick<Tile, "z" | "x" | "y">): string {
  return `https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/${tile.z}/${tile.y}/${tile.x}`;
}

export function ease(t: number): number {
  return 1 - (1 - t) ** 3;
}

export function between(a: View, b: View, t: number): View {
  let dx = b.x - a.x;
  if (dx > 0.5) dx -= 1;
  if (dx < -0.5) dx += 1;
  return { x: a.x + dx * t, y: a.y + (b.y - a.y) * t, zoom: b.zoom };
}
