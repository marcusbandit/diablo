import type { Message, QueuedLine } from "@diablo/hub";
import { expect, test } from "bun:test";
import { readOutbox, stillOpen, writeOutbox, type Outgoing } from "../src/lib/outbox";
import { moved, placeAt } from "../src/lib/lineup";
import { pieces, spokenText } from "../src/lib/spoken";
import { arrange, standing, unread, unreadAgain, withAgain } from "../src/lib/versions";

const m = (id: number, role: "user" | "assistant", text: string, meta: Record<string, unknown> = {}): Message => ({ id, role, text, ts: id, meta });
const texts = (rows: ReturnType<typeof arrange>) => rows.map((r) => r.message.text);

// q1 was answered, answered again, then edited, and the edit edited once more.
const LINE = [
  m(1, "user", "before"),
  m(2, "assistant", "before, answered"),
  m(3, "user", "first", { superseded_by: 6 }),
  m(4, "assistant", "a", { superseded_by: 6 }),
  m(5, "assistant", "a again", { regenerates: 4, superseded_by: 6 }),
  m(6, "user", "second", { edits: 3, superseded_by: 8 }),
  m(7, "assistant", "b", { superseded_by: 8 }),
  m(8, "user", "third", { edits: 6 }),
  m(9, "assistant", "c"),
  m(10, "user", "after"),
];

test("the newest version shows with how many there are", () => {
  const rows = arrange(standing(LINE), LINE, {});
  expect(texts(rows)).toEqual(["before", "before, answered", "third", "c", "after"]);
  expect(rows[2]).toMatchObject({ root: 8, at: 3, ids: [3, 6, 8] });
});

test("an earlier version of his line brings back what followed it and hides what came later", () => {
  expect(texts(arrange(standing(LINE), LINE, { 8: 6 }))).toEqual(["before", "before, answered", "second", "b"]);
  const first = arrange(standing(LINE), LINE, { 8: 3 });
  expect(texts(first)).toEqual(["before", "before, answered", "first", "a again"]);
  expect(first[2]).toMatchObject({ root: 8, at: 1 });
  expect(first[3]).toMatchObject({ root: 5, at: 2, ids: [4, 5] });
  expect(texts(arrange(standing(LINE), LINE, { 8: 3, 5: 4 }))).toEqual(["before", "before, answered", "first", "a"]);
});

test("an earlier version of a reply takes its place and nothing else moves", () => {
  const all = [m(1, "user", "q"), m(2, "assistant", "one", { superseded_by: 3 }), m(3, "assistant", "two", { regenerates: 2 }), m(4, "user", "next")];
  expect(texts(arrange(standing(all), all, { 3: 2 }))).toEqual(["q", "one", "next"]);
});

test("a version the browser has not read is asked for and not counted", () => {
  const page = LINE.slice(7);
  expect(arrange(page, page, {})[0].ids).toEqual([8]);
  expect(unread(page, new Map(page.map((x) => [x.id, x])))).toEqual([6]);
  expect(unread(LINE, new Map(LINE.map((x) => [x.id, x])))).toEqual([]);
});

test("what an edit replaces is gone before the hub has marked it", () => {
  const unmarked = LINE.map((x) => ({ ...x, meta: { ...x.meta, superseded_by: undefined } }));
  expect(standing(unmarked).map((x) => x.id)).toEqual([1, 2, 8, 9, 10]);
  const typed = [m(1, "user", "q"), m(2, "assistant", "a")];
  expect(standing(typed, [1])).toEqual([]);
  expect(standing([...typed, m(3, "user", "q2", { edits: 1 })], []).map((x) => x.id)).toEqual([3]);
});

test("an answer given again stands under its question, and goes only with it", () => {
  const all = [m(1, "user", "q1"), m(2, "assistant", "a1"), m(3, "user", "q2"), m(4, "assistant", "a2"), m(5, "assistant", "a1 again", { regenerates: 2, question: 1 })];
  expect(texts(arrange(standing(all), all, {}))).toEqual(["q1", "a1 again", "q2", "a2"]);
  const edited = [...all, m(6, "user", "q2 other", { edits: 3 }), m(7, "assistant", "a3")];
  expect(texts(arrange(standing(edited), edited, {}))).toEqual(["q1", "a1 again", "q2 other", "a3"]);
  expect(texts(arrange(standing(edited), edited, { 6: 3 }))).toEqual(["q1", "a1 again", "q2", "a2"]);
});

