import type { Colour } from "./paint";

export type Pair = [string, string];
/** A stretch of text, in the learned colour of its word where it has one. */
export type Run = { text: string; colour?: Colour };
/** runs is the base cut by colour, there only when one colour does not cover it. */
export type Piece = Run | { base: string; ruby: string; colour?: Colour; runs?: Run[] };

const KANJI = /[㐀-䶿一-鿿豈-﫿々]/;

export const isKanji = (c: string) => KANJI.test(c);
export const hasKanji = (text: string) => KANJI.test(text);

export function segments(text: string, pairs: Pair[], cursor = 0): { pieces: Piece[]; cursor: number } {
  const pieces: Piece[] = [];
  let plain = "";
  const flush = () => {
    if (plain) pieces.push({ text: plain });
    plain = "";
  };
  let i = 0;
  while (i < text.length) {
    let hit = -1;
    if (cursor < pairs.length && pairs[cursor][0] && text.startsWith(pairs[cursor][0], i)) hit = cursor;
    else if (isKanji(text[i])) {
      for (let k = cursor; k < pairs.length; k++) {
        if (pairs[k][0] && text.startsWith(pairs[k][0], i)) {
          hit = k;
          break;
        }
      }
    }
    if (hit >= 0) {
      flush();
      const [base, ruby] = pairs[hit];
      pieces.push({ base, ruby });
      cursor = hit + 1;
      i += base.length;
      continue;
    }
    plain += text[i];
    i++;
  }
  flush();
  return { pieces, cursor };
}

export function walk(lists: { text: string; code?: boolean }[][], pairs: Pair[] | null): (Piece[] | null)[][] {
  let cursor = 0;
  return lists.map((spans) =>
    spans.map((s) => {
      if (!pairs?.length || s.code || !hasKanji(s.text)) return null;
      const out = segments(s.text, pairs, cursor);
      cursor = out.cursor;
      return out.pieces.some((p) => "base" in p) ? out.pieces : null;
    }),
  );
}

export const hasRuby = (pieces: Piece[]) => pieces.some((p) => "base" in p);

export type FetchReadings = (texts: string[]) => Promise<Pair[][] | null>;

export const MAX_TEXTS = 40;
export const MAX_CHARS = 8000;
export const MAX_KEPT = 400;
export const NO_READER_MS = 600_000;

type Clock = { now: () => number; later: (run: () => void, ms: number) => unknown };

const realClock: Clock = { now: () => Date.now(), later: (run, ms) => setTimeout(run, ms) };

export class Readings {
  private known = new Map<string, Pair[]>();
  private queued = new Set<string>();
  private asking = new Set<string>();
  private listeners = new Set<() => void>();
  private timer = false;
  private quietUntil = 0;
  version = 0;
  available: boolean | null = null;

  constructor(
    private readonly fetchFn: FetchReadings,
    private readonly delayMs = 50,
    private readonly retryMs = 30_000,
    private readonly clock: Clock = realClock,
  ) {}

  get(text: string): Pair[] | undefined {
    return this.known.get(text);
  }

  pending(text: string): boolean {
    return this.queued.has(text) || this.asking.has(text);
  }

  want(text: string): void {
    if (this.known.has(text) || this.queued.has(text) || this.asking.has(text)) return;
    if (!hasKanji(text) || text.length > MAX_CHARS) {
      this.keep(text, []);
      return;
    }
    this.queued.add(text);
    this.schedule();
  }

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };

  private keep(text: string, pairs: Pair[]) {
    this.known.delete(text);
    this.known.set(text, pairs);
    for (const old of this.known.keys()) {
      if (this.known.size <= MAX_KEPT) break;
      this.known.delete(old);
    }
  }

  private schedule() {
    if (this.timer || !this.queued.size) return;
    this.timer = true;
    const wait = Math.max(this.delayMs, this.quietUntil - this.clock.now());
    this.clock.later(() => {
      this.timer = false;
      void this.flush();
    }, wait);
  }

  private async flush() {
    if (this.clock.now() < this.quietUntil) return this.schedule();
    const texts = [...this.queued];
    this.queued.clear();
    for (const t of texts) this.asking.add(t);
    const batches: string[][] = [];
    for (let k = 0; k < texts.length; k += MAX_TEXTS) batches.push(texts.slice(k, k + MAX_TEXTS));
    let changed = false;
    for (const batch of batches) {
      try {
        const ruby = await this.fetchFn(batch);
        if (ruby == null) {
          for (const t of batch) {
            this.asking.delete(t);
            this.queued.add(t);
          }
          if (this.available !== true) this.available = false;
          this.quietUntil = this.clock.now() + NO_READER_MS;
          changed = true;
          continue;
        }
        batch.forEach((t, k) => {
          const pairs = (Array.isArray(ruby[k]) ? ruby[k] : []).filter((p): p is Pair => Array.isArray(p) && typeof p[0] === "string" && typeof p[1] === "string" && p[0].length > 0);
          this.keep(t, pairs);
          this.asking.delete(t);
          if (pairs.length) this.available = true;
        });
        changed = true;
      } catch {
        for (const t of batch) {
          this.asking.delete(t);
          this.queued.add(t);
        }
        this.quietUntil = this.clock.now() + this.retryMs;
      }
    }
    if (changed) {
      this.version++;
      for (const l of this.listeners) l();
    }
    this.schedule();
  }
}
