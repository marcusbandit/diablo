import { afterEach, describe, expect, test } from "bun:test";

import { memoryDisk, memorySecrets } from "../src/engine/disk";
import { Engine } from "../src/engine/engine";
import { settled, Talks } from "../src/engine/talks";
import type { Talk, TalkLine } from "../src/engine/wire";
import { called, ended, endWord, lasted, newestFirst, stageOf } from "../src/talking";
import { FakeHub, until } from "./fakehub";

const line = (id: number, who: TalkLine["who"], text: string, name = ""): TalkLine => ({ id, at: 100 + id, who, name, text });

const talk = (more: Partial<Talk> = {}): Talk => ({
  id: "t1",
  kind: "call",
  title: "Restaurant Havnen",
  about: "a table on Friday",
  language: "da",
  state: "open",
  created: 90,
  began: 100,
  ended: null,
  why: "",
  result: "",
  kept: true,
  live: true,
  now: {},
  lines: [line(1, "they", "Restaurant Havnen, it's Bo.")],
  ...more,
});

const hubs: FakeHub[] = [];
const engines: Engine[] = [];

afterEach(async () => {
  await Promise.all(engines.splice(0).map((e) => e.stop()));
  hubs.splice(0).forEach((h) => h.stop());
});

async function online(...talks: Talk[]) {
  const hub = new FakeHub();
  hub.talks = talks;
  hubs.push(hub);
  const e = new Engine({ disk: memoryDisk(), secrets: memorySecrets("tok-known"), fetch: (input, init) => fetch(input, init), hubs: [hub.base], learnHubs: false, deviceName: "Test phone", source: "phone", pollMs: 60_000, retryMs: 40, streamRetryMs: 40, pingS: 5, speakMs: 60 });
  engines.push(e);
  await e.start();
  await until(() => e.state.link === "online" && hub.streaming > 0);
  return { hub, e };
}

describe("the words", () => {
  test("a call, a meeting and a phone that still rings are named", () => {
    expect(called(talk())).toBe("On the phone with Restaurant Havnen");
    expect(called(talk({ began: null }))).toBe("Calling Restaurant Havnen");
    expect(called(talk({ kind: "meeting", title: "Weekly plan" }))).toBe("In Weekly plan");
    expect(called(talk({ kind: "meeting", title: "Weekly plan", began: null }))).toBe("Joining Weekly plan");
    expect(ended(talk())).toBe("The call with Restaurant Havnen is over");
    expect(ended(talk({ kind: "meeting", title: "Weekly plan" }))).toBe("Weekly plan is over");
    expect([endWord("call"), endWord("meeting"), endWord("other")]).toEqual(["Hang up", "Leave", "Hang up"]);
  });

  test("the words and the field wait until somebody answers", () => {
    expect(stageOf(talk({ began: null }))).toBe("waiting");
    expect(stageOf(talk())).toBe("on");
    expect(stageOf(talk({ live: false }))).toBe("over");
    expect(stageOf(talk({ live: false, began: null }))).toBe("over");
  });

  test("the time runs like on a phone", () => {
    expect([-3, 0, 9.9, 75, 3725].map(lasted)).toEqual(["0:00", "0:00", "0:09", "1:15", "1:02:05"]);
  });

  test("the newest comes first, what is said now before it, and a name only where the speaker changes", () => {
    const rows = newestFirst(talk({ lines: [line(1, "they", "Hello."), line(2, "they", "It's Bo."), line(3, "he", "A table, please."), line(4, "note", "Pressed 1"), line(5, "owner", "By the window."), line(6, "they", "Sure.", "Bo")], now: { who: "he", name: "", text: "Thank" } }));
    expect(rows.map((r) => [r.key, r.name, r.now])).toEqual([
      ["now", "Diablo", true],
      ["6", "Bo", false],
      ["5", "Your words", false],
      ["4", "", false],
      ["3", "Diablo", false],
      ["2", "", false],
      ["1", "Restaurant Havnen", false],
    ]);
  });
});

test("somebody in a meeting without a name is someone, never the meeting", () => {
  const rows = newestFirst(talk({ kind: "meeting", title: "Weekly plan", lines: [line(1, "they", "Morning."), line(2, "they", "Hi.", "Sam")] }));
  expect(rows.map((r) => r.name)).toEqual(["Sam", "Someone"]);
});

