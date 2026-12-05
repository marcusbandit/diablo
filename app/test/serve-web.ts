// Serves the exported browser build with a fake hub on the same origin, as the real hub serves
// /app. For looking at the browser build by hand: bun test/serve-web.ts [port] [--long | --flight | --empty]
import { join } from "node:path";

import { FakeHub, seed, seedFlight, seedLong } from "./fakehub";

const hub = new FakeHub();
hub.chatDelayMs = 9000;
seed(hub);
if (process.argv.includes("--long")) seedLong(hub);
if (process.argv.includes("--flight")) seedFlight(hub);
if (process.argv.includes("--empty")) {
  hub.messages = [];
  hub.busy = [];
}
const dist = process.env.DIST ?? join(import.meta.dir, "..", "dist");

const server = Bun.serve({
  port: Number(process.argv.find((a) => /^\d+$/.test(a)) ?? 0),
  idleTimeout: 0,
  async fetch(req) {
    const url = new URL(req.url);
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
