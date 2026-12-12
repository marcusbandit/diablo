// Replies read aloud on the phone: what the engine hands the phone's voice, and when. The voice is a
// list here, the hub is FakeHub.
import { afterEach, describe, expect, test } from "bun:test";

import { memoryDisk, memorySecrets, type Disk } from "../src/engine/disk";
import { Engine, MAIN, type ReadAloud } from "../src/engine/engine";
import { FakeHub, question, until } from "./fakehub";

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

class Voice implements ReadAloud {
  said: { id: number; text: string; persona: string | null; asked: number }[] = [];
  waits: boolean[] = [];
  /** What was on screen when each reply was handed over. */
  shown: string[][] = [];
  engine: Engine | null = null;
  fails = false;
  constructor(public active = true) {}
  on = () => this.active;
  waiting = (on: boolean) => {
    this.waits.push(on);
    if (this.fails) throw new Error("no service");
  };
  say = (reply: { id: number; text: string; persona: string | null; asked: number }) => {
    this.shown.push(texts(this.engine!));
    this.said.push(reply);
    if (this.fails) throw new Error("no voice");
  };
  get words() {
    return this.said.map((r) => r.text);
  }
}

const texts = (e: Engine, section = MAIN) => (e.state.conversations[section] ?? []).map((l) => `${l.state}:${l.text}`);

async function engine(hub: FakeHub, voice: Voice | undefined, opts: { disk?: Disk; retryMs?: number } = {}): Promise<Engine> {
  const e = new Engine({
    disk: opts.disk ?? memoryDisk(),
    secrets: memorySecrets("tok-known"),
    fetch: (input, init) => fetch(input, init),
    hubs: [hub.base],
    deviceName: "Test phone",
    source: "phone",
    pollMs: 60_000,
    retryMs: opts.retryMs ?? 40,
    streamRetryMs: 40,
    pingS: 5,
    speakMs: 60,
    aloud: voice,
  });
  if (voice) voice.engine = e;
  engines.push(e);
  await e.start();
  return e;
}

const online = (e: Engine) => until(() => e.state.link === "online");

describe("with it on", () => {
  test("the reply to a typed line is read once, after it is on screen", async () => {
    const hub = fakeHub();
    const voice = new Voice();
    const e = await engine(hub, voice);
    await online(e);
    await e.send("Dim the lights");
    await until(() => voice.said.length === 1 && voice.waits.length === 2);
    expect(voice.said).toEqual([{ id: hub.messages[1].id, text: "Heard: Dim the lights", persona: "diablo", asked: expect.any(Number) }]);
    expect(voice.shown).toEqual([["sent:Dim the lights", "sent:Heard: Dim the lights"]]);
    expect(hub.received[0].aloud).toBe(true);
    expect(voice.waits).toEqual([true, false]);
  });

  test("several lines are read in order, each once, and the phone rests only after the last", async () => {
    const hub = fakeHub();
    hub.chatDelayMs = 20;
    const voice = new Voice();
    const e = await engine(hub, voice);
    await online(e);
    await e.send("One");
    await e.send("Two");
    await until(() => voice.waits.includes(false));
    expect(voice.words).toEqual(["Heard: One", "Heard: Two"]);
    expect(voice.waits).toEqual([true, true, false]);
  });

  test("a reply fetched from another client's turn is not read", async () => {
    const hub = fakeHub();
    const voice = new Voice();
    const e = await engine(hub, voice);
    await online(e);
    await until(() => hub.streaming === 1);
    hub.say("What is next", MAIN, "user", { client_id: "desktop-1" });
    hub.say("Said at the desk", MAIN);
    hub.push({ kind: "message", section: MAIN });
    hub.say("Pushed on its own", MAIN, "assistant", { pushed: true });
    hub.push({ kind: "turn", section: MAIN, state: "done" });
    await until(() => texts(e).length === 3);
    expect(voice.said).toEqual([]);
    expect(voice.waits).toEqual([]);
  });

  test("a line sent again after a refused, running or lost answer is read once", async () => {
    const hub = fakeHub();
    hub.chatFails = [503, 409, 504];
    const voice = new Voice();
    const e = await engine(hub, voice);
    await online(e);
    await e.send("Dim the lights");
    await until(() => voice.waits.includes(false), 8000);
    expect(hub.attempts.length).toBe(4);
    expect(new Set(hub.attempts).size).toBe(1);
    expect(voice.words).toEqual(["Heard: Dim the lights"]);
    expect(voice.waits).toEqual([true, false]);
  }, 10_000);

  test("a line the hub refused has nothing to read, and the phone rests", async () => {
    const hub = fakeHub();
    hub.chatFails = [400];
    const voice = new Voice();
    const e = await engine(hub, voice);
    await online(e);
    await e.send("Dim the lights");
    await until(() => voice.waits.includes(false));
    expect(voice.said).toEqual([]);
    expect(texts(e)).toEqual(["failed:Dim the lights"]);
    await e.retry(e.state.conversations[MAIN][0].clientId!);
    await until(() => voice.said.length === 1);
    expect(voice.words).toEqual(["Heard: Dim the lights"]);
  });

  test("an old line he sends again himself is read", async () => {
    const disk = memoryDisk();
    const created = Date.now() / 1000 - 3 * 3600;
    await disk.write("outbox", JSON.stringify([{ clientId: "phone-old", section: MAIN, text: "Old line", created, state: "failed", error: "busy" }]));
    const hub = fakeHub();
    const voice = new Voice();
    const e = await engine(hub, voice, { disk });
    await online(e);
    await e.retry("phone-old");
    await until(() => voice.said.length === 1);
    expect(voice.words).toEqual(["Heard: Old line"]);
    expect(voice.said[0].asked).toBeGreaterThan(created + 3600);
  });

  test("a hub that refuses the phone does not keep it awake, and a nudge sends nothing", async () => {
    const hub = fakeHub();
    hub.chatFails = [401];
    const voice = new Voice();
    const e = await engine(hub, voice);
    await online(e);
    await e.send("Dim the lights");
    await until(() => e.state.link === "refused" && voice.waits.includes(false));
    expect(voice.waits).toEqual([true, false]);
    e.setForeground(false);
    await e.nudge();
    expect(hub.attempts.length).toBe(1);
    await e.send("And the blinds");
    expect(voice.waits).toEqual([true, false]);
  });

  test("a reply with no words is not read", async () => {
    const hub = fakeHub();
    hub.replies = ["  "];
    const voice = new Voice();
    const e = await engine(hub, voice);
    await online(e);
    await e.send("Dim the lights");
    await until(() => voice.waits.includes(false));
    expect(voice.said).toEqual([]);
  });

  test("the reply to an answered question is read too", async () => {
    const hub = fakeHub();
    hub.questions = [question("q1")];
    const voice = new Voice();
    const e = await engine(hub, voice);
    await online(e);
    expect(await e.answer(e.state.questions[0], { choices: [0] })).toBeNull();
    expect(hub.answersAloud).toEqual([true]);
    expect(voice.words).toEqual(["Noted."]);
    expect(voice.shown[0]).toContain("sent:Noted.");
    expect(voice.waits).toEqual([true, false]);
  });

  test("a voice that breaks neither loses nor holds up the text", async () => {
    const hub = fakeHub();
    const voice = new Voice();
    voice.fails = true;
    const e = await engine(hub, voice);
    await online(e);
    await e.send("One");
    await e.send("Two");
    await until(() => texts(e).length === 4 && voice.waits.includes(false));
    expect(texts(e)).toEqual(["sent:One", "sent:Heard: One", "sent:Two", "sent:Heard: Two"]);
    expect(hub.received.map((r) => r.text)).toEqual(["One", "Two"]);
  });

  test("a line that waited offline for hours only shows its reply", async () => {
    const disk = memoryDisk();
    await disk.write("outbox", JSON.stringify([{ clientId: "phone-old", section: MAIN, text: "Old line", created: Date.now() / 1000 - 3 * 3600, state: "queued", error: null }]));
    const hub = fakeHub();
    const voice = new Voice();
    const e = await engine(hub, voice, { disk });
    await until(() => texts(e).length === 2);
    expect(voice.said).toEqual([]);
  });
});

