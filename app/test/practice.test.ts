import { describe, expect, test } from "bun:test";

import { bigSize, exchanges, readPractice } from "../src/practice";
import { FakeCoach } from "./fakehub";

describe("reading the session", () => {
  test("a question about a word shows the word, one to say in Japanese shows the English", () => {
    const coach = new FakeCoach();
    coach.take("start", "");
    expect(readPractice(coach.view())?.session?.open).toEqual({ id: "q0", ask: "mean", big: "天気", small: "" });
    coach.take("answer", "weather");
    const now = readPractice(coach.view())?.session;
    expect(now?.open).toEqual({ id: "q1", ask: "say", big: "water, please", small: "" });
    expect(now?.right).toBe(1);
  });

  test("the last result shows once it is over, and an answer that is no session reads as none", () => {
    const coach = new FakeCoach();
    coach.take("start", "");
    coach.take("answer", "a bus");
    coach.take("stop", "");
    expect(readPractice(coach.view())).toEqual({ on: false, session: null, last: { right: 0, missed: 1 } });
    expect(readPractice(null)).toBeNull();
    expect(readPractice({ on: true, session: { id: 2, status: "paused", item: { kind: "else" }, lines: "bad" } })?.session).toEqual({ id: 2, asking: false, right: 0, missed: 0, open: null, lines: [] });
  });
});

test("his answer stands with what came back on it, newest on top", () => {
  const coach = new FakeCoach();
  coach.take("start", "");
  coach.take("answer", "weather");
  coach.take("answer", "hint please");
  const said = exchanges(readPractice(coach.view())!.session!.lines);
  expect(said.map((x) => [x.mine, x.verdict])).toEqual([["hint please", "hint"], ["weather", "right"], ["", ""]]);
  expect(said[1].his).toContain("Just so.");
});

test("a word stands larger than a sentence", () => {
  expect(bigSize("天気")).toBeGreaterThan(bigSize("すみません、駅はどこですか"));
});
