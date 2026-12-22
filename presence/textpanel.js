.pragma library

var CORNERS = ["top-left", "top", "top-right"];

function read(saved) {
    const s = saved && typeof saved === "object" ? saved : {};
    return { mode: s.mode === "panel" ? "panel" : "beside", corner: CORNERS.includes(s.corner) ? s.corner : "top",
        at: typeof s.at === "number" && isFinite(s.at) ? s.at : 0, unsent: s.unsent === true };
}

function change(kept, asked) {
    const next = read(Object.assign({}, kept, asked));
    return next.mode === kept.mode && next.corner === kept.corner ? null : Object.assign(next, { unsent: true });
}

function news(hub, kept) {
    const got = read(hub);
    return hub && ["beside", "panel"].includes(hub.mode) && got.at > kept.at ? got : null;
}

function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(Math.max(lo, hi), v));
}

function width(room, most, margin) {
    return Math.max(0, Math.min(most, room.w - 2 * margin));
}

function across(corner, room, w, margin) {
    return corner === "top-left" ? margin : corner === "top-right" ? room.w - w - margin : Math.round((room.w - w) / 2);
}

function nearest(x, room, w, margin) {
    return CORNERS.reduce((best, corner) => Math.abs(across(corner, room, w, margin) - x) < Math.abs(across(best, room, w, margin) - x) ? corner : best, "top");
}

function held(at, room, size) {
    return { x: clamp(at.x, 0, room.w - size.w), y: clamp(at.y, 0, room.h - size.h) };
}

function drop(corner, margin, inset, taken) {
    return margin + (corner === "top" ? Math.max(0, taken - inset.top) : 0);
}

function inset(reserved, screen, room) {
    const r = reserved && reserved.length >= 4 ? reserved : [0, 0, 0, 0];
    return { left: clamp(r[0], 0, screen.w - room.w), top: clamp(r[1], 0, screen.h - room.h) };
}

function isFull(workspace) {
    if (!workspace || !workspace.hasFullscreen)
        return false;
    const known = ((workspace.toplevels && workspace.toplevels.values) || []).map(t => t.wayland).filter(w => !!w);
    return known.length === 0 || known.some(w => w.fullscreen === true);
}

function monitor(focused, names, full, now) {
    const free = name => names.includes(name) && !full.includes(name);
    if (free(focused))
        return focused;
    if (free(now))
        return now;
    return names.find(free) || (names.includes(focused) ? focused : names[0] || "");
}

function status(s, words) {
    const turn = s.mood === "listening" ? words.listening : s.mood === "speaking" ? words.speaking : "";
    const text = String((turn ? s.pill || turn : s.live || s.pill) || "");
    return text.charAt(0).toUpperCase() + text.slice(1);
}
