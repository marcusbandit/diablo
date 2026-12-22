import { describe, expect, test } from "bun:test";
import { broughtBy, closeArtifact, offerArtifact, openArtifact, openedArtifact } from "../src/lib/openArtifact";
import { parseRoute, routeHash } from "../src/lib/route";
import { amount, axis, cellNumber, csvRows, fileOf, headingNames, numberColumns, readChart, runs, slices, sortRows, tick } from "../src/views/artifacts/content";

describe("an artifact's file", () => {
  test("takes the kind's ending, and a script its language's", () => {
    expect(fileOf({ title: "Tea timer", kind: "html", lang: "" })).toEqual({ name: "Tea timer.html", type: "text/html" });
    expect(fileOf({ title: "Count", kind: "code", lang: "Python" }).name).toBe("Count.py");
    expect(fileOf({ title: "Count", kind: "code", lang: "klingon" }).name).toBe("Count.txt");
    expect(fileOf({ title: "notes.md", kind: "markdown", lang: "" }).name).toBe("notes.md");
    expect(fileOf({ title: "Later", kind: "hologram", lang: "" }).name).toBe("Later.txt");
  });
  test("has a name every system takes", () => {
    expect(fileOf({ title: '../a: "b"?\u0007', kind: "table", lang: "" }).name).toBe("a b.csv");
    expect(fileOf({ title: "///", kind: "svg", lang: "" }).name).toBe("artifact.svg");
  });
});

describe("a table", () => {
  test("keeps quoted commas, quotes and line breaks in their cell", () => {
    expect(csvRows('\ufeffa,b\r\n"1,2","say ""hi""\nthere"\r\n\r\n,x')).toEqual([["a", "b"], ["1,2", 'say "hi"\nthere'], ["", "x"]]);
    expect(csvRows("a\tb\n1\t2")).toEqual([["a", "b"], ["1", "2"]]);
    expect(csvRows("a;b\n1,5;2")).toEqual([["a", "b"], ["1,5", "2"]]);
    expect(csvRows("one\n")).toEqual([["one"]]);
  });
  test("knows a number from a date or a name", () => {
    expect(["1,020 kr", "-3", "12.5 %", "$4", "18 °C", "3 May 2030", "1 h 12 min", "", "v2", "3 May", "12 jan"].map((c) => cellNumber(c)?.value ?? null)).toEqual([1020, -3, 12.5, 4, 18, null, null, null, null, null, null]);
    expect(numberColumns([["1", "a", ""], ["", "2", ""]], 3)).toEqual([true, false, false]);
  });
  test("sorts by worth, and empty cells stay last both ways", () => {
    const rows = [["9"], [""], ["1,020"], ["38"]];
    expect(sortRows(rows, 0, false).map((r) => r[0])).toEqual(["9", "38", "1,020", ""]);
    expect(sortRows(rows, 0, true).map((r) => r[0])).toEqual(["1,020", "38", "9", ""]);
  });
});

