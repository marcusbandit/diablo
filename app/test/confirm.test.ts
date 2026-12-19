import { describe, expect, test } from "bun:test";

import { confirmed, endsConfirmed } from "../src/confirm";

describe("confirming aloud", () => {
  test("the closing confirmation goes and his words stay exactly as heard", () => {
    expect(confirmed("Quite fun. Confirming.")).toEqual({ words: "Quite fun.", said: true });
    expect(confirmed("Quite fun, confirming")).toEqual({ words: "Quite fun", said: true });
    expect(confirmed("tanoshi desu. Yes, confirm.")).toEqual({ words: "tanoshi desu.", said: true });
    expect(confirmed("楽しい. Confirming.")).toEqual({ words: "楽しい.", said: true });
    expect(confirmed("It is fun, I confirm")).toEqual({ words: "It is fun", said: true });
    expect(confirmed("Quite fun. Submit.")).toEqual({ words: "Quite fun.", said: true });
    expect(confirmed("Quite fun. Yes.")).toEqual({ words: "Quite fun.", said: true });
  });

  test("his mistakes are kept", () => {
    expect(confirmed("I are happy. Confirming.").words).toBe("I are happy.");
  });

  test("a line that is only a confirmation has no words", () => {
    expect(confirmed("Confirming.")).toEqual({ words: "", said: true });
    expect(confirmed("yes, confirming")).toEqual({ words: "", said: true });
    expect(confirmed("That's my answer.")).toEqual({ words: "", said: true });
  });

  test("words that are answers on their own are never taken off", () => {
    for (const answer of ["yes", "Confirm.", "to confirm", "to send", "done", "to submit", "it was confirmed"]) {
      expect(confirmed(answer)).toEqual({ words: answer, said: false });
    }
  });

  test("a line is sent the moment it ends in a confirmation after other words", () => {
    expect(endsConfirmed("quite fun confirming")).toBe(true);
    expect(endsConfirmed("confirming")).toBe(false);
    expect(endsConfirmed("quite fun")).toBe(false);
    expect(endsConfirmed("")).toBe(false);
  });
});
