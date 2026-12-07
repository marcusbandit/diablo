// A seeded fake hub on a fixed port, for the app on an emulator: adb reverse the port, then pair
// with diablo-next://pair?host=http://127.0.0.1:<port>&code=ABCD-EFGH. Every value is invented.
//   bun test/serve-hub.ts [port] [--quiet] [--long | --flight | --empty]
// --long ends the conversation on a long Markdown reply; --flight on a boarding pass; --empty starts with no conversation, reminders or list at all.
// POST /fake/busy {"on": false} ends the running turn; POST /fake/quiet clears every ask;
// POST /fake/fail makes the next line fail.
// --claude-out starts with Claude's login run out; the fake sign-in page's code is fake-code-1234.
// POST /fake/claude {"needed": true} runs it out, {"fail": "why"} fails the next sign-in start.
// --release 0.13.1=path/to.apk offers that APK as the newest app release, served at about 4 MB/s
// so the download's progress can be seen.
import { FakeHub, seed, seedFlight, seedLong } from "./fakehub";

const port = Number(process.argv.find((a) => /^\d+$/.test(a)) ?? 8799);
const hub = new FakeHub(port + 1);
hub.chatDelayMs = 9000;
seed(hub);
if (process.argv.includes("--long")) seedLong(hub);
if (process.argv.includes("--flight")) seedFlight(hub);
if (process.argv.includes("--claude-out")) hub.claude = { ...hub.claude, needed: true, since: Date.now() / 1000 - 3600 };
hub.claudeLoginMs = 1500;
hub.claudeCodeMs = 3000;
if (process.argv.includes("--empty")) {
  hub.messages = [];
  hub.busy = [];
  hub.reminders = [];
  hub.groceries = hub.groceries.filter((g) => g.state === "home");
}
if (process.argv.includes("--quiet")) {
  hub.questions = [];
  hub.tasks = hub.tasks.filter((t) => t.state !== "waiting");
  hub.busy = [];
}

const offer = (() => {
  const at = process.argv.indexOf("--release");
  if (at < 0) return null;
  const [version, path] = (process.argv[at + 1] ?? "").split("=");
  return version && path ? { version, path, tag: `app-v${version}`, name: `diablo-next-${version}.apk` } : null;
})();

function slowly(file: ReturnType<typeof Bun.file>): Response {
  const chunk = 256 * 1024;
  let at = 0;
  const body = new ReadableStream<Uint8Array>({
    async pull(c) {
      if (at >= file.size) return c.close();
      c.enqueue(new Uint8Array(await file.slice(at, at + chunk).arrayBuffer()));
      at += chunk;
      await Bun.sleep(60);
    },
  });
  return new Response(body, { headers: { "Content-Type": "application/vnd.android.package-archive", "Content-Length": String(file.size) } });
}

Bun.serve({
  port,
  idleTimeout: 0,
  async fetch(req) {
    const url = new URL(req.url);
    if (process.env.DEBUG_HUB) console.log(new Date().toISOString(), req.method, url.pathname, req.headers.get("X-Diablo-Token") ? "token" : "no token");
    if (url.pathname.startsWith("/v1/app/") && !req.headers.get("X-Diablo-Token")) return Response.json({ detail: "forbidden" }, { status: 403 });
    if (url.pathname === "/v1/app/release") {
      if (!offer) return Response.json({ release: null, checked: Date.now() / 1000, ok: true });
      const size = Bun.file(offer.path).size;
      return Response.json({
        release: { tag: offer.tag, version: offer.version, name: `Diablo next ${offer.version}`, notes: "", published: new Date().toISOString(), apk: { name: offer.name, size } },
        checked: Date.now() / 1000,
        ok: true,
      });
    }
    if (url.pathname.startsWith("/v1/app/apk/")) {
      if (!offer || url.pathname !== `/v1/app/apk/${offer.tag}`) return Response.json({ detail: "not the newest release" }, { status: 404 });
      return slowly(Bun.file(offer.path));
    }
    if (url.pathname === "/fake/busy") {
      const { on } = (await req.json().catch(() => ({ on: false }))) as { on?: boolean };
      hub.busy = on ? [{ id: 1, conv: "main", origin: "voice", since: Date.now() / 1000, words: "checking mail", step: "" }] : [];
      hub.push({ kind: "busy", turns: hub.busy, at: Date.now() / 1000 });
      return Response.json({ busy: hub.busy.length });
    }
    if (url.pathname === "/fake/claude") {
      const { needed, fail } = (await req.json().catch(() => ({}))) as { needed?: boolean; fail?: string };
      if (typeof needed === "boolean") hub.setClaudeNeeded(needed);
      if (fail) hub.claudeLoginFails = fail;
      return Response.json(hub.claude);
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
