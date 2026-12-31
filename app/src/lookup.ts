/** Words in Japanese text the app can open: where they are, and what the hub knows of one. */

import type { Piece } from "./furigana";
import { type Colour, COLOURS, type Example, readExamples, readPitch, recording, type Phrase } from "./practice";

export type CutKind = "word" | "particle" | "mark";
/** One word of a text, at and end counted in the code units a JavaScript string counts. */
export type Cut = { at: number; end: number; surface: string; lemma: string; reading: string; kind: CutKind };
/** Where a word stands in his practice: its colour and how many of the days to green it has. */
export type Standing = { colour: Colour; days: number; need: number };
/** What is known of a word when it is opened. meaning and pitch are null when the hub does not know them; practice is null
 * when the word is not one of his, and left out by a hub too old to say. taught is what the hub teaches the word with as practice
 * stands now: its examples, and its recording at two speeds. */
export type Detail = { surface: string; reading: string; lemma: string; meaning: string | null; pitch: Phrase[] | null; practice?: Standing | null; taught?: Taught };
export type Taught = { examples: Example[]; audio: string; slow: string };

const JAPANESE = /[぀-ヿ㐀-䶿一-鿿豈-﫿ｦ-ﾟ々]/;
export const hasJapanese = (text: string) => JAPANESE.test(text);

type Raw = Record<string, unknown>;
const obj = (v: unknown): Raw | null => (v && typeof v === "object" && !Array.isArray(v) ? (v as Raw) : null);
const str = (v: unknown) => (typeof v === "string" ? v : "");
const KINDS: CutKind[] = ["word", "particle", "mark"];

/** The words the hub cut a text into, kept only where they fit the text and follow each other. */
export function readCuts(v: unknown, text: string): Cut[] {
  const out: Cut[] = [];
  let at = 0;
  for (const raw of Array.isArray(v) ? v : []) {
    const x = obj(raw);
    const kind = KINDS.find((k) => k === x?.kind);
    if (!x || !kind || typeof x.at !== "number" || typeof x.end !== "number") continue;
    if (!Number.isInteger(x.at) || !Number.isInteger(x.end) || x.at < at || x.end <= x.at || x.end > text.length) continue;
    const surface = text.slice(x.at, x.end);
    if (str(x.surface) !== surface) continue;
    out.push({ at: x.at, end: x.end, surface, lemma: str(x.lemma) || surface, reading: str(x.reading), kind });
    at = x.end;
  }
  return out;
}

/** What the hub says of one word. */
export function readDetail(v: unknown, of: Cut): Detail {
  const x = obj(v);
  const meaning = str(x?.meaning).trim();
  const out: Detail = { surface: of.surface, reading: str(x?.reading) || of.reading, lemma: of.lemma, meaning: meaning || null, pitch: readPitch(x?.pitch) };
  if (x && "practice" in x) out.practice = readStanding(x.practice);
  const taught = { examples: readExamples(x?.examples), audio: recording(x?.audio), slow: recording(x?.slow) };
  if (taught.examples.length || taught.audio) out.taught = taught;
  return out;
}

/** A word without what it is taught with, which holds only for the moment it was asked for. */
export function untaught(detail: Detail): Detail {
  const { taught: _, ...rest } = detail;
  return rest;
}

function readStanding(v: unknown): Standing | null {
  const x = obj(v);
  const colour = COLOURS.find((c) => c === x?.colour);
  if (!x || !colour) return null;
  const count = (n: unknown) => (typeof n === "number" && Number.isFinite(n) ? Math.max(0, Math.round(n)) : 0);
  return { colour, days: count(x.days), need: count(x.need) };
}

export type Group = { cut: Cut | null; pieces: Piece[] };

const size = (p: Piece) => ("base" in p ? p.base.length : p.text.length);

/** The pieces of a text grouped by the word they are in; only words that can be opened carry their cut.
 * A reading over kanji stays whole in the group it starts in. */
export function splitPieces(pieces: Piece[], cuts: Cut[] | null): Group[] {
  const words = (cuts ?? []).filter((c) => c.kind === "word");
  if (!words.length) return [{ cut: null, pieces }];
  const groups: Group[] = [];
  const push = (cut: Cut | null, piece: Piece) => {
    const last = groups[groups.length - 1];
    if (last && last.cut === cut) last.pieces.push(piece);
    else groups.push({ cut, pieces: [piece] });
  };
  const inside = (at: number) => words.find((c) => at >= c.at && at < c.end) ?? null;
  let at = 0;
  for (const piece of pieces) {
    if ("base" in piece) {
      push(inside(at), piece);
      at += piece.base.length;
      continue;
    }
    let from = 0;
    while (from < piece.text.length) {
      const cut = inside(at + from);
      let to = piece.text.length;
      const edge = cut ? cut.end : words.find((c) => c.at > at + from)?.at;
      if (edge != null && edge - at < to) to = edge - at;
      push(cut, { ...piece, text: piece.text.slice(from, to) });
      from = to;
    }
    at += piece.text.length;
  }
  return groups;
}

