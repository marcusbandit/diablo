// The hub's wire types, as docs/api.md describes them.

export type Section = {
  id: string;
  name: string;
  icon: string;
  accent: string;
  brief: string;
  position: number;
  hidden: boolean;
  deleted: boolean;
  updated: number;
  panels?: string[];
  /** False while every component behind it is off or never used (docs/components.md). */
  on?: boolean;
};

export type Role = "user" | "assistant" | "system" | string;

export type Message = {
  id: number;
  role: Role;
  text: string;
  ts: number;
  /** The client it came from or was answered on: web, phone, voice, telegram, hub and so on. */
  source?: string;
  meta?: Record<string, unknown> | null;
  threads?: string[];
};

/** A message he pinned; `pinned` is when. */
export type Pin = { id: number; ts: number; role: Role; text: string; section: string; persona: string; pinned: number };

/** A line of the history: `channel` is where it was said, `section` is empty when it has none. */
export type HistoryLine = {
  id: number;
  ts: number;
  role: Role;
  text: string;
  channel: string;
  section: string;
  persona: string;
  spoken?: boolean;
};

export type HistoryPage = {
  messages: HistoryLine[];
  more: boolean;
  channels?: Record<string, number>;
  personas?: Record<string, number>;
};

/** A block from a reply's `objects` or a panel. Told apart by `kind`; unknown kinds are skipped. */
export type Block = { kind: string; [field: string]: unknown };

export type Paired = { token: string; deviceId: number; device: string; hub: string };

export type ChatReply = {
  reply: string;
  id: number;
  userId: number;
  section: string;
  objects: Block[];
  threads: { id: string; title: string }[];
};

export type Device = {
  id: number;
  name: string;
  kind?: string;
  created?: number;
  last_seen?: number | null;
  current?: boolean;
};

export type TaskState = "queued" | "working" | "waiting" | "done" | "failed";

/** Work Diablo runs or watches: a T3 thread or a job of his own, kept by the hub with no model turn. */
export type Task = {
  id: string;
  title: string;
  kind: "self_improvement" | "partner";
  machine: string;
  state: TaskState;
  step: string;
  started_at: number | null;
  finished_at: number | null;
  seen_at: number | null;
  updated_at: number | null;
  links: { pr: string; pr_number: number | null; pr_state: string; issue: string; thread: string };
  result: string;
  source: string;
  /** What a waiting card asks him, as hub/tasks.py clean_ask keeps it; null on every other state. */
  ask?: TaskAsk | null;
};

export type TaskAsk = {
  kind: "question" | "approval" | string;
  id: string;
  header: string;
  question: string;
  options: { label: string; description: string; recommended: boolean }[];
  multi: boolean;
  /** How many more questions wait behind this one. */
  more: number;
};

/**
 * A question Diablo asked that still waits, with where it was asked: hub/questions.py public()
 * plus message, section and conv. `recommended` is one 0-based option index, or null.
 */
export type Pending = Block & {
  id: string;
  header?: string;
  question?: string;
  options?: { label: string; description?: string }[];
  recommended?: number | null;
  multi?: boolean;
  allow_text?: boolean;
  state?: string;
  created?: number | null;
  expires?: number | null;
  section?: string | null;
  message?: number | null;
  conv?: string | null;
};

export type PairCode = { code: string; expires_at: number; ttl: number; url: string; link: string };

export type PairStatus =
  | { state: "unknown" | "expired" }
  | { state: "paired"; device: string }
  | { state: "waiting"; expires_at: number };

export type Health = { ok: boolean; role?: string; stt?: string; revision?: string };

/** The room camera as the hub sees it: `away` when the box it hangs on does not answer. */
export type CameraState = "idle" | "starting" | "live" | "no_camera" | "failed" | "away";
export type CameraStatus = { state: CameraState; detail?: string; host?: string; rotate?: number; size?: string; view?: string; vision_age_s?: number | null };

export type TurnEvent = {
  kind: "turn";
  section: string;
  state: "thinking" | "doing" | "done" | "failed";
  step?: string;
  tool?: string;
  id?: number;
  source?: string;
};

export type HubEvent =
  | { kind: "message"; section: string; id?: number; source?: string }
  | { kind: "sections" }
  | { kind: "panel"; modules: string[] }
  | TurnEvent
  | { kind: string; [field: string]: unknown };

