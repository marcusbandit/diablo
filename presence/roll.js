.pragma library

function pinned(card) {
    return card.kind === "call" || card.kind === "reminder";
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
        if (!now[card.id] || (evicted && evicted[card.id] === at))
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
