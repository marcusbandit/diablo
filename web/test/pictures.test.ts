import { describe, expect, test } from "bun:test";
import { broughtBy } from "../src/lib/openArtifact";
import { parseRoute, routeHash } from "../src/lib/route";
import { fileOf } from "../src/views/artifacts/content";
import { money } from "../src/views/pictures/money";

describe("pictures and videos", () => {
  test("the page has its own address", () => {
    expect(parseRoute("#/pictures")).toEqual({ view: "part", id: "pictures" });
    expect(routeHash({ view: "part", id: "pictures" })).toBe("#/pictures");
  });

  test("a price reads as on the card", () => {
    expect([0.0336, 0.02, 0, 0.0995, 0.34752, 2].map(money)).toEqual(["$0.034", "$0.020", "$0.00", "$0.10", "$0.35", "$2.00"]);
  });

  test("one is saved under its title as what it is", () => {
    expect(fileOf({ title: "Fox: the red one", kind: "image", lang: "", media_type: "image/jpeg" })).toEqual({ name: "Fox the red one.jpg", type: "image/jpeg" });
    expect(fileOf({ title: "Fox", kind: "video", lang: "", media_type: "video/mp4" })).toEqual({ name: "Fox.mp4", type: "video/mp4" });
  });

  test("a video that comes home plays in the chat and opens nothing", () => {
    const line = (block: object) => [{ role: "assistant", ts: 100, meta: { objects: [block] } }] as never;
    expect(broughtBy(line({ kind: "artifact", type: "video", artifact: "a" }), 110)).toBeNull();
    expect(broughtBy(line({ kind: "artifact", type: "html", artifact: "a" }), 110)).toBe("a");
  });
});
