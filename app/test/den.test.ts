import { describe, expect, test } from "bun:test";

import { answerText, collect, fromQuestion, fromTask, letter, ready, settledLine, simple, taskLine, toggle } from "../src/asks";
import type { BusyTurn, Task } from "../src/engine/wire";
import { elapsed, liveLine, receiptFor, stepsLine, stepWords, turnSince, type LiveTurn } from "../src/live";
import { parse, plain } from "../src/markdown";
import { S } from "../src/strings";
import { board, boardLine, type Carried, stack, taskTime, withAnswers, young } from "../src/tasks";
import { question, task } from "./fakehub";

const busy = (extra: Partial<BusyTurn>): BusyTurn => ({ id: 1, conv: "main", origin: "phone", since: 100, words: "thinking", step: "", ...extra });
const turn = (extra: Partial<LiveTurn> = {}): LiveTurn => ({ state: "thinking", step: "", tool: "", since: 100, ...extra });

describe("lettered choices", () => {
  test("options go by A, B, C", () => {
    expect([0, 1, 2, 25].map(letter)).toEqual(["A", "B", "C", "Z"]);
    expect(letter(26)).toBe("AA");
  });

  test("his pick is marked on one option only", () => {
    const ask = fromQuestion(question("q1", { options: [{ label: "Tonight" }, { label: "After review" }, { label: "Drop it" }], recommended: 1 }));
    expect(ask.recommended).toBe(1);
    expect(ask.options.map((o) => o.recommended)).toEqual([false, true, false]);
  });

  test("a recommended index out of range marks nothing", () => {
    const ask = fromQuestion(question("q1", { recommended: 7 }));
    expect(ask.recommended).toBeNull();
    expect(ask.options.some((o) => o.recommended)).toBe(false);
  });

  test("a waiting card's ask keeps the pick it was given", () => {
    const t: Task = {
      ...task("t1", "waiting"),
      title: "Fix the example",
      ask: { kind: "question", id: "r1", header: "", question: "Merge it?", options: [{ label: "Merge" }, { label: "Later", recommended: true }], multi: false, more: 0 },
    };
    const ask = fromTask(t)!;
    expect(ask.kind).toBe("Fix the example");
    expect(ask.recommended).toBe(1);
    expect(ask.words).toBe(true);
    expect(fromTask({ ...t, state: "working" })).toBeNull();
    expect(fromTask({ ...t, ask: null })).toBeNull();
  });

  test("a single pick replaces the other; a multi toggles", () => {
    expect(toggle([0], 2, false)).toEqual([2]);
    expect(toggle([2], 2, false)).toEqual([]);
    expect(toggle([2], 0, true)).toEqual([0, 2]);
    expect(toggle([0, 2], 0, true)).toEqual([2]);
  });

  test("an answer needs a pick, or words where words count", () => {
    const strict = fromQuestion(question("q1"));
    expect(ready(strict, [], "maybe")).toBe(false);
    expect(ready(strict, [1], "")).toBe(true);
    const open = fromQuestion(question("q2", { allow_text: true }));
    expect(ready(open, [], "maybe")).toBe(true);
    expect(ready(open, [], "  ")).toBe(false);
  });

  test("a task's answer reaches Diablo as one line naming the task", () => {
    const t: Task = { ...task("t1", "waiting"), ask: { kind: "question", id: "", header: "", question: "Which?", options: [{ label: "Red" }, { label: "Blue" }], multi: true, more: 0 } };
    const ask = fromTask(t)!;
    expect(answerText(ask, [0, 1], "")).toBe("Red, Blue");
    expect(taskLine(ask, [1], "and quickly")).toBe('About "Fix the example": Blue. and quickly');
  });

  test("simple asks are a single pick among a few short options", () => {
    expect(simple(fromQuestion(question("q1")))).toBe(true);
    expect(simple(fromQuestion(question("q1", { multi: true })))).toBe(false);
    expect(simple(fromQuestion(question("q1", { options: [{ label: "A label that is far too long to be a chip" }, { label: "No" }] })))).toBe(false);
  });

  test("one tap never sends a text the row does not show", () => {
    const sends = (body: string) =>
      simple(fromQuestion(question("q1", { exact: true, approval: { fields: [{ label: "To", value: "Alex Example" }], body, cut: false, approve: 0, always: true, kind: "speak", target: "kettle_send", scope: "" } })));
    expect(sends("")).toBe(true);
    expect(sends("Tea at four?")).toBe(false);
  });

  test("one tap never covers what the row does not show", () => {
    const paired = (fields: { label: string; value: string }[], body = "") =>
      simple(fromQuestion(question("q1", { paired: true, approval: { fields, body, cut: false, approve: 0, always: false, kind: "", target: "", scope: "" } })));
    expect(paired([{ label: "text", value: "milk" }])).toBe(true);
    expect(paired([{ label: "text", value: "milk" }], "more")).toBe(false);
    expect(paired([{ label: "text", value: "m".repeat(60) }])).toBe(false);
    expect(paired([{ label: "text", value: "牛乳を買う" }])).toBe(false);
    expect(paired([{ label: "a long argument name", value: "milk" }])).toBe(false);
  });

  test("everything that waits comes newest first, minus what he answered here", () => {
    const t: Task = { ...task("t1", "waiting"), updated_at: 50, ask: { kind: "question", id: "r1", header: "", question: "Go?", options: [], multi: false, more: 0 } };
    const list = collect(null, [question("q1", { created: 40 }), question("q2", { created: 60 })], [t, task("t2", "working")]);
    expect(list.map((a) => a.key)).toEqual(["q:q2", "t:t1:r1", "q:q1"]);
    expect(collect(null, [question("q1")], [t], new Set(["t:t1:r1"])).map((a) => a.key)).toEqual(["q:q1"]);
  });

  test("only what the hub lists needs him, whatever else is open", () => {
    const listed = [{ id: "q2", kind: "question" as const, title: "", text: "", since: 60, question: question("q2", { created: 60 }) }];
    expect(collect(listed, [question("q1")], [task("t1", "waiting")]).map((a) => a.key)).toEqual(["q:q2"]);
    expect(collect([], [question("q1")], [task("t1", "waiting")])).toEqual([]);
  });

  test("a mail approval says Mail", () => {
    expect(fromQuestion(question("q1", { header: "Mail" })).kind).toBe("Mail");
    expect(fromQuestion(question("q1", { header: "Question" })).kind).toBe("Question");
  });

  test("a settled question says how it ended", () => {
    expect(settledLine(question("q1", { state: "answered", answer: { choices: [1] } }))).toBe("You said No");
    expect(settledLine(question("q1", { state: "answered", answer: { labels: ["Yes"], text: "now" } }))).toBe("You said Yes. now");
    expect(settledLine(question("q1", { state: "expired" }))).toBe("Expired");
  });

  test("an approval brings the hub's fields and offers Always on its yes", () => {
    const approval = { fields: [{ label: "Repo", value: "example/widgets" }], body: "", cut: false, approve: 1, always: true, kind: "merge_pr", target: "example/widgets", scope: "Merge pull requests in example/widgets" };
    const ask = fromQuestion(question("q1", { approval }));
    expect(ask.approval?.fields).toEqual([{ label: "Repo", value: "example/widgets" }]);
    expect(ask.always).toBe(1);
    expect(fromQuestion(question("q1", { approval: { ...approval, always: false } })).always).toBeNull();
    expect(fromQuestion(question("q1", { approval: { ...approval, approve: 5 } })).always).toBeNull();
    expect(fromQuestion(question("q1", { approval, multi: true })).always).toBeNull();
    expect(fromQuestion(question("q1")).always).toBeNull();
  });

  test("a settled approval says Always, or the hub's line when a standing yes answered it", () => {
    expect(settledLine(question("q1", { state: "answered", answer: { labels: ["Yes"], always: true } }))).toBe(`You said ${S.ask.withAlways("Yes")}`);
    const because = "Approved because you said always on 28 Nov 2026.";
    expect(settledLine(question("q1", { state: "answered", answer: { labels: ["Yes"], source: "always", because } }))).toBe(because);
  });
});

