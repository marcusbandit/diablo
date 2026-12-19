import { describe, expect, test } from "bun:test";

import { confirmed, endsConfirmed } from "../src/confirm";
import cases from "./confirm-cases.json";

describe("confirming aloud", () => {
  test("the cases the hub reads the same way (tests/test_confirmwords.py)", () => {
    for (const [said, words, was] of cases as [string, string, boolean][]) {
      expect(confirmed(said)).toEqual({ words, said: was });
    }
  });

  test("his mistakes are kept", () => {
    expect(confirmed("I are happy. Confirming.").words).toBe("I are happy.");
  });

  test("a line is sent the moment it ends in a confirmation after other words", () => {
    expect(endsConfirmed("quite fun confirming")).toBe(true);
    expect(endsConfirmed("confirming")).toBe(false);
    expect(endsConfirmed("quite fun")).toBe(false);
    expect(endsConfirmed("I will send it")).toBe(false);
    expect(endsConfirmed("")).toBe(false);
  });
});
