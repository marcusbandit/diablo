import { describe, expect, test } from "bun:test";

import type { Shown } from "../src/engine/engine";
import { turnMessages } from "../src/engine/outbox";
import { NO_WORDS } from "../src/engine/wire";
import { EXCERPT, excerptOf, linkOf, linkTo, quoteBy } from "../src/replies";
import { S } from "../src/strings";

const line = (over: Partial<Shown>): Shown => ({ key: "m1", id: 1, role: "assistant", text: "", ts: 100, meta: null, persona: null, state: "sent", clientId: null, error: null, ...over });

describe("a link to a line", () => {
  test("names who said it and keeps a short excerpt", () => {
    const long = "word ".repeat(80);
    const link = linkTo(line({ id: 7, text: long, persona: "milim" }), "milim")!;
    expect(link).toMatchObject({ id: 7, speaker: "milim", ts: 100 });
    expect(link.excerpt.length).toBeLessThanOrEqual(EXCERPT);
    expect(link.excerpt.endsWith("...")).toBe(true);
    expect(linkTo(line({ role: "user", text: "Buy milk" }), null)!.speaker).toBe("marcus");
    expect(linkTo(line({ text: "x" }), null)!.speaker).toBe("diablo");
  });

  test("a line not stored yet cannot be replied to", () => {
    expect(linkTo(line({ id: null, role: "user", text: "hi" }), null)).toBeNull();
    expect(linkTo(line({ role: "system", text: "hi" }), null)).toBeNull();
  });

  test("files alone are named, and a card with no words says so", () => {
    const files = { attachments: [{ id: "f", name: "receipt.jpg", size: 1, media_type: "image/jpeg" }] };
    expect(excerptOf(line({ role: "user", text: NO_WORDS, meta: files }))).toBe(S.reply.files("receipt.jpg"));
    expect(excerptOf(line({ text: "  " }))).toBe(S.reply.card);
  });

  test("reads back what the hub stored, and nothing malformed", () => {
    expect(linkOf({ reply_to: { id: 4, speaker: "marcus", ts: 5, source: "phone", excerpt: "hi" } })).toEqual({ id: 4, speaker: "marcus", ts: 5, source: "phone", excerpt: "hi" });
    expect(linkOf({ reply_to: { id: "4" } })).toBeNull();
    expect(linkOf(null)).toBeNull();
    expect(quoteBy({ id: 1, speaker: "marcus", ts: null, source: "", excerpt: "" }, "#fff")).toEqual({ name: S.reply.you, tint: "#fff" });
  });

  test("a sent reply shows its quote at once", () => {
    const reply = { id: 9, speaker: "diablo", ts: 50, source: "", excerpt: "Booked." };
    const [mine] = turnMessages({ clientId: "c", section: "diablo", text: "move it", created: 60, state: "queued", error: null, reply }, { reply: "Moved.", id: 12, user_id: 11, section: "diablo", objects: [] });
    expect(mine.meta).toEqual({ section: "diablo", client_id: "c", reply_to: reply });
  });
});