describe("the live line", () => {
  test("the hub's own words come first, with how long it has run", () => {
    expect(liveLine([busy({ words: "checking mail", since: 100 })], {}, 140)).toBe("Checking mail · 40 s");
    expect(liveLine([busy({ words: "searching the web", since: 100 })], {}, 100 + 125)).toBe("Searching the web · 2 min");
  });

  test("a step heard on the stream fills in while the hub only says thinking", () => {
    expect(liveLine([busy({})], { diablo: turn({ state: "doing", step: "hue_light: desk lamp", tool: "lights" }) }, 105)).toBe("Lights · 5 s");
    expect(liveLine([], { diablo: turn({ state: "doing", step: "t3_thread_read on box-b: x" }) }, 100)).toBe("T3 on box-b");
  });

  test("nothing running is no line", () => {
    expect(liveLine([], {}, 100)).toBeNull();
  });

  test("in a section, the turn there wins over others", () => {
    const list = [busy({ conv: "sec-workout", words: "remembering", since: 90 }), busy({ id: 2, conv: "main", words: "checking mail", since: 95 })];
    expect(liveLine(list, {}, 100, "diablo")).toBe("Checking mail · 5 s");
    expect(liveLine(list, {}, 100, "workout")).toBe("Remembering · 10 s");
    expect(liveLine(list, {}, 100)).toBe("Checking mail · 5 s");
  });

  test("a section with nothing of its own still shows what he does elsewhere", () => {
    expect(liveLine([busy({ conv: "sec-workout", words: "remembering", since: 90 })], {}, 100, "diablo")).toBe("Remembering · 10 s");
  });

  test("steps read the way the hub says them", () => {
    expect(stepWords("Bash: ssh -p 22 me@box-c uptime")).toBe("on box-c");
    expect(stepWords("mcp__diablo__mail_read: inbox")).toBe("checking mail");
    expect(stepWords("t3_thread_launch on box-a: x")).toBe("launching on box-a");
    expect(stepWords("some_tool")).toBe("some tool");
  });

  test("time runs in seconds, then minutes, then hours", () => {
    expect([0.4, 1, 59, 60, 3599, 3600].map(elapsed)).toEqual(["", "1 s", "59 s", "1 min", "59 min", "1 h"]);
  });

  test("a reply's steps fold into one quiet line", () => {
    expect(stepsLine({ steps: [{ step: "mail_read: x", tool: "mail" }, { step: "mail_read: y" }, { step: "hue_light: z" }] })).toBe("Checking mail, the lights");
    expect(stepsLine({})).toBeNull();
  });
});