describe("a chart", () => {
  test("is read with its gaps, and never breaks on a bad one", () => {
    const spec = readChart('{"type":"line","labels":["a",2,"c"],"series":[{"name":"x","values":[1,null,"3"]}]}');
    expect(spec).toEqual({ type: "line", labels: ["a", "2", "c"], series: [{ name: "x", values: [1, null, null] }], unit: "" });
    for (const bad of ["", "null", "[]", "{}", '{"type":"radar","labels":["a"],"series":[]}', '{"type":"bar","labels":["a"],"series":[null]}']) expect(readChart(bad)).toBeNull();
  });
  test("has round steps that hold every value", () => {
    expect(axis([182000, 263400], true).ticks).toEqual([0, 100000, 200000, 300000]);
    expect(axis([-3, 7], true).ticks).toEqual([-4, -2, 0, 2, 4, 6, 8]);
    expect(axis([-8, -2], true).high).toBe(0);
    const near = axis([98, 103], false);
    expect(near.low).toBeGreaterThan(90);
    for (const values of [[0], [5], [-5], [0.001, 0.002], [1e9, 3e9]]) {
      const { low, high, ticks } = axis(values, false);
      expect(high).toBeGreaterThan(low);
      expect(low).toBeLessThanOrEqual(Math.min(...values));
      expect(high).toBeGreaterThanOrEqual(Math.max(...values));
      expect(ticks.length).toBeLessThan(12);
    }
  });
  test("breaks its line at a gap", () => {
    expect(runs([1, 2, null, 3, null])).toEqual([[0, 1], [3]]);
  });
  test("folds a pie's smallest slices together past eight", () => {
    const made = slices(Array.from({ length: 12 }, (_, i) => `s${i}`), Array.from({ length: 12 }, (_, i) => i + 1), "Other");
    expect(made).toHaveLength(8);
    expect(made[7]).toEqual({ label: "Other", value: 15, share: 15 / 78 });
    expect(made.reduce((sum, s) => sum + s.share, 0)).toBeCloseTo(1);
    expect(slices(["a", "b"], [1, null], "Other")).toEqual([{ label: "a", value: 1, share: 1 }]);
  });
  test("writes its amounts plainly", () => {
    expect([amount(1234.567, "kr"), amount(12, "%"), amount(0.00123), tick(250000), tick(9000)]).toEqual(["1,234.57 kr", "12%", "0.00123", "250K", "9,000"]);
  });
});

describe("a document's own links", () => {
  test("find a heading by its words", () => {
    expect(headingNames(["Setup", "What's next?", "Setup", "Trin 2: Æbler"])).toEqual(["setup", "whats-next", "setup-1", "trin-2-æbler"]);
  });
});

describe("opening an artifact", () => {
  const reply = (ts: number, id: string | null, role = "assistant") =>
    ({ id: ts, role, ts, text: "", meta: { objects: [{ kind: "artifact", title: "x", ...(id ? { artifact: id } : {}) }] } }) as never;
  test("a reply that just came brings its artifact, an old one or a build does not", () => {
    expect(broughtBy([reply(100, "aaa"), reply(110, "bbb")], 120)).toBe("bbb");
    expect(broughtBy([reply(100, "aaa")], 500)).toBeNull();
    expect(broughtBy([reply(110, null)], 120)).toBeNull();
    expect(broughtBy([reply(110, "aaa", "user")], 120)).toBeNull();
  });
  test("one he opened himself stays, whatever a reply brings", () => {
    const room = { matches: true };
    Object.assign(globalThis, { window: { matchMedia: () => room } });
    try {
      const now = Date.now() / 1000;
      offerArtifact([reply(now, "aaa")]);
      expect(openedArtifact()).toEqual({ id: "aaa", version: null, byHim: false });
      offerArtifact([reply(now, "bbb")]);
      expect(openedArtifact()?.id).toBe("bbb");
      openArtifact("aaa", 1);
      offerArtifact([reply(now, "bbb")]);
      offerArtifact([reply(now, "aaa")]);
      expect(openedArtifact()).toEqual({ id: "aaa", version: 1, byHim: true });
      closeArtifact();
      room.matches = false;
      offerArtifact([reply(now, "bbb")]);
      expect(openedArtifact()).toBeNull();
    } finally {
      closeArtifact();
      Reflect.deleteProperty(globalThis, "window");
    }
  });
  test("its window has an address of its own, and an old version too", () => {
    expect(parseRoute(routeHash({ view: "artifact", id: "0123456789ab", version: 3 }))).toEqual({ view: "artifact", id: "0123456789ab", version: 3 });
    for (const route of [{ view: "artifact", id: "ab", section: "a b" }, { view: "artifact", id: "ab", version: 2, section: "work" }] as const) expect(parseRoute(routeHash(route))).toEqual(route);
  });
  test("the page of them keeps its search in the address", () => {
    for (const route of [{ view: "artifacts" }, { view: "artifacts", q: "tea & milk", kind: "chart" }, { view: "artifacts", deleted: true }] as const) expect(parseRoute(routeHash(route))).toEqual(route);
    expect(parseRoute(routeHash({ view: "artifact", id: "0123456789ab" }))).toEqual({ view: "artifact", id: "0123456789ab" });
  });
});
