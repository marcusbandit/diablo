.pragma library
// What presence-settings.json keeps: whether the orb follows the cursor, whether replies show their
// voice cues, whether the central card is a window, and where he left it when it floats.
// tests/presence/prefs.test.mjs runs this in node.

function read(saved) {
    const s = saved && typeof saved === "object" ? saved : {};
    const panel = s.panel && typeof s.panel === "object" ? s.panel : {};
    const place = panel.place;
    const whole = place && typeof place === "object" && typeof place.screen === "string" && isFinite(place.x) && isFinite(place.y)
        && typeof place.x === "number" && typeof place.y === "number";
    return { follow: s.follow !== false, expressive: s.expressive === true, window: panel.window === true, place: whole ? { screen: place.screen, x: place.x, y: place.y } : null };
}

function write(prefs) {
    return JSON.stringify({ follow: prefs.follow, expressive: prefs.expressive === true, panel: { window: prefs.window, place: prefs.place } });
}

// How the central card is up: floating over everything, as a window, or neither. Until the
// settings are read it waits, so a card he keeps as a window never flashes up floating first.
function mode(open, known, window) {
    return !open || !known ? "" : window ? "window" : "float";
}

// The id of a card beside the orb that the central card shows already, so it is not drawn twice.
// As a window it may be out of sight, so his words stay beside the orb then. A card with a question
// stays there too: its answers are buttons on the small one only.
function shownBig(mode, view, card) {
    if (mode === "" || view !== "now" || !card || !card.id || card.question || (mode === "window" && card.voiced === true))
        return "";
    return card.id;
}

// Whether a newer panel.json asks for the central card to be seen: anything but the hub taking its
// card down while another page is open.
function news(before, after) {
    const a = after || {}, b = before || {};
    return !!a.open && (a.at || 0) > (b.at || 0) && !(b.card && !a.card && a.view === b.view);
}
