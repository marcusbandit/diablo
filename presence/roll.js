.pragma library

var LINGER_MS = [35000, 27000, 20000];
var FADE_MS = 1600;
var TICK_MS = 500;

function pinned(card) {
    return card.kind === "call" || card.kind === "reminder" || card.held === true;
}

function fleeting(card) {
    return pinned(card) || card.kind === "practice";
}

function settled(card) {
    const out = Object.assign({}, card, { growing: false });
    delete out.question;
    delete out.choices;
    return out;
}

function markOf(card) {
    const text = JSON.stringify(settled(card));
    let sum = 0;
    for (let i = 0; i < text.length; i++)
        sum = (sum * 31 + text.charCodeAt(i)) | 0;
    return `${text.length}:${sum}`;
}

function merge(entries, live, off, evicted) {
    const now = {};
    (live || []).forEach(card => now[card.id] = card);
    const out = [];
    for (const entry of entries || []) {
        const card = now[entry.id];
        if (card && (entry.live || (card.at || 0) <= entry.at)) {
            out.push({ id: entry.id, at: entry.at, card: card, live: true });
            delete now[entry.id];
        } else if (!card && !fleeting(entry.card) && !(off && off(entry.card))) {
            out.push({ id: entry.id, at: entry.at, card: entry.live ? settled(entry.card) : entry.card, live: false });
        }
    }
    for (const card of live || []) {
        const at = card.at || 0;
        if (!now[card.id] || (evicted && (evicted[card.id] === at || evicted[card.id] === markOf(card))))
            continue;
        let i = out.length;
        while (i > 0 && out[i - 1].at > at)
            i--;
        out.splice(i, 0, { id: card.id, at: at, card: card, live: true });
    }
    return out;
}

function roundStart(entries) {
    for (let i = entries.length - 1; i >= 0; i--) {
        if (entries[i].card.kind === "words")
            return i;
    }
    return Math.max(0, entries.length - 1);
}

function keeps(entries, i) {
    const card = entries[i].card;
    return i >= roundStart(entries) || pinned(card) || (entries[i].live && card.spoken === "speaking");
}

function faded(entries, i) {
    return !entries[i].live && i < roundStart(entries);
}

function coming(card) {
    return card.growing === true || card.spoken === "speaking";
}

function waits(card) {
    return pinned(card) || card.kind === "practice" || card.kind === "cut-off" || !!card.question || (card.choices || []).length > 0
        || (card.code || []).some(block => block.run === true);
}

function age(ages, entries, ms, held, linger, talking) {
    const out = {};
    const spent = [];
    const newest = entries.length - 1;
    const liveAbove = entries.slice(0, -1).some(e => e.live);
    const said = talking || entries.some(e => e.live && coming(e.card)) ? roundStart(entries) : -1;
    entries.forEach((entry, i) => {
        const card = entry.card;
        if (i === newest && (entry.live || !liveAbove))
            return;
        if (entry.live && (waits(card) || coming(card) || (held && held(card))))
            return;
        if (i === said && card.kind === "words")
            return;
        const mark = markOf(card);
        const was = ages[entry.id];
        const t = was && was.mark === mark ? was.t + ms : 0;
        out[entry.id] = { mark: mark, t: t };
        if (t >= linger[Math.min(Math.max(newest - i, 1), linger.length) - 1])
            spent.push(entry.id);
    });
    return { ages: out, spent: spent };
}

function closing(entries) {
    return entries.some(e => e.live && !pinned(e.card)) ? entries : entries.filter(e => e.live);
}

function stack(items, o) {
    const on = items.map(() => true);
    const tally = () => {
        let h = 0, n = 0;
        items.forEach((item, i) => {
            if (on[i]) {
                h += item.h;
                n++;
            }
        });
        return { h: n ? h + o.gap * (n - 1) : 0, n: n };
    };
    const drop = may => {
        for (let i = 0; i < items.length - 1; i++) {
            if (on[i] && may(items[i])) {
                on[i] = false;
                return true;
            }
        }
        return false;
    };
    const spare = item => !item.keep;
    while ((tally().h > o.most || tally().n > o.count) && drop(spare)) {}
    while (tally().h > o.screenH - 2 * o.edge && (drop(spare) || drop(item => !item.pinned))) {}
    const total = tally().h;
    const newest = items.length ? items[items.length - 1].h : 0;
    const below = !o.over && (o.faceY + newest <= o.screenH - o.edge || o.faceY - newest < o.edge);
    const wanted = below ? o.faceY + newest : o.faceY;
    const bottom = Math.min(Math.max(wanted, o.edge + total), o.screenH - o.edge);
    const y = items.map(() => null);
    let at = bottom;
    for (let i = items.length - 1; i >= 0; i--) {
        if (!on[i])
            continue;
        y[i] = at - items[i].h;
        at = y[i] - o.gap;
    }
    return { y: y, top: bottom - total, bottom: bottom, below: below };
}

function corners(mine, orbOnLeft) {
    const left = orbOnLeft !== !!mine;
    return { sharp: left ? "tl" : "tr", round: left ? "br" : "bl" };
}

function indent(mine, orbOnLeft, stagger) {
    return !!mine === orbOnLeft ? stagger : 0;
}

function sentAway(card, away, live) {
    const marks = away || {};
    if (card.kind === "reply")
        return (marks[card.persona || "diablo"] || 0) >= (card.at || 0);
    return card.kind === "words" && !live && (marks[card.to || "diablo"] || 0) >= (card.at || 0);
}
