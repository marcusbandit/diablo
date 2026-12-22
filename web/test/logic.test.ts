import { describe, expect, test } from "bun:test";
import { readFileSync } from "node:fs";
import type { Message, Pending, Section, TaskAsk, TonePhrase } from "@diablo/hub";
import tokens from "../../design/tokens.json";
import { barLayout } from "../src/blocks/bars";
import { knownBlocks } from "../src/blocks";
import { converted, diffLines, plainRate, sandboxDoc, tabDoc } from "../src/blocks/pure";
import { deviceLabel, takeTokenFromQuery } from "../src/lib/auth";
import { answerable, askOptions, asksIn, questionHeader, questionText, taskAnswerText, taskAskKey, togglePick } from "../src/lib/asks";
import { parseFlight, shortDate } from "../src/lib/flight";
import { ago, countdown, resetsIn } from "../src/lib/format";
import { blocksOf, hearWords, mergeMessages, newClientId, panelTouched, patchQuestion, shown, stepsOf } from "../src/lib/messages";
import { PAGE_SANDBOX, pageDoc, readFrame, readsAhead, stillDoc, tame } from "../src/lib/sandbox";
import { roomsKept, roomsShown, wakesRoom } from "../src/lib/rooms";
import { parseRoute, routeHash } from "../src/lib/route";
import { tokensCss, type TokenFile } from "../src/lib/tokens";
import { beats, fit, howSaid, inOrder, runs, steps } from "../src/lib/tone";
import { applyTurnEvent, turnWords } from "../src/views/turns";

const msg = (id: number, meta: Message["meta"] = null, text = `m${id}`): Message => ({ id, role: "assistant", text, ts: id, meta });

const room = (id: string, more: Partial<Section> = {}): Section => ({
  id, name: id, icon: "folder", accent: "#112233", brief: "", position: 0, hidden: false, deleted: false, updated: 1, ...more,
});

// emit_object's kinds, read out of the tool itself, so a kind added there fails here until it is drawn.
const EMITTED: string[] = JSON.parse(
  /"kind": \{"type": "string", "enum": (\["readout"[^\]]*\])/.exec(readFileSync(new URL("../../hub/agent.py", import.meta.url), "utf8"))![1],
);

describe("rooms", () => {
  const all = [
    room("mail", { position: 2, on: false, panels: ["mail"] }),
    room("home", { position: 1, on: true, panels: ["lights"] }),
    room("diablo"),
    room("gone", { deleted: true, on: false, panels: ["workout"] }),
    room("tucked", { hidden: true, on: true }),
  ];

  test("a room whose parts are off is left out, and one from an older hub stays", () => {
    expect(roomsShown(all).map((s) => s.id)).toEqual(["diablo", "home"]);
  });

  test("a room that is off can still be opened by its link", () => {
    expect(roomsKept(all).map((s) => s.id)).toEqual(["diablo", "home", "mail"]);
  });

  test("only news from a room that is off asks for the rooms again", () => {
    expect(wakesRoom(all, ["mail", "today"])).toBe(true);
    expect(wakesRoom(all, ["lights", "today"])).toBe(false);
    expect(wakesRoom(all, ["workout"])).toBe(false);
    expect(wakesRoom(all, undefined)).toBe(false);
  });
});

describe("token bootstrap", () => {
  test("takes ?token= and strips it from the query", () => {
    expect(takeTokenFromQuery("?token=abc&x=1", null)).toEqual({ token: "abc", search: "?x=1" });
    expect(takeTokenFromQuery("?token=abc", null)).toEqual({ token: "abc", search: "" });
  });
  test("a stored token wins over a link's", () => {
    expect(takeTokenFromQuery("?token=other", "mine")).toEqual({ token: "mine", search: "" });
    expect(takeTokenFromQuery("", null)).toEqual({ token: null, search: "" });
  });
  test("names the browser like pair.html does", () => {
    expect(deviceLabel("Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0")).toBe("Firefox on Linux");
    expect(deviceLabel("Mozilla/5.0 (Linux; Android 16) AppleWebKit/537.36 Chrome/140 Mobile Safari/537.36")).toBe("Chrome on Android");
  });
});

