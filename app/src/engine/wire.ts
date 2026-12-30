import type { Persona } from "../persona";

// What the hub sends, as docs/api.md describes it. Only the fields the app reads are typed;
// everything else rides along untouched.
import type { Voice } from "../cues";

/** A block from a reply's `objects` or a panel, told apart by `kind`. Unknown kinds are skipped. */
export type Block = { kind: string; [field: string]: unknown };

/** A file the hub keeps, from `POST /v1/files`. */
export type Attached = { id: string; name: string; size: number; media_type: string };
/** A file on its way to the hub: `local` names the app's own copy of it, and `id` is empty until the hub has it. */
export type Leaving = Attached & { local?: string };

/** A reminder as GET /v1/reminders lists it; `next_due_utc` is ISO 8601 in UTC, null when it will not fire again. */
export type Reminder = { id: number | string; text: string; kind?: string; repeats?: string; next_local?: string | null; next_due_utc: string | null };
/** The nearest flight still to leave, from GET /v1/flights/next: the booking, the reply it came in and the leg that is next. */
export type Trip = { flight: Record<string, unknown>; message: number; section: string; leg: number; departs: number };
/** The newest build of the app, from `GET /v1/app/release`. The APK comes from `GET /v1/app/apk/<tag>`. */
export type AppRelease = { tag: string; version: string; name: string; notes: string; published: string | null; apk: { name: string; size: number | null }; changes: { version: string; lines: string[] }[] };

/**
 * Claude's sign-in on the hub (GET /v1/claude/auth). `needed` while the login ran out and Gemini
 * answers; `url` is the sign-in page while a sign-in runs. `since` is unix seconds.
 */
export type ClaudeAuth = { needed: boolean; since: number | null; token: boolean; signing_in: boolean; url: string };

/**
 * A line he replied to, kept on his reply as `meta.reply_to`. The id is the link; the rest is what
 * the quote shows. `speaker` is "marcus" for his own lines, else the persona who said it.
 */
export type ReplyLink = { id: number; speaker: string; ts: number | null; source: string; excerpt: string; section?: string };

/** What the hub writes as his line when he sent files and no words (ATTACHED_ONLY in hub/server.py). */
export const NO_WORDS = "What do you make of this?";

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
};

export type Message = {
  id: number;
  role: "user" | "assistant" | "system" | string;
  source?: string;
  text: string;
  /** Unix seconds. */
  ts: number;
  meta?: Record<string, unknown> | null;
  threads?: string[];
  persona?: string;
  /** The reply with its expression cues, as it was written; null when it has no second version. */
  expressive?: string | null;
  /** The voice that said it and what it was sent; null when nothing was said. */
  voice?: Voice | null;
};

export type QuestionState = "pending" | "answered" | "expired" | "cancelled" | "superseded";

/**
 * What a yes on an approval does, as the hub shows it: fields such as To and Subject, the first
 * lines of what will be sent, the option that says yes, and whether Always is offered with the
 * line that says what Always would cover.
 */
export type Approval = {
  fields: { label: string; value: string }[];
  body: string;
  cut: boolean;
  approve: number | null;
  always: boolean;
  kind: string;
  target: string;
  scope: string;
  /** The Always answer with what it covers, in the hub's words. */
  always_label?: string;
};

/** A standing yes: an approval the hub gives itself, until he revokes it. */
export type ApprovalRule = {
  id: number;
  kind: string;
  target: string;
  detail: string;
  name: string;
  /** What it lets the hub approve, as the line to show. */
  label: string;
  /** Unix seconds. */
  created: number;
  /** The day it was made, as words. */
  since: string;
  source: string;
  uses: number;
  last_used: number | null;
  revoked: number | null;
};

/** A question Diablo asked with choices, and where it was asked. A mail approval is one too. */
export type Question = Block & {
  id: string;
  header: string;
  question: string;
  options: { label: string; description?: string }[];
  recommended: number | null;
  multi: boolean;
  allow_text: boolean;
  state: QuestionState;
  created?: number;
  expires?: number;
  section?: string | null;
  message?: number | null;
  conv?: string | null;
  /** How he answered, once he has. `always` when he said Always; source `always` with `because` when a standing yes answered it. */
  answer?: { choices?: number[]; labels?: string[]; text?: string; source?: string; at?: number; always?: boolean; because?: string; rule?: number } | null;
  /** On an approval, what the yes does. */
  approval?: Approval | null;
  /** Only a device he paired may answer it, and only when it shows everything. */
  paired?: boolean;
  exact?: boolean;
  quiet?: number[];
  /** The page of the app he answers it on. */
  page?: string;
};

