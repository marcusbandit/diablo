import { afterEach, describe, expect, test } from "bun:test";

import { doing, needsYou } from "../src/engine/derive";
import { memoryDisk, memorySecrets, type Disk, type Secrets } from "../src/engine/disk";
import { Engine, MAIN } from "../src/engine/engine";
import { sse } from "../src/engine/hub";
import { verdict } from "../src/engine/outbox";
import { hubList, readPairing } from "../src/engine/pair";
import type { HubEvent } from "../src/engine/wire";
import { mood } from "../src/mood";
import { CODE, FakeHub, question, section, task, until } from "./fakehub";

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

function engine(bases: string[], opts: { disk?: Disk; secrets?: Secrets; learn?: boolean } = {}): Engine {
  const e = new Engine({
    disk: opts.disk ?? memoryDisk(),
    secrets: opts.secrets ?? memorySecrets("tok-known"),
    fetch: (input, init) => fetch(input, init),
    hubs: bases,
    learnHubs: opts.learn ?? false,
    deviceName: "Test phone",
    source: "phone",
    pollMs: 60_000,
    retryMs: 40,
    streamRetryMs: 40,
    pingS: 5,
    speakMs: 60,
  });
  engines.push(e);
  return e;
}

const texts = (e: Engine, section = MAIN) => (e.state.conversations[section] ?? []).map((l) => `${l.state}:${l.text}`);

describe("hubs learned from pairing", () => {
  const paired = (hub: string) => memoryDisk({ meta: JSON.stringify({ device: { id: 1, name: "Test phone", hub }, hubs: [] }) });

  test("a fresh install knows no hub, shows pairing, and a bare code asks for the link", async () => {
    const e = engine([], { secrets: memorySecrets(null), learn: true });
    await e.start();
    await until(() => e.state.link === "unpaired");
    expect(e.state.hubs).toEqual([]);
    await e.pairFrom(CODE);
    expect(e.state.pairing.error).toBe("This phone knows no hub yet. Paste the whole pairing link.");
  });

  test("pairing keeps the hubs the hub names, and the standby takes over when the first is down", async () => {
    const pi = fakeHub();
    const standby = fakeHub();
    standby.role = "standby";
    standby.tokens.add("tok-1");
    pi.hubs = standby.hubs = [pi.base, standby.base];
    const e = engine([], { secrets: memorySecrets(null), learn: true });
    await e.start();
    await e.pairFrom(`diablo-next://pair?host=${encodeURIComponent(pi.base)}&code=${CODE}`);
    await until(() => e.state.link === "online");
    expect(e.state.hubs).toEqual([pi.base, standby.base]);
    pi.down = true;
    e.kick();
    await until(() => e.state.hub === standby.base && e.state.link === "online");
  });

  test("a hub from before it named its hubs leaves the phone on the hub that paired it", async () => {
    const hub = fakeHub();
    const e = engine([], { secrets: memorySecrets(null), learn: true });
    await e.start();
    await e.pairFrom(`diablo-next://pair?host=${encodeURIComponent(hub.base)}&code=${CODE}`);
    await until(() => e.state.link === "online");
    expect(e.state.hubs).toEqual([hub.base]);
  });

  test("a phone paired before keeps its hub after the update and learns the rest once", async () => {
    const pi = fakeHub();
    const standby = fakeHub();
    pi.hubs = [pi.base, standby.base];
    const e = engine([], { disk: paired(pi.base), learn: true });
    await e.start();
    await until(() => e.state.link === "online" && e.state.hubs.length === 2);
    expect(e.state.hubs).toEqual([pi.base, standby.base]);
    e.kick();
    await until(() => e.state.link === "online");
    e.kick();
    await until(() => e.state.link === "online");
    expect(pi.whoamiAsked).toBe(1);
  });

  test("a hub that answers slowly still teaches the phone its hubs while the next round runs", async () => {
    const pi = fakeHub();
    const standby = fakeHub();
    pi.hubs = [pi.base, standby.base];
    pi.whoamiMs = 300;
    const e = engine([], { disk: paired(pi.base), learn: true });
    await e.start();
    await until(() => e.state.link === "online" && pi.whoamiAsked === 1);
    e.kick();
    await until(() => e.state.hubs.length === 2);
    expect(e.state.hubs).toEqual([pi.base, standby.base]);
  });

  test("a hub that names fewer hubs adds to what the phone knows and drops none", async () => {
    const pi = fakeHub();
    const standby = "http://198.51.100.9:8755";
    const other = "http://198.51.100.10:8755";
    pi.hubs = [pi.base, other];
    const disk = memoryDisk({ meta: JSON.stringify({ device: { id: 1, name: "Test phone", hub: pi.base }, hubs: [pi.base, standby] }) });
    const e = engine([], { disk, learn: true });
    await e.start();
    await until(() => e.state.link === "online" && e.state.hubs.length === 3);
    expect(e.state.hubs).toEqual([pi.base, other, standby]);
  });

  test("a phone that only knows a mirroring standby finds the hub it mirrors", async () => {
    const pi = fakeHub();
    const standby = fakeHub();
    standby.role = "standby";
    standby.mirroring = true;
    standby.primary = pi.base;
    pi.hubs = [pi.base, standby.base];
    const e = engine([], { disk: paired(standby.base), learn: true });
    await e.start();
    await until(() => e.state.link === "online");
    expect(e.state.hub).toBe(pi.base);
    await until(() => e.state.hubs.length === 2);
    expect(e.state.hubs).toEqual([pi.base, standby.base]);
  });

  test("an unpaired phone keeps its hubs, so a typed code pairs again", async () => {
    const hub = fakeHub();
    const secrets = memorySecrets(null);
    const e = engine([], { secrets, learn: true });
    await e.start();
    await e.pairFrom(`diablo-next://pair?host=${encodeURIComponent(hub.base)}&code=${CODE}`);
    await until(() => e.state.link === "online");
    await e.unpair();
    expect(e.state.hubs).toEqual([hub.base]);
    await e.pairFrom(CODE);
    await until(() => e.state.link === "online");
    expect(await secrets.get()).toBe("tok-2");
  });

  test("the browser stays on its own origin whatever the hub names", async () => {
    const hub = fakeHub();
    hub.hubs = ["http://198.51.100.7:8755"];
    const e = engine([hub.base], { secrets: memorySecrets(null) });
    await e.start();
    await e.pairFrom(CODE);
    await until(() => e.state.link === "online");
    expect(e.state.hubs).toEqual([hub.base]);
    expect(hub.whoamiAsked).toBe(0);
  });

  test("only a hub's address is kept from what a hub names", () => {
    expect(hubList(["http://198.51.100.7:8755/", "http://198.51.100.7:8755", "javascript:alert(1)", 7, "https://hub.example.com/app", "https://hub.example.com"])).toEqual(["http://198.51.100.7:8755", "https://hub.example.com"]);
    expect(hubList("http://198.51.100.7:8755")).toEqual([]);
  });
});