describe("routes", () => {
  test("round trip", () => {
    for (const r of [
      { view: "approvals" },
      { view: "tasks" },
      { view: "memory" },
      { view: "japanese" },
      { view: "usage" },
      { view: "devices" },
      { view: "character" },
      { view: "intro" },
      { view: "section", id: "home" },
    ] as const) {
      expect(parseRoute(routeHash(r))).toEqual(r);
    }
  });
  test("anything else is the main section", () => {
    expect(parseRoute("")).toEqual({ view: "section", id: "diablo" });
    expect(parseRoute("#/nowhere")).toEqual({ view: "section", id: "diablo" });
  });
});

describe("messages", () => {
  test("merge keeps each id once, oldest first, newer copy wins", () => {
    const merged = mergeMessages([msg(3), msg(1)], [msg(2), msg(3, null, "new")]);
    expect(merged.map((m) => m.id)).toEqual([1, 2, 3]);
    expect(merged[2].text).toBe("new");
  });
  test("superseded messages are hidden", () => {
    expect(shown([msg(1, { superseded_by: 2 }), msg(2)]).map((m) => m.id)).toEqual([2]);
  });
  test("blocks and steps come from meta and skip junk", () => {
    const m = msg(1, { objects: [{ kind: "list" }, null, { nokind: 1 }, "x"], steps: [{ step: "hue_light: desk", tool: "lights" }] });
    expect(blocksOf(m)).toEqual([{ kind: "list" }]);
    expect(stepsOf(m)).toEqual([{ step: "hue_light: desk", tool: "lights" }]);
    expect(blocksOf(msg(2))).toEqual([]);
  });
  test("a question event patches its block in place", () => {
    const have = [msg(1), msg(2, { objects: [{ kind: "question", id: "q1", state: "pending" }] })];
    const out = patchQuestion(have, 2, { kind: "question", id: "q1", state: "answered" });
    expect(blocksOf(out[1])[0].state).toBe("answered");
    expect(out[0]).toBe(have[0]);
    expect(patchQuestion(have, 2, { kind: "question", id: "other" })).toBe(have);
  });
  test("panel events touch only sections that show the module", () => {
    expect(panelTouched(["lights", "network"], ["lights", "today"])).toBe(true);
    expect(panelTouched(["workout"], ["lights"])).toBe(false);
    expect(panelTouched(undefined, ["lights"])).toBe(false);
  });
  test("client ids are distinct", () => {
    expect(newClientId(1, 0.1)).not.toBe(newClientId(1, 0.2));
    expect(newClientId(1, 0.1)).toStartWith("web-");
  });
});

describe("turns", () => {
  test("thinking, steps, then done", () => {
    let t = applyTurnEvent({}, { kind: "turn", section: "home", state: "thinking" }, 10);
    expect(turnWords(t.home)).toBe("Thinking");
    t = applyTurnEvent(t, { kind: "turn", section: "home", state: "doing", step: "hue_light: desk", tool: "lights" }, 11);
    expect(t.home.steps).toEqual([{ step: "hue_light: desk", tool: "lights" }]);
    expect(t.home.since).toBe(10);
    expect(turnWords(t.home)).toBe("Using lights");
    t = applyTurnEvent(t, { kind: "turn", section: "home", state: "done", id: 5 }, 12);
    expect(t).toEqual({});
  });
  test("other events change nothing", () => {
    const t = {};
    expect(applyTurnEvent(t, { kind: "message", section: "home" }, 1)).toBe(t);
  });
});

describe("format", () => {
  test("countdown and ago", () => {
    expect(countdown(605)).toBe("10:05");
    expect(countdown(-3)).toBe("0:00");
    expect(ago(100, 130)).toBe("now");
    expect(ago(0, 7200)).toBe("2 h ago");
    expect(ago(0, 86400 * 1.5)).toBe("yesterday");
  });
});

