import { HubError } from "./hub";
import type { Talk } from "./wire";

export type TalkHead = Pick<Talk, "id" | "kind" | "title" | "began">;

export type TalkSource = { liveTalks(): Promise<Talk[]>; talk(id: string): Promise<Talk> };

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

const headOf = ({ id, kind, title, began }: Talk): TalkHead => ({ id, kind, title, began });

export class Talks {
  private live: TalkHead[] = [];
  private held = new Map<string, Talk>();
  private followed = new Map<string, number>();
  private listeners = new Set<() => void>();
  private source: TalkSource | null = null;
  private busy = false;
  private again = false;

  heads = (): TalkHead[] => this.live;

  one = (id: string): Talk | null => this.held.get(id) ?? null;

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
      do {
        this.again = false;
        await this.read(this.source);
      } while (this.again && this.source);
    } finally {
      this.busy = false;
    }
  }

  private async read(source: TalkSource) {
    let live: Talk[];
    try {
      live = await source.liveTalks();
    } catch (error) {
      if (error instanceof HubError && error.status === 404 && this.source === source) this.put([], this.held);
      return;
    }
    const found = new Map(live.map((talk) => [talk.id, talk]));
    for (const id of this.followed.keys()) {
      if (found.has(id)) continue;
      const talk = await source.talk(id).catch(() => null);
      const before = this.held.get(id);
      if (talk) found.set(id, talk);
      else if (before) found.set(id, { ...before, live: false, now: before.live ? {} : before.now });
    }
    if (this.source === source) this.put(live, found);
  }

  private put(live: Talk[], found: Map<string, Talk>) {
    const heads = live.map((talk) => {
      const before = this.live.find((head) => head.id === talk.id);
      return before && same(before, headOf(talk), ["kind", "title", "began"]) ? before : headOf(talk);
    });
    const held = new Map([...found].map(([id, talk]) => [id, settled(this.held.get(id), talk)]));
    const headsStill = heads.length === this.live.length && heads.every((head, i) => head === this.live[i]);
    const heldStill = held.size === this.held.size && [...held].every(([id, talk]) => this.held.get(id) === talk);
    if (headsStill && heldStill) return;
    if (!headsStill) this.live = heads;
    this.held = held;
    this.listeners.forEach((fn) => fn());
  }
}