describe("the outbox", () => {
  test("a line written offline waits, then goes once the hub is back", async () => {
    const hub = fakeHub();
    hub.down = true;
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "offline");
    await e.send("Dim the lights");
    expect(texts(e)).toEqual(["queued:Dim the lights"]);
    hub.down = false;
    await until(() => e.state.link === "online" && texts(e).length === 2);
    expect(texts(e)).toEqual(["sent:Dim the lights", "sent:Heard: Dim the lights"]);
    expect(hub.received.map((r) => r.text)).toEqual(["Dim the lights"]);
  });

  test("a line carries where he was in the app when he wrote it, even sent later", async () => {
    const hub = fakeHub();
    hub.down = true;
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "offline");
    await e.send("Is this one fine for my shins?", "workout", undefined, [], ["Workout", "Logging Pogo hops", "3 × 20"]);
    await e.send("And after that?", "workout");
    hub.down = false;
    await until(() => hub.received.length === 2);
    expect(hub.places).toEqual([["Workout", "Logging Pogo hops", "3 × 20"], []]);
  });

  test("a reply shows its quote while it waits, and the hub keeps the link", async () => {
    const hub = fakeHub();
    const first = hub.say("Your table is at eight.");
    hub.down = true;
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "offline");
    const link = { id: first.id, speaker: "diablo", ts: first.ts, source: "", excerpt: "Your table is at eight." };
    await e.send("Make it nine", MAIN, undefined, [], [], link);
    const waiting = e.state.conversations[MAIN]!.find((l) => l.text === "Make it nine")!;
    expect(waiting.meta?.reply_to).toEqual(link);
    hub.down = false;
    await until(() => hub.received.length === 1 && texts(e).includes("sent:Make it nine"));
    const stored = hub.messages.find((m) => m.text === "Make it nine")!;
    expect((stored.meta?.reply_to as { id: number }).id).toBe(first.id);
    const sent = e.state.conversations[MAIN]!.find((l) => l.text === "Make it nine" && l.state === "sent")!;
    expect((sent.meta?.reply_to as { id: number }).id).toBe(first.id);
  });

  test("what plain words meant comes back from the hub", async () => {
    const hub = fakeHub();
    hub.resolveMs = 0;
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "online");
    const out = await e.resolve("exercise", "that one where I bounce on my toes");
    expect(out?.match).toMatchObject({ name: "Pogo hops", known: false, group: "legs" });
    expect(out?.also.map((a) => a.id)).toEqual(["calf raises", "jump rope"]);
  });

  test("a file reaches the hub byte for byte, behind the token, and stays with his line", async () => {
    const hub = fakeHub();
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "online");
    const bytes = new Uint8Array([137, 80, 0, 255, 10]);
    const kept = await e.upload("small boat.png", "image/png", bytes);
    expect(kept).toEqual({ id: "file-1", name: "small boat.png", size: 5, media_type: "image/png" });
    expect(new Uint8Array(hub.files.get("file-1")!.bytes)).toEqual(bytes);
    await e.send("", MAIN, undefined, [kept]);
    await until(() => hub.received.length === 1 && texts(e).length === 2);
    expect(hub.received[0].attachments).toEqual(["file-1"]);
    expect(e.state.conversations[MAIN][0].meta?.attachments).toEqual([kept]);
    const bare = await fetch(`${hub.base}/v1/files?name=x`, { method: "POST", body: "x" });
    expect(bare.status).toBe(403);
  });

  test("lines leave in the order he wrote them", async () => {
    const hub = fakeHub();
    hub.down = true;
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "offline");
    for (const line of ["one", "two", "three"]) await e.send(line);
    hub.down = false;
    await until(() => hub.received.length === 3);
    expect(hub.received.map((r) => r.text)).toEqual(["one", "two", "three"]);
  });

  test("a line the hub is still running waits and is sent again with the same client id", async () => {
    const hub = fakeHub();
    hub.chatFails = [409];
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "online");
    // Every state the line passes through, caught as it changes: polling could miss the short
    // wait between the refusal and the retry.
    const seen: string[] = [];
    const unsubscribe = e.subscribe(() => {
      const now = texts(e).join(" ");
      if (seen[seen.length - 1] !== now) seen.push(now);
    });
    await e.send("still going");
    // No round is asked for: the outbox tries again on its own.
    await until(() => hub.received.length === 1);
    await until(() => texts(e).length === 2);
    unsubscribe();
    expect(texts(e)[0]).toBe("sent:still going");
    expect(hub.attempts.length).toBe(2);
    expect(hub.attempts[1]).toBe(hub.attempts[0]);
    const sending = seen.indexOf("sending:still going");
    expect(sending).toBeGreaterThanOrEqual(0);
    expect(seen.indexOf("queued:still going", sending)).toBeGreaterThan(sending);
  });

  test("a line the hub refuses for good is marked failed and the next one goes", async () => {
    const hub = fakeHub();
    hub.down = true;
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "offline");
    await e.send("bad");
    await e.send("good");
    hub.chatFails = [400];
    hub.down = false;
    await until(() => hub.received.length === 1);
    await until(() => texts(e).length === 3);
    expect(texts(e)).toEqual(["sent:good", "sent:Heard: good", "failed:bad"]);
    const failed = e.state.conversations[MAIN].find((l) => l.state === "failed")!;
    await e.retry(failed.clientId!);
    await until(() => hub.received.length === 2);
    expect(hub.received[1].text).toBe("bad");
  });

  test("a line sent as the hub restarted goes again once its stream drops, with the same client id", async () => {
    const hub = fakeHub();
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "online" && hub.streaming === 1);
    hub.chatHangs = 1;
    await e.send("are you there");
    await until(() => hub.attempts.length === 1);
    hub.closeStreams();
    await until(() => texts(e).length === 2);
    expect(texts(e)).toEqual(["sent:are you there", "sent:Heard: are you there"]);
    expect(hub.attempts.length).toBe(2);
    expect(hub.attempts[1]).toBe(hub.attempts[0]);
  });

  test("reconnect drops a send that never answers and sends it again", async () => {
    const hub = fakeHub();
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "online");
    hub.chatHangs = 1;
    await e.send("hello");
    await until(() => hub.attempts.length === 1 && e.state.sending !== null);
    await e.reconnect();
    await until(() => texts(e).length === 2);
    expect(texts(e)).toEqual(["sent:hello", "sent:Heard: hello"]);
    expect(e.state.sending).toBeNull();
    expect(hub.received.map((r) => r.text)).toEqual(["hello"]);
  });

  test("reconnect puts failed lines back in the queue and sends them", async () => {
    const hub = fakeHub();
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "online");
    hub.chatFails = [400];
    await e.send("once more");
    await until(() => texts(e).join() === "failed:once more");
    await e.reconnect();
    await until(() => texts(e).length === 2);
    expect(texts(e)).toEqual(["sent:once more", "sent:Heard: once more"]);
  });

  test("a hub answering 503 while it restarts only delays the line", async () => {
    const hub = fakeHub();
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "online");
    hub.chatFails = [503, 503, 502];
    await e.send("queue me");
    await until(() => texts(e).length === 2);
    expect(texts(e)).toEqual(["sent:queue me", "sent:Heard: queue me"]);
    expect(new Set(hub.attempts).size).toBe(1);
  });

  test("the outbox survives a restart", async () => {
    const hub = fakeHub();
    hub.down = true;
    const disk = memoryDisk();
    const first = engine([hub.base], { disk });
    await first.start();
    await first.send("before the crash");
    await first.stop();
    const second = engine([hub.base], { disk });
    await second.start();
    expect(texts(second)).toEqual(["queued:before the crash"]);
    hub.down = false;
    await until(() => hub.received.length === 1);
  });

  test("a line written before the store is read is kept", async () => {
    const hub = fakeHub();
    const e = engine([hub.base]);
    const sent = e.send("early");
    await e.start();
    await sent;
    await until(() => hub.received.length === 1);
    expect(hub.received[0].text).toBe("early");
  });

  test("statuses decide what a failed send means", () => {
    expect([0, 409, 429, 502, 503, 504].map((s) => verdict(s))).toEqual(["wait", "wait", "wait", "wait", "wait", "wait"]);
    expect([401, 403].map((s) => verdict(s))).toEqual(["unpaired", "unpaired"]);
    expect([400, 404, 500].map((s) => verdict(s))).toEqual(["fail", "fail", "fail"]);
    expect(verdict(502, "the agent failed: rate limited")).toBe("fail");
    expect(verdict(502, "the hub answered 502")).toBe("wait");
  });
});