describe("the receipt", () => {
  const lines = [
    { key: "a", role: "user", state: "sent", ts: 80 },
    { key: "b", role: "assistant", state: "sent", ts: 81 },
    { key: "c", role: "user", state: "sent", ts: 99 },
  ];

  test("a line sent while an older turn runs gets the receipt", () => {
    expect(receiptFor(lines, turnSince([busy({ since: 95 })], {}, "diablo"))).toBe("c");
  });

  test("a line the hub does not have yet gets none, nor one already answered", () => {
    const since = turnSince([busy({ since: 95 })], {}, "diablo");
    expect(receiptFor([...lines.slice(0, 2), { ...lines[2], state: "sending" }], since)).toBeNull();
    expect(receiptFor([...lines, { key: "d", role: "assistant", state: "sent", ts: 100 }], since)).toBeNull();
    expect(receiptFor([...lines, { key: "t1", role: "assistant", state: "live", ts: 95 }], since)).toBe("c");
  });

  test("a line that started its own turn gets none", () => {
    expect(receiptFor(lines, turnSince([], { diablo: turn({ since: 99.2 }) }, "diablo"))).toBeNull();
    expect(receiptFor(lines, null)).toBeNull();
  });

  test("the turn in front is the older of the hub's and the engine's", () => {
    expect(turnSince([busy({ since: 95 })], { diablo: turn({ since: 99 }) }, "diablo")).toBe(95);
    expect(turnSince([busy({ conv: "sec-workout", since: 95 })], {}, "diablo")).toBeNull();
  });
});

describe("the task stack", () => {
  const at = (t: Task, extra: Partial<Task>): Task => ({ ...t, ...extra });

  test("sorts cards by what they wait for", () => {
    const s = stack([task("a", "working"), task("b", "queued"), task("c", "waiting"), at(task("d", "done"), { finished_at: 90 })], 100);
    expect([s.running, s.waiting, s.finished].map((l) => l.length)).toEqual([2, 1, 1]);
  });

  test("finished cards stay only until put away, and not for ever", () => {
    const s = stack([at(task("d", "done"), { finished_at: 90, seen_at: 95 }), at(task("e", "failed"), { finished_at: 1 })], 13 * 3600);
    expect(s.finished).toEqual([]);
  });

  test("time runs to now, or to the finish", () => {
    expect(taskTime(at(task("a", "working"), { started_at: 100 }), 340)).toBe("4 min");
    expect(taskTime(at(task("a", "done"), { started_at: 100, finished_at: 160 }), 9999)).toBe("1 min");
  });
});