describe("blocks", () => {
  test("stacked bars pile up, grouped ones stand from the floor", () => {
    const stacked = barLayout(2, [[1, 3], [1, 1]], true);
    expect(stacked.max).toBe(4);
    expect(stacked.columns[1]).toEqual([{ bottom: 0, height: 0.75 }, { bottom: 0.75, height: 0.25 }]);
    const grouped = barLayout(2, [[1, 3], [2, 1]], false);
    expect(grouped.max).toBe(3);
    expect(grouped.columns[0]).toEqual([{ bottom: 0, height: 1 / 3 }, { bottom: 0, height: 2 / 3 }]);
    expect(barLayout(2, [[0, 0]], true).max).toBe(0);
  });
  test("diff lines are told apart", () => {
    expect(diffLines("--- a/x\n+++ b/x\n@@ -1 +1 @@\n-old\n+new\n same\n").map((l) => l.kind)).toEqual(["meta", "meta", "hunk", "del", "add", "ctx"]);
  });
  test("an html page gets the theme and a policy that forbids scripts", () => {
    const style = { getPropertyValue: (n: string) => (n === "--bg" ? "#000" : "") };
    const fragment = sandboxDoc("<p>hi</p>", style);
    expect(fragment).toContain("--bg:#000;");
    expect(fragment).toContain("default-src 'none'");
    expect(fragment).toEndWith("<p>hi</p>");
    const full = sandboxDoc("<html><head><title>x</title></head><body>b</body></html>", style);
    expect(full.indexOf("Content-Security-Policy")).toBeLessThan(full.indexOf("<title>"));
  });
  test("nothing a page brings comes before the policy", () => {
    const style = { getPropertyValue: () => "" };
    for (const page of ["<script>1</script><head></head>", "<!-- <head> --><script>1</script>", "<script>'<html>'</script>"]) {
      const doc = sandboxDoc(page, style);
      expect(doc.indexOf("Content-Security-Policy")).toBeLessThan(doc.indexOf(page));
      expect(doc).toEndWith(page);
    }
  });
  test("a page in a tab of its own stays in a sandboxed frame", () => {
    const tab = tabDoc(`<meta http-equiv="refresh" content="0;url=https://example.com">"></iframe><script>1</script>`, `a "b" <c>`);
    expect(tab.match(/<iframe sandbox="" /g)).toHaveLength(1);
    expect(tab).not.toContain("<script>");
    expect(tab).not.toContain('"></iframe><');
    expect(tab).toContain("<title>a &quot;b&quot; &lt;c></title>");
  });
  test("a converter turns an amount both ways, and only by a plain rate", () => {
    expect(plainRate("7.46")).toBe(7.46);
    expect(plainRate("7,46")).toBe(7.46);
    expect(plainRate("1 EUR = 7.46 DKK")).toBeNull();
    expect(plainRate("0")).toBeNull();
    expect(plainRate("17,250")).toBeNull();
    expect(plainRate("0,134")).toBe(0.134);
    expect(converted("1,000", 2)).toBe("2000");
    expect(converted("100", 7.46)).toBe("746");
    expect(converted("1", 1 / 7.46)).toBe("0.134");
    expect(converted("2,5", 2)).toBe("5");
    expect(converted("", 2)).toBe("");
    expect(converted("ten", 2)).toBe("");
  });
  test("the kinds the brain can send are all drawn", () => {
    expect(knownBlocks(EMITTED.map((kind) => ({ kind }))).map((b) => b.kind)).toEqual(EMITTED);
  });
  test("a flight takes its worst status and drops a leg without airports", () => {
    const flight = parseFlight({
      booking: "exmpl1", status: "on_time",
      legs: [
        { from: { code: "aaa" }, to: { code: "BBB" }, date: "2030-05-03", arrive_date: "2030-05-04", status: "cancelled" },
        { from: { code: "AAA" } },
      ],
      notices: [{ title: "Moved", options: [{ label: "Look", url: "javascript:1" }, { label: "Go", url: "https://example.com" }] }, {}],
    });
    expect(flight.status).toBe("cancelled");
    expect(flight.booking).toBe("EXMPL1");
    expect(flight.legs).toHaveLength(1);
    expect(flight.legs[0].later).toBe(1);
    expect(flight.notices).toHaveLength(1);
    expect(flight.notices[0].options.map((o) => o.url)).toEqual(["", "https://example.com"]);
    expect(shortDate("2030-05-03")).toBe("Fri 3 May");
    expect(shortDate("soon")).toBe("soon");
  });
});