describe("the link", () => {
  test("a line with files waits for the Pi while the standby answers, and plain lines go on", async () => {
    const pi = fakeHub();
    const standby = fakeHub();
    standby.role = "standby";
    const e = engine([pi.base, standby.base]);
    await e.start();
    await until(() => e.state.link === "online");
    const kept = await e.upload("boat.png", "image/png", new Uint8Array([1]));
    pi.down = true;
    e.kick();
    await until(() => e.state.hub === standby.base && e.state.link === "online");
    await e.send("Look", MAIN, undefined, [kept]);
    await e.send("Dim the lights");
    await until(() => standby.received.length === 1);
    expect(standby.received[0].text).toBe("Dim the lights");
    expect(texts(e)).toContain("queued:Look");
    pi.down = false;
    e.kick();
    await until(() => pi.received.length === 1);
    expect(pi.received[0].attachments).toEqual([kept.id]);
  });

  test("the standby takes over while the Pi does not answer", async () => {
    const pi = fakeHub();
    const standby = fakeHub();
    pi.down = true;
    const e = engine([pi.base, standby.base]);
    await e.start();
    await until(() => e.state.link === "online");
    expect(e.state.hub).toBe(standby.base);
  });

  test("a hub that stopped knowing this device is trouble", async () => {
    const hub = fakeHub();
    const e = engine([hub.base], { secrets: memorySecrets("tok-forgotten") });
    await e.start();
    await until(() => e.state.link === "refused");
    expect(doing(e.state)).toBe("trouble");
    expect(mood(doing(e.state), needsYou(e.state), e.state.link).headline).toBe("The hub stopped knowing this phone, sir.");
  });

  test("no token is unpaired, and a pairing link pairs", async () => {
    const hub = fakeHub();
    const secrets = memorySecrets(null);
    const e = engine([hub.base], { secrets });
    await e.start();
    await until(() => e.state.link === "unpaired");
    await e.pairFrom(`diablo-next://pair?host=${encodeURIComponent(hub.base)}&code=abcd-efgh`);
    await until(() => e.state.link === "online");
    expect(await secrets.get()).toBe("tok-1");
    expect(e.state.device).toEqual({ id: 1, name: "Test phone", hub: hub.base });
  });

  test("a link to a hub the app does not know waits for a yes", async () => {
    const hub = fakeHub();
    const e = engine([], { secrets: memorySecrets(null) });
    await e.start();
    await e.pairFrom(`diablo-next://pair?host=${encodeURIComponent(hub.base)}&code=${CODE}`, true);
    expect(e.state.pairing.confirm).toEqual({ host: hub.base, code: CODE });
    expect(e.state.device).toBeNull();
    await e.confirmHost(true);
    await until(() => e.state.link === "online");
    expect(e.state.hub).toBe(hub.base);
  });

  test("a wrong code says so", async () => {
    const hub = fakeHub();
    const e = engine([hub.base], { secrets: memorySecrets(null) });
    await e.start();
    await e.pairFrom("WXYZ-WXYZ");
    expect(e.state.pairing.error).toContain("does not know that code");
  });

  test("a paired app opened again by the link it paired with leaves it alone, across a restart", async () => {
    const hub = fakeHub();
    const disk = memoryDisk();
    const secrets = memorySecrets(null);
    const url = `diablo-next://pair?host=${encodeURIComponent(hub.base)}&code=${CODE}`;
    const first = engine([hub.base], { disk, secrets });
    await first.start();
    await first.pairFrom(url, true);
    await until(() => first.state.link === "online");
    await first.stop();
    const again = engine([hub.base], { disk, secrets });
    await again.start();
    await again.pairFrom(url, true);
    await until(() => again.state.link === "online");
    expect(await secrets.get()).toBe("tok-1");
    expect(again.state.device?.id).toBe(1);
    expect(again.state.pairing).toEqual({ working: false, error: null, confirm: null });
  });

  test("a used link opened again while paired shows no error", async () => {
    const hub = fakeHub();
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "online");
    const url = `diablo-next://pair?host=${encodeURIComponent(hub.base)}&code=WXYZ-WXYZ`;
    await e.pairFrom(url, true);
    e.kick();
    await until(() => e.state.pairing.error === null);
    await e.pairFrom(url, true);
    expect(e.state.pairing.error).toBeNull();
  });

  test("a pairing error goes once the hub answers", async () => {
    const hub = fakeHub();
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "online");
    await e.pairFrom("WXYZ-WXYZ");
    expect(e.state.pairing.error).toContain("does not know that code");
    e.kick();
    await until(() => e.state.pairing.error === null);
    expect(e.state.link).toBe("online");
  });

  test("a section the hub cannot give does not take the link down", async () => {
    const hub = fakeHub();
    hub.sections.push(section("gone", "Gone", 2));
    hub.broken.add("gone");
    hub.questions = [question("q00000009")];
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "online");
    expect(needsYou(e.state)).toBe(1);
  });

  test("pairing again forgets a hub an older link named", async () => {
    const other = fakeHub();
    const pi = fakeHub();
    const e = engine([pi.base], { secrets: memorySecrets(null) });
    await e.start();
    await e.pairFrom(`diablo-next://pair?host=${encodeURIComponent(other.base)}&code=${CODE}`, true);
    await e.confirmHost(true);
    await until(() => e.state.hub === other.base);
    await e.pairFrom(`diablo-next://pair?host=${encodeURIComponent(pi.base)}&code=${CODE}`);
    await until(() => e.state.hub === pi.base && e.state.link === "online");
    e.kick();
    await until(() => e.state.link === "online");
    expect(e.state.hub).toBe(pi.base);
  });

  test("a link pasted into the pairing field of a fresh install pairs without asking", async () => {
    const hub = fakeHub();
    const e = engine([], { secrets: memorySecrets(null) });
    await e.start();
    await e.pairFrom(`${hub.base}/app/pair.html?code=${CODE.replace("-", "")}`);
    expect(e.state.pairing.confirm).toBeNull();
    await until(() => e.state.link === "online");
    expect(e.state.hub).toBe(hub.base);
  });

  test("a pasted link to a hub the phone does not know asks first when it knows another", async () => {
    const pi = fakeHub();
    const other = fakeHub();
    const e = engine([pi.base], { secrets: memorySecrets(null) });
    const before = other.tokens.size;
    await e.start();
    await e.pairFrom(`${other.base}/app/pair.html?code=${CODE.replace("-", "")}`);
    expect(e.state.pairing.confirm?.host).toBe(other.base);
    await e.confirmHost(false);
    expect(other.tokens.size).toBe(before);
  });

  test("a dropped stream comes back", async () => {
    const hub = fakeHub();
    const e = engine([hub.base]);
    await e.start();
    await until(() => hub.streaming === 1);
    hub.closeStreams();
    await until(() => hub.streaming === 1);
  });
});

