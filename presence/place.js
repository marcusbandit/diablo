.pragma library
// Where Diablo's cards go, worked out from the orb, never from the cursor. Pure geometry, so
// tests/presence/place.test.mjs runs the same code in node (it drops the pragma line above).
// Every rect is {x, y, w, h} in the monitor's own coordinates.

// The orb's spot beside the cursor: his disc's left edge on the pointer's left edge, so he sits
// under the pointer's slanted side, `gap` below the tip. `flip` (x, y) says the cursor is too
// near the right or bottom edge: then the disc's right edge lines up with the pointer and he goes
// above it. `group` is the orb, `orbW` the box the disc is centred in, at the
// group's left (its right when flipped), and `disc` the disc's drawn width.
function orbSpot(cursor, group, orbW, disc, gap, flip) {
    flip = flip || {};
    const r = disc / 2;
    return {
        x: flip.x ? cursor.x - r + orbW / 2 - group.w : cursor.x + r - orbW / 2,
        y: flip.y ? cursor.y - gap - group.h : cursor.y + gap,
    };
}

function cardRect(face, card, screen, edge, gap, flip) {
    edge = edge === undefined ? 12 : edge;
    gap = gap === undefined ? 12 : gap;
    flip = flip || {};
    const fitsRight = face.cx + face.r + gap + card.w <= screen.w - edge;
    const fitsLeft = face.cx - face.r - gap - card.w >= edge;
    const right = flip.x ? !fitsLeft && fitsRight : fitsRight || !fitsLeft;
    const x = clamp(right ? face.cx + face.r + gap : face.cx - face.r - gap - card.w, edge, screen.w - card.w - edge);
    return { x: x, right: right };
}

function statusSpot(face, size, screen, edge, gap, over) {
    edge = edge === undefined ? 12 : edge;
    const under = face.cy + face.r + gap;
    const above = !!over || under + size.h > screen.h - edge;
    return {
        x: clamp(face.cx - size.w / 2, edge, screen.w - size.w - edge),
        y: above ? Math.max(edge, face.cy - face.r - gap - size.h) : under,
        above: above,
    };
}

function statusWidth(disc, gap) {
    return Math.floor(disc + 2 * gap) - 4;
}

function g2Path(w, h, radius, tail, inset, smoothing, tailShare, round, roundShare) {
    inset = inset || 0;
    smoothing = smoothing === undefined ? 1 : smoothing;
    tailShare = tailShare === undefined ? 0.3 : tailShare;
    roundShare = roundShare === undefined ? 1.7 : roundShare;
    const x0 = inset, y0 = inset, x1 = w - inset, y1 = h - inset;
    const room = Math.max(0, Math.min(x1 - x0, y1 - y0) / 2);
    const rad = d => d * Math.PI / 180;
    const n = v => Math.round(v * 1000) / 1000;
    const corner = wanted => {
        const R = Math.min(wanted, room);
        const p = Math.min((1 + smoothing) * R, room);
        const s = R > 0 ? Math.min(smoothing, p / R - 1) : 0;
        const arcDeg = 90 * (1 - s);
        const arc = Math.sin(rad(arcDeg / 2)) * R * Math.SQRT2;
        const alpha = (90 - arcDeg) / 2;
        const p3p4 = R * Math.tan(rad(alpha / 2));
        const beta = 45 * s;
        const c = p3p4 * Math.cos(rad(beta));
        const d = c * Math.tan(rad(beta));
        const b = (p - arc - c - d) / 3;
        return { R, k: R > 0 ? p : 0, a: 2 * b, b, c, d, arc };
    };
    const full = corner(radius), small = corner(radius * tailShare), large = corner(radius * roundShare);
    const of = name => tail === name ? small : round === name ? large : full;
    // Each corner as relative steps, from where it leaves one edge to where it joins the next.
    const turn = (g, ux, uy, vx, vy) => !(g.R > 0) ? "" : [
        `c ${n(g.a * ux)} ${n(g.a * uy)} ${n((g.a + g.b) * ux)} ${n((g.a + g.b) * uy)} ${n((g.a + g.b + g.c) * ux + g.d * vx)} ${n((g.a + g.b + g.c) * uy + g.d * vy)}`,
        n(g.arc) === 0 ? "" : `a ${n(g.R)} ${n(g.R)} 0 0 1 ${n(g.arc * (ux + vx))} ${n(g.arc * (uy + vy))}`,
        `c ${n(g.d * ux + g.c * vx)} ${n(g.d * uy + g.c * vy)} ${n(g.d * ux + (g.b + g.c) * vx)} ${n(g.d * uy + (g.b + g.c) * vy)} ${n(g.d * ux + (g.a + g.b + g.c) * vx)} ${n(g.d * uy + (g.a + g.b + g.c) * vy)}`,
    ].filter(step => step !== "").join(" ");
    const tl = of("tl"), tr = of("tr"), br = of("br"), bl = of("bl");
    return [
        `M ${n(x0 + tl.k)} ${n(y0)}`,
        `L ${n(x1 - tr.k)} ${n(y0)}`, turn(tr, 1, 0, 0, 1),
        `L ${n(x1)} ${n(y1 - br.k)}`, turn(br, 0, 1, -1, 0),
        `L ${n(x0 + bl.k)} ${n(y1)}`, turn(bl, -1, 0, 0, -1),
        `L ${n(x0)} ${n(y0 + tl.k)}`, turn(tl, 0, -1, 1, 0),
        "Z",
    ].filter(part => part !== "").join(" ");
}

