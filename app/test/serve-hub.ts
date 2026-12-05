// A seeded fake hub on a fixed port, for the app on an emulator: adb reverse the port, then pair
// with diablo-next://pair?host=http://127.0.0.1:<port>&code=ABCD-EFGH. Every value is invented.
//   bun test/serve-hub.ts [port] [--quiet] [--long | --flight | --empty]
// --long ends the conversation on a long Markdown reply; --flight on a boarding pass; --empty starts with none at all.
// POST /fake/busy {"on": false} ends the running turn; POST /fake/quiet clears every ask;
// POST /fake/fail makes the next line fail.
import { FakeHub, seed, seedFlight, seedLong } from "./fakehub";

const port = Number(process.argv.find((a) => /^\d+$/.test(a)) ?? 8799);
const hub = new FakeHub(port + 1);
hub.chatDelayMs = 9000;
seed(hub);
if (process.argv.includes("--long")) seedLong(hub);
if (process.argv.includes("--flight")) seedFlight(hub);
if (process.argv.includes("--empty")) {
  hub.messages = [];
  hub.busy = [];
}
if (process.argv.includes("--quiet")) {
  hub.questions = [];
  hub.tasks = hub.tasks.filter((t) => t.state !== "waiting");
  hub.busy = [];
}

Bun.serve({
  port,
  idleTimeout: 0,
  async fetch(req) {
    const url = new URL(req.url);
    if (url.pathname === "/fake/busy") {
      const { on } = (await req.json().catch(() => ({ on: false }))) as { on?: boolean };
      hub.busy = on ? [{ id: 1, conv: "main", origin: "voice", since: Date.now() / 1000, words: "checking mail", step: "" }] : [];
      hub.push({ kind: "busy", turns: hub.busy, at: Date.now() / 1000 });
      return Response.json({ busy: hub.busy.length });
    }
    if (url.pathname === "/fake/fail") {
      hub.chatFails.push(400);
      return Response.json({ ok: true });
    }
    if (url.pathname === "/fake/quiet") {
      for (const q of hub.questions.filter((x) => x.state === "pending")) {
        q.state = "cancelled";
        hub.push({ kind: "question", question: q, section: q.section });
      }
      for (const t of hub.tasks.filter((x) => x.state === "waiting")) {
        Object.assign(t, { state: "working", ask: null, step: "Back to work" });
        hub.push({ kind: "task", change: "updated", task: t });
      }
      return Response.json({ ok: true });
    }
    return fetch(hub.base + url.pathname + url.search, { method: req.method, headers: req.headers, body: req.body, signal: req.signal });
  },
});
console.log(`fake hub on http://127.0.0.1:${port}/`);