test("an earlier version leaves out what an edit in between withdrew", () => {
  const all = [m(1, "user", "q1"), m(2, "assistant", "a1"), m(3, "user", "q2"), m(4, "assistant", "a2"), m(5, "user", "q2 other", { edits: 3 }), m(6, "assistant", "a3"), m(7, "user", "q1 other", { edits: 1 }), m(8, "assistant", "a4")];
  expect(texts(arrange(standing(all), all, { 7: 1 }))).toEqual(["q1", "a1", "q2 other", "a3"]);
});

test("a line is done once it is answered, and not sent when the hub does not have it", () => {
  const line = (clientId: string, state: Outgoing["state"] = "sending"): Outgoing => ({ clientId, text: clientId, ts: 1, state });
  const rows = [m(1, "user", "a", { client_id: "answered" }), m(2, "assistant", "b", { client_id: "answered" }), m(3, "user", "c", { client_id: "joined", answered_by: 2 }), m(4, "user", "d", { client_id: "stored" })];
  const open = stillOpen([line("answered"), line("joined"), line("stored"), line("cut off"), line("on its way")], rows, new Set(["on its way"]));
  expect(open.map((x) => [x.clientId, x.state])).toEqual([["stored", "sending"], ["cut off", "failed"], ["on its way", "sending"]]);
});

test("lines on their way are kept over a reload, as not sent", () => {
  const kept = new Map<string, string>();
  const store = { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v), removeItem: (k: string) => void kept.delete(k) };
  writeOutbox("home", [{ clientId: "c1", text: "lamp off", ts: 1, state: "sending", edits: 4 }], store);
  expect(readOutbox("home", store)).toEqual([{ clientId: "c1", text: "lamp off", ts: 1, state: "failed", edits: 4 }]);
  expect(readOutbox("diablo", store)).toEqual([]);
  writeOutbox("home", [], store);
  expect(kept.size).toBe(0);
  kept.set("diablo.outbox.home", "not json");
  expect(readOutbox("home", store)).toEqual([]);
});

test("a page back in the past shows the answer given again, though it was stored after the page's end", () => {
  const page = [m(1, "user", "q"), m(2, "assistant", "a", { superseded_by: 40 }), m(3, "user", "next")];
  expect(unreadAgain(page)).toEqual([40]);
  const beyond = [m(41, "assistant", "a third", { regenerates: 40 }), m(40, "assistant", "a again", { regenerates: 2, superseded_by: 41 }), m(50, "assistant", "elsewhere", { regenerates: 30 })];
  const all = withAgain(page, beyond);
  expect(texts(arrange(standing(all), all, {}))).toEqual(["q", "a third", "next"]);
  expect(unreadAgain(withAgain(page, beyond.slice(1)))).toEqual([41]);
  expect(withAgain(page, [])).toBe(page);
});

test("a reply is read without its marks, code and tables", () => {
  expect(spokenText("## Plan\n\n- **Train** at [nine](https://example.com)\n- [x] `book` it\n\n```sh\nls\n```\n| a | b |\n| - | - |\nDone, 2 * 3 * 4.")).toBe(
    "Plan\n\nTrain at nine\nbook it\n\nDone, 2 * 3 * 4.",
  );
});

test("the first piece is short and none is too long", () => {
  const text = Array.from({ length: 80 }, (_, i) => `Sentence number ${i} is here.`).join(" ");
  const cut = pieces(text);
  expect(cut[0].length).toBeLessThanOrEqual(300);
  expect(Math.max(...cut.map((c) => c.length))).toBeLessThanOrEqual(1200);
  expect(cut.join(" ")).toBe(text);
  expect(pieces("x".repeat(3000)).join("")).toBe("x".repeat(3000));
  expect(pieces("  ")).toEqual([]);
});

test("a waiting line goes before another or last, and nowhere when that one is gone", () => {
  const lines = ["a", "b", "c"].map((client_id) => ({ client_id }) as QueuedLine);
  const ids = (list: QueuedLine[]) => list.map((x) => x.client_id).join("");
  expect(ids(moved(lines, "c", "a"))).toBe("cab");
  expect(ids(moved(lines, "a", null))).toBe("bca");
  expect(moved(lines, "a", "a")).toBe(lines);
  expect(moved(lines, "a", "gone")).toBe(lines);
  expect(moved(lines, "gone", "a")).toBe(lines);
  expect([placeAt([10, 30, 50], 5), placeAt([10, 30, 50], 31), placeAt([10, 30, 50], 90)]).toEqual([0, 2, 3]);
});

test("a line in the hub's queue leaves the browser's outbox", () => {
  const line: Outgoing = { clientId: "q", text: "q", ts: 1, state: "sending" };
  expect(stillOpen([line], [], new Set(), new Set(["q"]))).toEqual([]);
});
