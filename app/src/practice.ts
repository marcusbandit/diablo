/** The Japanese practice session as the hub tells it (GET /v1/coach), read into what the room draws. */

import type { Pair } from "./furigana";
import type { Point, Tone, TonePhrase } from "./tone";

export type Ask = "mean" | "repeat" | "say" | "reply";
export type Said = { id: number; mine: boolean; text: string; verdict: string; clientId?: string | null; persona?: string };
/** One accent phrase: each mora with 1 for high or 0 for low, and whether the voice falls after the last. */
export type Phrase = { moras: [string, 0 | 1][]; drop: boolean };
/** How well he has a word. word is the one it is about when the line holds more; pitch is null without a sure accent. */
export type Standing = { colour: Colour | null; word: string; pitch: Phrase[] | null };
/** big is what stands large: the Japanese line, or the English when he is to say it in Japanese. */
/** question is what the coach says to ask it, for reading it aloud. */
/** hear is the language the answer is expected in, left out by a hub too old to say. */
export type Open = { id: string; ask: Ask; big: string; small: string; question: string; hear?: string } & Standing;
/** The line he answered last, in the colour his answer gave its word. */
export type Was = { line: string; meaning: string; right: boolean } & Standing;
export type Session = { id: number; persona?: string; asking: boolean; right: number; missed: number; open: Open | null; was: Was | null; tone: Tone | null; lines: Said[] };
export type Practice = { on: boolean; session: Session | null; last: { right: number; missed: number } | null };

const ASKS: Record<string, Ask> = { mean: "mean", repeat: "repeat", say: "say", answer: "reply" };

type Raw = Record<string, unknown>;
const obj = (v: unknown): Raw | null => (v && typeof v === "object" && !Array.isArray(v) ? (v as Raw) : null);
const str = (v: unknown) => (typeof v === "string" ? v : "");
const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : 0);

const pairs = (v: unknown): Pair[] | null =>
  Array.isArray(v) ? v.filter((p): p is Pair => Array.isArray(p) && !!str(p[0]) && !!str(p[1])).map((p): Pair => [p[0], p[1]]) : null;

export function readPitch(v: unknown): Phrase[] | null {
  if (!Array.isArray(v) || !v.length) return null;
  const phrases = v.map(obj).map((p) => ({
    moras: (Array.isArray(p?.moras) ? p.moras : []).filter((m) => Array.isArray(m) && !!str(m[0])).map((m): [string, 0 | 1] => [m[0], m[1] === 1 ? 1 : 0]),
    drop: p?.drop === true,
  }));
  return phrases.every((p) => p.moras.length) ? phrases : null;
}

const points = (v: unknown): Point[][] =>
  (Array.isArray(v) ? v : []).map((mora) => (Array.isArray(mora) ? mora : []).filter((p) => Array.isArray(p) && Number.isFinite(p[0]) && Number.isFinite(p[1])).map((p): Point => [p[0], p[1]]));

function tone(v: unknown): Tone | null {
  const x = obj(v);
  const steps = readPitch(x?.phrases);
  if (!x || !steps) return null;
  const raw = x.phrases as Raw[];
  const phrases = steps.map((one, i): TonePhrase => ({
    ...one,
    his: points(raw[i].his).slice(0, one.moras.length),
    held: one.moras.map((_, at) => num((raw[i].held as unknown[] | undefined)?.[at])),
    off: (Array.isArray(raw[i].off) ? raw[i].off : []).filter((n: unknown) => typeof n === "number" && n >= 0 && n < one.moras.length),
  }));
  const before = (Array.isArray(x.before) ? x.before : []).map((one) => points(obj(one)?.his));
  return { line: str(x.line), meaning: str(x.meaning), colour: COLOURS.find((c) => c === x.colour) ?? null, kind: str(x.kind), result: str(x.result), model: str(x.model), phrases, before };
}

const standing = (x: Raw): Standing => ({ colour: COLOURS.find((c) => c === x.colour) ?? null, word: str(x.word), pitch: readPitch(x.pitch) });

function was(v: unknown): Was | null {
  const x = obj(v);
  return x && str(x.line) ? { line: str(x.line), meaning: str(x.meaning), right: x.right === true, ...standing(x) } : null;
}

