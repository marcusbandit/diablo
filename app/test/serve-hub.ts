// A seeded fake hub on a fixed port, for the app on an emulator: adb reverse the port, then pair
// with diablo-next://pair?host=http://127.0.0.1:<port>&code=ABCD-EFGH. Every value is invented.
//   bun test/serve-hub.ts [port] [--quiet] [--long | --flight | --places | --mail | --work | --milim | --cues | --empty | --days | --groups]
// --japanese ends it on replies with kanji, for the furigana over them.
// --cues ends it on replies with expression cues, for the Voice cues switch.
// --days holds only a conversation from nine days back to now, so the day lines show; --long ends it on a long Markdown reply; --flight on a boarding pass; --empty starts with no conversation, reminders or list at all.
// POST /fake/busy {"on": false} ends the running turn; POST /fake/quiet clears every ask;
// POST /fake/fail makes the next line fail; POST /fake/restart {"seconds": 20} restarts it, down that long.
// --claude-out starts with Claude's login run out; the fake sign-in page's code is fake-code-1234.
// POST /fake/claude {"needed": true} runs it out, {"fail": "why"} fails the next sign-in start.
// --wake <dir> serves the wake word models in <dir> (melspectrogram.onnx, embedding_model.onnx,
// diablo.onnx with diablo.json, milim.onnx with milim.json) the way GET /v1/wake does.
// --heard "words" is what the fake speech to text hears in every clip; speech is a short hum, or one of
// --hum <seconds>. POST /fake/mute {"on": true} makes every voice fail. POST /fake/reply {"text": "..."}
// is what the next reply says, and what the app tells of a reply it read aloud is printed.
// The hook audit's upload is taken and dropped. Hook names are invented, or with --real-names made by the
// real hub/parts/phone/hooknames.py through this box's claude login and kept in a temporary folder.
// POST /fake/practice {"sample": "new-taught"} shows a practice of test/samples (coach-*.json), null goes back to the fake questions.
// --latency 120 holds every answer back that long; --history 300 puts that many turns before the newest line.
// --write 40 writes each reply out piece by piece, one every 40 ms, so its words stream; a line with the word
// long in it gets a long reply, and one with the word note in it is told what he is doing first.
// --release 0.13.1=path/to.apk offers that APK as the newest app release, served at about 4 MB/s
// so the download's progress can be seen.
import { fakeSay, FakeHub, LONG_REPLY, seed, seedCues, seedDays, seedFlight, seedGroups, seedHistory, seedJapanese, seedLong, seedMail, seedMilim, seedPlaces, seedWork } from "./fakehub";
import { USAGE_MODES, type UsageMode } from "./fakeusage";

const port = Number(process.argv.find((a) => /^\d+$/.test(a)) ?? 8799);
const hub = new FakeHub(port + 1);
hub.hubs = [`http://127.0.0.1:${port}`];
hub.chatDelayMs = 9000;
seed(hub);
if (process.argv.includes("--long")) seedLong(hub);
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
if (process.argv.includes("--days")) seedDays(hub);
if (process.argv.includes("--groups")) seedGroups(hub);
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

const arg = (flag: string) => {
  const at = process.argv.indexOf(flag);
  return at < 0 ? null : (process.argv[at + 1] ?? null);
};
const wakeDir = arg("--wake");
const latency = Number(arg("--latency") ?? 0);
if (arg("--history")) seedHistory(hub, Number(arg("--history")));
if (arg("--write")) {
  hub.writeMs = Number(arg("--write"));
  hub.chatDelayMs = 0;
}
const realNames = process.argv.includes("--real-names");
const repo = new URL("../..", import.meta.url).pathname;
const namesDir = realNames ? (await import("node:fs")).mkdtempSync(`${(await import("node:os")).tmpdir()}/fake-hook-names-`) : "";
const python = process.env.DIABLO_PYTHON ?? `${repo}.venv-voice/bin/python`;
const NAME_PY = [
  "import asyncio, json, sys",
  "from hub.parts.phone import hooknames",
  "b = json.load(sys.stdin)",
  "print(json.dumps(asyncio.run(hooknames.name_app(b['package'], b.get('label'), b['hooks']))) if b.get('hooks') is not None else json.dumps({'apps': hooknames.names()}))",
].join("\n");
/** Hook names made up on the spot: the raw name's last word, spaced out. */
const invented: Record<string, Record<string, string>> = {};

const recipes: { name: string; app: string; hook: string; description: string }[] = [];

