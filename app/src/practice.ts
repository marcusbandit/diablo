/** The Japanese practice session as the hub tells it (GET /v1/coach), read into what the room draws. */

export type Ask = "mean" | "repeat" | "say" | "reply";
export type Said = { id: number; mine: boolean; text: string; verdict: string };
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
    .map((x) => ({ id: num(x.id), mine: x.role === "user", text: str(x.text), verdict: str(x.verdict) }));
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

export type Exchange = { id: number; mine: string; verdict: string; his: string };

/** What was said as exchanges, his answer with what came back on it, the newest on top. */
export function exchanges(said: Said[]): Exchange[] {
  const out: Exchange[] = [];
  for (const line of said) {
    const now = out[out.length - 1];
    if (line.mine) out.push({ id: line.id, mine: line.text, verdict: line.verdict, his: "" });
    else if (now) now.his = `${now.his} ${line.text}`.trim();
    else out.push({ id: line.id, mine: "", verdict: "", his: line.text });
  }
  return out.reverse();
}

/** The size the open line stands in: a word large, a sentence small enough to stay on two lines. */
export const bigSize = (text: string) => (text.length <= 5 ? 52 : text.length <= 9 ? 38 : 28);
