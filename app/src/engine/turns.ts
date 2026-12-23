import type { HubEvent, LiveTurn, TurnNote, TurnStep } from "./wire";

export type LiveReply = {
  id: string;
  section: string;
  clientId?: string;
  persona?: string;
  state: "thinking" | "doing" | "done";
  steps: TurnStep[];
  notes: TurnNote[];
  since: number;
  n: number;
  message?: number;
  reply?: number;
};

type Raw = { kind: string } & Record<string, unknown>;

const GONE_KEPT = 200;
const str = (value: unknown): string => (typeof value === "string" ? value : "");
const num = (value: unknown): number | undefined => (typeof value === "number" ? value : undefined);

export class LiveReplies {
  private turns: LiveReply[] = [];
  private words = new Map<string, string>();
  private gone: string[] = [];
  private seen = new Map<string, number>();
  private torn = new Map<string, HubEvent[]>();
  private listeners = new Set<() => void>();

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };
  list = (): LiveReply[] => this.turns;
  text = (id: string): string => this.words.get(id) ?? "";
  one = (id: string): LiveReply | undefined => this.turns.find((t) => t.id === id);

  private tell() {
    for (const listener of [...this.listeners]) listener();
  }

  private set(turn: LiveReply, was?: LiveReply) {
    this.turns = was ? this.turns.map((t) => (t === was ? turn : t)) : [...this.turns, turn];
  }

  private forget(id: string) {
    if (id && !this.gone.includes(id)) this.gone = [...this.gone, id].slice(-GONE_KEPT);
  }

  apply(from: HubEvent, now: number): boolean {
    const event = from as Raw;
    if (event.kind !== "turn" && event.kind !== "turn_text") return true;
    const section = str(event.section);
    const id = str(event.turn);
    if (!section || !id || this.gone.includes(id)) return true;
    const was = this.turns.find((t) => t.id === id && t.state !== "done");
    const n = num(event.n) ?? 0;
    if (was && n && n <= was.n) return true;
    const whole = !n || n === (was?.n ?? 0) + 1;
    const known = event.kind === "turn" ? this.state(event, section, id, n, was, now) : this.write(event, n, was);
    this.tell();
    if (event.state === "done" || event.state === "failed") return true;
    const late = this.torn.get(id);
    if (late) late.push(from);
    else if (!known || !whole) this.torn.set(id, [from]);
    return !this.torn.has(id);
  }

  private state(event: Raw, section: string, id: string, n: number, was: LiveReply | undefined, now: number): boolean {
    if (event.state === "done" || event.state === "failed") {
      this.forget(id);
      this.torn.delete(id);
      if (!was) return true;
      if (this.words.get(id) && event.state === "done") this.set({ ...was, state: "done", n, reply: num(event.id) }, was);
      else this.drop(was);
      return true;
    }
    if (event.state !== "thinking" && event.state !== "doing") return true;
    const turn: LiveReply = was ?? { id, section, clientId: str(event.client_id) || undefined, persona: str(event.persona) || undefined, state: "thinking", steps: [], notes: [], since: now, n: 0 };
    if (!was) this.seen.set(id, now);
    const steps = event.state === "doing" ? [...turn.steps, { step: str(event.step), tool: str(event.tool) }] : turn.steps;
    this.set({ ...turn, state: event.state, steps, n }, was);
    return true;
  }

  private write(event: Raw, n: number, was: LiveReply | undefined): boolean {
    if (!was) return false;
    const have = this.text(was.id);
    const at = num(event.at) ?? 0;
    if (at > have.length) return false;
    this.words.set(was.id, have.slice(0, at) + str(event.add));
    was.n = n;
    const note = str(event.note);
    if (note) this.set({ ...was, notes: [...was.notes, { after: num(event.after) ?? was.steps.length, text: note }] }, was);
    return true;
  }

  load(live: LiveTurn[], asked: number): boolean {
    const named = new Set(live.map((t) => t.turn));
    for (const turn of this.turns) {
      if (turn.state === "done" || named.has(turn.id) || (this.seen.get(turn.id) ?? 0) >= asked) continue;
      this.forget(turn.id);
      if (this.text(turn.id)) this.set({ ...turn, state: "done" }, turn);
      else this.drop(turn);
    }
    for (const id of this.torn.keys()) if (!named.has(id) && !this.one(id)) this.torn.delete(id);
    for (const t of live) {
      const was = this.one(t.turn);
      const late = this.torn.get(t.turn);
      if (this.gone.includes(t.turn) || (!late && was && was.n > t.n)) continue;
      this.torn.delete(t.turn);
      this.words.set(t.turn, t.text);
      this.set({ id: t.turn, section: t.section, clientId: t.client_id == null ? undefined : String(t.client_id), persona: t.persona ?? undefined, state: t.state, steps: t.steps, notes: t.notes, since: t.since, n: t.n, message: t.message ?? undefined }, was);
      if (!was) this.seen.set(t.turn, asked);
      for (const event of late ?? []) this.apply(event, asked);
    }
    this.tell();
    return !this.torn.size;
  }

  settle(turn: LiveReply) {
    this.forget(turn.id);
    this.drop(turn);
  }

  private drop(turn: LiveReply) {
    this.turns = this.turns.filter((t) => t.id !== turn.id);
    this.words.delete(turn.id);
    this.seen.delete(turn.id);
    this.torn.delete(turn.id);
    this.tell();
  }

  clear() {
    this.turns = [];
    this.words.clear();
    this.seen.clear();
    this.torn.clear();
    this.tell();
  }
}

const TABLE_BEGUN = /(^|\n)\|[^\n]*(\n\|?[-:| ]*(\n[| ]*)?)?$/;

export const steady = (text: string): string => text.replace(TABLE_BEGUN, "");

export type Work = { note: string } | TurnStep;

export function workOf(steps: TurnStep[], notes: TurnNote[]): Work[] {
  const out: Work[] = [];
  for (let i = 0; i <= steps.length; i++) {
    for (const note of notes) if (note.after === i || (i === steps.length && note.after > i)) out.push({ note: note.text });
    if (i < steps.length) out.push(steps[i]);
  }
  return out;
}
