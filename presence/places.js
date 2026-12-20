.pragma library

const TILE = 256;
const TILES = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile";
const MIN_ZOOM = 2;
const MAX_ZOOM = 17;
const TILE_MOST = 16;
const FIT_MOST = 16;
const ONE_PLACE = 16;
const MAPS = "https://www.google.com/maps/search/?api=1&query=";
const CREDIT = "© Esri © OpenStreetMap";
const WALK_MOST = 40;
const WORDS = { walk: "{n} min walk", metres: "{n} m", kilometres: "{n} km", of: "{i} of {n}", open: "Open in Google Maps", fallback: "Places" };

function text(value, most) {
    if (typeof value === "number" && isFinite(value))
        value = String(value);
    if (typeof value !== "string")
        return "";
    const out = value.replace(/\s+/g, " ").trim();
    return most && out.length > most ? out.slice(0, most - 1).trimEnd() + "…" : out;
}

function list(value) {
    if (Array.isArray(value))
        return value;
    return value && typeof value === "object" && typeof value.length === "number" ? Array.from(value) : [];
}

function coord(value, low, high) {
    if (value === null || value === undefined || value === "" || typeof value === "boolean")
        return null;
    const n = Number(value);
    return isFinite(n) && n >= low && n <= high ? n : null;
}

function point(value) {
    if (!value || typeof value !== "object")
        return null;
    const lat = coord(value.lat, -85.05, 85.05);
    const lon = coord(value.lon, -180, 180);
    if (lat === null || lon === null || (lat === 0 && lon === 0))
        return null;
    return { lat: lat, lon: lon };
}

function query(place) {
    const name = text(place?.name, 120);
    const address = text(place?.address, 160);
    const at = point(place);
    if (address)
        return `${name} ${address}`.trim();
    if (at)
        return `${at.lat.toFixed(6)},${at.lon.toFixed(6)}`;
    return name;
}

function googleHost(host) {
    return /^(www\.|maps\.)?google\.[a-z]{2,3}(\.[a-z]{2})?$/.test(host) || host === "maps.app.goo.gl";
}

function mapsUrl(place) {
    const given = text(place?.maps_url);
    const found = /^https:\/\/([^/?#:@]+)(\/[^\s]*)?$/i.exec(given);
    if (found && googleHost(found[1].toLowerCase()))
        return given;
    return MAPS + encodeURIComponent(query(place)).replace(/%2C/g, ",");
}

function distance(m) {
    const n = coord(m, 0, 40075000);
    if (n === null)
        return "";
    if (n < 1000)
        return WORDS.metres.replace("{n}", String(Math.max(10, Math.round(n / 10) * 10)));
    const km = n < 10000 ? (Math.round(n / 100) / 10).toFixed(1) : String(Math.round(n / 1000));
    return WORDS.kilometres.replace("{n}", km);
}

function walk(place) {
    const minutes = coord(place?.walk_min, 0, 100000);
    const far = distance(place?.distance_m);
    if (minutes !== null && (minutes <= WALK_MOST || !far))
        return WORDS.walk.replace("{n}", String(Math.max(1, Math.round(minutes))));
    return far;
}

function model(visual) {
    const v = visual || {};
    const listed = list(v.places).filter(p => p && typeof p === "object" && text(p.name));
    const places = listed.map((p, i) => {
        const at = point(p);
        return {
            n: i + 1, name: text(p.name, 120), kind: text(p.kind_label, 40), note: text(p.note, 200), price: text(p.price, 40),
            hours: text(p.hours, 80), address: text(p.address, 160), walk: walk(p), maps: mapsUrl(p),
            pinned: at !== null, lat: at ? at.lat : 0, lon: at ? at.lon : 0
        };
    });
    const origin = point(v.origin);
    return {
        title: text(v.title, 60) || WORDS.fallback,
        origin: origin ? { lat: origin.lat, lon: origin.lon, label: text(v.origin.label, 60) } : null,
        places: places,
        mapped: places.some(p => p.pinned)
    };
}

function credit() {
    return CREDIT;
}

function openLabel() {
    return WORDS.open;
}

function meta(place) {
    return [place?.walk, place?.price, place?.hours].filter(Boolean).join("  ·  ");
}

function counter(index, count) {
    return WORDS.of.replace("{i}", String(index + 1)).replace("{n}", String(count));
}

function step(index, by, count) {
    if (!(count > 0))
        return 0;
    return ((index + by) % count + count) % count;
}

function worldX(lon) {
    return (lon + 180) / 360;
}

function worldY(lat) {
    const s = Math.max(-0.9999, Math.min(0.9999, Math.sin(lat * Math.PI / 180)));
    return 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI);
}

function lonOf(x) {
    return x * 360 - 180;
}

function latOf(y) {
    const n = Math.PI - 2 * Math.PI * y;
    return 180 / Math.PI * Math.atan(Math.sinh(n));
}

function scale(zoom) {
    return TILE * Math.pow(2, zoom);
}

function clampZoom(zoom) {
    return Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, zoom));
}

