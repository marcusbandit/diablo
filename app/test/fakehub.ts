// A hub that answers the calls the engine makes, in memory, on a free local port. Every value in
// it is invented.
import type { Server } from "bun";

import type { ApprovalRule, Block, BusyTurn, Message, Question, Section, Task } from "../src/engine/wire";

import library from "./exercises.json";

export const CODE = "ABCD-EFGH";

export const section = (id: string, name: string, position: number): Section => ({
  id,
  name,
  icon: "flame",
  accent: "#ff4d2e",
  brief: "",
  position,
  hidden: false,
  deleted: false,
  updated: 0,
});

export class FakeHub {
  server: Server<undefined>;
  /** Answers 502 to everything, and closes streams, while true. */
  down = false;
  /** The next chat calls answer with these statuses, one each, instead of running. */
  chatFails: number[] = [];
  tokens = new Set<string>(["tok-known"]);
  sections: Section[] = [section("diablo", "Diablo", 0), section("workout", "Workout", 1)];
  messages: (Message & { section: string })[] = [];
  questions: Question[] = [];
  /** Standing approvals, newest first, revoked ones too. */
  rules: ApprovalRule[] = [];
  tasks: Task[] = [];
  busy: BusyTurn[] = [];
  /** The client id of every chat call, the refused ones too, in order. */
  attempts: string[] = [];
  /** Every line chat received, in order, with its client id. */
  received: { text: string; clientId: string }[] = [];
  revoked: number[] = [];
  /** Sections whose messages answer 404, like one deleted between two calls. */
  broken = new Set<string>();
  /** The workout room's sessions, newest last: invented sets and reps. */
  workout: { id: string; exercise: string; sets: number[]; at: string; open: boolean }[] = [
    { id: "s-1", exercise: "squats", sets: [15, 15, 12], at: "10:40", open: false },
    { id: "s-2", exercise: "inverted rows", sets: [8, 8, 7], at: "13:05", open: false },
  ];
  workoutRecent = ["push-ups", "squats", "inverted rows", "plank"];
  /** The groceries room's rows: invented items. */
  groceries: { id: number; name: string; state: "need" | "got" | "home" | "used" | "tossed" | "dropped" }[] = [
    { id: 1, name: "Oat milk", state: "need" },
    { id: 2, name: "Rye bread", state: "need" },
    { id: 3, name: "Apples", state: "got" },
    { id: 4, name: "Lentils", state: "home" },
  ];
  groceriesOften = [{ name: "Carrots", times: 5 }, { name: "Yoghurt", times: 3 }];
  private nextId = 1;
  private nextDevice = 1;
  private streams = new Set<ReadableStreamDefaultController<Uint8Array>>();
  private seen = new Map<string, { id: number; user_id: number; reply: string }>();

  /** How long a chat turn takes; while it runs the hub reports it as busy, like the real one. */
  chatDelayMs = 0;

  constructor(port = 0) {
    this.server = Bun.serve({ port, idleTimeout: 0, fetch: (req) => this.handle(req) });
  }

  get base() {
    return `http://127.0.0.1:${this.server.port}`;
  }

  stop() {
    this.closeStreams();
    this.server.stop(true);
  }

  workoutPanel(): Block[] {
    return [workoutLogger(this.workout, this.workoutRecent)];
  }

  /** Stores a message as the hub would, and tells the stream. */
  say(text: string, sectionId = "diablo", role = "assistant", meta: Record<string, unknown> = {}): Message {
    const m = { id: this.nextId++, role, text, ts: Date.now() / 1000, meta: { section: sectionId, ...meta }, section: sectionId };
    this.messages.push(m);
    return m;
  }

  push(event: Record<string, unknown>) {
    const data = new TextEncoder().encode(`data: ${JSON.stringify(event)}\n\n`);
    for (const c of this.streams) c.enqueue(data);
  }

  closeStreams() {
    for (const c of this.streams) {
      try {
        c.close();
      } catch {
        // already closed
      }
    }
    this.streams.clear();
  }

  get streaming() {
    return this.streams.size;
  }

  private json(body: unknown, status = 200) {
    return Response.json(body, { status });
  }

