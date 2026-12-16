import { describe, expect, test } from "bun:test";

import { AUTO_WAIT_MS, COACH_DUE_MS, opensNow, type Scene, SETTLE_MS, turns } from "../src/autoMic";

const HIS: Scene = { speaking: true, asking: true, ask: false, here: true, coach: false, busy: false, replaying: false, writing: false, phase: "ready" };

function room(first: Partial<Scene> = {}) {
  let at = 0;
  let timers: { at: number; run: () => void }[] = [];
  const log: string[] = [];
  let scene = { ...HIS, ...first };
  let id: string | null = "q1";
  const mic = turns({
    open: () => {
      log.push("open");
      show({ phase: "listening" });
    },
    cancel: () => log.push("cancel"),
    after: (ms, run) => {
      const timer = { at: at + ms, run };
      timers.push(timer);
      return () => void (timers = timers.filter((t) => t !== timer));
    },
  });
  const show = (change: Partial<Scene>, question = id) => {
    scene = { ...scene, ...change };
    id = question;
    mic.see(scene, id);
  };
  const pass = (ms: number) => {
    at += ms;
    for (const t of timers.filter((x) => x.at <= at)) {
      timers = timers.filter((x) => x !== t);
      t.run();
    }
  };
  show({});
  return { mic, show, pass, log, id: () => id };
}