describe("tokens", () => {
  test("dark on :root, light under the media query and data-theme", () => {
    const css = tokensCss(tokens as unknown as TokenFile);
    expect(css).toContain("--bg: #1e2024;");
    expect(css).toContain("--bg: #f4f3ef;");
    expect(css).toContain("@media (prefers-color-scheme: light)");
    expect(css).toContain(':root[data-theme="light"]');
    expect(css).toContain("--reading-width: 804px;");
    expect(css).toContain("--fail: #f4708f;");
    expect(css).not.toContain("--reading: 804px");
  });
});

const ask = (fields: Partial<Pending> = {}): Pending => ({
  kind: "question",
  id: "q1",
  header: "Which train",
  question: "Morning or afternoon?",
  options: [
    { label: "Morning", description: "09:12" },
    { label: "Afternoon", description: "13:40" },
  ],
  recommended: null,
  multi: false,
  allow_text: true,
  state: "pending",
  conv: "main",
  section: null,
  ...fields,
});

describe("asks", () => {
  test("the text is the hub's question field", () => {
    expect(questionText(ask())).toBe("Morning or afternoon?");
    expect(questionText(ask({ question: undefined, prompt: "older name" }))).toBe("older name");
    expect(questionHeader(ask())).toBe("Which train");
    expect(questionHeader(ask({ header: "" }))).toBe("Question");
  });
  test("recommended is one 0-based index on the question", () => {
    expect(askOptions(ask({ recommended: 1 })).map((o) => o.recommended)).toEqual([false, true]);
    expect(askOptions(ask({ recommended: 0 })).map((o) => o.recommended)).toEqual([true, false]);
    expect(askOptions(ask({ recommended: null })).some((o) => o.recommended)).toBe(false);
    expect(askOptions(ask({ recommended: 7 })).some((o) => o.recommended)).toBe(false);
    expect(askOptions(ask())[0]).toEqual({ index: 0, label: "Morning", description: "09:12", recommended: false });
  });
  test("an option without a label keeps the others' hub indices", () => {
    const opts = askOptions(ask({ options: [{ label: "" }, { label: "A" }, { label: "B" }], recommended: 2 }));
    expect(opts.map((o) => [o.index, o.label, o.recommended])).toEqual([[1, "A", false], [2, "B", true]]);
  });
  test("a task card's ask marks it on the option", () => {
    const t: TaskAsk = {
      kind: "question", id: "r1", header: "", question: "Ship?", multi: true, more: 0,
      options: [{ label: "Yes", description: "", recommended: false }, { label: "No", description: "", recommended: true }],
    };
    expect(askOptions(t).map((o) => o.recommended)).toEqual([false, true]);
    expect(taskAnswerText({ title: "Fix login" }, t, [0, 1], "")).toBe('About the task "Fix login", asking "Ship?": Yes, No');
    expect(taskAnswerText({ title: "Fix login" }, t, [], "after lunch")).toBe('About the task "Fix login", asking "Ship?": after lunch');
    expect(taskAskKey({ id: "t1" }, t)).not.toBe(taskAskKey({ id: "t1" }, { ...t, question: "Next one?" }));
  });
  test("old web chat questions and settled ones are not answerable", () => {
    expect(answerable(ask())).toBe(true);
    expect(answerable(ask({ conv: "web-abc" }))).toBe(false);
    expect(answerable(ask({ state: "answered" }))).toBe(false);
  });
  test("a section shows only its own asks; no section means the main one", () => {
    const list = [ask({ id: "a" }), ask({ id: "b", section: "home" }), ask({ id: "c", section: "diablo" }), ask({ id: "d", conv: "web-x" })];
    expect(asksIn(list, "diablo").map((q) => q.id)).toEqual(["a", "c"]);
    expect(asksIn(list, "home").map((q) => q.id)).toEqual(["b"]);
    expect(asksIn(list, "workout")).toEqual([]);
  });
  test("multi picks toggle, single picks replace", () => {
    expect(togglePick([], 2, true)).toEqual([2]);
    expect(togglePick([2], 0, true)).toEqual([0, 2]);
    expect(togglePick([0, 2], 2, true)).toEqual([0]);
    expect(togglePick([0, 2], 1, false)).toEqual([1]);
  });
});

