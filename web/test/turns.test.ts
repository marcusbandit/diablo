import type { HubEvent, LiveTurn } from "@diablo/hub";
import { describe, expect, test } from "bun:test";
import { runningIn, steady, TurnStore, turnWords, workOf } from "../src/views/turns";

const turn = (n: number, more: Partial<HubEvent>): HubEvent => ({ kind: "turn", section: "home", turn: "t1", client_id: "c1", n, ...more }) as HubEvent;
const text = (n: number, at: number, add: string, more: Partial<HubEvent> = {}): HubEvent => ({ kind: "turn_text", section: "home", turn: "t1", n, at, add, ...more }) as HubEvent;
const live = (more: Partial<LiveTurn> = {}): LiveTurn => ({ turn: "t1", section: "home", source: "web", client_id: "c1", message: 1, persona: "diablo", since: 5, state: "thinking", n: 1, steps: [], notes: [], text: "", ...more });

describe("turns", () => {
  test("a turn of an older hub starts, takes steps and ends", () => {
    const store = new TurnStore();
    const old = (more: Partial<HubEvent>) => store.apply({ kind: "turn", section: "home", ...more } as HubEvent, 10);
    expect(old({ state: "thinking" })).toBe(true);
    expect(turnWords(runningIn(store.list(), "home")!)).toBe("Thinking");
    old({ state: "doing", step: "hue_light: desk", tool: "lights" });
    expect(runningIn(store.list(), "home")).toMatchObject({ since: 10, steps: [{ step: "hue_light: desk", tool: "lights" }] });
    expect(turnWords(runningIn(store.list(), "home")!)).toBe("Using lights");
    old({ state: "done", id: 5 });
    expect(store.list()).toEqual([]);
  });

  test("other events change nothing", () => {
    const store = new TurnStore();
    const before = store.list();
    expect(store.apply({ kind: "message", section: "home" } as HubEvent, 1)).toBe(true);
    expect(store.list()).toBe(before);
  });

  test("one of two turns in a room ends and the other goes on", () => {
    const store = new TurnStore();
    store.apply(turn(1, { state: "thinking" }), 1);
    store.apply(turn(1, { state: "thinking", turn: "t2" }), 2);
    store.apply(turn(2, { state: "done", id: 9 }), 3);
    expect(store.list().map((t) => t.id)).toEqual(["t2"]);
  });

  test("the words come in pieces and new words alone do not touch the turns", () => {
    const store = new TurnStore();
    store.apply(turn(1, { state: "thinking" }), 1);
    const before = store.list();
    expect(store.apply(text(2, 0, "One \u{1F377} two"), 1)).toBe(true);
    expect(store.apply(text(3, 7, "three"), 1)).toBe(true);
    expect(store.text("t1")).toBe("One \u{1F377} three");
    expect(store.list()).toBe(before);
    store.apply(text(4, 0, "", { note: "One three", after: 0 } as Partial<HubEvent>), 1);
    expect(store.text("t1")).toBe("");
    expect(store.list()[0].notes).toEqual([{ after: 0, text: "One three" }]);
  });

  test("a missed event is noticed, and the snapshot mends it whatever came first", () => {
    const store = new TurnStore();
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
    const store = new TurnStore();
    expect(store.apply(turn(10, { state: "doing", step: "b", tool: "b" }), 1)).toBe(false);
    expect(store.load([live({ n: 8, steps: [{ step: "a", tool: "a" }] })], 1)).toBe(false);
    expect(store.apply(text(11, 0, "One"), 2)).toBe(false);
    expect(store.load([live({ n: 9, steps: [{ step: "a", tool: "a" }], notes: [{ after: 1, text: "x" }] })], 2)).toBe(true);
    expect(store.list()[0]).toMatchObject({ n: 11, notes: [{ text: "x" }], steps: [{ tool: "a" }, { tool: "b" }] });
    expect(store.text("t1")).toBe("One");
    expect(store.apply(text(12, 3, " two"), 3)).toBe(true);
  });

  test("a table shows once it is one", () => {
    const table = "Free:\n| A | B |\n| --- | --- |\n| one | two |\n| three | four |\n\nDone.";
    for (let end = 0; end <= table.length; end++) {
      const seen = steady(table.slice(0, end));
      if (seen.includes("| A")) expect(seen).toContain("| --- | --- |");
    }
    expect(steady(table)).toBe(table);
  });

  test("after a reconnect a turn that ended meanwhile is gone, and a new one stays", () => {
    const store = new TurnStore();
    store.apply(turn(1, { state: "thinking" }), 1);
    store.apply({ kind: "turn", section: "home", state: "thinking" } as HubEvent, 1);
    store.apply(turn(1, { state: "thinking", turn: "t2" }), 7);
    store.load([], 5);
    expect(store.list().map((t) => t.id)).toEqual(["t2"]);
  });

  test("a finished reply keeps its words until the stored one is there, and never comes back", () => {
    const store = new TurnStore();
    store.apply(turn(1, { state: "thinking" }), 1);
    store.apply(text(2, 0, "Done."), 1);
    store.apply(turn(3, { state: "done", id: 9 }), 1);
    expect(store.list()).toMatchObject([{ state: "done", reply: 9 }]);
    expect(runningIn(store.list(), "home")).toBeUndefined();
    store.load([live({ n: 2 })], 1);
    expect(store.list()).toHaveLength(1);
    store.drop(store.list()[0]);
    store.load([live({ n: 2 })], 1);
    expect(store.list()).toEqual([]);
  });

  test("what he wrote stands between the steps", () => {
    const step = (tool: string) => ({ step: tool, tool });
    expect(workOf([step("a"), step("b")], [{ after: 0, text: "x" }, { after: 1, text: "y" }, { after: 7, text: "z" }])).toEqual([{ note: "x" }, step("a"), { note: "y" }, step("b"), { note: "z" }]);
    expect(workOf([], [{ after: 0, text: "x" }])).toEqual([{ note: "x" }]);
  });
});
