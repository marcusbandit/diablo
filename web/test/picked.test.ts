import { describe, expect, test } from "bun:test";
import { base64, picked } from "../src/views/skills/picked";

const file = (path: string, size: number) => ({ name: path.split("/").pop() ?? "", size, webkitRelativePath: path.includes("/") ? path : "", arrayBuffer: async () => new Uint8Array([104, 105]).buffer });

describe("the files he picks for a skill", () => {
  test("a folder goes with its paths, a large file by name, and a folder no skill needs by name", async () => {
    expect(await picked([file("tea/SKILL.md", 2), file("tea/photo.png", 900_000), file("tea/node_modules/a.js", 2), file("tea/node_modules/b/node_modules/c.js", 2), file("tea/.git/HEAD", 2)])).toEqual([
      { path: "tea/SKILL.md", data: "aGk=" },
      { path: "tea/photo.png", data: null },
      { path: "tea/node_modules", data: null },
      { path: "tea/.git", data: null },
    ]);
  });

  test("one zip goes whole, and too much at once does not go", async () => {
    expect(await picked([file("tea.zip", 5_000_000)])).toEqual([{ path: "tea.zip", data: "aGk=" }]);
    expect(await picked([file("tea.zip", 50_000_000)])).toBeNull();
  });

  test("a long one is coded in pieces", () => expect(atob(base64(new Uint8Array(100_000).fill(65))).length).toBe(100_000));
});
