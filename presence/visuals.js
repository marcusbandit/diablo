.pragma library

const ROWS = 5;
const COLUMNS = 4;
const CELLS = 6;
const CODE_LINES = 12;
const CODE_COLUMNS = 44;
const CELL_CHARS = 40;
const KINDS = {
    places: "Places", git: "Commits", artifact: "Build", converter: "Converter", flight: "Flight",
    html: "Page", lights: "Lights", todos: "Todos", readout: "Readout", table: "Table", list: "List",
    code: "Code", diff: "Diff", image: "Picture"
};

function text(value, most) {
    const out = String(value ?? "").replace(/\s+/g, " ").trim();
    return most && out.length > most ? out.slice(0, most - 1).trimEnd() + "…" : out;
}

const ARTIFACT = /^[0-9a-f]{12}$/;

// An artifact he keeps, not a finished build: the central card draws the thing itself (webcard.py).
function kept(visual) {
    return visual?.kind === "artifact" && ARTIFACT.test(visual.artifact ?? "");
}

function label(visual) {
    if (kept(visual) && text(visual.facts?.[0]))
        return text(visual.facts[0], 24);
    return KINDS[visual?.kind] ?? text(visual?.kind);
}

function head(code, most) {
    const lines = String(code ?? "").replace(/\n+$/, "").split("\n");
    const out = [];
    let room = most;
    for (const line of lines) {
        if (room <= 0)
            break;
        out.push(line.slice(0, room * CODE_COLUMNS));
        room -= Math.max(1, Math.ceil(line.length / CODE_COLUMNS));
    }
    return { code: out.join("\n"), cut: out.length < lines.length || room < 0 };
}

function summary(visual) {
    const v = visual || {};
    switch (v.kind) {
    case "places":
        return (v.places || []).map(p => text(p?.name)).filter(Boolean).join(", ");
    case "git":
        return (v.commits || []).map(c => text(c?.text)).filter(Boolean).slice(0, 2).join(", ");
    case "artifact":
        return text(v.version);
    case "converter":
        return [text(v.a), text(v.b)].filter(Boolean).join(" to ") + (v.rate ? ` at ${text(v.rate)}` : "");
    case "flight": {
        const legs = v.legs || [];
        return legs.map(l => `${text(l?.from?.code)} ${text(l?.to?.code)}`.trim()).filter(Boolean).join(", ");
    }
    case "lights":
        return (v.lamps || []).map(l => text(l?.name)).filter(Boolean).join(", ");
    case "todos":
        return (v.todos || []).map(t => text(t?.text)).filter(Boolean).slice(0, 3).join(", ");
    default:
        return "";
    }
}

function compact(visual) {
    const v = visual || {};
    if (v.kind === "image")
        return v.src ? { shape: "image", src: String(v.src), caption: text(v.caption, 200) } : null;
    if (v.kind === "readout" && (v.cells || []).length)
        return { shape: "cells", title: text(v.title, 60), cells: v.cells.slice(0, CELLS).map(c => ({ v: text(c?.v, 16), k: text(c?.k, 24) })),
            more: v.cells.length > CELLS };
    if (v.kind === "table" && ((v.rows || []).length || (v.head || []).length)) {
        const width = Math.min(COLUMNS, Math.max((v.head || []).length, ...(v.rows || []).map(r => (r || []).length), 1));
        const cut = row => Array.from({ length: width }, (_, i) => text((row || [])[i], CELL_CHARS));
        return { shape: "table", title: text(v.title, 60), columns: width, head: (v.head || []).length ? cut(v.head) : [],
            rows: (v.rows || []).slice(0, ROWS).map(cut), more: (v.rows || []).length > ROWS || (v.head || []).length > COLUMNS };
    }
    if (v.kind === "list" && (v.items || []).length)
        return { shape: "rows", title: text(v.title, 60), rows: v.items.slice(0, ROWS).map(i => ({
            title: text(i?.title, 80), detail: text(i?.detail, 120), trailing: text(i?.trailing, 20) })), more: v.items.length > ROWS };
    if ((v.kind === "code" && v.code) || (v.kind === "diff" && v.diff)) {
        const shown = head(v.kind === "diff" ? v.diff : v.code, CODE_LINES);
        return { shape: "code", title: text(v.title, 60), language: v.kind === "diff" ? "diff" : text(v.lang || v.language), code: shown.code,
            more: shown.cut };
    }
    if (v.kind === "places" && (v.places || []).some(p => text(p?.name)))
        return { shape: "places", title: text(v.title, 60) || label(v), visual: v };
    if (!v.kind)
        return null;
    return { shape: "preview", title: text(v.title, 60) || label(v), kind: label(v), detail: text(summary(v), 120) };
}