describe("limit resets", () => {
  test("counts down and goes quiet once past", () => {
    expect(resetsIn(1000 + 40 * 60, 1000)).toBe("resets in 40 min");
    expect(resetsIn(1000 + 3 * 3600 + 20 * 60, 1000)).toBe("resets in 3 h 20 min");
    expect(resetsIn(1000 + 5 * 3600, 1000)).toBe("resets in 5 h");
    expect(resetsIn(1000 + 4 * 86400, 1000)).toBe("resets in 4 days");
    expect(resetsIn(900, 1000)).toBe("");
    expect(resetsIn(null, 1000)).toBe("");
  });
});

describe("words he is still saying", () => {
  const event = (more: object) => ({ kind: "live_words", id: "a", section: "diablo", state: "live", text: "turn on", since: 5, ttl_s: 6, ...more });
  test("they grow in one line, which the final text takes", () => {
    let all = hearWords([], event({}), "diablo", 1000);
    all = hearWords(all, event({ text: "turn on the lamp" }), "diablo", 2000);
    expect(all).toEqual([{ clientId: "a", text: "turn on the lamp", ts: 5, until: 8000 }]);
    all = hearWords(all, event({ text: "Turn on the lamp.", state: "final", ttl_s: 20 }), "diablo", 3000);
    expect(all).toEqual([{ clientId: "a", text: "Turn on the lamp.", ts: 5, until: 23000 }]);
  });
  test("a cancelled line goes, and another section's never shows", () => {
    expect(hearWords(hearWords([], event({}), "diablo", 0), event({ state: "gone" }), "diablo", 1)).toEqual([]);
    expect(hearWords([], event({ section: "practice" }), "diablo", 0)).toEqual([]);
  });
});

describe("how his Japanese sounds", () => {
  const one = (last: string, at: number, problem = "") => ({ right: 1, off: 1, last, problem, at, streak: 1 });
  test("the words that are wrong come first, the newest first", () => {
    const rows = inOrder({ 水: one("right", 50), 犬: one("off", 10, "early"), 先生: one("off", 20, "late") });
    expect(rows.map((row) => row.word)).toEqual(["先生", "犬", "水"]);
    expect(rows.map(howSaid)).toEqual(["Fell too late", "Fell too soon", "Right"]);
  });
  test("a mora without voice breaks his line, a fall behind the last mora is drawn", () => {
    expect(runs([[[0.5, 0]], [], [[0.5, 1]]])).toEqual([[[0.5, 0]], [[2.5, 1]]]);
    expect(steps({ moras: [["い", 0], ["ぬ", 1]], drop: true }).at(-1)).toEqual([2.5, 0]);
  });
  test("a whole sentence goes on rows before its morae get narrow, and no kana is wider than its mora", () => {
    const phrase = (kana: string[]) => ({ moras: kana.map((one): [string, number] => [one, 1]), drop: false });
    const short = fit([phrase(["い", "ぬ"])], 300, 18);
    expect(short).toEqual({ each: 64, kana: 20 });
    const whole = fit([phrase(["あ", "し", "た", "は"]), phrase(["きょ", "う", "と", "に"]), phrase(["い", "き", "ま", "す", "か"])], 300, 18);
    expect(whole).toEqual({ each: 34, kana: 16 });
    const long = fit([phrase(Array(15).fill("か"))], 300, 18);
    expect(long.each * 15).toBeLessThan(300);
    expect(long.kana).toBeLessThan(long.each);
  });
  test("bars only where a length was off", () => {
    const phrase = { moras: [], drop: false, his: [], held: [0.1, 0.05, 0.1], off: [1] } as TonePhrase;
    expect(beats({ kind: "late" }, phrase)).toEqual([]);
    expect(beats({ kind: "short" }, phrase)[1]).toBeCloseTo(1 / 3);
  });
});

