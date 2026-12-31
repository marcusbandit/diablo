// Serves the exported browser build with a fake hub on the same origin, as the real hub serves
// /app. For looking at the browser build by hand: bun test/serve-web.ts [port] [--groups | --long | --flight | --places | --mail | --work | --milim | --cues | --japanese | --empty] [--no-food | --few-days | --not-yet | --targets] [--claude-out]
// --claude-out starts with Claude's login run out; the fake sign-in page's code is fake-code-1234.
// POST /fake/claude {"needed": true} runs it out, {"fail": "why"} fails the next sign-in start.
// POST /fake/camera {"on": false} turns the room camera off, as if Diablo had.
// POST /fake/practice {"at": 6} opens that question of the fake practice (6 a line said wrong, 7 its second try, 8 a whole sentence), as if
// the ones before it were answered, -1 ends it with a recap. {"language": null} leaves the language out, as an older hub does.
// {"sample": "new-taught"} shows a practice of test/samples (coach-*.json), null goes back to the fake questions.
import { join } from "node:path";

import { addDays } from "../src/periods";
import { fakeSay, FakeHub, seed, seedCues, seedFlight, seedGroups, seedJapanese, seedLong, seedMail, seedMilim, seedPlaces, seedWork } from "./fakehub";
import { USAGE_MODES, type UsageMode } from "./fakeusage";

const hub = new FakeHub();
hub.chatDelayMs = 9000;
seed(hub);
if (process.argv.includes("--long")) seedLong(hub);
if (process.argv.includes("--groups")) seedGroups(hub);
if (process.argv.includes("--milim")) seedMilim(hub);
if (process.argv.includes("--cues")) seedCues(hub);
if (process.argv.includes("--japanese")) seedJapanese(hub);
if (process.argv.includes("--flight")) seedFlight(hub);
if (process.argv.includes("--places")) seedPlaces(hub);
if (process.argv.includes("--mail")) seedMail(hub);
if (process.argv.includes("--work")) seedWork(hub);
if (process.argv.includes("--claude-out")) hub.claude = { ...hub.claude, needed: true, since: Date.now() / 1000 - 3600 };
hub.claudeLoginMs = 1500;
hub.claudeCodeMs = 3000;
if (process.argv.includes("--empty")) {
  hub.messages = [];
  hub.busy = [];
}
if (process.argv.includes("--no-food")) hub.meals = [];
if (process.argv.includes("--targets")) hub.mealTargets = { protein_g: { low: 140, high: null } };
if (process.argv.includes("--few-days")) hub.meals = hub.meals.filter((m) => m.day >= addDays(hub.meals.at(-1)!.day, -5));
if (process.argv.includes("--not-yet")) hub.meals = hub.meals.filter((m) => m.day < hub.meals.at(-1)!.day);
if (process.argv.includes("--targets")) hub.body = { waist: [{ value: 94, ts: Date.now() / 1000 - 30 * 86400 }, { value: 92.5, ts: Date.now() / 1000 - 86400 }], weight: [{ value: 80, ts: Date.now() / 1000 - 86400 }], goal: 5 };
const dist = process.env.DIST ?? join(import.meta.dir, "..", "dist");

const server = Bun.serve({
  port: Number(process.argv.find((a) => /^\d+$/.test(a)) ?? 0),
  idleTimeout: 0,
  async fetch(req) {
    const url = new URL(req.url);
    if (url.pathname === "/fake/claude") {
      const { needed, fail } = (await req.json().catch(() => ({}))) as { needed?: boolean; fail?: string };
      if (typeof needed === "boolean") hub.setClaudeNeeded(needed);
      if (fail) hub.claudeLoginFails = fail;
      return Response.json(hub.claude);
    }
    if (url.pathname === "/fake/practice") {
      const { at, language, sample } = (await req.json().catch(() => ({}))) as { at?: number; language?: object | null; sample?: string | null };
      if (sample !== undefined) hub.coach.show(sample);
      if (language !== undefined) hub.coach.language = language;
      if (typeof at === "number") hub.coach.jump(at);
      return Response.json({ at: hub.coach.at });
    }
    if (url.pathname === "/fake/camera") {
      const { on } = (await req.json().catch(() => ({}))) as { on?: boolean };
      if (typeof on === "boolean") hub.cameraOn = on;
      return Response.json({ on: hub.cameraOn });
    }
    if (url.pathname === "/fake/usage") {
      const { mode } = (await req.json().catch(() => ({}))) as { mode?: UsageMode };
      if (mode && USAGE_MODES.includes(mode)) hub.usage = mode;
      return Response.json({ mode: hub.usage });
    }
    if (url.pathname === "/fake/say") return fakeSay(hub, req);
    if (url.pathname === "/fake/fail") {
      hub.chatFails.push(400);
      return Response.json({ ok: true });
    }
    if (url.pathname.startsWith("/v1/")) return fetch(hub.base + url.pathname + url.search, { method: req.method, headers: req.headers, body: req.body });
    const file = Bun.file(join(dist, url.pathname));
    return (await file.exists()) && url.pathname !== "/" ? new Response(file) : new Response(Bun.file(join(dist, "index.html")));
  },
});
console.log(`http://127.0.0.1:${server.port}/`);
