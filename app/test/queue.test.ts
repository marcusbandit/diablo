import { afterEach, describe, expect, test } from "bun:test";

import { Drafts, type Picked, sendable } from "../src/drafts";
import { memoryDisk, memorySecrets, type Disk } from "../src/engine/disk";
import { Engine, MAIN } from "../src/engine/engine";
import { memoryShelf, picturesOf, trim } from "../src/engine/vault";
import { S } from "../src/strings";
import { FakeHub, until } from "./fakehub";

const hubs: FakeHub[] = [];
const engines: Engine[] = [];

afterEach(async () => {
  await Promise.all(engines.splice(0).map((e) => e.stop()));
  hubs.splice(0).forEach((h) => h.stop());
});

type Phone = { disk: Disk; out: ReturnType<typeof memoryShelf>; seen: ReturnType<typeof memoryShelf>; told: boolean[]; secrets: ReturnType<typeof memorySecrets> };
const phone = (): Phone => ({ disk: memoryDisk(), out: memoryShelf(), seen: memoryShelf(), told: [], secrets: memorySecrets("tok-known") });

function fakeHub(): FakeHub {
  const hub = new FakeHub();
  hubs.push(hub);
  return hub;
}

/** The app opened on this phone: the same disk and files as last time, a new process. */
function open(bases: string[], p: Phone): Engine {
  const e = new Engine({
    disk: p.disk,
    secrets: p.secrets,
    vault: { out: p.out, seen: p.seen },
    later: (waiting) => p.told.push(waiting),
    fetch: (input, init) => fetch(input, init),
    hubs: bases,
    deviceName: "Test phone",
    source: "phone",
    retryMs: 40,
    streamRetryMs: 40,
    pingS: 5,
  });
  engines.push(e);
  return e;
}

async function online(hub: FakeHub, p: Phone): Promise<Engine> {
  const e = open([hub.base], p);
  await e.start();
  await until(() => e.state.link === "online" && hub.streaming === 1);
  return e;
}

async function offline(hub: FakeHub, p: Phone): Promise<Engine> {
  hub.down = true;
  const e = open([hub.base], p);
  await e.start();
  await until(() => e.state.link === "offline");
  return e;
}

const texts = (e: Engine, section = MAIN) => (e.state.conversations[section] ?? []).map((l) => `${l.state}:${l.text}`);
const BOAT = new Uint8Array([137, 80, 0, 255, 10]);

async function boat(e: Engine, text = "Look at this", bytes = BOAT) {
  const local = await e.keep("boat.png", { bytes: async () => bytes });
  await e.send(text, MAIN, undefined, [{ id: "", name: "boat.png", size: bytes.length, media_type: "image/png", local }]);
  return local;
}

