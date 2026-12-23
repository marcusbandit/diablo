import { afterEach, describe, expect, test } from "bun:test";

import { memoryDisk, memorySecrets, type Disk } from "../src/engine/disk";
import { Engine, MAIN } from "../src/engine/engine";
import type { Store } from "../src/engine/store";
import { LiveReplies, workOf } from "../src/engine/turns";
import type { HubEvent, LiveTurn } from "../src/engine/wire";
import { FakeHub, until } from "./fakehub";

const turn = (n: number, more: Record<string, unknown>): HubEvent => ({ kind: "turn", section: "home", turn: "t1", client_id: "c1", n, ...more }) as unknown as HubEvent;
const text = (n: number, at: number, add: string, more: Record<string, unknown> = {}): HubEvent => ({ kind: "turn_text", section: "home", turn: "t1", n, at, add, ...more }) as unknown as HubEvent;
const live = (more: Partial<LiveTurn> = {}): LiveTurn => ({ turn: "t1", section: "home", source: "web", client_id: "c1", message: 1, persona: "diablo", since: 5, state: "thinking", n: 1, steps: [], notes: [], text: "", ...more });

describe("the words of a running reply", () => {
  test("the words come in pieces and new words alone do not touch the turns", () => {
    const store = new LiveReplies();
    store.apply(turn(1, { state: "thinking" }), 1);
    const before = store.list();
    expect(store.apply(text(2, 0, "One \u{1F377} two"), 1)).toBe(true);
    expect(store.apply(text(3, 7, "three"), 1)).toBe(true);
    expect(store.text("t1")).toBe("One \u{1F377} three");
    expect(store.list()).toBe(before);
    store.apply(text(4, 0, "", { note: "One three", after: 0 }), 1);
    expect(store.text("t1")).toBe("");
    expect(store.list()[0].notes).toEqual([{ after: 0, text: "One three" }]);
  });

  test("a missed event is noticed, and the snapshot mends it whatever came first", () => {
    const store = new LiveReplies();
    store.apply(turn(1, { state: "thinking" }), 1);
    store.apply(text(2, 0, "One"), 1);
    expect(store.apply(text(4, 7, " three"), 1)).toBe(false);
    store.load([live({ n: 4, text: "One two three" })], 2);
    expect(store.apply(text(4, 7, " three"), 2)).toBe(true);
    expect(store.text("t1")).toBe("One two three");
    expect(store.apply(text(5, 13, "."), 2)).toBe(true);
    store.load([live({ n: 3, text: "One two" })], 3);
    expect(store.text("t1")).toBe("One two three.");
  });

  test("a snapshot older than the event that showed the gap is not the last word", () => {
    const store = new LiveReplies();
    expect(store.apply(turn(10, { state: "doing", step: "b", tool: "b" }), 1)).toBe(false);
    expect(store.load([live({ n: 8, steps: [{ step: "a", tool: "a" }] })], 1)).toBe(false);
    expect(store.apply(text(11, 0, "One"), 2)).toBe(false);
    expect(store.load([live({ n: 9, steps: [{ step: "a", tool: "a" }], notes: [{ after: 1, text: "x" }] })], 2)).toBe(true);
    expect(store.list()[0]).toMatchObject({ n: 11, notes: [{ text: "x" }], steps: [{ tool: "a" }, { tool: "b" }] });
    expect(store.text("t1")).toBe("One");
  });

  test("a turn that ended while nobody listened keeps its words, and one without any goes", () => {
    const store = new LiveReplies();
    store.apply(turn(1, { state: "thinking" }), 1);
    store.apply(text(2, 0, "Half"), 1);
    store.apply(turn(1, { state: "thinking", turn: "t2" }), 1);
    store.apply(turn(1, { state: "thinking", turn: "t3" }), 7);
    store.load([], 5);
    expect(store.list().map((t) => [t.id, t.state])).toEqual([["t1", "done"], ["t3", "thinking"]]);
  });

  test("a turn with a gap that ended while nobody listened asks for no more snapshots", () => {
    const store = new LiveReplies();
    store.apply(turn(1, { state: "thinking" }), 1);
    store.apply(text(2, 0, "Half"), 1);
    expect(store.apply(text(4, 9, " more"), 1)).toBe(false);
    expect(store.load([], 5)).toBe(true);
    expect(store.list()).toMatchObject([{ id: "t1", state: "done" }]);
    expect(store.load([live({ n: 9 })], 6)).toBe(true);
  });

  test("a settled reply never comes back, and a failed one goes at once", () => {
    const store = new LiveReplies();
    store.apply(turn(1, { state: "thinking" }), 1);
    store.apply(text(2, 0, "Done."), 1);
    store.apply(turn(3, { state: "done", id: 9 }), 1);
    expect(store.list()).toMatchObject([{ state: "done", reply: 9 }]);
    store.settle(store.list()[0]);
    store.load([live({ n: 2 })], 1);
    expect(store.list()).toEqual([]);
    store.apply(turn(1, { state: "thinking", turn: "t2" }), 1);
    store.apply(text(2, 0, "Half", { turn: "t2" }), 1);
    store.apply(turn(3, { state: "failed", turn: "t2" }), 1);
    expect(store.list()).toEqual([]);
  });

  test("what he wrote stands between the steps", () => {
    const step = (tool: string) => ({ step: tool, tool });
    expect(workOf([step("a"), step("b")], [{ after: 0, text: "x" }, { after: 1, text: "y" }, { after: 7, text: "z" }])).toEqual([{ note: "x" }, step("a"), { note: "y" }, step("b"), { note: "z" }]);
  });
});