describe("the event stream", () => {
  test("a new message is fetched and his face shows he is talking", async () => {
    const hub = fakeHub();
    hub.say("Earlier.");
    const e = engine([hub.base]);
    await e.start();
    await until(() => hub.streaming === 1 && texts(e).length === 1);
    expect(doing(e.state)).toBe("resting");
    const m = hub.say("The lamp is off.");
    hub.push({ kind: "message", section: MAIN, id: m.id });
    await until(() => texts(e).length === 2);
    expect(doing(e.state)).toBe("speaking");
    await until(() => !e.state.speaking);
  });

  test("the voice that said a reply arrives after the reply", async () => {
    const hub = fakeHub();
    const m = hub.say("The lamp is off.");
    m.expressive = "[calm] The lamp is off.";
    const e = engine([hub.base]);
    await e.start();
    await until(() => hub.streaming === 1 && texts(e).length === 1);
    expect(e.state.conversations[MAIN][0].expressive).toBe("[calm] The lamp is off.");
    expect(e.state.conversations[MAIN][0].voice).toBeNull();
    const voice = { engine: "fish", model: "s3-pro", cues: true, text: "[calm] The lamp is off." };
    hub.push({ kind: "voiced", section: MAIN, id: 999, voice });
    hub.push({ kind: "voiced", section: MAIN, id: m.id, voice });
    await until(() => e.state.conversations[MAIN][0].voice != null);
    expect(e.state.conversations[MAIN][0].voice).toEqual(voice);
    expect(texts(e)).toEqual(["sent:The lamp is off."]);
  });

  test("a reply spoken while the app was away gets its voice on return", async () => {
    const hub = fakeHub();
    const m = hub.say("The lamp is off.");
    m.expressive = "[calm] The lamp is off.";
    hub.say("Anything else?");
    const e = engine([hub.base]);
    await e.start();
    await until(() => hub.streaming === 1 && texts(e).length === 2);
    e.setForeground(false);
    m.voice = { engine: "fish", model: "s3-pro", cues: true, text: m.expressive };
    e.setForeground(true);
    await until(() => e.state.conversations[MAIN][0].voice != null);
    expect(texts(e).length).toBe(2);
  });

  test("a turn anywhere shows as thinking", async () => {
    const hub = fakeHub();
    const e = engine([hub.base]);
    await e.start();
    await until(() => hub.streaming === 1);
    hub.push({ kind: "busy", turns: [{ id: 1, conv: "telegram", origin: "telegram", since: 1, words: "thinking", step: "" }], at: 1 });
    await until(() => doing(e.state) === "thinking");
    hub.push({ kind: "busy", turns: [], at: 2 });
    await until(() => doing(e.state) === "resting");
  });

  test("a turn the stream never finished stops once the stream is gone", async () => {
    const hub = fakeHub();
    const e = engine([hub.base]);
    await e.start();
    await until(() => hub.streaming === 1);
    hub.push({ kind: "turn", section: MAIN, state: "thinking" });
    hub.push({ kind: "busy", turns: [{ id: 1, conv: "main", origin: "voice", since: 1, words: "thinking", step: "" }], at: 1 });
    await until(() => doing(e.state) === "thinking");
    e.setForeground(false);
    expect(doing(e.state)).toBe("resting");
  });

  test("an edit withdraws the message it replaced and what followed", async () => {
    const hub = fakeHub();
    const asked = hub.say("Dim it to 30", MAIN, "user");
    hub.say("Dimmed to 30.");
    const e = engine([hub.base]);
    await e.start();
    await until(() => texts(e).length === 2 && hub.streaming > 0);
    const edit = hub.say("Dim it to 20", MAIN, "user", { edits: asked.id });
    hub.say("Dimmed to 20.");
    hub.push({ kind: "message", section: MAIN, id: edit.id });
    await until(() => texts(e).length === 2 && texts(e)[0] === "sent:Dim it to 20");
    expect(texts(e)).toEqual(["sent:Dim it to 20", "sent:Dimmed to 20."]);
  });

  test("questions and waiting work count as needing him", async () => {
    const hub = fakeHub();
    hub.questions = [question("q00000001")];
    const e = engine([hub.base]);
    await e.start();
    await until(() => hub.streaming === 1);
    expect(needsYou(e.state)).toBe(1);
    hub.push({ kind: "task", change: "updated", task: task("task-1", "waiting") });
    await until(() => needsYou(e.state) === 2);
    expect(mood("resting", needsYou(e.state)).headline).toBe("Two things need you, sir.");
    hub.push({ kind: "question", question: question("q00000001", { state: "answered" }) });
    await until(() => needsYou(e.state) === 1);
  });

  test("a question from the old web chat is not one he can answer here", async () => {
    const hub = fakeHub();
    hub.questions = [question("q00000002", { conv: "web-abc" })];
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "online");
    expect(needsYou(e.state)).toBe(0);
  });

  test("answering takes the question away and fetches the reply", async () => {
    const hub = fakeHub();
    hub.questions = [question("q00000003")];
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "online");
    const q = e.state.questions[0];
    expect(await e.answer(q, { choices: [0] })).toBeNull();
    expect(needsYou(e.state)).toBe(0);
    expect(texts(e)).toEqual(["sent:Noted."]);
  });

  test("Always answers with the hub's yes and keeps a standing approval that can be revoked", async () => {
    const hub = fakeHub();
    hub.questions = [
      question("q00000003", {
        options: [{ label: "Send it" }, { label: "Don't send" }],
        approval: { fields: [], body: "", cut: false, approve: 0, always: true, kind: "send_mail", target: "alex@example.com", scope: "Send mail to Alex Example" },
      }),
    ];
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "online");
    expect(await e.answer(e.state.questions[0], { choices: [0], always: true })).toBeNull();
    expect(hub.questions[0].answer?.always).toBe(true);
    const rules = await e.rules();
    expect(rules?.map((r) => r.label)).toEqual(["Send mail to Alex Example"]);
    expect(await e.revokeRule(rules![0].id)).toBeNull();
    expect(await e.rules()).toEqual([]);
    expect(await e.revokeRule(99)).toBe("no such rule");
  });
});

