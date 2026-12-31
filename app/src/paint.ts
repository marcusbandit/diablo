/** How a Japanese text of practice is drawn, as the hub says it: its furigana, and which stretch wears which learned colour. */

import { type Pair, type Piece, type Run, segments } from "./furigana";

export const COLOURS = ["green", "yellow", "red", "new"] as const;
export type Colour = (typeof COLOURS)[number];

/** A word of a text in its colour, at and end counted in the code units a JavaScript string counts. */
export type Mark = { at: number; end: number; colour: Colour };
export type Paint = { ruby: Pair[]; marks: Mark[] };

const text = (v: unknown): v is string => typeof v === "string" && !!v;

export const pairs = (v: unknown): Pair[] | null => (Array.isArray(v) ? v.filter((p): p is Pair => Array.isArray(p) && text(p[0]) && text(p[1])).map((p): Pair => [p[0], p[1]]) : null);

/** The paint of a text, with only the marks that fit it and follow each other. Undefined from a hub too old to send one, null for a
 * text the hub gives no colours. */
export function readPaint(v: unknown, of: string): Paint | null | undefined {
  if (v === undefined) return undefined;
  const x = v && typeof v === "object" ? (v as { ruby?: unknown; marks?: unknown }) : null;
  if (!x || !of) return null;
  const marks: Mark[] = [];
  let from = 0;
  for (const one of Array.isArray(x.marks) ? x.marks : []) {
    const [at, end, name] = Array.isArray(one) ? one : [];
    const colour = COLOURS.find((c) => c === name);
    if (!colour || !Number.isInteger(at) || !Number.isInteger(end) || at < from || end <= at || end > of.length) continue;
    marks.push({ at, end, colour });
    from = end;
  }
  return { ruby: pairs(x.ruby) ?? [], marks };
}

/** A stretch of a text that begins at at, cut where a mark begins or ends. */
function runs(of: string, at: number, marks: Mark[]): Run[] {
  const out: Run[] = [];
  let from = 0;
  while (from < of.length) {
    const mark = marks.find((m) => m.end > at + from);
    const inside = mark && mark.at <= at + from;
    const to = mark ? Math.min(of.length, (inside ? mark.end : mark.at) - at) : of.length;
    out.push(inside ? { text: of.slice(from, to), colour: mark.colour } : { text: of.slice(from, to) });
    from = to;
  }
  return out;
}

/** The pieces of a text in the colours of its marks. A mark that covers part of the kanji under one reading colours those kanji, and
 * the reading too unless another colour shares it. */
export function inked(pieces: Piece[], marks: Mark[]): Piece[] {
  if (!marks.length) return pieces;
  let at = 0;
  return pieces.flatMap((piece): Piece[] => {
    const whole = "base" in piece ? piece.base : piece.text;
    const cut = runs(whole, at, marks);
    at += whole.length;
    if (!("base" in piece)) return cut;
    const colours = new Set(cut.flatMap((r) => r.colour ?? []));
    const colour = colours.size === 1 ? { colour: [...colours][0] } : {};
    return [{ ...piece, ...colour, ...(cut.length > 1 ? { runs: cut } : {}) }];
  });
}

/** Whether the furigana of a word already spells how it is read. */
export const rubySpells = (word: string, paint: Paint | null | undefined, reading: string) =>
  !!paint && segments(word, paint.ruby).pieces.map((p) => ("base" in p ? p.ruby : p.text)).join("") === reading;

/** Two lines as one with a space between them, each keeping its own colours and readings. */
export function joined(a: { text: string; paint?: Paint | null }, b: { text: string; paint?: Paint | null }): { text: string; paint?: Paint | null } {
  const both = `${a.text} ${b.text}`;
  const lead = both.length - both.trimStart().length;
  const said = both.trim();
  if (a.paint === undefined && b.paint === undefined) return { text: said };
  const moved = (paint: Paint | null | undefined, by: number) => (paint?.marks ?? []).map((m) => ({ ...m, at: m.at + by, end: m.end + by }));
  const marks = [...moved(a.paint, -lead), ...moved(b.paint, a.text.length + 1 - lead)];
  const ruby = [...(a.paint?.ruby ?? []), ...(b.paint?.ruby ?? [])];
  return { text: said, paint: marks.length || ruby.length ? { ruby, marks } : null };
}