describe("a photo that waits", () => {
  test("survives the app being closed, goes once with its text, and its copy goes after", async () => {
    const hub = fakeHub();
    const p = phone();
    const first = await offline(hub, p);
    const local = await boat(first);
    expect(texts(first)).toEqual(["queued:Look at this"]);
    expect(first.kept(null, local)).not.toBeNull();
    await first.stop();

    const second = open([hub.base], p);
    await second.start();
    expect(texts(second)).toEqual(["queued:Look at this"]);
    expect(second.kept(null, local)).not.toBeNull();
    hub.down = false;
    await until(() => texts(second).length === 2);
    expect(texts(second)[0]).toBe("sent:Look at this");
    expect(hub.received).toHaveLength(1);
    expect(hub.received[0].attachments).toEqual(["file-1"]);
    expect(new Uint8Array(hub.files.get("file-1")!.bytes)).toEqual(BOAT);
    await until(() => p.out.data.size === 0);
    expect([...p.seen.data.keys()]).toEqual(["file-1"]);
    expect(second.kept("file-1")).not.toBeNull();
  });

  test("an upload that does not get through holds the text back, and everything after it", async () => {
    const hub = fakeHub();
    const p = phone();
    const e = await online(hub, p);
    hub.uploadFails = [503, 502];
    await boat(e);
    await e.send("and this");
    await until(() => hub.received.length === 2);
    expect(hub.received.map((r) => [r.text, r.attachments?.length ?? 0])).toEqual([["Look at this", 1], ["and this", 0]]);
  });

  test("a file the hub will not take says so, keeps the photo, and leaves with it when removed", async () => {
    const hub = fakeHub();
    const p = phone();
    const e = await online(hub, p);
    hub.uploadFails = [413];
    await boat(e);
    await until(() => texts(e).join() === "failed:Look at this");
    expect(hub.attempts).toEqual([]);
    expect(p.out.data.size).toBe(1);
    const line = e.state.conversations[MAIN][0];
    await e.retry(line.clientId!);
    await until(() => hub.received.length === 1);
    expect(hub.received[0].attachments).toHaveLength(1);

    hub.uploadFails = [413];
    await boat(e, "again");
    await until(() => texts(e).includes("failed:again"));
    await e.discard(e.state.conversations[MAIN].find((l) => l.state === "failed")!.clientId!);
    await until(() => p.out.data.size === 0);
    expect(texts(e)).not.toContain("failed:again");
  });

  test("a copy that is gone is never sent as text alone", async () => {
    const hub = fakeHub();
    const p = phone();
    const e = await offline(hub, p);
    p.out.data.delete(await boat(e));
    hub.down = false;
    await until(() => texts(e).join() === "failed:Look at this");
    expect(e.state.conversations[MAIN][0].error).toBe(S.outbox.fileGone);
    expect(hub.attempts).toEqual([]);
  });

  test("a hub that let the file go gets it again", async () => {
    const hub = fakeHub();
    const p = phone();
    const e = await online(hub, p);
    const local = await e.keep("boat.png", { bytes: async () => BOAT });
    const kept = await e.uploadKept(local, "boat.png", "image/png");
    hub.files.clear();
    await e.send("Look", MAIN, undefined, [{ ...kept, id: "gone", local }]);
    await until(() => hub.received.length === 1);
    expect(hub.files.size).toBe(1);
    expect(new Set(hub.attempts).size).toBe(1);
  });

  test("picked and sent at once, it goes up one time", async () => {
    const hub = fakeHub();
    const e = await online(hub, phone());
    const local = await e.keep("boat.png", { bytes: async () => BOAT });
    const early = e.uploadKept(local, "boat.png", "image/png");
    await e.send("Look", MAIN, undefined, [{ id: "", name: "boat.png", size: 5, media_type: "image/png", local }]);
    await early;
    await until(() => hub.received.length === 1);
    expect(hub.files.size).toBe(1);
  });

  test("taken back while it waits, it never goes and the rest does", async () => {
    const hub = fakeHub();
    const p = phone();
    const e = await offline(hub, p);
    await boat(e);
    await e.send("keep me");
    await e.discard(e.state.conversations[MAIN][0].clientId!);
    expect(texts(e)).toEqual(["queued:keep me"]);
    await until(() => p.out.data.size === 0);
    hub.down = false;
    await until(() => hub.received.length === 1);
    expect(hub.received[0].text).toBe("keep me");
  });
});

describe("sending while a reply runs", () => {
  test("the hub has the next line before the first is answered, in order", async () => {
    const hub = fakeHub();
    const e = await online(hub, phone());
    hub.chatDelayMs = 400;
    await e.send("one");
    await e.send("two");
    await e.send("three");
    await until(() => texts(e).join() === "sent:one,sent:two,sent:three");
    expect(hub.received.map((r) => r.text)).toEqual(["one", "two", "three"]);
    expect(hub.messages.some((m) => m.role === "assistant")).toBe(false);
    await until(() => hub.messages.filter((m) => m.role === "assistant").length === 3);
    await until(() => e.state.sending === null);
  });

  test("a line keeps its key when the hub takes it, so it fills in where it stands", async () => {
    const hub = fakeHub();
    const p = phone();
    const e = await offline(hub, p);
    await e.send("hello");
    const key = e.state.conversations[MAIN][0].key;
    hub.down = false;
    await until(() => texts(e)[0] === "sent:hello");
    expect(e.state.conversations[MAIN][0].key).toBe(key);
  });

  test("a turn that fails after the hub took the line gives it back, photo and all", async () => {
    const hub = fakeHub();
    const p = phone();
    const e = await online(hub, p);
    hub.chatDelayMs = 60;
    hub.chatBreaks = 1;
    await boat(e);
    await until(() => texts(e).join() === "sent:Look at this");
    await until(() => texts(e).join() === "failed:Look at this");
    expect(p.out.data.size).toBe(1);
    await e.retry(e.state.conversations[MAIN][0].clientId!);
    await until(() => texts(e).length === 2);
    expect(texts(e)).toEqual(["sent:Look at this", "sent:Heard: Look at this"]);
  });
});