describe("reading the wire", () => {
  test("events split anywhere across chunks", () => {
    const got: HubEvent[] = [];
    const feed = sse((e) => got.push(e));
    feed('retry: 3000\n\ndata: {"kind":"mes');
    feed('sage","section":"diablo"}\n\n: ping\n\ndata: not json\n');
    feed('data: {"kind":"sections"}\r\n');
    expect(got).toEqual([{ kind: "message", section: "diablo" }, { kind: "sections" }]);
  });

  test("pairing links, the hub's page and typed codes", () => {
    expect(readPairing("abcdefgh")).toEqual({ host: null, code: "ABCD-EFGH" });
    expect(readPairing("diablo-next://pair?code=ABCD-EFGH&host=http://198.51.100.7:8755/")).toEqual({ host: "http://198.51.100.7:8755", code: "ABCD-EFGH" });
    expect(readPairing("diablo://pair?code=ABCD-EFGH")).toEqual({ host: null, code: "ABCD-EFGH" });
    expect(readPairing("https://hub.example.com/app/pair.html?code=ABCD-EFGH")).toEqual({ host: "https://hub.example.com", code: "ABCD-EFGH" });
    expect(readPairing("diablo-next://pair?code=ABCD-EFGH&host=javascript:alert(1)")).toBeNull();
    expect(readPairing("ftp://example.com/?code=ABCD-EFGH")).toBeNull();
    expect(readPairing("hello")).toBeNull();
  });
});

