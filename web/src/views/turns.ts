import type { HubEvent, LiveTurn, TurnNote, TurnStep } from "@diablo/hub";

/** One reply he is working on. */
export type Turn = {
  /** The hub's id of the turn, or "" for one it gave none. */
  id: string;
  section: string;
  clientId?: string;
  persona?: string;
  /** A spoken turn: nothing he types can be added to it. */
  spoken?: boolean;
  state: "thinking" | "doing" | "done";
  steps: TurnStep[];
  /** What he wrote on the way to more work. `after` is how many steps came before it. */
  notes: TurnNote[];
  since: number;
  /** The number of the last change that is in here. */
  n: number;
  /** Set once it is done and stored: the id of the reply. */
  reply?: number;
};

/** An event as it came: every field still has to be looked at. */
type Raw = { kind: string } & Record<string, unknown>;

const GONE_KEPT = 200;
const str = (value: unknown): string => (typeof value === "string" ? value : "");

/**
 * The running turns, put together from the hub's events and its snapshot. The words of a reply come
 * many times a second, so they are kept beside the turns: only what shows them has to follow.
 */
export class TurnStore {
  private turns: Turn[] = [];
  private words = new Map<string, string>();
  private gone: string[] = [];
  private seen = new Map<string, number>();
  /** The turns that miss an event, with every event since: they go on top of the next snapshot. */
  private torn = new Map<string, HubEvent[]>();
  private listeners = new Set<() => void>();

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };
  list = (): Turn[] => this.turns;
  text = (id: string): string => this.words.get(id) ?? "";

  private tell() {
    for (const listener of this.listeners) listener();
  }

  private set(turn: Turn, was?: Turn) {
    this.turns = was ? this.turns.map((t) => (t === was ? turn : t)) : [...this.turns, turn];
  }

  /** Takes one event in. False when one before it is missing: read the snapshot then. */
  apply(from: HubEvent, now: number): boolean {
    const event = from as Raw;
    if (event.kind !== "turn" && event.kind !== "turn_text") return true;
    const section = str(event.section);
    const id = str(event.turn);
    if (!section || (id && this.gone.includes(id))) return true;
    const was = this.turns.find((t) => t.section === section && t.id === id && t.state !== "done");
    const n = typeof event.n === "number" ? event.n : 0;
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

  private state(event: Raw, section: string, id: string, n: number, was: Turn | undefined, now: number): boolean {
    if (event.state === "done" || event.state === "failed") {
      if (id) this.gone = [...this.gone, id].slice(-GONE_KEPT);
      this.torn.delete(id);
      if (!was) return true;
      if (this.words.get(id) && typeof event.id === "number") this.set({ ...was, state: "done", n, reply: event.id }, was);
      else this.drop(was);
      return true;
    }
    if (event.state !== "thinking" && event.state !== "doing") return true;
    const turn: Turn = was && event.state === "doing" ? was : {
      id, section, clientId: str(event.client_id) || undefined, persona: str(event.persona) || undefined, spoken: event.source === "voice",
      state: "thinking", steps: [], notes: [], since: now, n: 0,
    };
    if (!was) this.seen.set(id || section, now);
    const steps = event.state === "doing" ? [...turn.steps, { step: str(event.step), tool: str(event.tool) }] : [];
    this.set({ ...turn, state: event.state, steps, n }, was);
    return true;
  }

  private write(event: Raw, n: number, was: Turn | undefined): boolean {
    if (!was) return false;
    const have = this.text(was.id);
    const at = typeof event.at === "number" ? event.at : 0;
    if (at > have.length) return false;
    this.words.set(was.id, have.slice(0, at) + str(event.add));
    // The count goes on in place: new words alone are no change of the turn.
    was.n = n;
    const note = str(event.note);
    if (note) this.set({ ...was, notes: [...was.notes, { after: typeof event.after === "number" ? event.after : was.steps.length, text: note }] }, was);
    return true;
  }

  /**
   * Takes the hub's snapshot in. What it does not name is over, unless it began after `asked`.
   * False when a turn still misses something the snapshot was too old for.
   */
  load(live: LiveTurn[], asked: number): boolean {
    const named = new Set(live.map((t) => t.turn));
    for (const turn of this.turns) {
      if (turn.state !== "done" && !named.has(turn.id) && (this.seen.get(turn.id || turn.section) ?? 0) < asked) this.drop(turn);
    }
    for (const id of this.torn.keys()) if (!named.has(id) && !this.turns.some((t) => t.id === id)) this.torn.delete(id);
    for (const t of live) {
      const was = this.turns.find((x) => x.id === t.turn);
      const late = this.torn.get(t.turn);
      if (this.gone.includes(t.turn) || (!late && was && was.n > t.n)) continue;
      this.torn.delete(t.turn);
      this.words.set(t.turn, t.text);
      this.set(
        { id: t.turn, section: t.section, clientId: t.client_id, persona: t.persona ?? undefined, spoken: t.source === "voice", state: t.state, steps: t.steps, notes: t.notes, since: t.since, n: t.n },
        was,
      );
      if (!was) this.seen.set(t.turn, asked);
      for (const event of late ?? []) this.apply(event, asked);
    }
    this.tell();
    return !this.torn.size;
  }

  /** Forgets a turn whose stored reply is on the page. */
  drop(turn: Turn) {
    if (!this.turns.includes(turn)) return;
    this.turns = this.turns.filter((t) => t !== turn);
    this.words.delete(turn.id);
    this.seen.delete(turn.id || turn.section);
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

/** The turn of a room that is still running, the first one. */
export function runningIn(turns: Turn[], section: string): Turn | undefined {
  return turns.find((t) => t.section === section && t.state !== "done");
}

export function turnWords(turn: Turn): string {
  if (turn.state === "thinking" || !turn.steps.length) return "Thinking";
  const last = turn.steps[turn.steps.length - 1];
  return last.tool ? `Using ${last.tool}` : last.step || "Working";
}

/** A table's first line is only pipes until the line under it is there and a cell of its first row. */
const TABLE_BEGUN = /(^|\n)\|[^\n]*(\n\|?[-:| ]*(\n[| ]*)?)?$/;

/** The words so far without a table that would show as pipes. */
export function steady(text: string): string {
  return text.replace(TABLE_BEGUN, "");
}

export type Work = { note: string } | TurnStep;

/** The steps of a reply with what he wrote in between, in order. */
export function workOf(steps: TurnStep[], notes: TurnNote[]): Work[] {
  const out: Work[] = [];
  for (let i = 0; i <= steps.length; i++) {
    for (const note of notes) if (note.after === i || (i === steps.length && note.after > i)) out.push({ note: note.text });
    if (i < steps.length) out.push(steps[i]);
  }
  return out;
}