describe("never twice", () => {
  test("a line whose answer was lost goes again under the same id, and the hub runs it once", async () => {
    const hub = fakeHub();
    const p = phone();
    const first = open([hub.base], p);
    first.setForeground(false);
    await first.start();
    hub.chatDelayMs = 80;
    await first.send("only once");
    void first.deliver();
    await until(() => hub.received.length === 1);
    // The app dies before it hears a word: what is on disk still says the line waits.
    const disk = memoryDisk(Object.fromEntries((p.disk as ReturnType<typeof memoryDisk>).data));
    await first.stop();
    expect(JSON.parse((await disk.read("outbox"))!)).toHaveLength(1);
    const second = open([hub.base], { ...p, disk });
    await second.start();
    await until(() => texts(second).length === 2);
    expect(hub.received.map((r) => r.text)).toEqual(["only once"]);
    expect(new Set(hub.attempts).size).toBe(1);
  });
});

describe("with the app closed", () => {
  async function closed(hub: FakeHub, p: Phone): Promise<Engine> {
    const e = open([hub.base], p);
    e.setForeground(false);
    await e.start();
    return e;
  }

  test("what waits goes without the app coming to the front", async () => {
    const hub = fakeHub();
    const p = phone();
    const first = await offline(hub, p);
    await boat(first);
    await first.send("second");
    expect(p.told).toEqual([true]);
    await first.stop();
    const e = await closed(hub, p);
    expect(await e.deliver()).toBe(false);
    hub.down = false;
    hub.chatDelayMs = 2000;
    const began = Date.now();
    expect(await e.deliver()).toBe(true);
    expect(Date.now() - began).toBeLessThan(1900);
    expect(hub.received.map((r) => [r.text, r.attachments?.length ?? 0])).toEqual([["Look at this", 1], ["second", 0]]);
    expect(hub.streaming).toBe(0);
  });

  test("a hub that no longer knows the phone is not asked again and again", async () => {
    const hub = fakeHub();
    const p = phone();
    const first = await offline(hub, p);
    await first.send("hello");
    await first.stop();
    hub.down = false;
    hub.tokens.clear();
    expect(await (await closed(hub, p)).deliver()).toBe(true);
  });

  test("the phone is told when lines wait and when none do", async () => {
    const hub = fakeHub();
    const p = phone();
    const e = await online(hub, p);
    await e.send("hello");
    await until(() => p.told.length === 2);
    expect(p.told).toEqual([true, false]);
  });
});

describe("what stays on the phone", () => {
  test("the newest pictures are there before he looks, and after a restart with no connection", async () => {
    const hub = fakeHub();
    const p = phone();
    hub.files.set("pic", { id: "pic", name: "cat.jpg", size: 5, media_type: "image/jpeg", bytes: BOAT.buffer as ArrayBuffer });
    hub.say("a cat", MAIN, "user", { attachments: [{ id: "pic", name: "cat.jpg", size: 5, media_type: "image/jpeg" }] });
    const first = await online(hub, p);
    await until(() => first.kept("pic") !== null);
    await first.stop();
    const second = await offline(hub, p);
    expect(texts(second)).toEqual(["sent:a cat"]);
    expect(second.kept("pic")).not.toBeNull();
  });

  test("only so much is kept, the newest of it", async () => {
    const shelf = memoryShelf();
    for (const [i, name] of ["old", "mid", "new"].entries()) {
      await shelf.put(name, { bytes: async () => new Uint8Array(10) });
      shelf.data.get(name)!.at = i;
    }
    await trim(shelf, 20);
    expect([...shelf.data.keys()]).toEqual(["mid", "new"]);
  });

  test("pictures are found in his files and in replies, big ones left out", () => {
    const file = (id: string, size: number, media_type = "image/png") => ({ id, name: id, size, media_type });
    const m = (id: number, meta: Record<string, unknown>) => ({ id, role: "user", text: "", ts: id, meta });
    expect(picturesOf([m(1, { attachments: [file("a", 5), file("doc", 5, "text/plain"), file("huge", 90_000_000)] }), m(2, { objects: [{ kind: "image", file: "b" }] })])).toEqual(["b", "a"]);
  });

  test("unpairing takes everything along", async () => {
    const hub = fakeHub();
    const p = phone();
    hub.say("a secret", MAIN);
    const e = await online(hub, p);
    await boat(e);
    await until(() => p.seen.data.size === 1 && e.state.sending === null);
    hub.uploadFails = [503, 503, 503, 503, 503, 503];
    await boat(e, "not yet");
    let cleared = false;
    e.onForget = () => void (cleared = true);
    await e.unpair();
    expect(texts(e)).toEqual([]);
    expect(p.seen.data.size + p.out.data.size).toBe(0);
    expect(cleared).toBe(true);
    const disk = [...(p.disk as ReturnType<typeof memoryDisk>).data.values()].join();
    expect(disk).not.toContain("secret");
    expect(disk).not.toContain("not yet");
  });

  test("unpaired from the hub's side, the conversation goes and his unsent words stay", async () => {
    const hub = fakeHub();
    const p = phone();
    hub.say("a secret", MAIN);
    const e = await online(hub, p);
    hub.down = true;
    e.kick();
    await until(() => e.state.link === "offline");
    await e.send("still mine");
    hub.tokens.clear();
    hub.down = false;
    await until(() => e.state.link === "refused");
    await until(() => texts(e).join() === "queued:still mine");
    await until(() => !(p.disk as ReturnType<typeof memoryDisk>).data.get(`messages:${MAIN}`)?.includes("secret"));
  });
});