export const totalSize = (pieces: Piece[]) => pieces.reduce((n, p) => n + size(p), 0);

export type Point = { x: number; y: number };
export type Box = { w: number; h: number };

/** Where a popup of this size goes for a tap at this point: under it, over it when there is no room below,
 * and always inside the screen. */
export function place(tap: Point, popup: Box, screen: Box, gap = 14, edge = 12): { left: number; top: number } {
  const left = Math.max(edge, Math.min(tap.x - popup.w / 2, screen.w - popup.w - edge));
  const below = tap.y + gap;
  const above = tap.y - gap - popup.h;
  const fits = below + popup.h <= screen.h - edge;
  const top = fits ? below : above >= edge ? above : Math.max(edge, Math.min(below, screen.h - popup.h - edge));
  return { left, top };
}

export type FetchCuts = (texts: string[]) => Promise<unknown[] | null>;

const MAX_TEXTS = 40;
const MAX_CHARS = 8000;
const MAX_KEPT = 600;
const NO_READER_MS = 600_000;
const RETRY_MS = 30_000;

type Clock = { now: () => number; later: (run: () => void, ms: number) => unknown };
const realClock: Clock = { now: () => Date.now(), later: (run, ms) => setTimeout(run, ms) };

/** Asks the hub for the words of the Japanese texts on screen, in batches, and keeps the answers. */
export class Cuts {
  private known = new Map<string, Cut[]>();
  private queued = new Set<string>();
  private asking = new Set<string>();
  private listeners = new Set<() => void>();
  private timer = false;
  private quietUntil = 0;
  version = 0;

  constructor(
    private readonly fetchFn: FetchCuts,
    private readonly delayMs = 80,
    private readonly clock: Clock = realClock,
  ) {}

  get(text: string): Cut[] | undefined {
    return this.known.get(text);
  }

  want(text: string): void {
    if (this.known.has(text) || this.queued.has(text) || this.asking.has(text)) return;
    if (!hasJapanese(text) || text.length > MAX_CHARS) return void this.keep(text, []);
    this.queued.add(text);
    this.schedule();
  }

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };

  private keep(text: string, cuts: Cut[]) {
    this.known.delete(text);
    this.known.set(text, cuts);
    for (const old of this.known.keys()) {
      if (this.known.size <= MAX_KEPT) break;
      this.known.delete(old);
    }
  }

  private schedule() {
    if (this.timer || !this.queued.size) return;
    this.timer = true;
    this.clock.later(() => {
      this.timer = false;
      void this.flush();
    }, Math.max(this.delayMs, this.quietUntil - this.clock.now()));
  }

  private async flush() {
    if (this.clock.now() < this.quietUntil) return this.schedule();
    const texts = [...this.queued];
    this.queued.clear();
    for (const t of texts) this.asking.add(t);
    let changed = false;
    for (let k = 0; k < texts.length; k += MAX_TEXTS) {
      const batch = texts.slice(k, k + MAX_TEXTS);
      const back = (wait: number) => {
        for (const t of batch) {
          this.asking.delete(t);
          this.queued.add(t);
        }
        this.quietUntil = this.clock.now() + wait;
      };
      try {
        const found = await this.fetchFn(batch);
        if (found == null) {
          back(NO_READER_MS);
          continue;
        }
        const missing: string[] = [];
        batch.forEach((t, i) => {
          this.asking.delete(t);
          if (found[i] === undefined) return void missing.push(t);
          this.keep(t, readCuts(found[i], t));
          changed = true;
        });
        if (missing.length) {
          for (const t of missing) this.queued.add(t);
          this.quietUntil = this.clock.now() + RETRY_MS;
        }
      } catch {
        back(RETRY_MS);
      }
    }
    if (changed) {
      this.version++;
      for (const l of this.listeners) l();
    }
    this.schedule();
  }
}

export type Opened = { cut: Cut; tap: Point; n: number };

/** The one word popup the app has open, or none. */
export class Popup {
  private now: Opened | null = null;
  private count = 0;
  private listeners = new Set<() => void>();

  get = () => this.now;

  open(cut: Cut, tap: Point) {
    this.now = { cut, tap, n: ++this.count };
    this.tell();
  }

  close() {
    if (!this.now) return false;
    this.now = null;
    this.tell();
    return true;
  }

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => void this.listeners.delete(listener);
  };

  private tell() {
    for (const l of this.listeners) l();
  }
}
