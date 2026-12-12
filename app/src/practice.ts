/** The Japanese practice session as the hub tells it (GET /v1/coach), read into what the room draws. */

export type Ask = "mean" | "repeat" | "say" | "reply";
export type Said = { id: number; mine: boolean; text: string; verdict: string; clientId?: string | null };
/** big is what stands large: the Japanese line, or the English when he is to say it in Japanese. */
export type Open = { id: string; ask: Ask; big: string; small: string };
export type Session = { id: number; asking: boolean; right: number; missed: number; open: Open | null; lines: Said[] };
export type Practice = { on: boolean; session: Session | null; last: { right: number; missed: number } | null };

const ASKS: Record<string, Ask> = { mean: "mean", repeat: "repeat", say: "say", answer: "reply" };
const KANA = /^[぀-ヿ　-〿＀-￯\s]*$/;

type Raw = Record<string, unknown>;
const obj = (v: unknown): Raw | null => (v && typeof v === "object" && !Array.isArray(v) ? (v as Raw) : null);
const str = (v: unknown) => (typeof v === "string" ? v : "");
const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : 0);

function open(v: unknown): Open | null {
  const x = obj(v);
  const ask = ASKS[str(x?.kind)];
  if (!x || !ask) return null;
  const line = str(x.line);
  const meaning = str(x.meaning);
  const big = ask === "say" ? meaning : line;
  if (!big) return null;
  return { id: str(x.id), ask, big, small: ask === "repeat" ? meaning : "" };
}

function lines(v: unknown): Said[] {
  return (Array.isArray(v) ? v : [])
    .map(obj)
    .filter((x): x is Raw => !!x && !!str(x.text))
    .map((x) => ({ id: num(x.id), mine: x.role === "user", text: str(x.text), verdict: str(x.verdict), clientId: str(x.client_id) || null }));
}

export function readPractice(v: unknown): Practice | null {
  const x = obj(v);
  if (!x) return null;
  const s = obj(x.session);
  const last = obj(x.last);
  return {
    on: x.on === true,
    session: s ? { id: num(s.id), asking: s.status === "asking", right: num(s.right), missed: num(s.missed), open: open(s.item), lines: lines(s.lines) } : null,
    last: last ? { right: num(last.right), missed: num(last.missed) } : null,
  };
}

export type Exchange = { key: string; mine: string; verdict: string; his: string };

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
    else if (now) now.his = `${now.his} ${line.text}`.trim();
    else out.push({ key, mine: "", verdict: "", his: line.text });
  }
  return out.reverse();
}

/** The size the open line stands in: a word large, a sentence small enough to stay on two lines. */
export const bigSize = (text: string) => (text.length <= 5 ? 52 : text.length <= 9 ? 38 : 28);

export const COLOURS = ["green", "yellow", "red", "new"] as const;
export type Colour = (typeof COLOURS)[number];
/** reading is empty when the word is kana already. days of need is how far it is to green. */
export type Word = { word: string; reading: string; meaning: string; days: number };
export type Words = { need: number; by: Record<Colour, Word[]> };

/** His words as the hub tells them (GET /v1/coach/words). */
export function readWords(v: unknown): Words | null {
  const x = obj(v);
  const by = obj(x?.words);
  if (!x || !by) return null;
  const list = (colour: Colour) =>
    (Array.isArray(by[colour]) ? (by[colour] as unknown[]) : [])
      .map(obj)
      .filter((w): w is Raw => !!w && !!str(w.word))
      .map((w) => ({ word: str(w.word), reading: KANA.test(str(w.word)) ? "" : str(w.reading), meaning: str(w.meaning), days: num(w.days) }));
  return { need: num(x.green_days), by: { green: list("green"), yellow: list("yellow"), red: list("red"), new: list("new") } };
}

/** The colour the list opens on: the first of them that holds a word. */
export const firstColour = (words: Words): Colour => COLOURS.find((colour) => words.by[colour].length) ?? "green";
