// The agent picker: who a line goes to is decided when he sends it, and travels with it.
import { afterEach, describe, expect, test } from "bun:test";

import { type Disk, memoryDisk, memorySecrets } from "../src/engine/disk";
import { Engine, MAIN } from "../src/engine/engine";
import { FakeHub, until } from "./fakehub";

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

async function engine(bases: string[], disk: Disk = memoryDisk()): Promise<Engine> {
  const e = new Engine({
    disk,
    secrets: memorySecrets("tok-known"),
    fetch: (input, init) => fetch(input, init),
    hubs: bases,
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
  return e;
}

const send = (e: Engine, text: string, agent?: "diablo" | "milim" | null) => e.send(text, MAIN, undefined, [], [], undefined, agent);

describe("who a line goes to", () => {
  test("a picked agent is named to the hub, and automatic names nobody", async () => {
    const hub = fakeHub();
    const e = await engine([hub.base]);
    await send(e, "one", "milim");
    await send(e, "two", "diablo");
    await send(e, "three", null);
    await send(e, "four");
    await until(() => hub.received.length === 4);
    expect(hub.agents).toEqual(["milim", "diablo", null, null]);
  });

  test("a line still waiting keeps its agent across a restart, whatever is picked later", async () => {
    const disk = memoryDisk();
    const offline = await engine([], disk);
    await send(offline, "said while away", "milim");
    await offline.stop();
    const hub = fakeHub();
    const e = await engine([hub.base], disk);
    await send(e, "said at home", "diablo");
    await until(() => hub.received.length === 2);
    expect(hub.received.map((r) => r.text)).toEqual(["said while away", "said at home"]);
    expect(hub.agents).toEqual(["milim", "diablo"]);
  });
});
