import { describe, expect, test } from "bun:test";

import byVersion from "../changes.json";
import pkg from "../package.json";
import { type Change, changeList, linesBetween, MOST_LINES, openingLines } from "../src/changes";
import { compareVersions } from "../src/update";

const LIST: Change[] = [
  { version: "0.9.0", lines: ["Old thing"] },
  { version: "0.10.0", lines: ["Lamps answer faster", "Minor UI fixes"] },
  { version: "0.11.0", lines: ["Groceries remember the shop", "Minor UI fixes"] },
];

describe("what an update changed", () => {
  test("covers every version since the installed one, newest first, each line once", () => {
    expect(linesBetween(LIST, "0.9.0", "0.11.0")).toEqual(["Groceries remember the shop", "Minor UI fixes", "Lamps answer faster"]);
    expect(linesBetween(LIST, "0.10.0", "0.11.0")).toEqual(["Groceries remember the shop", "Minor UI fixes"]);
    expect(linesBetween(LIST, "0.11.0", "0.11.0")).toEqual([]);
  });

  test("a version newer than the one on offer is left out", () => {
    expect(linesBetween(LIST, "0.9.0", "0.10.0")).toEqual(["Lamps answer faster", "Minor UI fixes"]);
  });

  test("many skipped versions stay short", () => {
    const many = Array.from({ length: 9 }, (_, i) => ({ version: `1.${i}.0`, lines: [`Line ${i} a`, `Line ${i} b`] }));
    const lines = linesBetween(many, "0.1.0", "1.8.0");
    expect(lines).toHaveLength(MOST_LINES);
    expect(lines[0]).toBe("Line 8 a");
  });
});

describe("the card on opening", () => {
  test("shows after an update, with the skipped versions", () => {
    expect(openingLines(LIST, "0.9.0", "0.11.0", true)).toHaveLength(3);
  });
  test("not on a fresh install, and not twice", () => {
    expect(openingLines(LIST, null, "0.11.0", false)).toEqual([]);
    expect(openingLines(LIST, "0.11.0", "0.11.0", true)).toEqual([]);
  });
  test("an install that never remembered a version gets this one's lines", () => {
    expect(openingLines(LIST, null, "0.11.0", true)).toEqual(LIST[2].lines);
  });
});

describe("the release's own lines", () => {
  const run = (version: string) => Bun.spawnSync(["node", `${import.meta.dir}/../scripts/what-changed.mjs`, version]);

  test("the app and its package say the same version", async () => {
    const config = await Bun.file(`${import.meta.dir}/../app.config.ts`).text();
    expect(config.match(/^  version: "([^"]+)"/m)?.[1]).toBe(pkg.version);
  });

  test("this version has short plain lines, so it can be released", () => {
    const out = run(pkg.version);
    expect(out.stderr.toString()).toBe("");
    expect(out.exitCode).toBe(0);
    expect(out.stdout.toString()).toStartWith("## What changed\n\n- ");
    expect(changeList(byVersion).map((c) => c.version)).toContain(pkg.version);
  });

  test("every version with lines passes, and none is newer than the app", () => {
    for (const version of Object.keys(byVersion)) {
      expect(run(version).exitCode).toBe(0);
      expect(compareVersions(version, pkg.version)).toBeLessThanOrEqual(0);
    }
  });

  test("a version without lines is refused", () => {
    expect(run("999.0.0").exitCode).toBe(1);
    expect(run("").exitCode).toBe(1);
  });
});
