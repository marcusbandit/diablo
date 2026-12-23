import { afterEach, describe, expect, test } from "bun:test";

import { memoryDisk, memorySecrets, type Disk } from "../src/engine/disk";
import { Engine, MAIN } from "../src/engine/engine";
import { Kept } from "../src/engine/kept";
import { KEEP, Store } from "../src/engine/store";
import type { Message } from "../src/engine/wire";
import { FakeHub, section, seed, until } from "./fakehub";

const line = (id: number, more: Partial<Message> = {}): Message => ({ id, role: id % 2 ? "user" : "assistant", text: `Line ${id}`, ts: id, meta: {}, ...more }) as Message;
const lines = (from: number, to: number) => Array.from({ length: to - from + 1 }, (_, i) => line(from + i));

function counting(disk: Disk) {
  const wrote: Record<string, number> = {};
  const read: string[] = [];
  return {
    wrote,
    read,
    disk: {
      read: (key: string) => (read.push(key), disk.read(key)),
      write: (key: string, text: string) => ((wrote[key] = (wrote[key] ?? 0) + 1), disk.write(key, text)),
      remove: (key: string) => disk.remove(key),
    } as Disk,
  };
}

describe("a long conversation on disk", () => {
  const old = (n: number) => memoryDisk({ sections: JSON.stringify([section(MAIN, "Diablo", 0)]), [`messages:${MAIN}`]: JSON.stringify(lines(1, n)) });

  test("what an older version kept is all still there, and the next start reads a short tail first", async () => {
    const disk = old(400);
    const store = await Store.open(disk);
    expect(store.messages(MAIN)).toHaveLength(400);
    await store.save();
    const again = await Store.open(disk);
    expect(again.messages(MAIN).length).toBeLessThan(60);
    expect(again.messages(MAIN).at(-1)?.id).toBe(400);
    await again.rest();
    expect(again.messages(MAIN).map((m) => m.id)).toEqual(lines(1, 400).map((m) => m.id));
  });

  test("a new message writes the tail and leaves the rest alone", async () => {
    const disk = old(400);
    await (await Store.open(disk)).save();
    const spy = counting(disk);
    const store = await Store.open(spy.disk);
    store.addMessages(MAIN, [line(401)]);
    await store.save();
    expect(spy.wrote[`recent:${MAIN}`]).toBe(1);
    expect(spy.wrote[`messages:${MAIN}`]).toBeUndefined();
  });

  test("the tail rolls into the rest and nothing is lost or doubled over many saves", async () => {
    const disk = old(100);
    let store = await Store.open(disk);
    for (let id = 101; id <= 900; id += 37) {
      store.addMessages(MAIN, lines(id, id + 36));
      await store.save();
      if (id % 2) store = await Store.open(disk);
    }
    const last = await Store.open(disk);
    await last.rest();
    const ids = last.messages(MAIN).map((m) => m.id);
    expect(ids).toEqual([...new Set(ids)].sort((a, b) => a - b));
    expect(ids.at(-1)).toBe(store.messages(MAIN).at(-1)?.id);
    expect(ids.length).toBeGreaterThanOrEqual(KEEP - 1);
  });

  test("a save on its way when the hub is forgotten writes nothing of it back", async () => {
    const disk = memoryDisk({ sections: JSON.stringify([section(MAIN, "Diablo", 0)]) });
    let free = () => undefined as void;
    const slow = new Promise<void>((resolve) => (free = resolve));
    let held = false;
    const store = await Store.open({
      ...disk,
      write: async (key, text) => {
        const first = key.startsWith("messages:") && !held;
        if (first) {
          held = true;
          await disk.write(key, text);
          await slow;
        } else await disk.write(key, text);
      },
    });
    store.addMessages(MAIN, lines(1, 400));
    const saving = store.save();
    await until(() => held);
    store.forgetHub();
    await store.save();
    free();
    await saving;
    expect([...disk.data.values()].join()).not.toContain("Line 4");
  });

  test("forgetting the hub leaves nothing to read back", async () => {
    const disk = old(400);
    await (await Store.open(disk)).save();
    const store = await Store.open(disk);
    const rest = store.rest();
    store.forgetHub();
    await store.save();
    await rest;
    store.setSections([section(MAIN, "Diablo", 0)]);
    await store.save();
    const again = await Store.open(disk);
    await again.rest();
    expect(again.messages(MAIN)).toEqual([]);
  });
});

