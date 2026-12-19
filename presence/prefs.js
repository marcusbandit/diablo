.pragma library
// What presence-settings.json keeps: whether the orb follows the cursor or sits docked and where, whether
// replies show their voice cues, whether the central card is a window, and where he left it when it floats.
// tests/presence/prefs.test.mjs runs this in node.

function read(saved) {
    const s = saved && typeof saved === "object" ? saved : {};
    const panel = s.panel && typeof s.panel === "object" ? s.panel : {};
    const place = panel.place;
    const whole = place && typeof place === "object" && typeof place.screen === "string" && isFinite(place.x) && isFinite(place.y)
        && typeof place.x === "number" && typeof place.y === "number";
    return { follow: s.follow !== false, expressive: s.expressive === true, window: panel.window === true, place: whole ? { screen: place.screen, x: place.x, y: place.y } : null,
        dock: dock(s.dock) ?? (s.follow === false ? { screen: null, x: 1, y: 1 } : null), dockAt: typeof s.dockAt === "number" && isFinite(s.dockAt) ? s.dockAt : 0 };
}

// Where the orb sits while he does not follow the cursor: {screen, x, y}, x and y each 0 to 1 across the
// room he has there (place.js dockSpot). The screen is null until the first drag or pick names one. Anything
// else is no place, which means the home corner, except in a file from before docking where following was
// off: that sat in the bottom right corner, and stays there.
function dock(saved) {
    if (!saved || typeof saved !== "object" || typeof saved.x !== "number" || typeof saved.y !== "number" || !isFinite(saved.x) || !isFinite(saved.y))
        return null;
    return { screen: typeof saved.screen === "string" && saved.screen !== "" ? saved.screen : null, x: Math.max(0, Math.min(1, saved.x)), y: Math.max(0, Math.min(1, saved.y)) };
}

function write(prefs) {
    return JSON.stringify({ follow: prefs.follow, expressive: prefs.expressive === true, dock: prefs.dock ?? null, dockAt: prefs.dockAt ?? 0,
        panel: { window: prefs.window, place: prefs.place } });
}

// What the hub says about the dock (`dock` in onscreen.json: {mode, x, y, at}, the stamp its own clock
// puts on every change) against the stamp of the last change of the hub's this presence took in or sent
// on. A newer stamp is a change the assistants made, to apply; the same or older is one already known, so
// the file written again at every recheck never undoes what he changed here while the hub was out of reach.
// Answers {follow, dock, at} to apply, or null.
function hubDock(hub, seenAt, kept) {
    if (!hub || typeof hub !== "object" || typeof hub.at !== "number" || !(hub.at > (seenAt || 0)))
        return null;
    const mode = hub.mode === "dock" ? false : hub.mode === "follow" ? true : null;
    if (mode === null)
        return null;
    const place = dock(hub);
    const held = kept && typeof kept === "object" ? kept : null;
    return { follow: mode, dock: place ? { screen: held?.screen ?? null, x: place.x, y: place.y } : held, at: hub.at };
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
