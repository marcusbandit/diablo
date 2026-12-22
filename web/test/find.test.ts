import { describe, expect, test } from "bun:test";
import { excerpt, pieces, score, wordsOf } from "../src/lib/find";
import { parseRoute, routeHash } from "../src/lib/route";
import { fill } from "../src/lib/words";
import { matching, type PaletteEntry } from "../src/views/palette/registry";
import { panelFor } from "../src/views/palette/shortcuts";
import { channelsOf, roomOf } from "../src/views/search/history";

const entry = (title: string, more: Partial<PaletteEntry> = {}): PaletteEntry => ({ id: title, title, run: () => {}, ...more });
const press = (key: string, more = {}) => ({ key, ctrlKey: true, metaKey: false, altKey: false, shiftKey: false, ...more });

describe("matching words", () => {
  test("every word must be there, and the start of a word counts for more", () => {
    expect(score(["dev"], "Devices")).toBeGreaterThan(score(["dev"], "Paired devices"));
    expect(score(["ice"], "Devices")).toBeGreaterThan(0);
    expect(score(["devices", "lamp"], "Devices")).toBe(0);
    expect(score(["pair"], "Devices", "pair phone")).toBeGreaterThan(0);
  });
  test("pieces join back into the text", () => {
    const text = "The lamp, the LAMP and a (lamp)";
    expect(pieces(text, ["lamp"]).filter((p) => p.hit).map((p) => p.text)).toEqual(["lamp", "LAMP", "lamp"]);
    expect(pieces(text, ["lamp", "("]).map((p) => p.text).join("")).toBe(text);
    expect(pieces(text, [])).toEqual([{ text, hit: false }]);
  });
  test("an excerpt shows the match and drops the Markdown", () => {
    expect(excerpt("## Plan\n\n- [x] book the **train** at [example](https://example.com)", ["train"])).toBe("Plan book the train at example");
    const long = `${"before ".repeat(60)}needle${" after".repeat(60)}`;
    const cut = excerpt(long, ["needle"]);
    expect(cut).toContain("needle");
    expect(cut.startsWith("...") && cut.endsWith("...")).toBe(true);
    expect(cut.length).toBeLessThan(230);
  });
});

describe("the palette", () => {
  const groups = [
    { id: "rooms", title: "Rooms", entries: [entry("Home"), entry("Workout")] },
    { id: "pages", title: "Pages", entries: [entry("Usage"), entry("Devices", { words: "phone home" })] },
    { id: "facts", title: "Facts", typedOnly: true, entries: [entry("Homemade bread")] },
  ];
  test("shows its groups in order, without those that wait for words", () => {
    expect(matching(groups, " ").map((g) => g.id)).toEqual(["rooms", "pages"]);
  });
  test("narrows to what matches, best group first", () => {
    const found = matching(groups, "home");
    expect(found.map((g) => g.id)).toEqual(["rooms", "facts", "pages"]);
    expect(found[0].entries.map((e) => e.title)).toEqual(["Home"]);
    expect(matching(groups, "zebra")).toEqual([]);
  });
  test("opens on its own keys only", () => {
    expect(panelFor(press("k"))).toBe("palette");
    expect(panelFor(press("K", { ctrlKey: false, metaKey: true }))).toBe("palette");
    expect(panelFor(press("/", { shiftKey: true }))).toBe("shortcuts");
    expect(panelFor(press("K", { shiftKey: true }))).toBeNull();
    expect(panelFor(press("F", { shiftKey: true }))).toBe("find");
    expect(panelFor(press("f"))).toBeNull();
    expect(panelFor(press("k", { ctrlKey: false }))).toBeNull();
    expect(panelFor(press("k", { altKey: true }))).toBeNull();
  });
});

describe("search", () => {
  test("the address keeps the words and the message", () => {
    for (const r of [{ view: "search", q: "50% off/on" }, { view: "search", q: "" }, { view: "section", id: "home", at: 42 }] as const) {
      expect(parseRoute(routeHash(r))).toEqual(r);
    }
    expect(parseRoute("#/s/home/x")).toEqual({ view: "section", id: "home" });
    expect(parseRoute("#/search/50%")).toEqual({ view: "search", q: "50%" });
  });
  test("a line without a room is in the main one, unless an old web chat holds it", () => {
    expect(roomOf({ section: "home", channel: "web" })).toBe("home");
    expect(roomOf({ section: "", channel: "telegram" })).toBe("diablo");
    expect(roomOf({ section: "", channel: "api" })).toBeNull();
  });
  test("the channels are the ones the hub holds, named or not", () => {
    expect(channelsOf({ voice: 3, desktop: 9, "": 4, web: 0 }).map((c) => [c.id, c.name])).toEqual([["", "All channels"], ["desktop", "Desktop"], ["voice", "Voice"]]);
    expect(channelsOf()).toHaveLength(1);
  });
  test("fills the places of a line", () => {
    expect(fill("Open in {room}, {what}", { room: "Home" })).toBe("Open in Home, {what}");
  });
});