describe("with it off", () => {
  test("nothing is read and the hub is not told", async () => {
    const hub = fakeHub();
    const voice = new Voice(false);
    const e = await engine(hub, voice);
    await online(e);
    await e.send("Dim the lights");
    await until(() => texts(e).length === 2);
    expect(voice.said).toEqual([]);
    expect(voice.waits).toEqual([]);
    expect(hub.received[0].aloud).toBeUndefined();
  });

  test("an engine with no voice at all, as in the browser, works as before", async () => {
    const hub = fakeHub();
    const e = await engine(hub, undefined);
    await online(e);
    await e.send("Dim the lights");
    await until(() => texts(e).length === 2);
    expect(hub.received[0].aloud).toBeUndefined();
  });

  test("turned off while the reply was on its way, it stays silent", async () => {
    const hub = fakeHub();
    hub.chatDelayMs = 80;
    const voice = new Voice();
    const e = await engine(hub, voice);
    await online(e);
    await e.send("Dim the lights");
    await until(() => hub.received.length === 1);
    voice.active = false;
    await until(() => texts(e).length === 2 && voice.waits.includes(false));
    expect(voice.said).toEqual([]);
  });
});

describe("with the app away", () => {
  test("a reply that lands behind another app is read", async () => {
    const hub = fakeHub();
    hub.chatDelayMs = 80;
    const voice = new Voice();
    const e = await engine(hub, voice);
    await online(e);
    await e.send("Dim the lights");
    await until(() => hub.received.length === 1);
    e.setForeground(false);
    await until(() => voice.said.length === 1);
    expect(voice.words).toEqual(["Heard: Dim the lights"]);
  });

  test("a line that could not get through goes again when the phone nudges, with the timers asleep", async () => {
    const hub = fakeHub();
    hub.chatFails = [503];
    const voice = new Voice();
    const e = await engine(hub, voice, { retryMs: 60_000 });
    await online(e);
    (e as unknown as { flushTries: number }).flushTries = 10;
    await e.send("Dim the lights");
    await until(() => hub.attempts.length === 1);
    await e.nudge();
    expect(hub.attempts.length).toBe(1);
    e.setForeground(false);
    hub.down = true;
    await e.nudge();
    hub.down = false;
    await Promise.all([e.nudge(), e.nudge()]);
    await until(() => voice.waits.includes(false));
    expect(hub.attempts.length).toBe(2);
    expect(voice.words).toEqual(["Heard: Dim the lights"]);
    await e.nudge();
    expect(hub.attempts.length).toBe(2);
  });
});