  private async handle(req: Request): Promise<Response> {
    const url = new URL(req.url);
    const path = url.pathname;
    if (this.down) return new Response("down", { status: 502 });
    if (path === "/v1/health") return this.json({ ok: true, role: "pi" });
    if (path === "/v1/pair" && req.method === "POST") {
      const body = (await req.json()) as { code: string; name: string };
      if (body.code !== CODE) return this.json({ detail: "that code is wrong, used or expired" }, 403);
      const token = `tok-${this.nextDevice}`;
      this.tokens.add(token);
      return this.json({ token, device: { id: this.nextDevice++, name: body.name }, hub: "fake" });
    }
    const token = req.headers.get("X-Diablo-Token") ?? url.searchParams.get("token");
    if (!token || !this.tokens.has(token)) return this.json({ detail: "forbidden" }, 403);

    if (path === "/v1/events") {
      let held: ReadableStreamDefaultController<Uint8Array>;
      const stream = new ReadableStream<Uint8Array>({
        start: (c) => {
          held = c;
          this.streams.add(c);
          c.enqueue(new TextEncoder().encode("retry: 3000\n\n"));
        },
        cancel: () => void this.streams.delete(held),
      });
      return new Response(stream, { headers: { "Content-Type": "text/event-stream" } });
    }
    if (path === "/v1/sections") return this.json({ sections: this.sections });
    const msgs = path.match(/^\/v1\/sections\/([^/]+)\/messages$/);
    if (msgs) {
      const id = decodeURIComponent(msgs[1]);
      if (this.broken.has(id)) return this.json({ detail: "no such section" }, 404);
      const after = Number(url.searchParams.get("after") ?? 0);
      const before = Number(url.searchParams.get("before") ?? 0);
      const limit = Number(url.searchParams.get("limit") ?? 100);
      let list = this.messages.filter((m) => m.section === id && m.id > after && (before <= 0 || m.id < before));
      list = after > 0 ? list.slice(0, limit) : list.slice(-limit);
      return this.json({ messages: list.map(({ section: _s, ...m }) => m) });
    }
    if (path === "/v1/chat" && req.method === "POST") {
      const body = (await req.json()) as { text: string; section: string; client_id: string };
      this.attempts.push(body.client_id);
      const fail = this.chatFails.shift();
      if (fail) return this.json({ detail: `failed with ${fail}` }, fail);
      const again = this.seen.get(body.client_id);
      if (again) return this.json({ ...again, section: body.section, objects: [] });
      this.received.push({ text: body.text, clientId: body.client_id });
      const user = this.say(body.text, body.section, "user", { client_id: body.client_id });
      if (this.chatDelayMs) await this.slowTurn(body.section);
      const reply = this.say(`Heard: ${body.text}`, body.section);
      const out = { id: reply.id, user_id: user.id, reply: reply.text };
      this.seen.set(body.client_id, out);
      return this.json({ ...out, section: body.section, objects: [] });
    }
    if (path === "/v1/questions") {
      const states = (url.searchParams.get("state") ?? "pending").split(",");
      return this.json({ questions: this.questions.filter((q) => states.includes(q.state)) });
    }
    const answer = path.match(/^\/v1\/questions\/([^/]+)\/answer$/);
    if (answer) {
      const q = this.questions.find((x) => x.id === answer[1]);
      if (!q) return this.json({ detail: "no such question" }, 404);
      if (q.state !== "pending") return this.json({ detail: "already answered" }, 409);
      const given = (await req.json().catch(() => ({}))) as { choices?: number[]; text?: string; always?: boolean };
      if (given.always && !q.approval?.always) return this.json({ detail: "this question cannot be answered always" }, 400);
      const choices = given.always ? [q.approval?.approve ?? 0] : (given.choices ?? []);
      q.state = "answered";
      q.answer = { choices, labels: choices.map((i) => q.options[i]?.label ?? ""), text: given.text ?? "", at: Date.now() / 1000, ...(given.always ? { always: true } : {}) };
      if (given.always && q.approval) this.rules.unshift(rule(this.rules.length + 1, q.approval.kind, q.approval.target, q.approval.scope, Date.now() / 1000));
      this.push({ kind: "question", question: q, section: q.section });
      const reply = this.say("Noted.", q.section ?? "diablo");
      return this.json({ reply: reply.text, id: reply.id, user_id: 0, section: q.section, objects: [] });
    }
    if (path === "/v1/approvals/rules") return this.json({ rules: this.rules.filter((r) => r.revoked == null) });
    const revoke = path.match(/^\/v1\/approvals\/rules\/(\d+)$/);
    if (revoke && req.method === "DELETE") {
      const r = this.rules.find((x) => x.id === Number(revoke[1]));
      if (!r) return this.json({ detail: "no such rule" }, 404);
      r.revoked ??= Date.now() / 1000;
      return this.json({ rule: r });
    }
    if (path === "/v1/tasks") return this.json({ tasks: this.tasks });
    if (path === "/v1/sections/workout/panel") return this.json({ section: "workout", objects: this.workoutPanel(), generated: Date.now() / 1000 });
    if (path === "/v1/sections/groceries/panel") return this.json({ section: "groceries", objects: [this.groceriesBlock()], generated: Date.now() / 1000 });
    if (path === "/v1/act" && req.method === "POST") {
      const body = (await req.json()) as { module: string; action: string; args: Record<string, unknown> };
      if (body.module === "groceries") return this.groceriesAct(body.action, body.args);
      if (body.module !== "workout") return this.json({ detail: "no module" }, 404);
      const open = this.workout.find((w) => w.open);
      if (body.action === "close") {
        if (!open) return this.json({ detail: "no session is open" }, 400);
        open.open = false;
      } else {
        const exercise = String(body.args.exercise ?? open?.exercise ?? "push-ups");
        const reps = body.action === "sets" ? (body.args.reps as number[]) : [Number(body.args.did)];
        if (open && open.exercise === exercise) open.sets.push(...reps);
        else {
          if (open) open.open = false;
          this.workout.push({ id: `s-${this.workout.length + 1}`, exercise, sets: reps, at: "15:20", open: true });
        }
        this.workoutRecent = [exercise, ...this.workoutRecent.filter((x) => x !== exercise)];
      }
      return this.json({ ok: true, message: "logged", panel: { objects: this.workoutPanel() } });
    }
    if (path === "/v1/busy") return this.json({ kind: "busy", turns: this.busy, at: Date.now() / 1000 });
    if (path === "/v1/facts") return this.json({ facts: [{ id: 1, ts: 1, text: "Alex Example likes tea.", tags: [] }] });
    const device = path.match(/^\/v1\/devices\/(\d+)$/);
    if (device && req.method === "DELETE") {
      this.revoked.push(Number(device[1]));
      return this.json({ ok: true });
    }
    return this.json({ detail: "not found" }, 404);
  }