// A rectangle as one more sub-path of a filled shape, which with the odd-even rule cuts it out.
function holePath(r) {
    return !r || r.width < 1 || r.height < 1 ? "" : ` M ${r.x} ${r.y} L ${r.x + r.width} ${r.y} L ${r.x + r.width} ${r.y + r.height} L ${r.x} ${r.y + r.height} Z`;
}

// Where the orb goes once the pointer has rested a moment: "follow" stays beside it, "corner"
// glides to the bottom right corner, out of the way of what is on screen, and "away" fades him
// out over a fullscreen window, a video whose player has hidden the pointer. While Marcus needs
// him (talking to him, a card or the central card up, a passing moment) he stays beside it.
function restSpot(resting, needed, fullscreen) {
    if (!resting || needed)
        return "follow";
    return fullscreen ? "away" : "corner";
}

// The narrowest his bubble gets beside the central card.
const BUBBLE_LEAST = 260;

// The central card: a share of the monitor, never past a sensible size. `want` is the size its
// content asks for, a long list: it grows to that, up to panelRoom, and no smaller than its usual
// size. `place` is where Marcus left it (panelPlace), the middle without one.
function panelRect(screen, edge, want, place) {
    edge = edge === undefined ? 12 : edge;
    let w = Math.min(1240, Math.max(320, screen.w * 0.62), screen.w - 2 * edge);
    let h = Math.min(900, Math.max(240, screen.h * 0.72), screen.h - 2 * edge);
    if (want) {
        const room = panelRoom(screen, edge);
        w = Math.max(w, Math.min(want.w || 0, room.w));
        h = Math.max(h, Math.min(want.h || 0, room.h));
    }
    const at = place || {};
    return {
        x: Math.round(edge + (screen.w - 2 * edge - w) * share(at.x)),
        y: Math.round(edge + (screen.h - 2 * edge - h) * share(at.y)),
        w: Math.round(w), h: Math.round(h),
    };
}

// Where a card let go at `rect` stays: its share of the room left over on each axis, 0 against the
// left or top edge and 1 against the right or bottom. A share keeps it on screen whatever its size
// or the monitor's, and a card against an edge stays there when it grows.
function panelPlace(rect, screen, edge) {
    edge = edge === undefined ? 12 : edge;
    const along = (at, size, room) => {
        const free = room - 2 * edge - size;
        return free > 0 ? share((at - edge) / free) : 0.5;
    };
    return { x: along(rect.x, rect.w, screen.w), y: along(rect.y, rect.h, screen.h) };
}

function share(v) {
    return typeof v === "number" && isFinite(v) ? Math.max(0, Math.min(1, v)) : 0.5;
}

// The most of the monitor the central card may take when its content asks for more. It leaves a
// lane as wide as the narrowest bubble, so his words always fit beside it.
function panelRoom(screen, edge) {
    edge = edge === undefined ? 12 : edge;
    return {
        w: Math.round(Math.max(Math.min(320, screen.w - 2 * edge), Math.min(2100, screen.w * 0.86, screen.w - 3 * edge - BUBBLE_LEAST))),
        h: Math.round(Math.min(1240, Math.max(240, screen.h * 0.86), screen.h - 2 * edge)),
    };
}

