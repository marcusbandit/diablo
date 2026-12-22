import { describe, expect, test } from "bun:test";
import type { Message } from "@diablo/hub";
import { alertFor, firstNew } from "../src/views/notify/alerts";
import { startsFor } from "../src/views/notify/reading";

const line = (more: Partial<Message>): Message => ({ id: 7, role: "assistant", text: "The **lamp** is off.", ts: 1, source: "web", ...more });

describe("what is worth calling him for", () => {
  test("a reply he asked for here, in plain words, by whoever gave it", () => {
    expect(alertFor(line({}), "home")).toEqual({ id: 7, section: "home", title: "Diablo replied", body: "The lamp is off." });
    expect(alertFor(line({ meta: { persona: "milim" } }), "home")?.title).toBe("Milim replied");
  });
  test("his own lines and answers given somewhere else are not", () => {
    expect(alertFor(line({ role: "user" }), "home")).toBeNull();
    for (const source of ["voice", "telegram", "phone", "desktop", "hub"]) expect(alertFor(line({ source }), "home")).toBeNull();
  });
  test("scheduled work and an open question are, an answered one is a reply", () => {
    expect(alertFor(line({ source: "schedule" }), "diablo")?.title).toBe("Scheduled work finished");
    expect(alertFor(line({ source: "hub", meta: { kind: "scheduled" } }), "diablo")?.title).toBe("Scheduled work finished");
    const ask = (state: string) => ({ meta: { objects: [{ kind: "question", state, question: "Which train?" }] } });
    expect(alertFor(line({ text: "", source: "hub", ...ask("pending") }), "diablo")).toMatchObject({ title: "Diablo has a question", body: "Which train?" });
    expect(alertFor(line(ask("answered")), "diablo")?.title).toBe("Diablo replied");
  });
});

test("the new line goes above the first line of someone else he has not read", () => {
  const lines = [line({ id: 1 }), line({ id: 2, role: "user" }), line({ id: 3 }), line({ id: 4 })];
  expect(firstNew(lines, 1)).toBe(3);
  expect(firstNew(lines, 4)).toBeNull();
  expect(firstNew(lines, null)).toBeNull();
});

test("a room nobody has read starts where this browser first saw it, and stays there", () => {
  const kept = new Map<string, string>();
  const store = { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v) };
  expect(startsFor({ home: 10 }, store)).toEqual({ home: 10 });
  expect(startsFor({ home: 14, music: 3 }, store)).toEqual({ home: 10, music: 3 });
});