  /** A turn that takes `chatDelayMs`, told to the stream the way the hub tells it. */
  private async slowTurn(sectionId: string) {
    const conv = sectionId === "diablo" ? "main" : `sec-${sectionId}`;
    const turn: BusyTurn = { id: Date.now(), conv, origin: "phone", since: Date.now() / 1000, words: "thinking", step: "" };
    this.busy = [...this.busy, turn];
    this.push({ kind: "busy", turns: this.busy, at: Date.now() / 1000 });
    this.push({ kind: "turn", section: sectionId, state: "thinking" });
    await new Promise((r) => setTimeout(r, this.chatDelayMs / 2));
    turn.words = "the lights";
    turn.step = "hue_light: corner lamp";
    this.push({ kind: "busy", turns: this.busy, at: Date.now() / 1000 });
    this.push({ kind: "turn", section: sectionId, state: "doing", step: turn.step, tool: "lights" });
    await new Promise((r) => setTimeout(r, this.chatDelayMs / 2));
    this.busy = this.busy.filter((b) => b !== turn);
    this.push({ kind: "busy", turns: this.busy, at: Date.now() / 1000 });
    this.push({ kind: "turn", section: sectionId, state: "done" });
  }

  groceriesBlock(): Block {
    const rows = (state: string) => this.groceries.filter((x) => x.state === state).map(({ id, name }) => ({ id, name }));
    const listed = new Set(this.groceries.filter((x) => x.state === "need" || x.state === "got").map((x) => x.name.toLowerCase()));
    return { kind: "groceries", title: "Groceries", need: rows("need"), got: rows("got"), home: rows("home"), often: this.groceriesOften.filter((o) => !listed.has(o.name.toLowerCase())) };
  }

