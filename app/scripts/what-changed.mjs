#!/usr/bin/env node
// Prints the What changed section of one version's release notes from app/changes.json, and fails
// when the version has no lines or they are not short and plain.
// Usage: node app/scripts/what-changed.mjs X.Y.Z
import { readFileSync } from "node:fs";

const MOST = 5;
const LONGEST = 60;
const CODE = /#\d|\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b|\b(PRs?|pull request|commit|API|JSON|APK|refactor(ed)?|endpoint|regression)\b|[`\u2013\u2014]|https?:/i;

const version = process.argv[2] ?? "";
const changes = JSON.parse(readFileSync(new URL("../changes.json", import.meta.url), "utf8"));
const lines = changes[version];
const wrong = !Array.isArray(lines) || !lines.length
  ? [`no lines for ${version || "(no version)"}`]
  : [
      ...(lines.length > MOST ? [`${lines.length} lines, ${MOST} at most`] : []),
      ...lines.flatMap((line) =>
        typeof line !== "string" || !line.trim() || line !== line.trim() || line.includes("\n") ? ["an empty or untrimmed line"]
        : line.length > LONGEST ? [`over ${LONGEST} characters: ${line}`]
        : CODE.test(line) ? [`not plain words: ${line}`]
        : []),
    ];
if (wrong.length) {
  for (const why of wrong) console.error(`what-changed: app/changes.json: ${why}`);
  process.exit(1);
}
console.log(["## What changed", "", ...lines.map((line) => `- ${line}`)].join("\n"));
