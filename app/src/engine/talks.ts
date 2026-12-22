import { HubError } from "./hub";
import type { Talk, TalkEntry } from "./wire";

export type TalkHead = Pick<Talk, "id" | "kind" | "title" | "began">;

export type TalkSource = { talkEntries(): Promise<TalkEntry[]>; talk(id: string): Promise<Talk> };

const GAP_MS = 700;

const same = <T extends object>(a: T, b: T, keys: (keyof T)[]) => keys.every((k) => a[k] === b[k]);

export function settled(was: Talk | undefined, next: Talk): Talk {
  if (!was) return next;
  const held = new Map(was.lines.map((line) => [line.id, line]));
  const lines = next.lines.map((line) => {
    const before = held.get(line.id);
    return before && same(before, line, ["at", "who", "name", "text"]) ? before : line;
  });
  const still = lines.length === was.lines.length && lines.every((line, i) => line === was.lines[i]);
  const talk = { ...next, lines: still ? was.lines : lines, now: same(was.now, next.now, ["who", "name", "text"]) ? was.now : next.now };
  return (Object.keys(talk) as (keyof Talk)[]).every((k) => talk[k] === was[k]) ? was : talk;
}

const headOf = ({ id, kind, title, began }: TalkEntry): TalkHead => ({ id, kind, title, began });

const wordless = (entry: TalkEntry): Talk => ({ ...entry, now: {}, lines: [] });

const finished = (talk: Talk): Talk => (talk.live ? { ...talk, live: false, now: {} } : talk);

const settledFor = (before: Talk, entry: TalkEntry) => !before.live && !entry.live && before.state === "over" && same<TalkEntry>(before, entry, ["state", "ended", "result", "kept"]);

export class Talks {
  private live: TalkHead[] = [];
  private blank = new Map<string, Talk>();
  private held = new Map<string, Talk>();
  private followed = new Map<string, number>();
  private listeners = new Set<() => void>();
  private source: TalkSource | null = null;
  private busy = false;
  private again = false;

  constructor(private readonly gap = GAP_MS) {}

  heads = (): TalkHead[] => this.live;

  one = (id: string): Talk | null => this.held.get(id) ?? this.blank.get(id) ?? null;

  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => void this.listeners.delete(fn);
  };

  follow(id: string): () => void {
    this.followed.set(id, (this.followed.get(id) ?? 0) + 1);
    if (this.source) void this.load(this.source);
    return () => {
      const left = (this.followed.get(id) ?? 1) - 1;
      if (left) this.followed.set(id, left);
      else this.followed.delete(id);
    };
  }

  clear() {
    this.source = null;
    this.again = false;
    this.put([], new Map());
  }

  async load(source: TalkSource): Promise<void> {
    this.source = source;
    if (this.busy) {
      this.again = true;
      return;
    }
    this.busy = true;
    try {
      await this.read(source);
    } finally {
      setTimeout(() => this.rested(), this.gap);
    }
  }

  private rested() {
    this.busy = false;
    const due = this.again;
    this.again = false;
    if (due && this.source) void this.load(this.source);
  }

  private async read(source: TalkSource) {
    let entries: TalkEntry[];
    try {
      entries = await source.talkEntries();
    } catch (error) {
      if (error instanceof HubError && error.status === 404 && this.source === source) this.put([], new Map([...this.held].map(([id, talk]) => [id, finished(talk)])));
      return;
    }
    const found = new Map<string, Talk>();
    await Promise.all(
      [...this.followed.keys()].map(async (id) => {
        const before = this.held.get(id);
        const entry = entries.find((each) => each.id === id);
        if (before && entry && settledFor(before, entry)) {
          found.set(id, before);
          return;
        }
        const talk = await source.talk(id).catch(() => null);
        if (talk) found.set(id, talk);
        else if (before) found.set(id, entry?.live ? before : finished(before));
      }),
    );
    if (this.source === source) this.put(entries.filter((each) => each.live), found);
  }

  private put(live: TalkEntry[], found: Map<string, Talk>) {
    const heads = live.map((entry) => {
      const before = this.live.find((head) => head.id === entry.id);
      return before && same(before, headOf(entry), ["kind", "title", "began"]) ? before : headOf(entry);
    });
    const held = new Map([...found].map(([id, talk]) => [id, settled(this.held.get(id), talk)]));
    const headsStill = heads.length === this.live.length && heads.every((head, i) => head === this.live[i]);
    const heldStill = held.size === this.held.size && [...held].every(([id, talk]) => this.held.get(id) === talk);
    if (headsStill && heldStill) return;
    if (!headsStill) {
      this.live = heads;
      this.blank = new Map(live.map((entry) => [entry.id, wordless(entry)]));
    }
    this.held = held;
    this.listeners.forEach((fn) => fn());
  }
}