describe("the microphone opening by itself", () => {
  test("with the coach silent it opens a beat after the question is there", () => {
    const r = room();
    r.mic.begin(false, "q1");
    expect(r.log).toEqual([]);
    r.pass(SETTLE_MS);
    expect(r.log).toEqual(["open"]);
  });

  test("it waits for the question to be said, also in the moment before the sound starts", () => {
    const r = room();
    r.mic.begin(true, "q1");
    r.pass(SETTLE_MS + 100);
    expect(r.log).toEqual([]);
    r.show({ coach: true });
    r.pass(20_000);
    expect(r.log).toEqual([]);
    r.show({ coach: false });
    r.pass(SETTLE_MS);
    expect(r.log).toEqual(["open"]);
  });

  test("a voice that never starts does not keep it closed for good", () => {
    const r = room();
    r.mic.begin(true, "q1");
    r.pass(COACH_DUE_MS);
    r.pass(SETTLE_MS);
    expect(r.log).toEqual(["open"]);
  });

  test("silence falls back to a tap: it never opens twice for one turn", () => {
    const r = room();
    r.mic.begin(false, "q1");
    r.pass(SETTLE_MS);
    r.show({ phase: "ready" });
    r.pass(60_000);
    r.show({});
    r.pass(60_000);
    expect(r.log).toEqual(["open"]);
    r.mic.begin(false, "q2");
    r.show({}, "q2");
    r.pass(SETTLE_MS);
    expect(r.log).toEqual(["open", "open"]);
  });

  test("a hint is a new turn on the same question", () => {
    const r = room();
    r.mic.begin(false, "q1");
    r.pass(SETTLE_MS);
    r.show({ phase: "ready" });
    r.mic.begin(false, "q1");
    r.pass(SETTLE_MS);
    expect(r.log).toEqual(["open", "open"]);
  });

  test.each([
    ["Speaking off", { speaking: false }],
    ["Ask", { ask: true }],
    ["a stopped session", { asking: false }],
    ["the app in the background", { here: false }],
    ["a phrase playing again", { replaying: true }],
    ["the coach talking", { coach: true }],
    ["an answer on its way", { busy: true }],
    ["words he is typing", { writing: true }],
    ["a refused microphone", { phase: "refused" }],
  ] as [string, Partial<Scene>][])("%s keeps it closed", (_, change) => {
    expect(opensNow({ ...HIS, ...change })).toBe(false);
    const r = room();
    r.mic.begin(false, "q1");
    r.show(change);
    r.pass(60_000);
    expect(r.log).toEqual([]);
  });

  test("something in the way at the last moment stops it, and it opens once that is over", () => {
    const r = room();
    r.mic.begin(false, "q1");
    r.pass(SETTLE_MS - 1);
    r.show({ replaying: true });
    r.pass(5_000);
    expect(r.log).toEqual([]);
    r.show({ replaying: false });
    r.pass(SETTLE_MS);
    expect(r.log).toEqual(["open"]);
  });

  test("a question another device moved on to does not open it", () => {
    const r = room();
    r.mic.begin(false, "q1");
    r.show({}, "q2");
    r.pass(60_000);
    expect(r.log).toEqual([]);
  });

  test("a page one step behind does not take the turn away: it opens once the question is there", () => {
    const r = room({ asking: false });
    r.show({}, null);
    r.mic.begin(false, "q1");
    r.show({}, null);
    r.pass(1_000);
    expect(r.log).toEqual([]);
    r.show({ asking: true }, "q1");
    r.pass(SETTLE_MS);
    expect(r.log).toEqual(["open"]);
    r.show({ phase: "ready" });
    r.mic.begin(false, "q2");
    r.show({}, "q1");
    r.pass(1_000);
    expect(r.log).toEqual(["open"]);
    r.show({}, "q2");
    r.pass(SETTLE_MS);
    expect(r.log).toEqual(["open", "open"]);
  });

  test("turning Speaking on, or coming back from Ask, is his turn again", () => {
    const r = room({ speaking: false });
    r.show({ speaking: true });
    r.pass(SETTLE_MS);
    expect(r.log).toEqual(["open"]);
    r.show({ phase: "ready", ask: true });
    r.show({ ask: false });
    r.pass(SETTLE_MS);
    expect(r.log).toEqual(["open", "open"]);
  });

  test("a tap of his own takes the turn, so it does not open again after it", () => {
    const r = room();
    r.mic.begin(false, "q1");
    r.mic.used();
    r.pass(60_000);
    expect(r.log).toEqual([]);
  });

  test("leaving the app closes one that opened by itself, and not one he opened", () => {
    const r = room();
    r.mic.begin(false, "q1");
    r.pass(SETTLE_MS);
    r.show({ here: false });
    expect(r.log).toEqual(["open", "cancel"]);
    const own = room();
    own.mic.used();
    own.show({ phase: "listening" });
    own.show({ here: false });
    expect(own.log).toEqual([]);
  });

  test("a session paused, or a question answered at the desk, closes the one that opened by itself", () => {
    const paused = room();
    paused.mic.begin(false, "q1");
    paused.pass(SETTLE_MS);
    paused.show({ asking: false });
    expect(paused.log).toEqual(["open", "cancel"]);
    const desk = room();
    desk.mic.begin(false, "q1");
    desk.pass(SETTLE_MS);
    desk.show({}, "q2");
    desk.show({ phase: "ready" });
    desk.pass(60_000);
    expect(desk.log).toEqual(["open", "cancel"]);
  });

  test("Speaking turned on while he records by hand does not open a second one after it", () => {
    const r = room({ speaking: false, phase: "listening" });
    r.show({ speaking: true });
    r.show({ phase: "ready" });
    r.pass(60_000);
    expect(r.log).toEqual([]);
  });

  test("an answer that comes back after he left the page opens nothing", () => {
    const r = room();
    r.mic.drop();
    r.mic.begin(false, "q1");
    r.mic.begin(true, "q1");
    r.pass(60_000);
    expect(r.log).toEqual([]);
  });

  test("the permission prompt covering the app does not close it", () => {
    const r = room();
    r.mic.begin(false, "q1");
    r.pass(SETTLE_MS);
    r.log.length = 0;
    r.show({ phase: "asking" });
    r.show({ here: false });
    r.show({ phase: "listening" });
    r.show({ here: true });
    expect(r.log).toEqual([]);
  });

  test("a phrase heard again shuts the microphone and it comes back once the phrase is over", () => {
    const r = room();
    r.mic.begin(false, "q1");
    r.pass(SETTLE_MS);
    expect(r.mic.hold()).toBe(true);
    r.show({ phase: "ready", replaying: true, coach: true });
    r.pass(30_000);
    expect(r.log).toEqual(["open"]);
    r.show({ replaying: false, coach: false });
    r.pass(SETTLE_MS);
    expect(r.log).toEqual(["open", "open"]);
  });

  test("a phrase heard again does not bring back a microphone for another question", () => {
    const r = room();
    r.mic.begin(false, "q1");
    r.pass(SETTLE_MS);
    r.mic.hold();
    r.show({ phase: "ready", replaying: true, coach: true });
    r.show({}, "q2");
    r.show({ replaying: false, coach: false });
    r.pass(60_000);
    expect(r.log).toEqual(["open"]);
  });

  test("a microphone he opened himself is not taken over by a phrase heard again", () => {
    const r = room();
    r.mic.used();
    r.show({ phase: "listening" });
    expect(r.mic.hold()).toBe(false);
  });

  test("he gets long to think before he starts", () => {
    expect(AUTO_WAIT_MS).toBeGreaterThanOrEqual(30_000);
  });
});