export type Need = { id: string; kind: "question" | "task"; title: string; text: string; since: number; question?: Question; cards?: string[] };

export type TaskState = "queued" | "working" | "waiting" | "done" | "failed";

/** What a waiting card waits on him for: a question with up to four options, or an approval. */
export type TaskAsk = {
  kind: "question" | "approval" | string;
  id: string;
  header: string;
  question: string;
  options: { label: string; description?: string; recommended?: boolean; dismiss?: boolean }[];
  multi: boolean;
  /** How many more questions wait behind this one. */
  more: number;
};

/** Work Diablo runs or watches: a T3 thread or a card of his own. */
export type Task = {
  id: string;
  title: string;
  kind: string;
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
  /** On a waiting card, what it waits on him for. */
  ask?: TaskAsk | null;
};

/** One turn the hub runs right now, whatever started it. */
export type BusyTurn = { id: string | number; conv: string; origin: string; since: number; words: string; step: string };

/** One thing Diablo remembers. */
export type Fact = { id: number; ts: number; text: string; tags: string[] };

/** How sure he is of a fact. The hub works it out; the app only shows it. */
export type Stage = "mentioned" | "learned" | "confirmed" | "let_go";

/** A fact as the memory endpoints send it, with its stage and the words to show for it. */
export type MemoryFact = Fact & {
  stage: Stage;
  stage_label: string;
  /** How he came to hold it, in a few words: heard twice, you told me, never true. */
  about: string;
  heard: number;
  told: boolean;
  edited: number | null;
  let_go: number | null;
  reason: string | null;
  reason_label: string | null;
  replaced_by: number | null;
  /** Message ids in the list; resolved lines in a fact opened on its own. */
  sources: number[];
};

export type MemoryGroup = { stage: Stage; label: string; count: number; facts: MemoryFact[] };

/** Why a fact is let go: the id the hub takes, and the words to show. */
export type Reason = { id: string; label: string };

/** `GET /v1/memory`: every stage in order, and the reasons a fact can be let go with. */
export type MemoryPage = {
  q: string;
  total: number;
  counts: Record<Stage, number>;
  groups: MemoryGroup[];
  reasons: Reason[];
};

/** A line a fact came from; `section` is where it can be opened, null when the app has no such place. */
export type FactSource = { id: number; ts: number; role: string; who: string; channel: string; channel_label: string; section: string | null; text: string };

/** The fact in `GET /v1/facts/{id}`. */
export type FactDetail = Omit<MemoryFact, "sources"> & {
  sources: FactSource[];
  replacement: { id: number; text: string } | null;
  replaces: { id: number; text: string }[];
};

export type MemoryExport = { markdown: string; filename: string; count: number };

/** One exercise as the resolver shows it; `known` is false for one the library does not hold yet. */
export type ResolvedItem = { id: string; name: string; group: string; timed: boolean; known: boolean; point?: string };

/** What plain words meant (POST /v1/resolve): the likeliest match, others he may have meant, how sure. */
export type Resolved = { kind: string; text: string; match: ResolvedItem | null; also: ResolvedItem[]; sure: number; by: "name" | "diablo" | "search" };

export type ChatReply = {
  reply: string;
  id: number;
  user_id: number;
  section: string;
  objects: Block[];
  /** The question this line answered, when it named one of its options. */
  answered?: string;
  /** Who answered. */
  persona?: string | null;
};

export type Paired = { token: string; device: { id: number; name: string }; hub: string; hubs?: string[] };

export type WhoAmI = { master: boolean; device: { id: number; name: string } | null; hub: string; hubs?: string[] };

export type StandbyStatus = { role?: string; state?: string; primary?: string };

export type Health = { ok: boolean; role?: string; stt?: string; revision?: string };

/** A page of Diablo's browser in his hands (docs/browser.md). `writes` says whether what he types lands in a field, and whether that one hides it. */
export type WebView = { hold: string; n: number; address: string; title: string; writes: "" | "text" | "secret"; field: string; dialog: { text: string; kind: string } | null; width: number; height: number };

