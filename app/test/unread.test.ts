import { afterEach, describe, expect, test } from "bun:test";

import { memoryDisk, memorySecrets, type Disk } from "../src/engine/disk";
import { Engine, MAIN, type Look } from "../src/engine/engine";
import { arrived, elsewhere, hidden, left, reach, said, seenTo, startAt, type Arrival, type Mark } from "../src/engine/unread";
import { FakeHub, until } from "./fakehub";

const their = (id: number, seen = false, open = false): Arrival => ({ id, from: "theirs", seen, open });
const own = (id: number): Arrival => ({ id, from: "own", seen: false, open: false });
const sent = (id: number): Arrival => ({ id, from: "other", seen: false, open: false });

describe("the read position", () => {
  const base = startAt(10);

  test("the line goes above the first message he missed and stays there", () => {
    const m = arrived(base, [their(12), their(11)]);
    expect(m).toMatchObject({ read: 10, last: 12, line: 11 });
    expect(arrived(m, [their(13)]).line).toBe(11);
  });

  test("a message he watched arrive makes no line", () => {
    expect(arrived(base, [their(11, true, true)])).toMatchObject({ read: 11, line: null });
  });

  test("reading it all keeps the line, and leaving then clears it", () => {
    const read = seenTo(arrived(base, [their(11), their(12)]), 12);
    expect(read).toMatchObject({ read: 12, line: 11, share: true });
    expect(left(read).line).toBeNull();
  });

  test("leaving with something unread keeps the line", () => {
    const m = arrived(base, [their(11)]);
    expect(left(m)).toBe(m);
    expect(hidden(m)).toBe(m);
  });

  test("away with everything read, the next message takes the line over", () => {
    const m = hidden(seenTo(arrived(base, [their(11)]), 11));
    expect(m).toMatchObject({ line: 11, stale: true });
    expect(arrived(m, [their(14), their(15)])).toMatchObject({ line: 14, stale: false });
  });

  test("scrolled up in the open chat, a live message places the line but never moves one", () => {
    expect(arrived(base, [their(11, false, true)]).line).toBe(11);
    const reading = seenTo(arrived(base, [their(11)]), 11);
    expect(arrived(reading, [their(12, false, true)])).toMatchObject({ line: 11, last: 12, read: 11 });
  });

  test("his own message never makes a line, and clears the one there is", () => {
    expect(arrived(base, [own(11)]).line).toBeNull();
    expect(said(arrived(base, [their(11)]))).toMatchObject({ read: 11, line: null });
    expect(arrived(base, [their(11), own(12), their(13)])).toMatchObject({ read: 12, line: 13 });
  });

  test("a line written offline and delivered later leaves what came meanwhile unread", () => {
    expect(arrived(base, [their(11), sent(12), their(13)])).toMatchObject({ read: 10, line: 11, last: 13 });
    expect(arrived(arrived(base, [sent(12), their(13)]), [their(11)])).toMatchObject({ read: 10, line: 11 });
    expect(arrived(base, [sent(11)]).line).toBeNull();
  });

  test("older history never counts as unread", () => {
    expect(arrived(base, [their(3), own(4)])).toBe(base);
  });

  test("reading on another device clears the line here, its own echo does not", () => {
    const m = arrived(base, [their(11), their(12)]);
    expect(elsewhere(m, 12, [11, 12])).toMatchObject({ read: 12, line: null });
    expect(elsewhere(m, 11, [11, 12])).toMatchObject({ read: 11, line: 12 });
    const read = seenTo(m, 12);
    expect(elsewhere(read, 12, [11, 12])).toBe(read);
  });

  test("a message the filter hides is not read", () => {
    const lines = [
      { id: 11, theirs: true, shown: true },
      { id: 12, theirs: true, shown: false },
      { id: 13, theirs: true, shown: true },
    ];
    expect(reach(base, lines)).toBe(11);
    expect(reach(base, lines.map((l) => ({ ...l, shown: true })))).toBe(13);
  });
});