async function hookNames(body: { package?: string; hooks?: { id: string; name: string }[] } | null): Promise<unknown> {
  if (realNames) {
    const run = Bun.spawn([python, "-c", NAME_PY], { cwd: repo, env: { ...process.env, DIABLO_HUB_PHONE: namesDir }, stdin: new Blob([JSON.stringify(body ?? {})]), stdout: "pipe", stderr: "inherit" });
    return JSON.parse(await new Response(run.stdout).text());
  }
  if (!body?.package || !body.hooks) return { apps: invented };
  const mine = (invented[body.package] ??= {});
  for (const h of body.hooks) {
    const word = h.name.split(/[.|/]/).filter(Boolean).pop() ?? h.name;
    mine[h.id] ??= `Opens ${word.replace(/([a-z])([A-Z])/g, "$1 $2").toLowerCase()}`;
  }
  return { package: body.package, names: mine, missing: 0 };
}
const heard = arg("--heard") ?? "What is on today";

async function wakeManifest(): Promise<unknown> {
  const files: Record<string, { sha256: string; size: number }> = {};
  const words: Record<string, { file: string; threshold: number; patience: number }> = {};
  if (wakeDir) {
    for (const name of ["melspectrogram.onnx", "embedding_model.onnx", "diablo.onnx", "milim.onnx"]) {
      const f = Bun.file(`${wakeDir}/${name}`);
      if (!(await f.exists())) continue;
      const hash = new Bun.CryptoHasher("sha256").update(await f.arrayBuffer()).digest("hex");
      files[name] = { sha256: hash, size: f.size };
      const word = name.replace(/\.onnx$/, "");
      const meta = Bun.file(`${wakeDir}/${word}.json`);
      if (word !== "melspectrogram" && word !== "embedding_model" && (await meta.exists())) {
        const m = (await meta.json()) as { threshold: number; patience?: number };
        words[word] = { file: name, threshold: m.threshold, patience: m.patience ?? 2 };
      }
    }
  }
  const ready = "melspectrogram.onnx" in files && "embedding_model.onnx" in files && Object.keys(words).length > 0;
  return { ready, files, words };
}

const humS = Number(arg("--hum") ?? 0.5);
let mute = false;