describe("the headline and the link", () => {
  test("offline with nothing waiting says the hub is gone", () => {
    expect(mood("resting", 0, "offline").headline).toBe("I can't reach the hub, sir.");
  });

  test("offline, what needs him still outranks the link", () => {
    expect(mood("resting", 1, "offline").headline).toBe("One thing needs you, sir.");
  });

  test("a restart is told even while something needs him", () => {
    expect(mood("resting", 1, "offline", "restarting").headline).toBe("Restarting, sir. Back in a moment.");
  });

  test("unpaired, the block stays calm whatever it held", () => {
    const m = mood("resting", 2, "unpaired");
    expect(m.headline).toBe("We haven't met on this phone, sir.");
    expect(m.fill).not.toBe(mood("resting", 2).fill);
  });
});

describe("busy", () => {
  test("what the hub runs at connect stays once the stream opens", async () => {
    const hub = fakeHub();
    hub.busy = [{ id: 1, conv: "main", origin: "voice", since: Date.now() / 1000, words: "checking mail", step: "" }];
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "online" && hub.streaming > 0);
    await new Promise((r) => setTimeout(r, 50));
    expect(e.state.busy.map((b) => b.words)).toEqual(["checking mail"]);
  });

  test("a turn remembers when it began", async () => {
    const hub = fakeHub();
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "online" && hub.streaming > 0);
    const before = Date.now() / 1000;
    hub.push({ kind: "turn", section: "diablo", state: "thinking" });
    await until(() => !!e.state.turns.diablo);
    hub.push({ kind: "turn", section: "diablo", state: "doing", step: "hue_light: lamp", tool: "lights" });
    await until(() => e.state.turns.diablo?.tool === "lights");
    expect(e.state.turns.diablo.since).toBeGreaterThanOrEqual(before - 1);
    expect(e.state.turns.diablo.since).toBeLessThanOrEqual(Date.now() / 1000);
  });
});

