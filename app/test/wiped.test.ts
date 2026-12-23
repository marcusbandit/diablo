import { afterEach, describe, expect, test } from "bun:test";

import { type Disk, memoryDisk, memorySecrets } from "../src/engine/disk";
import { Engine, MAIN } from "../src/engine/engine";
import { CODE, FakeHub, question, section, task, until } from "./fakehub";

const hubs: FakeHub[] = [];
const engines: Engine[] = [];

afterEach(async () => {
  await Promise.all(engines.splice(0).map((e) => e.stop()));
  hubs.splice(0).forEach((h) => h.stop());
});

type Hold = { asked: boolean; free: () => void };

function late() {
  const holds: { base: string; path: string; hold: Hold; gate: Promise<void> }[] = [];
  return {
    hold(hub: FakeHub, path: string): Hold {
      let free = () => undefined as void;
      const gate = new Promise<void>((resolve) => (free = resolve));
      const hold: Hold = { asked: false, free };
      holds.push({ base: hub.base, path, hold, gate });
      return hold;
    },
    fetch: async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
      const url = String(input);
      const at = holds.findIndex((h) => url.startsWith(h.base) && new URL(url).pathname.startsWith(h.path));
      if (at < 0) return fetch(input, init);
      const [{ hold, gate }] = holds.splice(at, 1);
      const answer = await fetch(input, init);
      const text = await answer.text();
      hold.asked = true;
      await gate;
      return new Response(text, { status: answer.status });
    },
  };
}

function fakeHub(...said: string[]): FakeHub {
  const hub = new FakeHub();
  hubs.push(hub);
  for (const text of said) hub.say(text);
  return hub;
}

async function online(hub: FakeHub, net: ReturnType<typeof late>, disk: Disk = memoryDisk()): Promise<Engine> {
  const e = new Engine({ disk, secrets: memorySecrets("tok-known"), fetch: net.fetch, hubs: [], learnHubs: true, deviceName: "Test phone", source: "phone", retryMs: 40, streamRetryMs: 40, pingS: 5, speakMs: 60 });
  engines.push(e);
  await e.start();
  await until(() => e.state.link === "online" && hub.streaming === 1);
  return e;
}

const at = (hub: FakeHub) => memoryDisk({ meta: JSON.stringify({ device: { id: 1, name: "Test phone", hub: hub.base }, hubs: [hub.base] }) });

async function move(e: Engine, to: FakeHub): Promise<void> {
  await e.pairFrom(`diablo-next://pair?host=${encodeURIComponent(to.base)}&code=${CODE}`);
  await e.confirmHost(true);
}

const settle = () => Bun.sleep(30);
const said = (e: Engine) => Object.values(e.state.conversations).flat().map((l) => l.text);
const everything = (disk: Disk & { data: Map<string, string> }) => [...disk.data.values()].join("\n");

