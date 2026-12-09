import { describe, expect, test } from "bun:test";

import { drawsMail, parseMail } from "../src/mail";
import { mailBlocks } from "./fakehub";

describe("mail card", () => {
  test("reads the hub's mail block", () => {
    const m = parseMail(mailBlocks()[1]);
    expect(m.from).toBe("Sam Example");
    expect(m.unread).toBe(true);
    expect(m.dueState).toBe("past");
    expect(m.url.startsWith("https://mail.google.com/")).toBe(true);
  });

  test("drops a link that is not https and falls back to the address", () => {
    const m = parseMail({ kind: "mail", address: "alex@example.com", summary: "Hi", url: "javascript:alert(1)" });
    expect(m.from).toBe("alex@example.com");
    expect(m.url).toBe("");
    expect(m.dueState).toBe("");
  });
});

test("an empty mail block leaves the message's own line", () => {
  expect(drawsMail({ kind: "mail" })).toBe(false);
  expect(drawsMail({ kind: "mail", address: "alex@example.com" })).toBe(true);
});
