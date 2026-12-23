import type { Disk } from "./disk";

const INDEX = "kept";
const MOST = 48;
const BIGGEST = 600_000;

type Entry = { value: unknown; text: string; at: number };

export class Kept {
  private held = new Map<string, Entry>();
  private dirty = new Set<string>();
  private gone = new Set<string>();
  private listeners = new Set<() => void>();
  private wipes = 0;
  private opened = false;
  private waiting = new Set<() => void>();

  constructor(private readonly disk: Disk) {}

  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => void this.listeners.delete(fn);
  };

  whenOpen(fn: () => void): () => void {
    if (this.opened) fn();
    else this.waiting.add(fn);
    return () => void this.waiting.delete(fn);
  }

  async open(): Promise<void> {
    try {
      await this.readAll();
    } finally {
      this.opened = true;
      for (const fn of [...this.waiting]) fn();
      this.waiting.clear();
    }
  }

  private async readAll(): Promise<void> {
    const wipes = this.wipes;
    const keys = read<string[]>(await this.disk.read(INDEX)) ?? [];
    const texts = await Promise.all(keys.map((key) => this.disk.read(`kept:${key}`)));
    if (wipes !== this.wipes) return;
    const early = this.held;
    this.held = new Map();
    keys.forEach((key, i) => {
      const value = read<unknown>(texts[i]);
      if (value != null) this.held.set(key, { value, text: texts[i]!, at: 0 });
    });
    for (const [key, entry] of early) this.held.set(key, entry);
    this.tell();
  }

  get(key: string): unknown {
    return this.held.get(key)?.value ?? null;
  }

  put<T>(key: string, value: T): T {
    if (value == null) return value;
    const text = JSON.stringify(value);
    const was = this.held.get(key);
    this.held.delete(key);
    if (was?.text === text) {
      this.held.set(key, was);
      return was.value as T;
    }
    this.held.set(key, { value, text, at: Date.now() });
    this.gone.delete(key);
    this.dirty.add(key);
    for (const old of this.held.keys()) {
      if (this.held.size <= MOST) break;
      this.held.delete(old);
      this.dirty.delete(old);
      this.gone.add(old);
    }
    this.tell();
    return value;
  }

  async save(): Promise<void> {
    if (!this.dirty.size && !this.gone.size) return;
    const small = (key: string) => (this.held.get(key)?.text.length ?? Infinity) <= BIGGEST;
    const put = [...this.dirty].filter(small);
    const drop = [...this.gone, ...[...this.dirty].filter((key) => this.held.has(key) && !small(key))];
    this.dirty.clear();
    this.gone.clear();
    await Promise.all(put.map((key) => this.disk.write(`kept:${key}`, this.held.get(key)!.text)));
    await this.disk.write(INDEX, JSON.stringify([...this.held.keys()].filter(small)));
    await Promise.all(drop.map((key) => this.disk.remove(`kept:${key}`)));
  }

  async clear(): Promise<void> {
    this.wipes += 1;
    for (const key of this.held.keys()) this.gone.add(key);
    this.held.clear();
    this.dirty.clear();
    this.tell();
    for (const key of read<string[]>(await this.disk.read(INDEX)) ?? []) if (!this.held.has(key)) this.gone.add(key);
    await this.save();
  }

  private tell() {
    for (const fn of [...this.listeners]) fn();
  }
}

function read<T>(text: string | null): T | null {
  try {
    return text ? (JSON.parse(text) as T) : null;
  } catch {
    return null;
  }
}
