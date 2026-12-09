import { describe, expect, test } from "bun:test";

import { Drafts, FILE_BYTES, PER_MESSAGE, type Picked, sendable } from "../src/drafts";
import { HubError } from "../src/engine/hub";
import type { Attached } from "../src/engine/wire";
import { until } from "./fakehub";

const picked = (name: string, size = 10): Picked => ({ name, type: "image/png", size, uri: null, read: async () => new Uint8Array(10) });
const kept = (name: string): Attached => ({ id: `id-${name}`, name, size: 10, media_type: "image/png" });

describe("an unsent message", () => {
  test("a file uploads when picked, and the message waits for it", async () => {
    let finish: (() => void) | null = null;
    const d = new Drafts((name) => new Promise((ok) => (finish = () => ok(kept(name)))));
    d.write("diablo", " look ");
    d.attach("diablo", [picked("boat.png")]);
    await until(() => finish !== null);
    expect(sendable(d.get("diablo"))).toBe(false);
    expect(d.take("diablo")).toBeNull();
    finish!();
    await until(() => sendable(d.get("diablo")));
    expect(d.take("diablo")).toEqual({ text: "look", files: [kept("boat.png")], reply: null });
    expect(d.get("diablo")).toEqual({ text: "", tiles: [], over: false, reply: null });
  });

  test("files alone can go, and each conversation keeps its own", async () => {
    const d = new Drafts(async (name) => kept(name));
    d.attach("diablo", [picked("a.png")]);
    d.write("workout", "ten more");
    await until(() => sendable(d.get("diablo")));
    expect(d.take("diablo")!.text).toBe("");
    expect(d.get("workout").text).toBe("ten more");
  });

  test("one that failed goes again, and one taken out does not come back", async () => {
    let fail = true;
    const d = new Drafts(async (name) => {
      if (fail) throw new HubError(0, "no hub answers");
      return kept(name);
    });
    d.attach("diablo", [picked("a.png"), picked("b.png")]);
    await until(() => d.get("diablo").tiles.every((t) => t.state === "failed"));
    expect(d.take("diablo")).toBeNull();
    fail = false;
    const [a, b] = d.get("diablo").tiles;
    d.again("diablo", a.key);
    d.remove("diablo", b.key);
    await until(() => sendable(d.get("diablo")));
    expect(d.take("diablo")!.files).toEqual([kept("a.png")]);
  });

  test("uploads go two at a time, and an empty file never does", async () => {
    let most = 0;
    let now = 0;
    const d = new Drafts(async (name) => {
      most = Math.max(most, ++now);
      await Bun.sleep(2);
      now -= 1;
      return kept(name);
    });
    d.attach("diablo", [picked("none.txt", 0), ...Array.from({ length: 5 }, (_, i) => picked(`${i}.png`))]);
    expect(d.get("diablo").tiles[0].state).toBe("empty");
    await until(() => d.get("diablo").tiles.slice(1).every((t) => t.state === "ready"));
    expect(most).toBe(2);
    expect(sendable(d.get("diablo"))).toBe(false);
  });

  test("too big never uploads, and the ninth file stays out", async () => {
    const sent: string[] = [];
    const d = new Drafts(async (name) => (sent.push(name), kept(name)));
    d.attach("diablo", [picked("huge.png", FILE_BYTES + 1), ...Array.from({ length: PER_MESSAGE }, (_, i) => picked(`${i}.png`))]);
    expect(d.get("diablo").tiles.length).toBe(PER_MESSAGE);
    expect(d.get("diablo").over).toBe(true);
    expect(d.get("diablo").tiles[0].state).toBe("big");
    await until(() => sent.length === PER_MESSAGE - 1);
    expect(sent).not.toContain("huge.png");
  });
});

describe("a reply", () => {
  const link = { id: 41, speaker: "milim", ts: 1_700_000_000, source: "phone", excerpt: "Water, now." };

  test("rides with the message and leaves with it", () => {
    const d = new Drafts(async (name) => kept(name));
    d.replyTo("diablo", link);
    expect(d.take("diablo")).toBeNull();
    d.write("diablo", "done");
    expect(d.get("workout").reply).toBeNull();
    expect(d.take("diablo")).toEqual({ text: "done", files: [], reply: link });
    expect(d.get("diablo").reply).toBeNull();
  });

  test("closes without touching the words", () => {
    const d = new Drafts(async (name) => kept(name));
    d.write("diablo", "half a thought");
    d.replyTo("diablo", link);
    d.replyTo("diablo", null);
    expect(d.get("diablo")).toEqual({ text: "half a thought", tiles: [], over: false, reply: null });
  });
});