// The side of the central card his words stand on and how wide they are there: the left, or the
// right when the left has no room, up to `most` wide. Never over the card.
function bubbleSide(panel, screen, edge, gap, most) {
    const left = panel.x - edge - gap, right = screen.w - edge - gap - panel.x - panel.w;
    const onRight = left < BUBBLE_LEAST && right > left;
    const w = Math.round(Math.max(BUBBLE_LEAST, Math.min(most, onRight ? right : left)));
    return { right: onRight, w: w };
}

function bubbleRect(panel, side, gap) {
    return { x: side.right ? panel.x + panel.w + gap : panel.x - gap - side.w, right: side.right };
}

// The central card moved aside just enough for his words when neither side has room for them, to
// whichever side is the shorter way, the left bubble when they tie.
function makeRoom(panel, screen, edge, gap) {
    const lane = edge + BUBBLE_LEAST + gap;
    if (panel.x >= lane || screen.w - panel.x - panel.w >= lane || panel.w + lane + edge > screen.w)
        return panel;
    const toRight = lane - panel.x, toLeft = panel.x + panel.w - (screen.w - lane);
    return Object.assign({}, panel, { x: toRight <= toLeft ? lane : screen.w - lane - panel.w });
}

// Whether something covers the central card's window, so the page drawn over it must hide: it is
// on a workspace nobody sees, under another fullscreen window or a special workspace, or under a
// floating window. Fullscreen itself, only a pinned one is over it. `mine` and `clients` are
// Hyprland's own rows; `special` names the special workspace open on its monitor, "" for none.
// Workspaces are told apart by name: Hyprland gives a special one no id.
function covered(mine, clients, seen, special) {
    const inSpecial = special !== "" && special === mine.workspace.name;
    if (!inSpecial && (!seen || special))
        return true;
    const hit = c => c.at[0] < mine.at[0] + mine.size[0] && mine.at[0] < c.at[0] + c.size[0]
        && c.at[1] < mine.at[1] + mine.size[1] && mine.at[1] < c.at[1] + c.size[1];
    return clients.some(c => c.address !== mine.address && c.mapped !== false && !c.hidden && (c.pinned || c.workspace?.name === mine.workspace.name)
        && (c.fullscreen > 0 || ((!(mine.fullscreen > 0) || c.pinned) && c.floating && hit(c) && (!mine.floating || c.focusHistoryID < mine.focusHistoryID))));
}

// How many columns of `width` fit side by side in `room`, `gap` apart; at least one.
function columnsIn(room, width, gap) {
    return Math.max(1, Math.floor((room + gap) / (width + gap)));
}

// A list's sections in `count` columns, read down each column in order. Every section is a
// block: `pad` above and below, its heading heads[s] high, then its items rows[s]; blocks in a
// column sit `block` apart. Whole sections go into the columns when that keeps the tallest one
// within maxH; past that a section breaks between items and its heading starts the rest in the
// next column, unless the list scrolls either way and breaking saves little. `whole` true or
// false asks for one of the two only. Returns {columns: [[{section, from, to}]], h}, `to`
// exclusive, h the tallest column.
function listColumns(heads, rows, count, maxH, gaps, whole) {
    const g = Object.assign({ pad: 14, block: 14 }, gaps || {});
    count = Math.max(1, Math.floor(count));
    const sections = [];
    for (let s = 0; s < heads.length; s++) {
        const items = rows[s] || [];
        if (items.length)
            sections.push({ s: s, head: heads[s] || 0, items: items });
    }
    if (!sections.length)
        return { columns: [], h: 0 };
    if (whole === true)
        return wholeSections(sections, count, g);
    if (whole === false)
        return brokenSections(sections, count, g);
    const kept = wholeSections(sections, count, g);
    if (kept.h <= maxH)
        return kept;
    const broken = brokenSections(sections, count, g);
    return broken.h <= maxH || broken.h < kept.h * 0.8 ? broken : kept;
}

