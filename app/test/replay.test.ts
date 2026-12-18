import { describe, expect, test } from "bun:test";

import { clipCache } from "../src/clips";
import { exchanges, readPractice } from "../src/practice";
import { type Played, replayer } from "../src/replay";

function page(listening = false) {
  const heard: [string, string | null][] = [];
  const ends: ((how: Played) => void)[] = [];
  const mic = { listening, opened: 0 };
  const replay = replayer({
    play: (text, persona) => {
      ends.at(-1)?.("stopped");
      heard.push([text, persona]);
      return new Promise<Played>((done) => ends.push(done));
    },
    hush: () => ends.at(-1)?.("stopped"),
    pauseMic: () => {
      const was = mic.listening;
      mic.listening = false;
      return was;
    },
    openMic: () => {
      mic.listening = true;
      mic.opened++;
    },
  });
  const end = async (how: Played) => {
    ends.at(-1)!(how);
    await new Promise((r) => setTimeout(r, 0));
  };
  return { replay, heard, mic, end };
}

describe("hearing a coach phrase again", () => {
  test("says the phrase in its voice and is idle again once it has played", async () => {
    const { replay, heard, mic, end } = page();
    replay.tap("a", "What is it?", "milim");
    expect(heard).toEqual([["What is it?", "milim"]]);
    expect(replay.get()).toMatchObject({ key: "a", failed: false });
    await end("played");
    expect(replay.get().key).toBeNull();
    expect(mic.opened).toBe(0);
  });

  test("a microphone that was listening is closed while it plays and opened again after", async () => {
    const { replay, mic, end } = page(true);
    replay.tap("a", "One", null);
    expect(mic.listening).toBe(false);
    expect(replay.get().reopen).toBe(true);
    await end("played");
    expect(mic.listening).toBe(true);
    expect(mic.opened).toBe(1);
  });

  test("a second tap stops it instead of saying it twice over, and the microphone comes back", async () => {
    const { replay, heard, mic } = page(true);
    replay.tap("a", "One", null);
    replay.tap("a", "One", null);
    await new Promise((r) => setTimeout(r, 0));
    expect(heard).toHaveLength(1);
    expect(replay.get().key).toBeNull();
    expect(mic.opened).toBe(1);
  });

  test("another phrase takes over, and the microphone opens only after that one", async () => {
    const { replay, mic, end } = page(true);
    replay.tap("a", "One", null);
    replay.tap("b", "Two", null);
    await new Promise((r) => setTimeout(r, 0));
    expect(replay.get()).toMatchObject({ key: "b", reopen: true });
    expect(mic.opened).toBe(0);
    await end("played");
    expect(mic.opened).toBe(1);
  });

  test("a phrase that could not be played says so, can be tapped again, and gives the microphone back", async () => {
    const { replay, heard, mic, end } = page(true);
    replay.tap("a", "One", null);
    await end("failed");
    expect(replay.get()).toMatchObject({ key: "a", failed: true });
    expect(mic.opened).toBe(1);
    replay.tap("a", "One", null);
    expect(heard).toHaveLength(2);
    expect(replay.get()).toMatchObject({ key: "a", failed: false });
  });

  test("once something else takes over, nothing opens the microphone", async () => {
    const { replay, mic, end } = page(true);
    replay.tap("a", "One", null);
    replay.drop();
    await end("stopped");
    expect(mic.opened).toBe(0);
    expect(replay.get().key).toBeNull();
  });

  test("a new line said over a replay still hands the microphone back, after the line", async () => {
    const { replay, heard, mic, end } = page(true);
    replay.tap("a", "One", null);
    expect(replay.take("A hint.", "diablo")).toBe(true);
    await new Promise((r) => setTimeout(r, 0));
    expect(heard.at(-1)).toEqual(["A hint.", "diablo"]);
    expect(replay.get()).toMatchObject({ key: null, reopen: true });
    expect(mic.opened).toBe(0);
    await end("played");
    expect(mic.opened).toBe(1);
  });

  test("a new line with no microphone owed is left to the ordinary voice", () => {
    const { replay, heard } = page();
    replay.tap("a", "One", null);
    expect(replay.take("A hint.", null)).toBe(false);
    expect(heard).toHaveLength(1);
    expect(replay.get().key).toBeNull();
  });

  test("when the question moves on the sound plays out and the microphone stays closed", async () => {
    const { replay, mic, end } = page(true);
    replay.tap("a", "One", null);
    replay.shut();
    expect(replay.get()).toMatchObject({ key: "a", reopen: false });
    await end("played");
    expect(mic.opened).toBe(0);
  });
});

describe("the clips made of spoken lines", () => {
  const counting = (fail = () => false) => {
    const made: [string, string | null][] = [];
    const clip = clipCache(async (text, persona) => {
      made.push([text, persona]);
      return fail() ? null : new ArrayBuffer(made.length);
    }, 2);
    return { made, clip };
  };

  test("the same words in the same voice are made once, however they are spaced", async () => {
    const { made, clip } = counting();
    const first = await clip("A red one.\n What is it?", "diablo");
    expect(await clip("A red one. What is it?", "diablo")).toBe(first!);
    await clip("A red one. What is it?", "milim");
    expect(made).toEqual([["A red one. What is it?", "diablo"], ["A red one. What is it?", "milim"]]);
  });

  test("a clip that could not be made is tried again, and the oldest gives way", async () => {
    let down = true;
    const { made, clip } = counting(() => down);
    expect(await clip("one", null)).toBeNull();
    down = false;
    expect(await clip("one", null)).not.toBeNull();
    await clip("two", null);
    await clip("three", null);
    await clip("one", null);
    expect(made.map(([text]) => text)).toEqual(["one", "one", "two", "three", "one"]);
  });
});

test("each exchange keeps the voice the coach said it in", () => {
  const read = readPractice({
    on: true,
    session: {
      id: 1,
      persona: "milim",
      status: "asking",
      lines: [
        { id: 1, role: "assistant", text: "First.", persona: "diablo" },
        { id: 2, role: "user", text: "weather", persona: "" },
        { id: 3, role: "assistant", text: "Second.", persona: "milim" },
      ],
    },
  });
  expect(read?.session?.persona).toBe("milim");
  expect(exchanges(read!.session!.lines).map((x) => [x.his, x.persona])).toEqual([["Second.", "milim"], ["First.", "diablo"]]);
});

test("a sound that is no coach line plays under its key, and a second tap on it stops it", async () => {
  let hushed = 0;
  let ended: (how: "played") => void = () => undefined;
  const r = replayer({ play: async () => "played", hush: () => void hushed++, pauseMic: () => false, openMic: () => undefined });
  r.sound("tone:take:t1", () => new Promise((done) => (ended = done)));
  expect(r.get().key).toBe("tone:take:t1");
  r.sound("tone:take:t1", async () => "played");
  expect(hushed).toBe(1);
  ended("played");
  await Bun.sleep(0);
  expect(r.get().key).toBeNull();
});