const hubs: FakeHub[] = [];
const engines: Engine[] = [];
afterEach(async () => {
  await Promise.all(engines.splice(0).map((e) => e.stop()));
  hubs.splice(0).forEach((h) => h.stop());
});

function fakeHub(): FakeHub {
  const hub = new FakeHub();
  hub.say("Good morning, sir.");
  hubs.push(hub);
  return hub;
}

async function open(hub: FakeHub, disk: Disk = memoryDisk(), look: Partial<Look> | null = {}): Promise<Engine> {
  const e = new Engine({ disk, secrets: memorySecrets("tok-known"), fetch: (i, init) => fetch(i, init), hubs: [hub.base], deviceName: "Test phone", source: "phone", retryMs: 30, streamRetryMs: 30, leaveMs: 20, shareMs: 5 });
  engines.push(e);
  if (look) e.look("pane", { ...facing, ...look });
  await e.start();
  await until(() => e.state.link === "online" && hub.streaming > 0);
  return e;
}

const facing: Look = { section: MAIN, seeing: true, atEnd: true, who: null };
const line = (e: Engine) => e.state.unread[MAIN] ?? null;
const size = (e: Engine) => e.state.conversations[MAIN]?.length ?? 0;
const mark = (e: Engine) => (e as unknown as { store: { marks: Record<string, Mark> } }).store.marks[MAIN];

function say(hub: FakeHub, text: string, role = "assistant", meta: Record<string, unknown> = {}) {
  const m = hub.say(text, MAIN, role, meta);
  hub.push({ kind: "message", section: MAIN, id: m.id });
  return m;
}