// listColumns with whole sections only: the split of the blocks into at most `count` runs whose
// tallest run is the shortest, tried against every run height a column could have.
function wholeSections(sections, count, g) {
    const heights = sections.map(x => 2 * g.pad + x.head + sum(x.items, 0, x.items.length));
    const span = (i, j) => sum(heights, i, j) + g.block * (j - i - 1);
    const pack = limit => {
        const columns = [[]];
        let h = 0;
        for (let i = 0; i < sections.length; i++) {
            if (columns[columns.length - 1].length && h + g.block + heights[i] > limit) {
                columns.push([]);
                h = 0;
            }
            const column = columns[columns.length - 1];
            h += (column.length ? g.block : 0) + heights[i];
            column.push({ section: sections[i].s, from: 0, to: sections[i].items.length });
        }
        return columns;
    };
    const limits = [];
    for (let i = 0; i < heights.length; i++)
        for (let j = i + 1; j <= heights.length; j++)
            limits.push(span(i, j));
    limits.sort((a, b) => a - b);
    for (let k = 0; k < limits.length; k++) {
        const columns = pack(limits[k]);
        if (columns.length <= count)
            return { columns: columns, h: tallest(columns, sections, g) };
    }
    const columns = pack(Infinity);
    return { columns: columns, h: tallest(columns, sections, g) };
}

// listColumns with sections free to break between items: the lowest column height at which
// filling each column as far as it goes needs no more than `count` of them.
function brokenSections(sections, count, g) {
    const fill = limit => {
        const columns = [[]];
        let h = 0;
        for (let i = 0; i < sections.length; i++) {
            const x = sections[i];
            let from = 0;
            while (from < x.items.length) {
                const column = columns[columns.length - 1];
                let used = h + (column.length ? g.block : 0) + 2 * g.pad + x.head;
                let to = from;
                while (to < x.items.length && used + x.items[to] <= limit) {
                    used += x.items[to];
                    to++;
                }
                // No heading at the foot of a column with one item of many under it.
                const lonely = to === from + 1 && x.items.length - from > 2;
                if (to === from || (lonely && column.length)) {
                    if (column.length) {
                        columns.push([]);
                        h = 0;
                        continue;
                    }
                    used += x.items[to];
                    to++;
                }
                column.push({ section: x.s, from: from, to: to });
                h = used;
                from = to;
                if (from < x.items.length) {
                    columns.push([]);
                    h = 0;
                }
            }
        }
        if (!columns[columns.length - 1].length)
            columns.pop();
        return columns;
    };
    let lo = 0, hi = tallest(fill(Infinity), sections, g);
    for (let k = 0; k < 40 && hi - lo > 0.5; k++) {
        const mid = (lo + hi) / 2;
        if (fill(mid).length <= count)
            hi = mid;
        else
            lo = mid;
    }
    const columns = fill(hi);
    return { columns: columns, h: tallest(columns, sections, g) };
}

function tallest(columns, sections, g) {
    const bySection = {};
    for (let i = 0; i < sections.length; i++)
        bySection[sections[i].s] = sections[i];
    let most = 0;
    for (let c = 0; c < columns.length; c++) {
        let h = 0;
        for (let p = 0; p < columns[c].length; p++) {
            const piece = columns[c][p], x = bySection[piece.section];
            h += (p ? g.block : 0) + 2 * g.pad + x.head + sum(x.items, piece.from, piece.to);
        }
        most = Math.max(most, h);
    }
    return most;
}

// The columns a list is laid out in, the first that fits: the card's usual height with whole
// sections, in the fewest columns its usual width holds, then wider; the same with sections
// broken between items; then taller, up to the most it may take, scrolling past that.
function listFit(heads, rows, minCols, maxCols, baseH, roomH, gaps) {
    minCols = Math.max(1, Math.floor(minCols));
    maxCols = Math.max(minCols, Math.floor(maxCols));
    const modes = [true, false];
    for (let m = 0; m < modes.length; m++) {
        for (let c = minCols; c <= maxCols; c++) {
            const r = listColumns(heads, rows, c, baseH, gaps, modes[m]);
            if (r.h <= baseH)
                return r;
        }
    }
    return listColumns(heads, rows, maxCols, roomH, gaps);
}

function sum(values, from, to) {
    let total = 0;
    for (let i = from; i < to; i++)
        total += values[i] || 0;
    return total;
}