/** Marcus's own words on Diablo's character, the default he falls back to, and recent spoken attempts that were refused. */
export type Character = {
  text: string;
  default: string;
  refused: { ts?: number; said?: string; tool?: string; [field: string]: unknown }[];
};

export type Fact = {
  id: number;
  ts: number;
  text: string;
  tags: string[];
  /** How sure he is of it: mentioned once, learned, confirmed or let go (docs/api.md, Memory). */
  stage?: "mentioned" | "learned" | "confirmed" | "let_go";
  stage_label?: string;
  heard?: number;
  told?: boolean;
};

/** A fact as `/v1/memory` gives it (hub/memory.py public). `about` says in a few words how he came to hold it. */
export type MemoryFact = Required<Pick<Fact, "id" | "ts" | "text" | "tags">> & {
  stage: NonNullable<Fact["stage"]>;
  stage_label: string;
  about: string;
  edited?: number | null;
  let_go?: number | null;
  persona?: string | null;
};

export type MemoryReason = { id: string; label: string };

export type MemoryPage = {
  q: string;
  total: number;
  groups: { stage: MemoryFact["stage"]; label: string; count: number; facts: MemoryFact[] }[];
  reasons: MemoryReason[];
};

/** A line a fact came from; `section` is null when no room shows it. */
export type MemorySource = { id: number; ts: number; who: string; channel_label: string; section: string | null; text: string };

export type MemoryDetail = MemoryFact & {
  sources: MemorySource[];
  replacement: { id: number; text: string } | null;
  replaces: { id: number; text: string }[];
};

/** A yes he gave once that holds for one kind of action on one target (hub/standing.py). */
export type StandingRule = {
  id: number;
  label: string;
  created: number;
  since: string;
  uses: number;
  last_used: number | null;
  revoked: number | null;
};

export type BrainInfo = {
  backend: string;
  /** `claude` or a provider's id, and the model's name for a screen. */
  interface: string;
  name: string;
  model: string;
  effort: string;
  /** The hub picks the model for each message; `model` is what it uses with the router off. */
  router?: boolean;
  describe: string;
};

/** One thing he did for a reply, and the tool in a word or two. */
export type TurnStep = { step: string; tool: string };

/** What he wrote on the way to more work, with how many steps came before it. */
export type TurnNote = { after: number; text: string };

/** A chat turn running now (GET /v1/turns). `n` counts its events, `text` is the reply so far. */
export type LiveTurn = {
  turn: string;
  section: string;
  source: string;
  client_id?: string;
  message: number | null;
  persona: string | null;
  /** A waiting line can be added to its reply. */
  joins?: boolean;
  since: number;
  state: "thinking" | "doing";
  n: number;
  steps: TurnStep[];
  notes: TurnNote[];
  text: string;
};

/** A typed line that waits its turn on the hub (GET /v1/queue). `held` waits until he sends it himself. */
export type QueuedLine = {
  client_id: string;
  section: string;
  text: string;
  state: "waiting" | "running" | "failed" | "held";
  error: string;
  created: number;
  persona: string;
  source: string;
  attachments?: string[];
  files?: UploadedFile[];
  edits?: number;
  reply_to?: number;
  /** The turn whose reply could not take it in. */
  alone?: string;
};

export type UploadedFile = {
  id: string;
  name: string;
  media_type?: string;
  size?: number;
};

export type UsageSpan = {
  calls: number;
  units: number;
  unit?: string;
  tokens_in?: number;
  tokens_out?: number;
  cost: number | null;
  failed?: number;
  /** Calls that went through without a price, so `cost` is short by them. */
  unpriced?: number;
};

export type UsageLimit = {
  label: string;
  used?: number | null;
  max?: number | null;
  fraction?: number | null;
  unit?: string;
  /** Epoch seconds the window starts over, when the provider says. */
  resets_at?: number | null;
  note?: string;
  /** Credit that tops itself up, so running low is no warning. */
  renews?: boolean;
  /** A share the hub worked out itself, like Claude's daily one, so nothing stops when it is gone. */
  derived?: boolean;
  /** How many of its periods it is overrun by, 1 for one whole day's share. */
  overuse?: number;
};

export type UsageModelRow = {
  model: string;
  calls: number;
  units: number;
  tokens: number;
  cost: number | null;
  unpriced?: number;
};

