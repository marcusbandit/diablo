import { afterEach, describe, expect, test } from "bun:test";

import { memoryDisk, memorySecrets } from "../src/engine/disk";
import { Engine } from "../src/engine/engine";
import { cause, emptyWatch, KEPT_OUTAGES, loaded, missed, reached, readWatch, restarting, size, span } from "../src/engine/hubload";
import { mood } from "../src/mood";
import { FakeHub, loadSnapshot, until } from "./fakehub";

const MIN = 60_000;

describe("why the hub is away", () => {
  test("nothing known says unknown, and an answering hub has no cause", () => {
    expect(cause(emptyWatch(), 0)).toBeNull();
    expect(cause(missed(emptyWatch(), 1000), 2000)).toBe("unknown");
  });

  test("the last snapshot's level explains an outage that started soon after it", () => {
    let w = loaded(emptyWatch(), loadSnapshot("overloaded"), 0);
    w = missed(w, 2 * MIN);
    expect(cause(w, 6 * MIN)).toBe("overloaded");
    expect(cause(missed(loaded(emptyWatch(), loadSnapshot("busy"), 0), MIN), 2 * MIN)).toBe("busy");
    expect(cause(missed(loaded(emptyWatch(), loadSnapshot("calm"), 0), MIN), 2 * MIN)).toBe("calm");
  });

  test("a snapshot long before the outage says nothing", () => {
    const w = missed(loaded(emptyWatch(), loadSnapshot("overloaded"), 0), 30 * MIN);
    expect(cause(w, 31 * MIN)).toBe("unknown");
  });

  test("a restart the hub announced explains the next couple of minutes only", () => {
    let w = loaded(emptyWatch(), loadSnapshot("calm"), 0);
    w = restarting(w, "merged on main: a fix", MIN);
    w = missed(w, MIN + 3000);
    expect(cause(w, MIN + 20_000)).toBe("restarting");
    expect(cause(w, 5 * MIN)).toBe("calm");
  });

  test("outages open and close, newest kept, and survive a reload", () => {
    let w = emptyWatch();
    for (let i = 0; i < KEPT_OUTAGES + 3; i++) {
      w = missed(w, i * 10 * MIN);
      w = missed(w, i * 10 * MIN + 5000);
      w = reached(w, i * 10 * MIN + 15_000);
    }
    expect(w.outages.length).toBe(KEPT_OUTAGES);
    expect(w.outages.at(-1)).toEqual({ from: (KEPT_OUTAGES + 2) * 10 * MIN, to: (KEPT_OUTAGES + 2) * 10 * MIN + 15_000 });
    expect(w.downSince).toBeNull();
    expect(readWatch(JSON.stringify(w))).toEqual(w);
    expect(readWatch("not json")).toEqual(emptyWatch());
  });

  test("an outage nobody watched ends at the last look, not hours later", () => {
    let w = missed(emptyWatch(), 0);
    w = missed(w, 15_000);
    w = reached(w, 8 * 60 * MIN);
    expect(w.outages).toEqual([{ from: 0, to: 15_000 }]);
    w = missed(w, 9 * 60 * MIN);
    w = missed(w, 17 * 60 * MIN);
    expect(w.outages.at(-2)).toEqual({ from: 9 * 60 * MIN, to: 9 * 60 * MIN });
    expect(w.outages.at(-1)).toEqual({ from: 17 * 60 * MIN, to: null });
    expect(w.downSince).toBe(17 * 60 * MIN);
  });

  test("spans and sizes read short", () => {
    expect(span(40_000)).toBe("40 s");
    expect(span(4 * MIN)).toBe("4 min");
    expect(span(130 * MIN)).toBe("2 h");
    expect(size(640)).toBe("640 MB");
    expect(size(2200)).toBe("2.1 GB");
  });

  test("the den's headline says why", () => {
    expect(mood("resting", 0, "offline", "overloaded").headline).toBe("The hub is overloaded. Back soon.");
    expect(mood("resting", 0, "offline", "restarting").headline).toBe("Restarting, sir. Back in a moment.");
    expect(mood("resting", 0, "offline").headline).toBe("I can't reach the hub, sir.");
    expect(mood("resting", 1, "offline", "overloaded").headline).toBe("One thing needs you, sir.");
  });
});

describe("the engine keeps the hub watch", () => {
  const hubs: FakeHub[] = [];
  const engines: Engine[] = [];
  afterEach(async () => {
    await Promise.all(engines.splice(0).map((e) => e.stop()));
    hubs.splice(0).forEach((h) => h.stop());
  });

  function start(disk = memoryDisk()) {
    const hub = new FakeHub();
    hubs.push(hub);
    const e = new Engine({ disk, secrets: memorySecrets("tok-known"), fetch: (i, init) => fetch(i, init), hubs: [hub.base], deviceName: "Test phone", source: "phone", pollMs: 60_000, retryMs: 40, streamRetryMs: 40, pingS: 5 });
    engines.push(e);
    return { hub, e, disk };
  }

  test("it reads the load on connect, keeps it on disk, and names an outage from it", async () => {
    const { hub, e, disk } = start();
    hub.load = loadSnapshot("overloaded");
    await e.start();
    await until(() => e.state.hubWatch.snapshot?.level === "overloaded");
    expect(hub.loadAsked).toBe(1);
    expect(JSON.parse(disk.data.get("hubwatch")!).snapshot.level).toBe("overloaded");
    hub.down = true;
    hub.closeStreams();
    await until(() => e.state.link === "offline");
    expect(e.state.hubWatch.downSince).not.toBeNull();
    expect(cause(e.state.hubWatch, Date.now())).toBe("overloaded");
    hub.down = false;
    hub.load = loadSnapshot("calm");
    await until(() => e.state.link === "online" && e.state.hubWatch.snapshot?.level === "calm");
    expect(hub.loadAsked).toBe(2);
    expect(e.state.hubWatch.outages.length).toBe(1);
    expect(e.state.hubWatch.outages[0].to).not.toBeNull();
  });

  test("a restart the hub announces on the stream is remembered", async () => {
    const { hub, e } = start();
    await e.start();
    await until(() => e.state.link === "online" && hub.streaming > 0);
    hub.push({ kind: "restarting", reason: "merged on main: a fix", at: Date.now() / 1000, back_s: 15 });
    await until(() => e.state.hubWatch.restarting != null);
    hub.down = true;
    hub.closeStreams();
    await until(() => e.state.link === "offline");
    expect(cause(e.state.hubWatch, Date.now())).toBe("restarting");
  });
});