/** A soft hum at 24 kHz, standing in for his voice. */
function hum(): ArrayBuffer {
  const rate = 24000;
  const n = Math.round(rate * humS);
  const out = new DataView(new ArrayBuffer(44 + n * 2));
  const text = (at: number, s: string) => [...s].forEach((c, i) => out.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF");
  out.setUint32(4, 36 + n * 2, true);
  text(8, "WAVEfmt ");
  out.setUint32(16, 16, true);
  out.setUint16(20, 1, true);
  out.setUint16(22, 1, true);
  out.setUint32(24, rate, true);
  out.setUint32(28, rate * 2, true);
  out.setUint16(32, 2, true);
  out.setUint16(34, 16, true);
  text(36, "data");
  out.setUint32(40, n * 2, true);
  for (let i = 0; i < n; i++) out.setInt16(44 + i * 2, Math.round(Math.sin((2 * Math.PI * 220 * i) / rate) * 3000), true);
  return out.buffer as ArrayBuffer;
}

Bun.serve({
  port,
  idleTimeout: 0,
  async fetch(req) {
    const url = new URL(req.url);
    if (process.env.DEBUG_HUB) console.log(new Date().toISOString(), req.method, url.pathname, req.headers.get("X-Diablo-Token") ? "token" : "no token");
    if (/^\/v1\/(app|wake|stt|speech|hearing)/.test(url.pathname) && !req.headers.get("X-Diablo-Token")) return Response.json({ detail: "forbidden" }, { status: 403 });
    if (url.pathname === "/v1/wake") return Response.json(await wakeManifest());
    if (url.pathname.startsWith("/v1/wake/") && wakeDir) {
      const f = Bun.file(`${wakeDir}/${url.pathname.slice("/v1/wake/".length).replace(/[^a-z_.]/g, "")}`);
      return (await f.exists()) ? new Response(f) : Response.json({ detail: "no such wake file" }, { status: 404 });
    }
    if (url.pathname === "/v1/hearing") return Response.json({ words: [] });
    if (url.pathname === "/v1/phone/hooks" && req.method === "POST") {
      await req.arrayBuffer();
      return Response.json({ ok: true, apps: 0 });
    }
    if (url.pathname === "/v1/phone/recipes") {
      if (req.method === "POST") {
        const b = (await req.json()) as { app: string; hook: string; title: string };
        const name = b.title.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
        const at = recipes.findIndex((r) => r.app === b.app && r.hook === b.hook);
        const row = { name, app: b.app, hook: b.hook, description: b.title };
        if (at < 0) recipes.push(row);
        else recipes[at] = row;
        return Response.json({ ok: true, name, replaced: at >= 0 });
      }
      const app = url.searchParams.get("app");
      return Response.json({ recipes: recipes.filter((r) => !app || r.app === app) });
    }
    if (url.pathname.startsWith("/v1/phone/recipes/") && req.method === "DELETE") {
      const at = recipes.findIndex((r) => r.name === decodeURIComponent(url.pathname.split("/").pop() ?? ""));
      if (at < 0) return Response.json({ detail: "no recipe by that name" }, { status: 404 });
      recipes.splice(at, 1);
      return Response.json({ ok: true });
    }
    if (url.pathname === "/v1/phone/hooks/names") {
      const body = req.method === "POST" ? ((await req.json()) as { package?: string; hooks?: { id: string; name: string }[] }) : null;
      return Response.json(await hookNames(body));
    }
    if (url.pathname === "/v1/stt" && req.method === "POST") {
      const clip = await req.arrayBuffer();
      if (process.env.DEBUG_HUB) console.log("stt clip", clip.byteLength, "bytes");
      return Response.json({ text: heard, language: "en", backend: "fake" });
    }
    if (url.pathname === "/v1/speech" && req.method === "POST") {
      const body = (await req.json()) as { text: string; persona?: string };
      if (process.env.DEBUG_HUB) console.log("speech", body.persona ?? "(whoever)", JSON.stringify(body.text));
      if (mute) return Response.json({ detail: "no voice answers" }, { status: 502 });
      return new Response(hum(), { headers: { "Content-Type": "audio/wav" } });
    }
    // His take and the model line of a pitch retry, whole or one mora: a hum the phone can play, where the shared fake has a stub.
    if (url.pathname === "/v1/coach/say" && req.headers.get("X-Diablo-Token")) {
      console.log("practice say", url.searchParams.get("text"), url.searchParams.get("slow") ? "slow" : "");
      return new Response(hum(), { headers: { "Content-Type": "audio/wav" } });
    }
    const clip = url.pathname.match(/^\/v1\/coach\/(model|take)\/([^/]+)$/);
    if (clip && req.headers.get("X-Diablo-Token")) {
      const mora = url.searchParams.get("mora");
      console.log("practice clip", clip[1], decodeURIComponent(clip[2]), mora == null ? "whole" : `mora ${mora}`);
      return new Response(hum(), { headers: { "Content-Type": "audio/wav" } });
    }
    if (url.pathname === "/v1/voice/sum-up" && req.method === "POST") {
      const body = (await req.json()) as { text: string; place?: string };
      console.log("sum up", body.place ?? "", body.text.length, "characters");
      return Response.json({ say: mute ? "" : "That ran long. The shelf takes three oak boards. The rest is in the chat.", via: "fake", ms: 1 });
    }
    if (url.pathname === "/v1/voice/place" && req.method === "POST") {
      console.log("played", JSON.stringify(await req.json()));
      return Response.json({ ok: true });
    }
    if (url.pathname === "/fake/mute") {
      mute = ((await req.json().catch(() => ({}))) as { on?: boolean }).on === true;
      return Response.json({ mute });
    }
    if (url.pathname === "/fake/reply") {
      hub.replies.push(((await req.json()) as { text: string }).text);
      return Response.json({ ok: true });
    }
    if (url.pathname === "/v1/app/release") {
      if (!offer) return Response.json({ release: null, changes: [], checked: Date.now() / 1000, ok: true });
      const size = Bun.file(offer.path).size;
      return Response.json({
        release: { tag: offer.tag, version: offer.version, name: `Diablo next ${offer.version}`, notes: "", published: new Date().toISOString(), apk: { name: offer.name, size } },
        changes: [
          { version: offer.version, lines: ["Reminders can repeat every week", "Groceries remember the shop"] },
          { version: "0.49.5", lines: ["The example card is easier to read"] },
        ],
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
    if (url.pathname === "/fake/restart") {
      const { seconds } = (await req.json().catch(() => ({}))) as { seconds?: number };
      hub.restart((seconds ?? 20) * 1000);
      return Response.json({ ok: true });
    }
    if (url.pathname === "/fake/practice") {
      const { at, paused, sample } = (await req.json().catch(() => ({}))) as { at?: number; paused?: boolean; sample?: string | null };
      if (sample !== undefined) hub.coach.show(sample);
      if (typeof at === "number") Object.assign(hub.coach, { on: at >= 0, at: Math.max(0, at) });
      if (typeof paused === "boolean") hub.coach.paused = paused;
      hub.push({ kind: "coach", at: Date.now() / 1000 });
      return Response.json({ at: hub.coach.at });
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
    if (latency && url.pathname.startsWith("/v1/")) await Bun.sleep(latency);
    if (hub.writeMs && url.pathname === "/v1/chat" && req.method === "POST") {
      const { text } = (await req.clone().json()) as { text?: string };
      if (/\blong\b/i.test(text ?? "")) hub.replies.push(LONG_REPLY);
      if (/\bnote\b/i.test(text ?? "")) hub.noteFirst = "Let me look at the shelf plan first.";
    }
    const out = await fetch(hub.base + url.pathname + url.search, { method: req.method, headers: req.headers, body: req.body, signal: req.signal });
    if (process.env.DEBUG_HUB && out.status >= 400) console.log(new Date().toISOString(), req.method, url.pathname, out.status);
    return out;
  },
});
console.log(`fake hub on http://127.0.0.1:${port}/`);