/** One thing he does on it. `x` and `y` run from 0 to 1. */
export type WebTouch =
  | { do: "tap"; x: number; y: number }
  | { do: "scroll"; x: number; y: number; dx: number; dy: number }
  | { do: "type" | "key"; text: string }
  | { do: "back" | "reload" }
  | { do: "answer"; yes: boolean };

export type TalkLine = { id: number; at: number; who: "they" | "he" | "owner" | "note"; name: string; text: string };

export type TalkNow = { who?: TalkLine["who"]; name?: string; text?: string };

export type Talk = {
  id: string;
  kind: string;
  title: string;
  about: string;
  language: string;
  state: "open" | "over";
  created: number;
  began: number | null;
  ended: number | null;
  why: string;
  result: string;
  kept: boolean;
  live: boolean;
  now: TalkNow;
  lines: TalkLine[];
};

export type TalkEntry = Omit<Talk, "now" | "lines">;

/** The room camera as the hub sees it: `away` when the box it hangs on does not answer. */
export type CameraState = "idle" | "starting" | "live" | "no_camera" | "failed" | "off" | "away";
export type CameraStatus = { state: CameraState; on?: boolean; detail?: string; host?: string; rotate?: number; size?: string; view?: string; vision_age_s?: number | null };

/** GET /v1/load: how busy the hub's box is, judged by the hub. Memory in MB. */
export type LoadSnapshot = {
  at: number;
  level: "calm" | "busy" | "overloaded";
  why: string[];
  role?: string;
  up_s?: number;
  lag_ms?: number;
  hub: {
    turns?: number;
    sessions?: number;
    subagents?: number;
    watched_threads?: number | null;
    processes?: number;
    memory_mb?: number;
    claude?: number;
    mcp?: number;
    box_processes?: number;
    restarts?: { day: number; last_at: number | null; last_reason: string };
  };
  box: {
    cores?: number;
    load?: number[];
    cpu_pressure?: number | null;
    memory_total_mb?: number | null;
    memory_available_mb?: number | null;
    swap_total_mb?: number | null;
    swap_used_mb?: number | null;
  };
};

export type TurnStep = { step: string; tool: string };

export type TurnNote = { after: number; text: string };

export type LiveTurn = {
  turn: string;
  section: string;
  source: string;
  client_id?: string;
  message: number | null;
  persona: string | null;
  since: number;
  state: "thinking" | "doing";
  n: number;
  steps: TurnStep[];
  notes: TurnNote[];
  text: string;
};

export type TurnEvent = {
  kind: "turn";
  section: string;
  state: "thinking" | "doing" | "done" | "failed";
  step?: string;
  tool?: string;
  id?: number;
  source?: string;
};

/** What he is saying at his desk right now; `final` is the full transcription taking its place. */
export type LiveWords = {
  kind: "live_words";
  id: string;
  text: string;
  persona: string;
  section: string;
  state: "live" | "final" | "gone";
  /** Heard nothing more for this long, the words go away on their own. */
  ttl_s: number;
  /** Unix seconds. */
  since: number;
};

export type HubEvent =
  | { kind: "message"; section: string; id?: number }
  | { kind: "sections" }
  | { kind: "read"; section: string; id: number }
  | { kind: "panel"; modules: string[] }
  | TurnEvent
  | { kind: "question"; question: Question; message?: number; section?: string }
  | { kind: "task"; change: string; task: Task }
  | { kind: "needs"; needs: Need[] }
  | { kind: "busy"; turns: BusyTurn[]; at: number }
  | { kind: "memory"; change: string; id: number }
  | { kind: "coach"; state: string }
  | LiveWords
  | { kind: "claude_auth"; needed: boolean }
  | { kind: "restarting"; reason: string; at: number; back_s?: number }
  | { kind: string; [field: string]: unknown };

/** Words typed into a field that is not the chat, such as the meal log, that are for an assistant: this app sends them. */
export interface ChatLine {
  text: string;
  section: string;
  agent: Persona | null;
  where: string[];
}

export interface Acted {
  message: string;
  panel: Block[] | null;
  chat: ChatLine | null;
}