describe("the Work page's groups", () => {
  const at = (t: Task, extra: Partial<Task>): Task => ({ ...t, ...extra });
  const ids = (list: Task[]) => list.map((t) => t.id);
  const asks = at(task("c", "waiting"), { ask: { kind: "question", id: "r1", header: "", question: "Go?", options: [], multi: false, more: 0 } });

  test("his first, then running, then failed, then done, the newest first", () => {
    const tasks = [
      at(task("d1", "done"), { finished_at: 80 }),
      at(task("d2", "done"), { finished_at: 90 }),
      at(task("f", "failed"), { finished_at: 70 }),
      at(task("away", "done"), { finished_at: 95, seen_at: 96 }),
      task("q", "queued"),
      task("a", "working"),
      asks,
      task("bare", "waiting"),
    ];
    const b = board(tasks, 100);
    expect(ids(b.needs)).toEqual(["c", "bare"]);
    expect(ids(b.running)).toEqual(["a", "q"]);
    expect(ids(b.failed)).toEqual(["f"]);
    expect(ids(b.done)).toEqual(["d2", "d1"]);
    expect(boardLine(b)).toBe("2 need you · 2 running · 1 failed · 2 done");
    expect(boardLine(board([task("a", "waiting")], 100))).toBe("1 needs you");
    expect(boardLine(board([], 100))).toBeNull();
  });

  test("a card he answered here runs until it asks something else, and waits again when the answer was refused", () => {
    const on = (state: Carried) => (key: string) => (key === "t:c:r1" ? state : null);
    const shown = (t: Task, state: Carried) => board(withAnswers([t, task("q", "queued")], on(state)), 100);
    expect(ids(shown(asks, "sent").needs)).toEqual([]);
    expect(shown(asks, "sent").running.map((t) => [t.id, t.step])).toEqual([["c", S.work.sent], ["q", ""]]);
    expect(shown(asks, "queued").running[0].step).toBe(S.work.unsent);
    expect(ids(shown(asks, "failed").needs)).toEqual(["c"]);
    expect(ids(shown(at(asks, { ask: { ...asks.ask!, id: "r2" } }), "sent").needs)).toEqual(["c"]);
  });

  test("seconds count only while a card has worked under a minute", () => {
    expect(young([at(task("a", "working"), { started_at: 50 })], 100)).toBe(true);
    expect(young([at(task("a", "working"), { started_at: 30 }), at(task("q", "queued"), { started_at: 90 })], 100)).toBe(false);
  });
});

describe("markdown", () => {
  test("reads blocks", () => {
    const md = parse("# Title\n\nSome **bold** and *soft* words.\n\n- one\n- [x] two\n\n1. first\n\n> quoted\n\n```py\nprint(1)\n```\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n---");
    expect(md.map((b) => b.type)).toEqual(["h", "p", "li", "li", "li", "p", "code", "table", "hr"]);
    const p = md[1] as { spans: { text: string; bold?: boolean; italic?: boolean }[] };
    expect(p.spans).toEqual([{ text: "Some " }, { text: "bold", bold: true }, { text: " and " }, { text: "soft", italic: true }, { text: " words." }]);
    expect((md[3] as { checked: boolean | null }).checked).toBe(true);
    expect((md[5] as { quote: boolean }).quote).toBe(true);
    expect(md[6]).toEqual({ type: "code", lang: "py", text: "print(1)" });
  });

  test("reads links, code and snake case", () => {
    const [p] = parse("See [the docs](https://example.com/a) or https://example.com/b. Run `make_it` with some_name_here.") as { spans: { text: string; link?: string; code?: boolean }[] }[];
    expect(p.spans.filter((s) => s.link).map((s) => s.link)).toEqual(["https://example.com/a", "https://example.com/b"]);
    expect(p.spans.find((s) => s.code)?.text).toBe("make_it");
    expect(p.spans.map((s) => s.text).join("")).toContain("some_name_here");
  });

  test("a plain preview drops the marks", () => {
    expect(plain("**Done**, sir.\n\n- the lamp")).toBe("Done, sir.\nthe lamp");
  });
});

describe("markdown edges", () => {
  test("a picture is its caption, a link only when the phone can open it", () => {
    const [p] = parse("Here: ![Plan](/srv/plan (1).png) and ![Map](https://example.com/m.png) and ![](/srv/a.png)");
    expect((p as { spans: { text: string; link?: string }[] }).spans).toEqual([
      { text: "Here: Plan and " },
      { text: "Map", link: "https://example.com/m.png" },
      { text: " and a.png" },
    ]);
  });

  test("a fence inside a quote closes, and its lines lose the quote marker", () => {
    const md = parse("> ```\n> code\n> ```\n\nMore text");
    expect(md).toEqual([
      { type: "code", lang: "", text: "code" },
      { type: "p", spans: [{ text: "More text" }], quote: false },
    ]);
  });

  test("a line that opens and closes its own fence is inline code", () => {
    const md = parse("```ls -la```\n\nThen this.");
    expect(md.map((b) => b.type)).toEqual(["p", "p"]);
    expect((md[0] as { spans: { text: string; code?: boolean }[] }).spans).toEqual([{ text: "ls -la", code: true }]);
  });

  test("a rule under a line with a bar is a rule, not a table", () => {
    expect(parse("Tonight | after review\n\n---").map((b) => b.type)).toEqual(["p", "hr"]);
    expect(parse("Tonight | after review\n---").some((b) => b.type === "table")).toBe(false);
  });
});