describe("what is held", () => {
  test("lines that did not change stay the same objects, and a talk that did not change at all too", () => {
    const was = talk();
    expect(settled(was, talk())).toBe(was);
    const next = settled(was, talk({ lines: [line(1, "they", "Restaurant Havnen, it's Bo."), line(2, "he", "Hi.")] }));
    expect(next.lines[0]).toBe(was.lines[0]);
    expect(next.lines).toHaveLength(2);
    const speaking = settled(was, talk({ now: { who: "he", text: "Hi" } }));
    expect(speaking.lines).toBe(was.lines);
    expect(speaking.now.text).toBe("Hi");
  });

  test("words being said leave the strip alone", async () => {
    const talks = new Talks();
    let now = talk();
    const source = { liveTalks: async () => [now], talk: async () => now };
    await talks.load(source);
    const heads = talks.heads();
    now = talk({ now: { who: "they", text: "One mo" } });
    await talks.load(source);
    expect(talks.heads()).toBe(heads);
    expect(talks.one("t1")?.now.text).toBe("One mo");
  });

  test("changes that come while it reads are read once more, not once each", async () => {
    const talks = new Talks();
    let asked = 0;
    let open = () => {};
    const source = {
      liveTalks: async () => {
        asked += 1;
        if (asked === 1) await new Promise<void>((resolve) => (open = resolve));
        return [talk()];
      },
      talk: async () => talk(),
    };
    const first = talks.load(source);
    for (let i = 0; i < 5; i++) void talks.load(source);
    open();
    await first;
    expect(asked).toBe(2);
  });

  test("a hub that does not answer leaves the words, and one that knows no talks clears the strip", async () => {
    const { HubError } = await import("../src/engine/hub");
    const talks = new Talks();
    await talks.load({ liveTalks: async () => [talk()], talk: async () => talk() });
    await talks.load({ liveTalks: () => Promise.reject(new HubError(0, "away")), talk: async () => talk() });
    expect(talks.heads()).toHaveLength(1);
    await talks.load({ liveTalks: () => Promise.reject(new HubError(404, "not found")), talk: async () => talk() });
    expect(talks.heads()).toHaveLength(0);
  });

  test("a followed talk the hub no longer has counts as over and keeps its words", async () => {
    const talks = new Talks();
    const leave = talks.follow("t1");
    await talks.load({ liveTalks: async () => [talk()], talk: async () => talk() });
    const gone = { liveTalks: async () => [], talk: () => Promise.reject(new Error("gone")) };
    await talks.load(gone);
    expect(talks.one("t1")).toMatchObject({ live: false, now: {} });
    expect(talks.one("t1")?.lines).toHaveLength(1);
    leave();
    await talks.load(gone);
    expect(talks.one("t1")).toBeNull();
  });
});

describe("with the hub", () => {
  test("a talk shows as it starts, follows its words, and ends with its last ones", async () => {
    const { hub, e } = await online();
    expect(e.talks.heads()).toEqual([]);
    hub.talks = [talk()];
    hub.push({ kind: "dialogue", id: "t1" });
    await until(() => e.talks.heads().length === 1);
    const leave = e.talks.follow("t1");
    hub.talks = [talk({ now: { who: "he", text: "Good even" } })];
    hub.push({ kind: "dialogue", id: "t1" });
    await until(() => e.talks.one("t1")?.now.text === "Good even");
    expect(await e.endTalk("t1")).toBeNull();
    await until(() => e.talks.heads().length === 0);
    await until(() => e.talks.one("t1")?.state === "over");
    expect(e.talks.one("t1")?.ended).toBe(160);
    leave();
  });

  test("a call shows from the first ring, opens when somebody answers, and can be hung up before that", async () => {
    const { hub, e } = await online(talk({ began: null, lines: [] }), talk({ id: "t2", began: null, lines: [] }));
    await until(() => e.talks.heads().length === 2);
    const leave = [e.talks.follow("t1"), e.talks.follow("t2")];
    await until(() => e.talks.one("t1") !== null);
    expect(called(e.talks.heads()[0])).toBe("Calling Restaurant Havnen");
    expect(stageOf(e.talks.one("t1")!)).toBe("waiting");
    hub.talks[0] = talk();
    hub.push({ kind: "dialogue", id: "t1" });
    await until(() => stageOf(e.talks.one("t1")!) === "on");
    expect(called(e.talks.heads()[0])).toBe("On the phone with Restaurant Havnen");
    expect(await e.endTalk("t2")).toBeNull();
    await until(() => stageOf(e.talks.one("t2")!) === "over");
    expect(e.talks.heads().map((head) => head.id)).toEqual(["t1"]);
    leave.forEach((go) => go());
  });

  test("a line of his goes to the hub, and one after the end comes back with the hub's words", async () => {
    const { hub, e } = await online(talk());
    expect(await e.sayInTalk("t1", "Ask for the window")).toBeNull();
    expect(hub.saidInTalks).toEqual([{ id: "t1", text: "Ask for the window" }]);
    await e.endTalk("t1");
    expect(await e.sayInTalk("t1", "Wait")).toEqual({ error: "It is over.", status: 409 });
  });

  test("a hub that went away says so", async () => {
    const { hub, e } = await online(talk());
    hub.stop();
    expect(await e.sayInTalk("t1", "Hello")).toEqual({ error: "I can't reach the hub, sir.", status: 0 });
  });

  test("unpairing forgets the words", async () => {
    const { e } = await online(talk());
    await until(() => e.talks.heads().length === 1);
    await e.unpair();
    expect(e.talks.heads()).toEqual([]);
    expect(e.talks.one("t1")).toBeNull();
  });
});