describe("a draft on the phone", () => {
  const picked = (name: string): Picked => ({ name, type: "image/png", size: 5, uri: "x", read: async () => BOAT });
  const drafts = (e: Engine, p: Phone) =>
    new Drafts((n, t, b) => e.upload(n, t, b), { keep: (n, f) => e.keep(n, f), letGo: (l) => e.letGo(l), upload: (l, n, t) => e.uploadKept(l, n, t), uri: (l) => e.kept(null, l), disk: p.disk });

  test("can be sent with no connection, and goes with its photo", async () => {
    const hub = fakeHub();
    const p = phone();
    const e = await offline(hub, p);
    const d = drafts(e, p);
    d.write(MAIN, "Look");
    d.attach(MAIN, [picked("boat.png")]);
    await until(() => sendable(d.get(MAIN)));
    const out = d.take(MAIN)!;
    await e.send(out.text, MAIN, undefined, out.files);
    hub.down = false;
    await until(() => hub.received.length === 1);
    expect(hub.received[0].attachments).toEqual(["file-1"]);
  });

  test("comes back after the app was closed, and a sent one does not", async () => {
    const hub = fakeHub();
    const p = phone();
    const e = await offline(hub, p);
    const d = drafts(e, p);
    d.write(MAIN, "half a thou");
    d.attach(MAIN, [picked("boat.png")]);
    await until(() => sendable(d.get(MAIN)));
    await d.picking(MAIN);
    await until(() => (p.disk as ReturnType<typeof memoryDisk>).data.get("drafts")?.includes("boat.png") ?? false);
    const again = drafts(e, p);
    expect(await again.load()).toHaveLength(1);
    expect(again.get(MAIN).text).toBe("half a thou");
    expect(again.get(MAIN).tiles[0]).toMatchObject({ name: "boat.png", state: "ready" });
    expect(await again.pickedFor()).toBe(MAIN);
    again.take(MAIN);
    await Bun.sleep(5);
    const last = drafts(e, p);
    expect(await last.load()).toEqual([]);
    expect(last.get(MAIN).text).toBe("");
  });

  test("a photo taken out of it leaves no copy", async () => {
    const hub = fakeHub();
    const p = phone();
    const d = drafts(await offline(hub, p), p);
    d.attach(MAIN, [picked("boat.png")]);
    await until(() => sendable(d.get(MAIN)));
    d.remove(MAIN, d.get(MAIN).tiles[0].key);
    await until(() => p.out.data.size === 0);
  });

  test("copies nothing names are swept once they are old", async () => {
    const hub = fakeHub();
    const p = phone();
    const e = await offline(hub, p);
    const [left, named, fresh] = await Promise.all(["a", "b", "c"].map((n) => e.keep(n, { bytes: async () => BOAT })));
    const waits = await boat(e);
    for (const n of [left, named, waits]) p.out.data.get(n)!.at = 0;
    await e.sweep([named]);
    expect([...p.out.data.keys()].sort()).toEqual([named, fresh, waits].sort());
  });
});