describe("the sandbox of an artifact page (web/test/sandbox.py proves it in real browsers)", () => {
  const style = { getPropertyValue: () => "#000" };
  const frame = {};
  test("the page never gets the app's origin", () => {
    expect(PAGE_SANDBOX).not.toContain("same-origin");
    expect(PAGE_SANDBOX).not.toContain("navigation");
    expect(PAGE_SANDBOX).not.toContain("popups");
  });
  test("the policy and the prelude come first, on one line", () => {
    const doc = pageDoc("<script>mine()</script>", style);
    expect(doc.indexOf("Content-Security-Policy")).toBeLessThan(doc.indexOf("<script>"));
    expect(doc.split("\n")).toHaveLength(1);
    // Only Chrome sees the page in the source: Firefox would fetch from it ahead of the policy.
    expect(pageDoc("<script>mine()</script>", style, false)).toEndWith("</script><script>mine()</script>");
    expect(["Mozilla/5.0 (X11) Gecko/20100101 Firefox/162.0", "Version/26.0 Safari/605.1.15", "", "HeadlessChrome/150.0"].map(readsAhead)).toEqual([true, true, true, false]);
    expect(doc).not.toContain("mine()</script>");
    expect(doc).toEndWith('("\\u003cscript>mine()\\u003c/script>")</script>');
    expect(stillDoc("<p>x</p>", style)).not.toContain("script");
    expect(stillDoc(`<img srcset="a"><img/SRCSET = b>srcset`, style)).toEndWith(`<img data-srcset="a"><img/data-srcset = b>srcset`);
  });
  test("links and frames become harmless, and nothing else changes", () => {
    expect(tame(`<LINK rel=x><link/><iframe src=a></iframe><linked><link-x>a < link &lt;link`)).toBe(
      `<base data-tag="link" rel=x><base data-tag="link"/><x-iframe src=a></x-iframe><linked><link-x>a < link &lt;link`,
    );
    expect(tame(`<p>it's <b title="<link>" onclick='i<frame'>`)).toBe(`<p>it's <b title="&lt;link>" onclick='i&lt;frame'>`);
    expect(tame(`<script>i<frame</script><script type="x/shader">i<frame</script>`)).toBe(`<script>i<\\u0066rame</script><script type="x/shader">i<\uE000frame</script>`);
    expect(tame(`<template shadowrootmode=closed><script>x.shadowRootMode</script>`)).toBe(`<template data-shadowrootmode=closed><script>x.\\u0073hadowRootMode</script>`);
  });
  test("a drawing may move, but not an address into a link", () => {
    const moved = (name: string) => stillDoc(`<set attributeName=${name}>`, style).endsWith(`<set data-attributeName=${name}>`);
    expect(["href", `"href"`, "'xlink:href'", `" HREF "`, "a:href", `"&#104;ref"`, `"h&#x72;ef"`].map(moved)).not.toContain(false);
    expect(["width", `"stroke-width"`, `'xlink:title' `, `"d"/`].map(moved)).not.toContain(true);
  });
  test("only the frame itself is heard, and only as text", () => {
    const from = (data: unknown, source: unknown = frame) => readFrame({ source, data }, frame);
    expect(from({ artifact: 1, kind: "error", text: " x is not defined ", line: 3 })).toEqual({ kind: "error", text: "x is not defined", line: 3 });
    expect(from({ artifact: 1, kind: "error", text: "a".repeat(9000), line: "3" })).toEqual({ kind: "error", text: "a".repeat(500), line: 0 });
    expect(from({ artifact: 1, kind: "error", text: "x" }, {})).toBeNull();
    expect(readFrame({ source: null, data: { artifact: 1, kind: "error", text: "x" } }, null)).toBeNull();
    expect(from({ artifact: 1, kind: "link", url: "https://example.com/a" })).toEqual({ kind: "link", url: "https://example.com/a" });
    for (const url of ["javascript:alert(1)", "data:text/html,x", "/app/", "file:///x", `https://example.com/${"a".repeat(2000)}`, 4])
      expect(from({ artifact: 1, kind: "link", url })).toBeNull();
    for (const data of [null, "x", 4, {}, { kind: "error", text: "x" }, { artifact: 1, kind: "save" }]) expect(from(data)).toBeNull();
  });
});
