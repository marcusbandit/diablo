import { describe, expect, test } from "bun:test";

import { FILE_BYTES, type Picked } from "../src/drafts";
import { forget, gather, roomFor, sendAll, type Shot, withIds, without } from "../src/plate";

const photo = (name: string, size = 1000): Picked => ({ name, type: "image/jpeg", size, uri: `file:///${name}`, read: async () => name });
const counter = () => {
  let n = 0;
  return () => `s${++n}`;
};

describe("the photos of one meal", () => {
  test("camera shots and picked photos add up, in order, each with a key of its own", () => {
    const key = counter();
    const first = gather([], [photo("main.jpg")], 6, key);
    const both = gather(first.shots, [photo("side.jpg"), photo("drink.jpg")], 6, key);
    expect(both.shots.map((s) => [s.name, s.key, s.id])).toEqual([["main.jpg", "s1", null], ["side.jpg", "s2", null], ["drink.jpg", "s3", null]]);
    expect(both.refused).toBeNull();
    expect(roomFor(both.shots, 6)).toBe(3);
  });

  test("past the limit the rest are left out and he is told", () => {
    const key = counter();
    const full = gather([], ["a", "b", "c", "d", "e"].map((n) => photo(n)), 6, key);
    const over = gather(full.shots, [photo("f"), photo("g")], 6, key);
    expect(over.shots.map((s) => s.name)).toEqual(["a", "b", "c", "d", "e", "f"]);
    expect(over.refused).toBe("many");
    expect(gather(over.shots, [photo("h")], 6, key)).toMatchObject({ refused: "many" });
    expect(roomFor(over.shots, 6)).toBe(0);
  });

  test("a photo over the hub's file limit never goes", () => {
    const out = gather([], [photo("huge", FILE_BYTES + 1), photo("fine")], 6, counter());
    expect(out.shots.map((s) => s.name)).toEqual(["fine"]);
    expect(out.refused).toBe("big");
  });

  test("each photo can be taken out on its own", () => {
    const { shots } = gather([], [photo("a"), photo("b"), photo("c")], 6, counter());
    expect(without(shots, "s2").map((s) => s.name)).toEqual(["a", "c"]);
  });
});

describe("sending them", () => {
  test("all go up in order and the ids come back in the same order", async () => {
    const { shots } = gather([], [photo("a"), photo("b")], 6, counter());
    const sent: string[] = [];
    const out = await sendAll(shots, async (s) => (sent.push(s.name), `id-${s.name}`), () => undefined);
    expect(out).toEqual({ ids: ["id-a", "id-b"] });
    expect(sent).toEqual(["a", "b"]);
  });

  test("a failed upload keeps every photo, and the retry sends only the ones the hub lacks", async () => {
    let shots: Shot[] = gather([], [photo("a"), photo("b"), photo("c")], 6, counter()).shots;
    let down = true;
    const sent: string[] = [];
    const offline = new Error("offline");
    const upload = async (s: Shot) => {
      sent.push(s.name);
      if (s.name === "b" && down) throw offline;
      return `id-${s.name}`;
    };
    expect(await sendAll(shots, upload, (ids) => (shots = withIds(shots, ids)))).toEqual({ failed: offline });
    expect(shots.map((s) => [s.name, s.id])).toEqual([["a", "id-a"], ["b", null], ["c", null]]);
    down = false;
    expect(await sendAll(shots, upload, (ids) => (shots = withIds(shots, ids)))).toEqual({ ids: ["id-a", "id-b", "id-c"] });
    expect(sent).toEqual(["a", "b", "b", "c"]);
  });

  test("a photo added while the others go up keeps its place and goes next time", async () => {
    const key = counter();
    let shots: Shot[] = gather([], [photo("a")], 6, key).shots;
    const first = shots;
    const out = await sendAll(first, async (s) => {
      shots = gather(shots, [photo("late")], 6, key).shots;
      return `id-${s.name}`;
    }, (ids) => (shots = withIds(shots, ids)));
    expect(out).toEqual({ ids: ["id-a"] });
    expect(shots.map((s) => [s.name, s.id])).toEqual([["a", "id-a"], ["late", null]]);
  });

  test("copies the hub has lost are sent again from scratch", async () => {
    const shots = withIds(gather([], [photo("a"), photo("b")], 6, counter()).shots, { s1: "gone-1", s2: "gone-2" });
    const sent: string[] = [];
    const out = await sendAll(forget(shots), async (s) => (sent.push(s.name), `new-${s.name}`), () => undefined);
    expect(out).toEqual({ ids: ["new-a", "new-b"] });
    expect(sent).toEqual(["a", "b"]);
  });
});