describe("asks answered through Talk", () => {
  test("stay answered across a restart, and wait again once their line is thrown away", async () => {
    const hub = fakeHub();
    hub.down = true;
    const disk = memoryDisk();
    const first = engine([hub.base], { disk });
    await first.start();
    await until(() => first.state.link === "offline");
    await first.send('About "Fix the example": Merge', MAIN, "t:task-1:r1");
    expect(first.state.answered).toEqual(["t:task-1:r1"]);
    await first.stop();

    const again = engine([hub.base], { disk });
    await again.start();
    expect(again.state.answered).toEqual(["t:task-1:r1"]);
    const line = again.state.conversations[MAIN].find((l) => l.state === "queued")!;
    await again.discard(line.clientId!);
    expect(again.state.answered).toEqual([]);
  });
});


describe("Claude's sign-in", () => {
  test("is read on connect and follows the hub's event", async () => {
    const hub = fakeHub();
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.claude !== null);
    expect(e.state.claude?.needed).toBe(false);
    hub.setClaudeNeeded(true);
    await until(() => e.state.claude?.needed === true);
    hub.setClaudeNeeded(false);
    await until(() => e.state.claude?.needed === false);
  });

  test("a sign-in opens the hub's page, a wrong code says why, the right one signs Claude in", async () => {
    const hub = fakeHub();
    hub.claude = { ...hub.claude, needed: true, since: 1 };
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.claude?.needed === true);
    expect(await e.claudeCode("fake-code-1234")).toEqual({ error: "no sign-in is running, start again", status: 409 });
    hub.claudeLoginFails = "claude setup-token gave no sign-in link";
    expect(await e.claudeLogin()).toEqual({ error: "claude setup-token gave no sign-in link", status: 502 });
    expect(await e.claudeLogin()).toEqual({ url: "https://example.com/claude-sign-in?state=demo" });
    expect(await e.claudeCode("nope")).toEqual({ error: "claude did not take that code", status: 400 });
    const out = await e.claudeCode("  fake-code-1234 ");
    expect("error" in out).toBe(false);
    expect(e.state.claude?.needed).toBe(false);
  });

  test("a hub from before sign-ins shows nothing", async () => {
    const hub = fakeHub();
    hub.claudeMissing = true;
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "online");
    await e.refreshClaude();
    expect(e.state.claude).toBeNull();
  });
});

describe("the room camera", () => {
  test("turns off and on through the hub, and the hub's word is kept", async () => {
    const hub = fakeHub();
    const e = engine([hub.base]);
    await e.start();
    await until(() => e.state.link === "online");
    expect((await e.camera())?.state).toBe("live");
    expect((await e.cameraPower(false))?.state).toBe("off");
    expect((await e.camera())?.on).toBe(false);
    const src = e.cameraStream();
    const r = await fetch(src!.uri, { headers: src!.headers });
    expect(r.status).toBe(503);
    expect(((await r.json()) as { state: string }).state).toBe("off");
    expect((await e.cameraPower(true))?.state).toBe("live");
    expect(hub.cameraPowerCalls).toEqual([false, true]);
  });
});