// Where an answer card opens while he works by voice: beside the cursor, clear of it, on the side with room, and
// above it low on the screen. p is the cursor on its own monitor; y is where the newest card starts, or ends when over.
function answerSpot(p, w, screen, edge) {
    const right = p.x + 20 + w <= screen.w - edge;
    const over = p.y > screen.h * 0.62;
    return {
        x: clamp(right ? p.x + 20 : p.x - 20 - w, edge, screen.w - edge - w),
        y: clamp(over ? p.y - 8 : p.y + 8, edge, screen.h - edge),
        right: right, over: over,
    };
}

// The dock: where the orb sits while he does not follow the cursor. `place` is {x, y}, each 0 to 1 across
// the room his orb has (the monitor less what other layers reserve, `inset` {left, top, right, bottom},
// and a margin), so a place means the same on any monitor size. The eight anchors are the corners and
// the middles of the edges.
const DOCK_MARGIN = 22;
const ANCHORS = [
    { name: "top-left", x: 0, y: 0 }, { name: "top", x: 0.5, y: 0 }, { name: "top-right", x: 1, y: 0 },
    { name: "left", x: 0, y: 0.5 }, { name: "right", x: 1, y: 0.5 },
    { name: "bottom-left", x: 0, y: 1 }, { name: "bottom", x: 0.5, y: 1 }, { name: "bottom-right", x: 1, y: 1 },
];
const DOCK_HOME = { x: 0, y: 1 };

function dockRoom(group, screen, edge, inset) {
    inset = inset || {};
    const m = Math.max(edge === undefined ? 12 : edge, DOCK_MARGIN);
    const left = (inset.left || 0) + m, top = (inset.top || 0) + m;
    return {
        left: left, top: top,
        right: Math.max(left, screen.w - (inset.right || 0) - m - group.w),
        bottom: Math.max(top, screen.h - (inset.bottom || 0) - m - group.h),
    };
}

// The orb's top left corner for a dock place.
function dockSpot(place, group, screen, edge, inset) {
    const room = dockRoom(group, screen, edge, inset);
    return {
        x: room.left + clamp(Number(place.x), 0, 1) * (room.right - room.left),
        y: room.top + clamp(Number(place.y), 0, 1) * (room.bottom - room.top),
    };
}

// The dock place of an orb whose top left corner is dropped at `at`, held inside the room.
function dockPlace(at, group, screen, edge, inset) {
    const room = dockRoom(group, screen, edge, inset);
    const share = (v, lo, hi) => hi > lo ? clamp((v - lo) / (hi - lo), 0, 1) : 0;
    return { x: share(at.x, room.left, room.right), y: share(at.y, room.top, room.bottom) };
}

// Which half of the screen a dock place is in: the cards grow toward the other one.
function dockSide(place) {
    return { x: Number(place.x) > 0.5, y: Number(place.y) > 0.5 };
}

function anchors() {
    return ANCHORS;
}

function dockHome() {
    return DOCK_HOME;
}

// The anchor's name a place is on, or "" for a place in between.
function dockAnchor(place) {
    const hit = ANCHORS.find(a => Math.abs(a.x - Number(place.x)) < 0.02 && Math.abs(a.y - Number(place.y)) < 0.02);
    return hit ? hit.name : "";
}

// "x,y" as a point, or null for anything else.
function parsePoint(text) {
    const parts = String(text).trim().split(",");
    if (parts.length !== 2 || parts[0].trim() === "" || parts[1].trim() === "")
        return null;
    const x = Number(parts[0]), y = Number(parts[1]);
    return isFinite(x) && isFinite(y) ? { x: x, y: y } : null;
}

// The index of the rect holding the point, else the one nearest it; -1 for no rects.
function nearestRect(p, rects) {
    let best = -1, bestD = Infinity;
    for (let i = 0; i < rects.length; i++) {
        const r = rects[i];
        const dx = Math.max(r.x - p.x, 0, p.x - (r.x + r.w));
        const dy = Math.max(r.y - p.y, 0, p.y - (r.y + r.h));
        const d = dx * dx + dy * dy;
        if (d === 0)
            return i;
        if (d < bestD) {
            bestD = d;
            best = i;
        }
    }
    return best;
}

function clamp(v, lo, hi) {
    return hi < lo ? lo : Math.max(lo, Math.min(hi, v));
}