  private groceriesAct(action: string, args: Record<string, unknown>) {
    const next: Record<string, string> = { bought: "got", unbought: "need", remove: "dropped", used: "used", tossed: "tossed" };
    if (action === "add") {
      const name = String(args.name ?? "").trim();
      if (!name) return this.json({ detail: "nothing to add" }, 502);
      if (!this.groceries.some((x) => x.state === "need" && x.name.toLowerCase() === name.toLowerCase()))
        this.groceries.push({ id: this.groceries.length + 1, name: name.charAt(0).toUpperCase() + name.slice(1), state: "need" });
    } else if (action === "clear") {
      for (const x of this.groceries) if (x.state === "got") x.state = "home";
    } else if (next[action]) {
      const row = this.groceries.find((x) => x.id === args.id);
      if (!row) return this.json({ detail: "no such item" }, 502);
      row.state = next[action] as typeof row.state;
    } else return this.json({ detail: "no action" }, 400);
    return this.json({ ok: true, message: "done", panel: { objects: [this.groceriesBlock()] } });
  }
}

type Entry = { id: string; name: string; group: string; timed: boolean };

export function workoutLogger(sessions: FakeHub["workout"], recentIds: string[]): Block {
  const byId = new Map((library as Entry[]).map((e) => [e.id, e]));
  const view = (w: FakeHub["workout"][number]) => {
    const e = byId.get(w.exercise)!;
    return { id: w.id, exercise: w.exercise, name: e.name, timed: e.timed, sets: w.sets, at: w.at, open: w.open };
  };
  const open = sessions.find((w) => w.open);
  const recent = recentIds.map((id) => byId.get(id)!).filter(Boolean);
  const defaults = ["push-ups", "squats", "inverted rows", "plank", "lunges", "sit-ups", "glute bridges", "burpees"]
    .filter((id) => !recentIds.includes(id))
    .map((id) => byId.get(id)!);
  const last = sessions[sessions.length - 1];
  return {
    kind: "sets",
    title: "Sets and reps",
    current: open ? { ...view(open), suggest: open.sets[open.sets.length - 1] } : null,
    last: last ? { exercise: last.exercise, name: byId.get(last.exercise)!.name, did: last.sets[last.sets.length - 1], timed: byId.get(last.exercise)!.timed } : null,
    today: [...sessions].reverse().map(view),
    sets_today: sessions.reduce((n, w) => n + w.sets.length, 0),
    recent,
    defaults,
    library,
  };
}

export function question(id: string, extra: Partial<Question> = {}): Question {
  return {
    kind: "question",
    id,
    header: "Lamp",
    question: "Dim the desk lamp?",
    options: [{ label: "Yes" }, { label: "No" }],
    recommended: 0,
    multi: false,
    allow_text: false,
    state: "pending",
    section: "diablo",
    message: null,
    conv: "main",
    ...extra,
  };
}

export function rule(id: number, kind: string, target: string, label: string, created: number, uses = 0): ApprovalRule {
  return { id, kind, target, detail: "", name: "", label, created, since: "28 Nov 2026", source: "question q0", uses, last_used: null, revoked: null };
}

export function task(id: string, state: Task["state"]): Task {
  return {
    id,
    title: "Fix the example",
    kind: "partner",
    machine: "box",
    state,
    step: "",
    started_at: 1,
    finished_at: null,
    seen_at: null,
    updated_at: 1,
    links: { pr: "", pr_number: null, pr_state: "", issue: "", thread: "" },
    result: "",
    source: "tool",
  };
}

/** Waits until `check` holds, or fails after `ms`. */
export async function until(check: () => boolean, ms = 3000): Promise<void> {
  const end = Date.now() + ms;
  while (!check()) {
    if (Date.now() > end) throw new Error("timed out waiting");
    await new Promise((r) => setTimeout(r, 10));
  }
}

/**
 * A day in the hub, for looking at the app on an emulator or in a browser: a conversation with
 * steps, Markdown and an ask inline, a single and a multi question and a mail approval waiting,
 * running and waiting work, and a turn in progress. Every value is invented.
 */