function open(v: unknown): Open | null {
  const x = obj(v);
  const ask = ASKS[str(x?.kind)];
  if (!x || !ask) return null;
  const line = str(x.line);
  const meaning = str(x.meaning);
  const big = ask === "say" ? meaning : line;
  if (!big) return null;
  return { id: str(x.id), ask, big, small: ask === "repeat" ? meaning : "", question: str(x.question), ...standing(x), ...(ask === "say" ? { word: "", pitch: null } : {}), ...(str(x.hear) ? { hear: str(x.hear) } : {}) };
}

function lines(v: unknown): Said[] {
  return (Array.isArray(v) ? v : [])
    .map(obj)
    .filter((x): x is Raw => !!x && !!str(x.text))
    .map((x) => ({ id: num(x.id), mine: x.role === "user", text: str(x.text), verdict: str(x.verdict), clientId: str(x.client_id) || null, ...(str(x.persona) ? { persona: str(x.persona) } : {}) }));
}

export function readPractice(v: unknown): Practice | null {
  const x = obj(v);
  if (!x) return null;
  const s = obj(x.session);
  const last = obj(x.last);
  return {
    on: x.on === true,
    session: s ? { id: num(s.id), ...(str(s.persona) ? { persona: str(s.persona) } : {}), asking: s.status === "asking", right: num(s.right), missed: num(s.missed), open: open(s.item), was: was(s.was), tone: tone(obj(s.item)?.tone), lines: lines(s.lines) } : null,
    last: last ? { right: num(last.right), missed: num(last.missed) } : null,
  };
}

export type Exchange = { key: string; mine: string; verdict: string; his: string; persona?: string };

/** The lines with the answer he is still saying at the end, until the hub has that very answer. */
export function withLive(said: Said[], live: { id: string; text: string } | null): Said[] {
  if (!live || said.some((l) => l.clientId === live.id)) return said;
  return [...said, { id: 0, mine: true, text: live.text, verdict: "", clientId: live.id }];
}

/** What was said as exchanges, his answer with what came back on it, the newest on top. */
export function exchanges(said: Said[]): Exchange[] {
  const out: Exchange[] = [];
  for (const line of said) {
    const now = out[out.length - 1];
    const key = line.clientId ?? String(line.id);
    if (line.mine) out.push({ key, mine: line.text, verdict: line.verdict, his: "" });
    else if (now) Object.assign(now, { his: `${now.his} ${line.text}`.trim() }, line.persona ? { persona: line.persona } : {});
    else out.push({ key, mine: "", verdict: "", his: line.text, ...(line.persona ? { persona: line.persona } : {}) });
  }
  return out.reverse();
}

/** The size the open line stands in: a word large, a sentence small enough to stay on two lines. */
export const bigSize = (text: string) => (text.length <= 5 ? 52 : text.length <= 9 ? 38 : 28);

export const COLOURS = ["green", "yellow", "red", "new"] as const;
export type Colour = (typeof COLOURS)[number];
/** ruby is each kanji run with its reading, null from a hub too old to say. days of need is how far it is to green. */
export type Word = { word: string; ruby: Pair[] | null; meaning: string; days: number };
/** off is the words he last said wrong, with what it was, the newest first. */
export type Words = { need: number; by: Record<Colour, Word[]>; off: { word: string; kind: string }[] };

/** His words as the hub tells them (GET /v1/coach/words). */
export function readWords(v: unknown): Words | null {
  const x = obj(v);
  const by = obj(x?.words);
  if (!x || !by) return null;
  const list = (colour: Colour) =>
    (Array.isArray(by[colour]) ? (by[colour] as unknown[]) : [])
      .map(obj)
      .filter((w): w is Raw => !!w && !!str(w.word))
      .map((w) => ({ word: str(w.word), ruby: pairs(w.ruby), meaning: str(w.meaning), days: num(w.days) }));
  const said = Object.entries(obj(x.said) ?? {}).map(([word, how]) => ({ word, ...(obj(how) ?? {}) }) as Raw & { word: string });
  const off = said.filter((w) => w.last === "off").sort((a, b) => num(b.at) - num(a.at)).map((w) => ({ word: w.word, kind: str(w.problem) }));
  return { need: num(x.green_days), off, by: { green: list("green"), yellow: list("yellow"), red: list("red"), new: list("new") } };
}

/** The colour the list opens on: the first of them that holds a word. */
export const firstColour = (words: Words): Colour => COLOURS.find((colour) => words.by[colour].length) ?? "green";