export type UsageDay = {
  day: string;
  value: number;
  calls?: number;
  cost?: number | null;
  tokens?: number;
  /** Calls that day without a known price. */
  unpriced?: number;
};

export type UsageHour = {
  /** Epoch seconds the hour starts. */
  at: number;
  calls: number;
  cost: number | null;
  tokens: number;
  /** Calls that hour without a known price. */
  unpriced?: number;
};

export type UsageService = {
  id: string;
  name: string;
  does: string;
  source: string;
  unit: string;
  source_note: string;
  cost_kind: string;
  /** USD a month for a flat subscription, or null when there is none or it is not set. */
  plan_month?: number | null;
  limits: UsageLimit[];
  status: string;
  checked: number | null;
  balance?: { value: number; unit?: string } | null;
  provider?: { month?: number | null; day?: number | null; [key: string]: unknown } | null;
  error?: string;
  today: UsageSpan;
  month: UsageSpan;
  /** Since the report's `since`, or null when none was asked for. */
  session?: UsageSpan | null;
  /** Over the days asked for, or null when none were. */
  window?: UsageSpan | null;
  history: UsageDay[];
  /** Today by the hour so far, oldest first. */
  hours?: UsageHour[];
  history_unit: string;
  models: UsageModelRow[];
  /** What to show over the days asked for, or null when none were. */
  shown?: UsageShown | null;
  figure?: UsageFigure | null;
  setup?: UsageSetup | null;
};

export type UsageFigure = {
  live: boolean;
  left: number | null;
  unit: string;
  since: number | null;
  set: boolean;
  editable: boolean;
};

export type UsageSetup = {
  code: "no_key" | "key_refused" | "no_permission" | "unreachable";
  message: string;
  steps: string[];
  link: { label: string; url: string } | null;
};

/** `at least` is short by calls without a price, `unknown` has a null cost, `plan` and `credits` are not money. */
export type CostState = "exact" | "at least" | "unknown" | "plan" | "credits";

export type UsageLeft = {
  label: string;
  /** The share left, 0 to 1. */
  left: number;
  /** What is left in `unit`, or null for a plan window. */
  amount: number | null;
  unit: string;
  resets_at: number | null;
  starts_at: number | null;
  /** The share that would be left at an even pace since the period began. */
  even: number | null;
  renews: boolean;
  derived: boolean;
  overuse: number;
  state: "ok" | "near" | "out";
};

export type UsageShown = {
  active: boolean;
  counts: boolean;
  cost: number | null;
  cost_state: CostState;
  plan_month: number | null;
  tokens: number;
  calls: number;
  call_word: string;
  unplaced: number;
  limits: UsageLeft[];
  balance: { amount: number; unit: string } | null;
  figure: UsageFigure | null;
  setup: UsageSetup | null;
  models: { model: string | null; calls: number; tokens: number; cost: number | null; cost_state: CostState }[];
};

export type UsageTotal = {
  cost: number | null;
  cost_state: CostState;
  /** The flat plans a month, beside the cost and never in it. */
  plan_month: number | null;
  plan_unknown: boolean;
  tokens: number;
  calls: number;
};

/** What each hour of today or each day used, by service id, never a running total. */
export type UsageChart = {
  step: "hour" | "day";
  start: number;
  end: number;
  points: { at: number; cost: Record<string, number>; tokens: Record<string, number>; unpriced: string[] }[];
  unplaced: number;
};

export type UsageReport = {
  services: UsageService[];
  free: { name: string; why: string }[];
  generated: number;
  since?: number | null;
  ttl?: number;
  days?: number | null;
  total?: UsageTotal | null;
  chart?: UsageChart | null;
};

/** How he says a word: last is right or off, problem what was off the last time it was. */
export type SaidStanding = { right: number; off: number; last: string; problem: string; at: number; streak: number };
/** A place in a mora, 0 to 1, and a height, 0 the low step and 1 the high one. */
export type TonePoint = [number, number];
/** The steps of a phrase, his voice on every mora, how long each was held, and the morae that were off. */
export type TonePhrase = { moras: [string, 0 | 1][]; drop: boolean; his: TonePoint[][]; held: number[]; off: number[] };
export type SaidLine = { id: number; at: number; line: string; right: boolean; problem: string; again: number | null; kind: string; phrases: TonePhrase[] };
export type SaidHistory = { word: string; standing: SaidStanding | null; said: SaidLine[] };