describe("a reply drawn while it is written", () => {
  const hubs: FakeHub[] = [];
  const engines: Engine[] = [];

  afterEach(async () => {
    await Promise.all(engines.splice(0).map((e) => e.stop()));
    hubs.splice(0).forEach((h) => h.stop());
  });

  function fakeHub(): FakeHub {
    const hub = new FakeHub();
    hubs.push(hub);
    return hub;
  }

  async function online(hub: FakeHub, disk: Disk = memoryDisk(), more: { handoverMs?: number } = {}): Promise<Engine> {
    const e = new Engine({ disk, secrets: memorySecrets("tok-known"), fetch: (i, o) => fetch(i, o), hubs: [hub.base], deviceName: "Test phone", source: "phone", retryMs: 40, streamRetryMs: 40, pingS: 5, speakMs: 60, ...more });
    engines.push(e);
    await e.start();
    await until(() => e.state.link === "online" && hub.streaming === 1);
    return e;
  }

  const rows = (e: Engine) => (e.state.conversations[MAIN] ?? []).filter((l) => l.role === "assistant");
  const words = (e: Engine) => rows(e).map((l) => (l.turn ? e.written.text(l.turn) : l.text));

  function watch(e: Engine) {
    const seen: { keys: string[]; words: string[] }[] = [];
    const look = () => seen.push({ keys: rows(e).map((l) => l.key), words: words(e) });
    const off = [e.subscribe(look), e.written.subscribe(look)];
    return { seen, stop: () => off.forEach((fn) => fn()) };
  }

  test("his line shows before anything is awaited", async () => {
    const e = await online(fakeHub());
    void e.send("Good morning");
    expect(e.state.conversations[MAIN].map((l) => l.text)).toEqual(["Good morning"]);
  });

  test("the words grow in one row, and the stored message takes the same row", async () => {
    const hub = fakeHub();
    hub.writeMs = 5;
    hub.replies.push("The shelf takes three oak boards, sir. The long wall is plaster.");
    const e = await online(hub);
    const look = watch(e);
    void e.send("Plan the shelf");
    await until(() => rows(e).some((l) => l.id != null) && !e.state.sending);
    look.stop();
    expect(new Set(look.seen.flatMap((s) => s.keys)).size).toBe(1);
    const lengths = look.seen.flatMap((s) => s.words.map((w) => w.length));
    expect(lengths).toEqual([...lengths].sort((a, b) => a - b));
    expect(new Set(lengths).size).toBeGreaterThan(3);
    const first = look.seen.findIndex((s) => s.keys.length);
    expect(look.seen.slice(first).every((s) => s.keys.length === 1)).toBe(true);
    expect(words(e)).toEqual(["The shelf takes three oak boards, sir. The long wall is plaster."]);
    expect(e.written.list()).toEqual([]);
  });

  test("what he says on the way to more work leaves the row for the steps", async () => {
    const hub = fakeHub();
    const e = await online(hub);
    const t = hub.begin(MAIN, "c-elsewhere");
    t.write("Let me look.");
    await until(() => words(e).join() === "Let me look.");
    t.aside("Let me look.");
    t.step("WebSearch: oak", "the web");
    await until(() => rows(e).length === 0 && e.state.turns[MAIN]?.tool === "the web");
    expect(e.written.list()[0].notes).toEqual([{ after: 0, text: "Let me look." }]);
    t.write("Oak it is.");
    await until(() => words(e).join() === "Oak it is.");
  });

  test("a stream that drops in the middle still ends in one whole reply", async () => {
    const hub = fakeHub();
    const e = await online(hub);
    const t = hub.begin(MAIN, "c-1");
    t.write("The first half");
    await until(() => words(e).join() === "The first half");
    const key = rows(e)[0].key;
    hub.closeStreams();
    const reply = hub.say("The first half and the second.", MAIN, "assistant", { client_id: "c-1" });
    t.end("done", reply.id);
    await until(() => rows(e)[0]?.id === reply.id);
    expect(rows(e).map((l) => [l.key, l.text])).toEqual([[key, "The first half and the second."]]);
    await Bun.sleep(80);
    expect(words(e)).toEqual(["The first half and the second."]);
  });

  test("a stream that comes back in the middle has every word", async () => {
    const hub = fakeHub();
    const e = await online(hub);
    const t = hub.begin(MAIN, "c-1");
    t.write("One ");
    await until(() => words(e).join() === "One ");
    hub.closeStreams();
    t.write("two ");
    await until(() => hub.streaming === 1 && words(e).join() === "One two ");
    t.write("three.");
    await until(() => words(e).join() === "One two three.");
  });

  async function patchy(hub: FakeHub, fails: (path: string) => boolean): Promise<Engine> {
    const e = new Engine({
      disk: memoryDisk(), secrets: memorySecrets("tok-known"), hubs: [hub.base], deviceName: "Test phone", source: "phone", retryMs: 40, streamRetryMs: 40, pingS: 5, speakMs: 60,
      fetch: async (i, o) => (fails(new URL(String(i)).pathname) ? new Response("busy", { status: 500 }) : fetch(i, o)),
    });
    engines.push(e);
    await e.start();
    await until(() => e.state.link === "online" && hub.streaming === 1);
    return e;
  }

  test("a snapshot that fails after a reconnect is asked for again", async () => {
    const hub = fakeHub();
    let failing = 0;
    let failed = 0;
    const e = await patchy(hub, (path) => path === "/v1/turns" && failing > 0 && (failing--, failed++, true));
    const t = hub.begin(MAIN, "c-1");
    t.write("One ");
    await until(() => words(e).join() === "One ");
    failing = 2;
    hub.closeStreams();
    t.write("two.");
    await until(() => words(e).join() === "One two.");
    expect(failed).toBe(2);
  });

  test("a hub that cannot say what runs is not asked in a tight loop, and not at all once the stream is gone", async () => {
    const hub = fakeHub();
    let asked = 0;
    const e = await patchy(hub, (path) => path === "/v1/turns" && (asked++, true));
    await Bun.sleep(200);
    expect(asked).toBeLessThan(8);
    e.setForeground(false);
    await Bun.sleep(20);
    const then = asked;
    await Bun.sleep(150);
    expect(asked).toBe(then);
  });

  test("the hub's own copy of a reply replaces the one its answer made", async () => {
    const hub = fakeHub();
    const asked = hub.say("Plan the shelf", MAIN, "user", { client_id: "c-1" });
    const e = await online(hub);
    const reply = hub.say("Oak, three boards.", MAIN, "assistant", { client_id: "c-1", persona: "milim", steps: [{ step: "WebSearch: oak", tool: "the web" }] });
    const { store } = e as unknown as { store: Store };
    store.addMessages(MAIN, [{ id: reply.id, role: "assistant", text: reply.text, ts: reply.ts, meta: { section: MAIN, client_id: "c-1", objects: [] } }]);
    expect(store.cursor(MAIN)).toBe(asked.id);
    hub.push({ kind: "message", section: MAIN, id: reply.id });
    await until(() => rows(e)[0]?.persona === "milim");
    expect(rows(e)[0].meta?.steps).toHaveLength(1);
    expect(rows(e)).toHaveLength(1);
  });

  test("words whose message never comes go away", async () => {
    const hub = fakeHub();
    const e = await online(hub, memoryDisk(), { handoverMs: 60 });
    const t = hub.begin(MAIN, "c-1");
    t.write("Lost words");
    await until(() => rows(e).length === 1);
    t.end("done", 9999);
    await until(() => rows(e).length === 0);
    expect(e.written.list()).toEqual([]);
  });

  test("two replies at once each keep their own row", async () => {
    const hub = fakeHub();
    const e = await online(hub);
    const one = hub.begin(MAIN, "c-1");
    const two = hub.begin(MAIN, "c-2");
    one.write("First.");
    two.write("Second.");
    await until(() => words(e).join("|") === "First.|Second.");
    const keys = rows(e).map((l) => l.key);
    const reply = hub.say("Second, whole.", MAIN, "assistant", { client_id: "c-2" });
    hub.push({ kind: "message", section: MAIN, id: reply.id });
    two.end("done", reply.id);
    await until(() => rows(e).some((l) => l.id === reply.id));
    expect(rows(e).find((l) => l.id === reply.id)?.key).toBe(keys[1]);
    expect(words(e).sort()).toEqual(["First.", "Second, whole."]);
    expect(e.state.turns[MAIN]?.state).toBe("thinking");
  });

  test("only the stream that is open asks for words, and one reply is fetched once", async () => {
    const hub = fakeHub();
    const e = await online(hub);
    const asked: string[] = [];
    const handle = hub.begin(MAIN, "c-1");
    handle.write("Hello.");
    await until(() => rows(e).length === 1);
    const reply = hub.say("Hello.", MAIN, "assistant", { client_id: "c-1" });
    const real = globalThis.fetch;
    globalThis.fetch = ((input: RequestInfo | URL, init?: RequestInit) => {
      asked.push(new URL(String(input)).pathname);
      return real(input, init);
    }) as typeof fetch;
    try {
      hub.push({ kind: "message", section: MAIN, id: reply.id });
      handle.end("done", reply.id);
      await until(() => rows(e)[0]?.id === reply.id);
      await Bun.sleep(60);
    } finally {
      globalThis.fetch = real;
    }
    expect(asked.filter((p) => p.includes("messages"))).toHaveLength(1);
  });
});