function wrap(x) {
    return ((x % 1) + 1) % 1;
}

function toScreen(view, lat, lon) {
    const s = scale(view.zoom);
    let dx = worldX(lon) - view.cx;
    dx -= Math.round(dx);
    return { x: view.w / 2 + dx * s, y: view.h / 2 + (worldY(lat) - view.cy) * s };
}

function points(m) {
    const out = (m?.places || []).filter(p => p.pinned).map(p => ({ lat: p.lat, lon: p.lon }));
    if (m?.origin)
        out.push({ lat: m.origin.lat, lon: m.origin.lon });
    return out;
}

function fit(pts, w, h, pad) {
    if (!pts || !pts.length || !(w > 0) || !(h > 0))
        return null;
    const xs = pts.map(p => worldX(p.lon));
    const ys = pts.map(p => worldY(p.lat));
    const left = Math.min(...xs), right = Math.max(...xs), top = Math.min(...ys), bottom = Math.max(...ys);
    const cx = (left + right) / 2, cy = (top + bottom) / 2;
    const dx = right - left, dy = bottom - top;
    if (dx < 1e-9 && dy < 1e-9)
        return { cx: cx, cy: cy, zoom: ONE_PLACE };
    const roomW = Math.max(1, w - 2 * pad), roomH = Math.max(1, h - 2 * pad);
    const zx = dx > 0 ? Math.log2(roomW / (dx * TILE)) : FIT_MOST;
    const zy = dy > 0 ? Math.log2(roomH / (dy * TILE)) : FIT_MOST;
    return { cx: cx, cy: cy, zoom: Math.max(MIN_ZOOM, Math.min(FIT_MOST, Math.floor(Math.min(zx, zy)))) };
}

function zoomAround(view, zoom, px, py) {
    const before = scale(view.zoom), after = scale(zoom);
    const wx = view.cx + (px - view.w / 2) / before;
    const wy = view.cy + (py - view.h / 2) / before;
    return { cx: wrap(wx - (px - view.w / 2) / after), cy: Math.max(0, Math.min(1, wy - (py - view.h / 2) / after)) };
}

function pan(view, dx, dy) {
    const s = scale(view.zoom);
    return { cx: wrap(view.cx - dx / s), cy: Math.max(0, Math.min(1, view.cy - dy / s)) };
}

function reveal(view, lat, lon, inset) {
    const at = toScreen(view, lat, lon);
    const dx = at.x < inset ? at.x - inset : at.x > view.w - inset ? at.x - (view.w - inset) : 0;
    const dy = at.y < inset ? at.y - inset : at.y > view.h - inset ? at.y - (view.h - inset) : 0;
    if (!dx && !dy)
        return null;
    const s = scale(view.zoom);
    return { cx: wrap(view.cx + dx / s), cy: Math.max(0, Math.min(1, view.cy + dy / s)) };
}

function tileZoom(zoom) {
    return Math.max(0, Math.min(TILE_MOST, Math.round(zoom)));
}

function slots(w, h) {
    const least = TILE * Math.SQRT1_2;
    return { cols: Math.ceil(w / least) + 2, rows: Math.ceil(h / least) + 2 };
}

function tileUrl(z, x, y) {
    return `${TILES}/${z}/${y}/${x}`;
}

function mod(a, n) {
    return ((a % n) + n) % n;
}

function slot(view, index, cols, rows) {
    const z = tileZoom(view.zoom);
    const n = Math.pow(2, z);
    const size = TILE * Math.pow(2, view.zoom - z);
    const ctx = view.cx * n, cty = view.cy * n;
    const tx0 = Math.floor(ctx - view.w / 2 / size), ty0 = Math.floor(cty - view.h / 2 / size);
    const c = index % cols, r = Math.floor(index / cols);
    const tx = tx0 + mod(c - tx0, cols), ty = ty0 + mod(r - ty0, rows);
    const x = view.w / 2 + (tx - ctx) * size, y = view.h / 2 + (ty - cty) * size;
    const shown = ty >= 0 && ty < n && x < view.w && y < view.h && x + size > 0 && y + size > 0;
    return { shown: shown, x: x, y: y, size: size, url: shown ? tileUrl(z, mod(tx, n), ty) : "" };
}
