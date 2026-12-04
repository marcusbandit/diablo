import { afterEach, describe, expect, test } from "bun:test";

import { memoryDisk, memorySecrets } from "../src/engine/disk";
import { Engine, MAIN } from "../src/engine/engine";
import type { FactDetail, Reason } from "../src/engine/wire";
import { ago, bandLine, day, OPEN_AT_FIRST, opensInTalk, sections } from "../src/memory";
import { FakeHub, seedMemory, until } from "./fakehub";

const hubs: FakeHub[] = [];
const engines: Engine[] = [];

afterEach(async () => {
  await Promise.all(engines.splice(0).map((e) => e.stop()));
  hubs.splice(0).forEach((h) => h.stop());
});

/** One fact from the engine, failing the test when the hub had none. */
async function opened(e: Engine, id: number): Promise<{ fact: FactDetail; reasons: Reason[] }> {
  const out = await e.fact(id);
  if (!out || out === "gone") throw new Error(`no fact ${id}`);
  return out;
}

async function online(): Promise<{ hub: FakeHub; e: Engine }> {
  const hub = new FakeHub();
  hubs.push(hub);
  seedMemory(hub);
  const e = new Engine({
    disk: memoryDisk(),
    secrets: memorySecrets("tok-known"),
    fetch: (input, init) => fetch(input, init),
    hubs: [hub.base],
    deviceName: "Test phone",
    source: "phone",
    pollMs: 60_000,
    retryMs: 40,
    streamRetryMs: 40,
    pingS: 5,
    speakMs: 60,
  });
  engines.push(e);
  await e.start();
  await until(() => e.state.link === "online" && hub.streaming > 0);
  return { hub, e };
}

describe("how long ago and which day", () => {
  const now = Date.UTC(2026, 10, 29, 12) / 1000;
  test("the list says it in the fewest letters", () => {
    expect(ago(now - 3600, now)).toBe("today");
    expect(ago(now - 3 * 86400, now)).toBe("3 d");
    expect(ago(now - 15 * 86400, now)).toBe("2 w");
    expect(ago(now - 70 * 86400, now)).toBe("2 mo");
    expect(ago(now - 800 * 86400, now)).toBe("2 y");
    expect(ago(now + 50, now)).toBe("today");
  });
  test("a day carries its year only when it is not this one", () => {
    expect(day(Date.UTC(2026, 10, 4, 12) / 1000, now)).toBe("4 Nov");
    expect(day(Date.UTC(2025, 0, 9, 12) / 1000, now)).toBe("9 Jan 2025");
  });
});

describe("his memory", () => {
  test("comes grouped by the hub, and a search runs there", async () => {
    const { hub, e } = await online();
    const page = await e.memory();
    expect(page?.groups.map((g) => g.stage)).toEqual(["mentioned", "learned", "confirmed", "let_go"]);
    expect(page?.total).toBe(8);
    expect(e.memoryShown).toBe(page);
    const found = await e.memory("tea");
    expect(found?.groups.flatMap((g) => g.facts.map((f) => f.id))).toEqual([5]);
    expect(e.memoryShown).toBe(page);
    const shown = sections(page!.groups, OPEN_AT_FIRST, false);
    expect(shown.map((x) => [x.group.stage, x.data.length])).toEqual([["mentioned", 3], ["learned", 2], ["confirmed", 3], ["let_go", 0]]);
    expect(sections(page!.groups, OPEN_AT_FIRST, true).at(-1)?.data.length).toBe(2);
    hub.facts = [];
    expect(sections((await e.memory())!.groups, OPEN_AT_FIRST, false)).toEqual([]);
  });

  test("one memory says where it came from, and changes reach the hub", async () => {
    const { hub, e } = await online();
    const walk = await opened(e, 4);
    expect(walk.fact.sources.map((s) => s.text)).toEqual(["Back from the walk with the dog", "I walk the example dog before work, every morning"]);
    expect(walk.fact.sources.every(opensInTalk)).toBe(true);
    expect(walk.reasons.map((r) => r.id)).toEqual(["stale", "contradicted"]);
    expect(bandLine(walk.fact)).toBe("Learned · Heard 2 times");
    expect((await opened(e, 5)).fact.replaces).toEqual([{ id: 9, text: "Marcus drinks his coffee black" }]);
    expect(await e.fact(4242)).toBe("gone");

    const tick = e.state.memoryTick;
    const edited = await e.changeFact(1, { edit: "Marcus reads the app unfolded at his desk" });
    expect("error" in edited ? edited.error : edited.stage).toBe("confirmed");
    expect(e.state.memoryTick).toBeGreaterThan(tick);
    const gone = await e.changeFact(2, { forget: "stale" });
    expect("error" in gone ? gone.error : [gone.stage, gone.reason_label]).toEqual(["let_go", "No longer true"]);
    const back = await e.changeFact(2, { restore: true });
    expect("error" in back ? back.error : back.stage).toBe("mentioned");
    const right = await e.changeFact(3, { confirm: true });
    expect("error" in right ? right.error : right.stage).toBe("confirmed");
    const bad = await e.changeFact(42, { confirm: true });
    expect(bad).toEqual({ error: "no such fact" });
    expect(hub.facts.find((f) => f.id === 1)?.text).toBe("Marcus reads the app unfolded at his desk");
    expect((await e.exportMemory())?.markdown.startsWith("# What Diablo knows")).toBe(true);
  });

  test("a change made elsewhere moves the tick", async () => {
    const { hub, e } = await online();
    const tick = e.state.memoryTick;
    hub.push({ kind: "learned", what: "skill", change: "created", label: "x" });
    hub.push({ kind: "learned", what: "fact", change: "created", label: "y", id: 11 });
    await until(() => e.state.memoryTick === tick + 1);
    hub.push({ kind: "memory", change: "let_go", id: 2 });
    await until(() => e.state.memoryTick === tick + 2);
  });

  test("Talk fetches back until the line a memory came from is held", async () => {
    const { e } = await online();
    await until(() => (e.state.conversations[MAIN]?.length ?? 0) >= 200);
    const first = (await opened(e, 4)).fact.sources.at(-1)!;
    expect(e.state.conversations[MAIN]?.some((l) => l.id === first.id)).toBe(false);
    expect(await e.reach(MAIN, first.id)).toBe(true);
    expect(e.state.conversations[MAIN]?.some((l) => l.id === first.id)).toBe(true);
    expect(await e.reach(MAIN, 999_999)).toBe(false);
    expect(await e.reach(MAIN, -5)).toBe(false);
  });
});