function fileName(src) {
    const name = String(src ?? "").split(/[?#]/)[0].split("/").pop();
    try {
        return decodeURIComponent(name);
    } catch (error) {
        return name;
    }
}

function row(visual) {
    const v = visual || {};
    if (!compact(v))
        return null;
    const file = v.kind === "image" ? fileName(v.src) : "";
    return { shape: "preview", title: text(v.title || v.caption, 60) || file || label(v), kind: label(v), detail: text(summary(v), 120) };
}

function laid(visuals) {
    const all = (visuals || []).map((visual, index) => ({ visual: visual, index: index, shown: compact(visual) })).filter(e => e.shown);
    return all.length <= 2 ? all : all.map((e, i) => i === 0 ? e : Object.assign({}, e, { shown: row(e.visual) }));
}

function full(visual, id) {
    const card = whole(visual, id);
    if (card && visual?.cut === true && !card.page && !card.places) {
        if (card.code)
            card.code = card.code.map(block => Object.assign({}, block, { code: block.code + "\n…" }));
        else
            card.lines = card.lines.concat(["…"]);
    }
    return card;
}

function whole(visual, id) {
    const v = visual || {};
    const card = { id: String(id), kind: "visual", title: text(v.title, 60) || label(v), big: "", lines: [] };
    switch (v.kind) {
    case "image":
        return null;
    case "html":
    case "table":
        if (v.page)
            return Object.assign(card, { page: String(v.page) });
        return Object.assign(card, { lines: [(v.head || []).join("  ·  ")].concat((v.rows || []).map(r => (r || []).join("  ·  "))).filter(Boolean) });
    case "code":
        return Object.assign(card, { code: [{ language: text(v.lang || v.language), code: String(v.code ?? "") }] });
    case "diff":
        return Object.assign(card, { code: [{ language: "diff", code: String(v.diff ?? "") }] });
    case "readout":
        return Object.assign(card, { lines: (v.cells || []).map(c => `${text(c?.k)}  ${text(c?.v)}`.trim()) });
    case "list":
        return Object.assign(card, { lines: (v.items || []).map(i => [text(i?.title), text(i?.detail), text(i?.trailing)].filter(Boolean).join("  ·  ")) });
    case "places":
        return (v.places || []).some(p => text(p?.name)) ? Object.assign(card, { places: v })
            : Object.assign(card, { lines: [summary(v)].filter(Boolean) });
    case "git":
        return Object.assign(card, { lines: (v.commits || []).map(c => [text(c?.text), text(c?.rtime), text(c?.rstate)].filter(Boolean).join("  ·  ")) });
    case "artifact":
        if (kept(v))
            return Object.assign(card, { page: `artifact:${v.artifact}` });
        return Object.assign(card, { big: text(v.version, 24), lines: (v.facts || []).map(f => text(f)) });
    case "converter":
        return Object.assign(card, { big: text(v.rate, 24), lines: [summary(v)].filter(Boolean) });
    case "flight": {
        const booking = [text(v.airline), text(v.booking)].filter(Boolean).join("  ·  ");
        const legs = (v.legs || []).map(l => [text(l?.flight), `${text(l?.from?.code)} ${text(l?.depart)}`.trim(),
            `${text(l?.to?.code)} ${text(l?.arrive)}`.trim(), text(l?.date)].filter(Boolean).join("  ·  "));
        return Object.assign(card, { lines: [booking].concat(legs).filter(Boolean) });
    }
    case "lights":
        return Object.assign(card, { lines: (v.lamps || []).map(l => [text(l?.name), l?.on === false ? "off" : l?.on === true ? "on" : ""].filter(Boolean).join("  ·  ")) });
    case "todos":
        return Object.assign(card, { lines: (v.todos || []).map(t => text(t?.text)).filter(Boolean) });
    default:
        return Object.assign(card, { lines: [summary(v)].filter(Boolean) });
    }
}

function imageHeight(naturalWidth, naturalHeight, width, most) {
    if (!(naturalWidth > 0) || !(naturalHeight > 0))
        return 0;
    return Math.min(most, Math.round(width * naturalHeight / naturalWidth));
}
