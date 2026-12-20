import { describe, expect, test } from "bun:test";

import { choosePersona, chosenPersona, only, reveal, speakers } from "../src/persona";

type Line = { key: string; id: number | null; role: string; persona: string | null };
const line = (key: string, role: string, persona: string | null = null, id: number | null = 1): Line => ({ key, id, role, persona });

describe("who said what", () => {
  test("a reply without a persona is Diablo's, and a line of yours goes with the reply after it", () => {
    const lines = [line("a", "user"), line("b", "assistant", "milim"), line("c", "user"), line("d", "assistant")];
    expect(speakers(lines)).toEqual(["milim", "milim", "diablo", "diablo"]);
  });

  test("a persona the hub gave a line of yours wins over the reply after it", () => {
    expect(speakers([line("a", "user", "milim"), line("b", "assistant", "diablo")])).toEqual(["milim", "diablo"]);
  });

  test("a line still waiting to be sent belongs to no one", () => {
    expect(speakers([line("a", "assistant", "milim"), line("b", "user", null, null), line("c", "system")])).toEqual(["milim", null, null]);
  });
});

describe("one persona's conversation", () => {
  const lines = [
    line("a", "user"),
    line("b", "assistant", "diablo"),
    line("c", "user"),
    line("d", "assistant", "milim"),
    line("e", "user", null, null),
  ];

  test("everyone shows every line", () => {
    expect(only(lines, null)).toBe(lines);
  });

  test("Milim's hides Diablo's turns and keeps what is still being sent", () => {
    expect(only(lines, "milim").map((l) => l.key)).toEqual(["c", "d", "e"]);
  });

  test("Diablo's hides Milim's turns", () => {
    expect(only(lines, "diablo").map((l) => l.key)).toEqual(["a", "b", "e"]);
  });
});

describe("a line to one of them while the other is shown", () => {
  test("shows everyone, so the line and its reply stay in view", () => {
    choosePersona("diablo");
    reveal("milim");
    expect(chosenPersona()).toBeNull();
  });

  test("leaves the filter alone when it is the one shown, or on automatic", () => {
    choosePersona("milim");
    reveal("milim");
    reveal(null);
    expect(chosenPersona()).toBe("milim");
    choosePersona(null);
  });
});