export function seed(hub: FakeHub, now = Date.now() / 1000) {
  hub.say("Turn the corner lamp blue", "diablo", "user");
  hub.say("Done, sir. The corner lamp is blue, the others are off.", "diablo", "assistant", { steps: [{ step: "hue_light: corner lamp", tool: "lights" }] });
  hub.say("How is the example build?", "diablo", "user");
  const reply = hub.say(
    "Halfway. **About four minutes**, then I'll merge it if you say so.\n\n- tests pass on `main`\n- one review finding left, a *small* one",
    "diablo",
    "assistant",
    { steps: [{ step: "Bash: buildq status", tool: "a command" }, { step: "t3_thread_read on box: example", tool: "T3 on box" }] },
  );
  const merge = question("q00000001", {
    header: "Merge",
    question: "Merge #42 into main?",
    options: [{ label: "Merge" }, { label: "Later" }],
    recommended: 0,
    message: reply.id,
    created: now - 120,
    approval: {
      fields: [
        { label: "Repo", value: "example/widgets" },
        { label: "Pull request", value: "#42 Fix the example build" },
      ],
      body: "",
      cut: false,
      approve: 0,
      always: true,
      kind: "merge_pr",
      target: "example/widgets",
      scope: "Merge pull requests in example/widgets",
      always_label: "Always merge pull requests in example/widgets",
    },
  });
  reply.meta = { ...reply.meta, objects: [merge] };
  const rooms = question("q00000002", {
    header: "Question",
    question: "Which rooms should the den show first?",
    options: [
      { label: "Workout", description: "Sets today and the logger" },
      { label: "Groceries", description: "What to buy, ticked in the shop" },
      { label: "Lights", description: "The lamps and their colours" },
    ],
    recommended: 1,
    multi: true,
    allow_text: true,
    created: now - 600,
  });
  const mail = question("q00000003", {
    header: "Mail",
    question: "Send the reply to Alex Example?",
    options: [{ label: "Send it" }, { label: "Don't send" }],
    recommended: null,
    conv: "mail-approval-3",
    created: now - 1800,
    approval: {
      fields: [
        { label: "To", value: "Alex Example <alex@example.com>" },
        { label: "Subject", value: "Re: Friday" },
      ],
      body: "Hi Alex,\n\nFriday at ten works. I will bring the drawings and the sample board.\n\nDiablo",
      cut: false,
      approve: 0,
      always: true,
      kind: "mail.reply",
      target: "alex@example.com",
      scope: "Reply to Alex Example past the limit",
      always_label: "Always reply to Alex Example past the limit",
    },
  });
  const lamp = question("q00000004", { state: "answered", answer: { choices: [0], labels: ["Yes"], at: now - 7200 }, created: now - 7300 });
  const ruled = question("q00000005", {
    header: "Merge",
    question: "Merge #41 into main?",
    options: [{ label: "Merge" }, { label: "Later" }],
    state: "answered",
    answer: { choices: [0], labels: ["Merge"], source: "always", rule: 1, because: "Approved because you said always on 28 Nov 2026.", at: now - 5400 },
    created: now - 5400,
  });
  hub.questions = [merge, rooms, mail, lamp, ruled];
  hub.rules = [
    rule(2, "send_mail", "sam@example.com", "Send mail to Sam Example", now - 3600),
    rule(1, "merge_pr", "example/gadgets", "Merge pull requests in example/gadgets", now - 86400, 3),
  ];
  hub.tasks = [
    { ...task("t-mail", "working"), title: "Sorting mail", step: "Reading the inbox", started_at: now - 240, updated_at: now - 30 },
    {
      ...task("t-build", "waiting"),
      title: "Example build",
      step: "Waiting on you",
      started_at: now - 900,
      updated_at: now - 60,
      links: { pr: "https://example.com/pr/42", pr_number: 42, pr_state: "open", issue: "", thread: "" },
      ask: {
        kind: "question",
        id: "req-1",
        header: "Ship",
        question: "Ship it tonight or after the review?",
        options: [
          { label: "Tonight", description: "Live in ten minutes, fixes follow" },
          { label: "After review", description: "Two findings are still open, both small", recommended: true },
          { label: "Drop it", description: "Close the PR, keep the branch" },
        ],
        multi: false,
        more: 0,
      },
    },
    { ...task("t-backup", "queued"), title: "Nightly backup", started_at: null, updated_at: now - 100 },
    { ...task("t-fix", "done"), title: "Fix the example", result: "Merged", started_at: now - 3000, finished_at: now - 600, updated_at: now - 600 },
  ];
  hub.busy = [{ id: 1, conv: "main", origin: "voice", since: now - 40, words: "checking mail", step: "mail_read: inbox" }];
}