describe("the outbox on disk", () => {
  test("a save on its way never puts an older outbox over a newer one", async () => {
    const disk = memoryDisk({ sections: JSON.stringify([section(MAIN, "Diablo", 0)]) });
    let free = () => undefined as void;
    const slow = new Promise<void>((resolve) => (free = resolve));
    let held = false;
    const store = await Store.open({
      ...disk,
      write: async (key, text) => {
        if (key.startsWith("messages:")) {
          held = true;
          await slow;
        }
        await disk.write(key, text);
      },
    });
    store.queue(MAIN, "First", "c-1");
    store.addMessages(MAIN, lines(1, 400));
    const saving = store.save();
    await until(() => held);
    await store.enqueue(MAIN, "Second", "c-2");
    free();
    await saving;
    const again = await Store.open(disk);
    expect(again.outbox.map((l) => l.text)).toEqual(["First", "Second"]);
  });

  test("a line the hub took is saved as taken", async () => {
    const disk = memoryDisk({ sections: JSON.stringify([section(MAIN, "Diablo", 0)]) });
    const store = await Store.open(disk);
    await store.enqueue(MAIN, "First", "c-1");
    store.addMessages(MAIN, [line(1, { meta: { client_id: "c-1" } })]);
    await store.save();
    const again = await Store.open(disk);
    expect([again.outbox.length, again.handed.length]).toEqual([0, 1]);
  });
});

describe("what a room showed last", () => {
  test("comes back on the next start, and the same answer again is the same object", async () => {
    const disk = memoryDisk();
    const kept = new Kept(disk);
    const first = kept.put("reminders", [{ id: 1 }]);
    expect(kept.put("reminders", [{ id: 1 }])).toBe(first);
    await kept.save();
    const next = new Kept(disk);
    await next.open();
    expect(next.get("reminders")).toEqual([{ id: 1 }]);
  });

  test("keeps a bounded number and forgets the oldest on disk too", async () => {
    const disk = memoryDisk();
    const kept = new Kept(disk);
    for (let i = 0; i < 60; i++) kept.put(`k${i}`, { i });
    await kept.save();
    const next = new Kept(disk);
    await next.open();
    expect(next.get("k0")).toBeNull();
    expect(next.get("k59")).toEqual({ i: 59 });
    expect(await disk.read("kept:k0")).toBeNull();
  });

  test("an answer too big to keep takes the older one off the disk", async () => {
    const disk = memoryDisk();
    const kept = new Kept(disk);
    kept.put("usage:90", { of: "last week" });
    kept.put("trip", { to: "Sometown" });
    await kept.save();
    const big = { of: "x".repeat(600_001) };
    kept.put("usage:90", big);
    await kept.save();
    expect(kept.get("usage:90")).toBe(big);
    expect(await disk.read("kept:usage:90")).toBeNull();
    const next = new Kept(disk);
    await next.open();
    expect(next.get("usage:90")).toBeNull();
    expect(next.get("trip")).toEqual({ to: "Sometown" });
    kept.put("usage:90", { of: "today" });
    await kept.save();
    expect(await disk.read("kept:usage:90")).toBe(JSON.stringify({ of: "today" }));
  });

  test("an answer that came before the disk was read wins", async () => {
    const disk = memoryDisk();
    const old = new Kept(disk);
    old.put("reminders", ["old"]);
    await old.save();
    const kept = new Kept(disk);
    const opening = kept.open();
    kept.put("reminders", ["new"]);
    await opening;
    expect(kept.get("reminders")).toEqual(["new"]);
  });
});

describe("the engine and its rooms", () => {
  const hubs: FakeHub[] = [];
  const engines: Engine[] = [];
  afterEach(async () => {
    await Promise.all(engines.splice(0).map((e) => e.stop()));
    hubs.splice(0).forEach((h) => h.stop());
  });
  const start = async (hub: FakeHub, disk: Disk) => {
    const e = new Engine({ disk, secrets: memorySecrets("tok-known"), fetch: (i, o) => fetch(i, o), hubs: [hub.base], deviceName: "Test phone", source: "phone", retryMs: 40, streamRetryMs: 40, speakMs: 60 });
    engines.push(e);
    await e.start();
    return e;
  };

  test("a room has its last answer with no hub, and unpairing takes it away", async () => {
    const hub = new FakeHub();
    hubs.push(hub);
    seed(hub);
    const disk = memoryDisk();
    const e = await start(hub, disk);
    await until(() => e.state.link === "online");
    const list = await e.reminders();
    expect(list?.length).toBeGreaterThan(0);
    await e.stop();
    hub.down = true;
    const off = await start(hub, disk);
    await until(() => off.state.link === "offline" && off.rooms.get("reminders") != null);
    expect(await off.reminders()).toBeNull();
    expect(off.rooms.get("reminders")).toEqual(list as never);
    await off.unpair();
    expect(off.rooms.get("reminders")).toBeNull();
    expect(await disk.read("kept:reminders")).toBeNull();
  });
});