describe("the New line in the app", () => {
  test("a first launch marks nothing", async () => {
    const e = await open(fakeHub());
    expect(line(e)).toBeNull();
  });

  test("a message that came while the app was away gets the line, and it outlives a kill", async () => {
    const hub = fakeHub();
    const disk = memoryDisk();
    const first = await open(hub, disk);
    first.setForeground(false);
    await first.stop();
    const missed = hub.say("The parcel is here.");
    hub.say("It is by the door.");

    const second = await open(hub, disk);
    expect(line(second)).toBe(missed.id);
    await until(() => hub.reads[MAIN] === missed.id + 1);
    expect(line(second)).toBe(missed.id);
    await second.stop();

    const third = await open(hub, disk);
    expect(line(third)).toBe(missed.id);
  });

  test("watched live at the end there is no line, scrolled up there is", async () => {
    const hub = fakeHub();
    const e = await open(hub);
    say(hub, "Here already.");
    await until(() => size(e) === 2);
    expect(line(e)).toBeNull();
    e.look("pane", { ...facing, atEnd: false });
    const below = say(hub, "And one below.");
    await until(() => size(e) === 3);
    expect(line(e)).toBe(below.id);
    e.look("pane", facing);
    expect(mark(e)).toMatchObject({ read: below.id, line: below.id });
  });

  test("another section open counts as not looking, and leaving clears a line he has read", async () => {
    const hub = fakeHub();
    const e = await open(hub, memoryDisk(), { section: "workout" });
    const missed = say(hub, "While you were training.");
    await until(() => line(e) === missed.id);
    e.look("pane", facing);
    expect(line(e)).toBe(missed.id);
    e.look("pane", null);
    await until(() => line(e) === null);
  });

  test("a fold that swaps the pane keeps the line", async () => {
    const hub = fakeHub();
    const e = await open(hub, memoryDisk(), null);
    const missed = say(hub, "Before the fold.");
    await until(() => line(e) === missed.id);
    e.look("phone", facing);
    e.look("phone", null);
    e.look("split", facing);
    await new Promise((r) => setTimeout(r, 60));
    expect(line(e)).toBe(missed.id);
  });

  test("a covered chat is not being looked at", async () => {
    const hub = fakeHub();
    const e = await open(hub, memoryDisk(), { seeing: false });
    const missed = say(hub, "Behind the drawer.");
    await until(() => line(e) === missed.id);
    expect(mark(e).read).toBeLessThan(missed.id);
  });

  test("his own message clears it", async () => {
    const hub = fakeHub();
    const e = await open(hub, memoryDisk(), null);
    say(hub, "Still there, sir?");
    await until(() => line(e) !== null);
    e.look("pane", facing);
    await e.send("Yes");
    expect(line(e)).toBeNull();
  });

  test("a scheduled prompt is not his message, so it reads nothing", async () => {
    const h = fakeHub();
    const e = await open(h, memoryDisk(), null);
    const missed = say(h, "The example page changed, sir.");
    await until(() => line(e) === missed.id);
    const prompt = h.say("Check the example page", MAIN, "user", { client_id: "scheduled-1" });
    prompt.source = "schedule";
    h.push({ kind: "message", section: MAIN, id: prompt.id });
    await until(() => e.state.conversations[MAIN].some((l) => l.id === prompt.id));
    expect(line(e)).toBe(missed.id);
    expect(h.reads[MAIN] ?? 0).toBeLessThan(missed.id);
  });

  test("a position the hub could not take in full is sent again", async () => {
    const h = fakeHub();
    const e = await open(h);
    const asked: number[] = [];
    h.read = (_section: string, id: number) => {
      asked.push(id);
      return asked.length < 2 ? id - 1 : id;
    };
    const m = say(h, "Dinner is at eight, sir.");
    await until(() => asked.length === 1);
    e.kick();
    await until(() => asked.length === 2);
    expect(asked).toEqual([m.id, m.id]);
  });

  test("a line sent from the outbox later does not read what came meanwhile", async () => {
    const hub = fakeHub();
    const e = await open(hub, memoryDisk(), null);
    hub.down = true;
    hub.closeStreams();
    await until(() => e.state.link === "offline");
    await e.send("Written offline");
    const missed = hub.say("Sent while you were offline.");
    hub.down = false;
    await until(() => hub.received.length === 1 && size(e) === 4);
    expect(line(e)).toBe(missed.id);
  });

  test("reading on one device clears it on the other", async () => {
    const hub = fakeHub();
    const phone = await open(hub, memoryDisk(), null);
    const desk = await open(hub);
    const missed = say(hub, "For both of you.");
    await until(() => hub.reads[MAIN] === missed.id);
    await until(() => size(phone) === 2 && line(phone) === null);
    expect(line(desk)).toBeNull();
    expect(mark(phone).read).toBe(missed.id);
  });

  test("a window nobody has in focus keeps what it read to itself", async () => {
    const hub = fakeHub();
    const desk = await open(hub);
    desk.setAttended(false);
    const missed = say(hub, "On an empty desk.");
    await until(() => size(desk) === 2);
    await new Promise((r) => setTimeout(r, 40));
    expect(hub.reads[MAIN]).toBeUndefined();
    desk.setAttended(true);
    await until(() => hub.reads[MAIN] === missed.id);
  });

  test("a new device starts from what the others have read", async () => {
    const hub = fakeHub();
    hub.reads[MAIN] = 1;
    const missed = hub.say("Not read anywhere yet.");
    expect(line(await open(hub, memoryDisk(), null))).toBe(missed.id);
  });

  test("a hub from before read positions still gives a line on this device", async () => {
    const hub = fakeHub();
    hub.readsMissing = true;
    const e = await open(hub, memoryDisk(), null);
    const missed = say(hub, "An older hub.");
    await until(() => line(e) === missed.id);
    expect(e.state.link).toBe("online");
  });

  test("a message the filter hides stays unread", async () => {
    const hub = fakeHub();
    const e = await open(hub, memoryDisk(), { who: "milim" });
    const missed = say(hub, "From Diablo.", "assistant", { persona: "diablo" });
    say(hub, "From Milim.", "assistant", { persona: "milim" });
    await until(() => size(e) === 3);
    expect(line(e)).toBe(missed.id);
    e.look("pane", facing);
    expect(mark(e).read).toBe(missed.id + 1);
  });
});