describe("an answer that lands after the app left its hub", () => {
  test("a trip, a day of meals and a day of training are not kept once he unpaired", async () => {
    const hub = fakeHub();
    hub.trip = { flight: { number: "XX 100" }, leg: 0 } as never;
    const net = late();
    const disk = at(hub);
    const e = await online(hub, net, disk);
    const holds = ["/v1/flights/next", "/v1/meals", "/v1/workout"].map((path) => net.hold(hub, path));
    const trip = e.nextTrip();
    const meals = e.mealDays("2026-01-01", "2026-01-01");
    const sets = e.workoutDays("2026-01-01", "2026-01-07");
    await until(() => holds.every((h) => h.asked));
    await e.unpair();
    holds.forEach((h) => h.free());
    expect(await trip).toBeUndefined();
    expect(await meals).toBeNull();
    expect(await sets).toBeNull();
    expect(e.rooms.get("trip")).toBeNull();
    await e.stop();
    expect(everything(disk)).not.toContain("XX 100");
  });

  test("the first hub's reminders never show under the second", async () => {
    const one = fakeHub();
    one.reminders = [{ id: 1, text: "Water the first garden", next_due_utc: "2099-01-01T00:00:00Z", repeats: "once" }] as never;
    const two = fakeHub();
    const net = late();
    const disk = at(one);
    const e = await online(one, net, disk);
    const hold = net.hold(one, "/v1/reminders");
    const asked = e.reminders();
    await until(() => hold.asked);
    await move(e, two);
    hold.free();
    expect(await asked).toBeNull();
    expect(e.rooms.get("reminders")).toBeNull();
    await until(() => e.state.link === "online" && e.state.hub === two.base);
    await e.stop();
    expect(everything(disk)).not.toContain("first garden");
  });

  test("the first hub's messages, older ones and sections never join the second's", async () => {
    const one = fakeHub("First hub, line one", "First hub, line two");
    const two = fakeHub("Second hub");
    const net = late();
    const disk = at(one);
    const e = await online(one, net, disk);
    one.sections = [...one.sections, section("private", "First hub's own", 9)];
    const lists = net.hold(one, "/v1/sections");
    one.push({ kind: "sections" });
    await until(() => lists.asked);
    const older = net.hold(one, `/v1/sections/${MAIN}/messages`);
    const page = e.older();
    await until(() => older.asked);
    const newer = net.hold(one, `/v1/sections/${MAIN}/messages`);
    const m = one.say("First hub, line three");
    one.push({ kind: "message", section: MAIN, id: m.id });
    await until(() => newer.asked);
    await move(e, two);
    for (const h of [lists, older, newer]) h.free();
    expect(await page).toBe(false);
    await until(() => e.state.link === "online" && e.state.hub === two.base && said(e).includes("Second hub"));
    await settle();
    expect(said(e)).toEqual(["Second hub"]);
    expect(e.state.sections.map((s) => s.id)).not.toContain("private");
    await e.stop();
    expect(everything(disk)).not.toContain("First hub");
  });

  test("what waited at the first hub is gone at once, and a round on its way brings none of it back", async () => {
    const one = fakeHub();
    one.tasks = [task("t1", "working", { title: "First hub's work" })];
    one.questions = [question("q1", { title: "First hub's question" } as never)];
    one.claude = { needed: true, since: null, token: false, signing_in: false, url: "" };
    const two = fakeHub();
    const net = late();
    const e = await online(one, net, at(one));
    await until(() => e.state.tasks.length === 1 && e.state.questions.length === 1 && e.state.claude?.needed === true);
    const hold = net.hold(one, "/v1/tasks");
    e.kick();
    await until(() => hold.asked);
    const move1 = net.hold(two, "/v1/health");
    await move(e, two);
    expect([e.state.tasks, e.state.questions, e.state.needs, e.state.claude]).toEqual([[], [], null, null]);
    hold.free();
    await settle();
    expect([e.state.tasks, e.state.questions, e.state.needs]).toEqual([[], [], null]);
    expect(e.state.link).not.toBe("online");
    move1.free();
    await until(() => e.state.link === "online" && e.state.hub === two.base);
    expect(e.state.tasks).toEqual([]);
  });

  test("an ask the first hub never took is not put back under the second", async () => {
    const one = fakeHub();
    const q = question("q1");
    one.questions = [q];
    const two = fakeHub();
    const net = late();
    const e = await online(one, net, at(one));
    await until(() => e.state.questions.length === 1);
    const hold = net.hold(one, "/v1/questions/q1/answer");
    const out = e.answer(q, { choices: [0] });
    await until(() => hold.asked);
    await move(e, two);
    hold.free();
    expect(await out).not.toBeNull();
    await until(() => e.state.link === "online" && e.state.hub === two.base);
    await settle();
    expect(e.state.questions).toEqual([]);
    expect(e.state.needs ?? []).toEqual([]);
  });

  test("a reply on its way from the first hub is not shown, and the line goes to the second", async () => {
    const one = fakeHub();
    one.replies = ["Only the first hub knows"];
    const two = fakeHub();
    two.replies = ["The second answers"];
    const net = late();
    const disk = at(one);
    const e = await online(one, net, disk);
    one.closeStreams();
    await until(() => one.streaming === 1);
    const hold = net.hold(one, "/v1/chat");
    const pulls = [net.hold(one, `/v1/sections/${MAIN}/messages`)];
    void e.send("Good evening");
    await until(() => hold.asked);
    await move(e, two);
    hold.free();
    pulls.forEach((h) => h.free());
    await until(() => said(e).includes("The second answers"));
    await settle();
    expect(said(e)).toEqual(["Good evening", "The second answers"]);
    await e.stop();
    expect(everything(disk)).not.toContain("Only the first hub");
  });

  test("Claude's sign-in of the first hub is not shown after unpairing", async () => {
    const hub = fakeHub();
    const net = late();
    const e = await online(hub, net, at(hub));
    const hold = net.hold(hub, "/v1/claude");
    const out = e.claudeCode("code");
    await until(() => hold.asked);
    await e.unpair();
    hold.free();
    await out;
    expect(e.state.claude).toBeNull();
  });

  test("whoever keeps something of the hub's in memory hears that it has to go", async () => {
    const one = fakeHub();
    const two = fakeHub();
    const e = await online(one, late(), at(one));
    const heard: unknown[] = [];
    e.rooms.put("trip", { trip: { to: "Sometown" } });
    const off = e.whenWiped(() => heard.push(e.rooms.get("trip")));
    await move(e, two);
    expect(heard).toEqual([null]);
    off();
    await e.unpair();
    expect(heard).toEqual([null]);
  });

  test("pairing again with the same hub keeps what is here", async () => {
    const hub = fakeHub("Still here");
    const net = late();
    const e = await online(hub, net, at(hub));
    const hold = net.hold(hub, "/v1/sections");
    e.kick();
    await until(() => hold.asked);
    await e.pairFrom(CODE);
    hold.free();
    await until(() => e.state.link === "online" && hub.streaming === 1);
    expect(said(e)).toEqual(["Still here"]);
    expect(e.state.pairing).toEqual({ working: false, error: null, confirm: null });
  });
});
