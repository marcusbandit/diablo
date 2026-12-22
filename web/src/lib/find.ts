export function wordsOf(query: string): string[] {
  return query.toLowerCase().split(/\s+/).filter(Boolean).slice(0, 12);
}

/** How well words match a title and its other words, higher is better, or 0 when one is missing. */
export function score(words: string[], title: string, also = ""): number {
  const name = title.toLowerCase();
  const rest = also.toLowerCase();
  let total = 0;
  for (const w of words) {
    if (name.startsWith(w)) total += 8;
    else if (startsWord(name, w)) total += 5;
    else if (name.includes(w)) total += 3;
    else if (startsWord(rest, w)) total += 2;
    else if (rest.includes(w)) total += 1;
    else return 0;
  }
  return total;
}

function startsWord(text: string, word: string): boolean {
  for (let at = text.indexOf(word); at >= 0; at = text.indexOf(word, at + 1)) {
    if (at === 0 || !/[\p{L}\p{N}]/u.test(text[at - 1])) return true;
  }
  return false;
}

export type Piece = { text: string; hit: boolean };

/** The text cut into plain and matching pieces. Joined again they are the text. */
export function pieces(text: string, words: string[]): Piece[] {
  if (!text) return [];
  const wanted = [...new Set(words)].sort((a, b) => b.length - a.length).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!wanted.length) return [{ text, hit: false }];
  const out: Piece[] = [];
  let from = 0;
  for (const m of text.matchAll(new RegExp(wanted.join("|"), "giu"))) {
    if (m.index > from) out.push({ text: text.slice(from, m.index), hit: false });
    out.push({ text: m[0], hit: true });
    from = m.index + m[0].length;
  }
  if (from < text.length) out.push({ text: text.slice(from), hit: false });
  return out;
}

/** One line of the text around its first match, `lead` characters before it, without its Markdown marks. */
export function excerpt(text: string, words: string[], chars = 220, lead = Math.round(chars / 3)): string {
  const flat = plain(text);
  if (flat.length <= chars) return flat;
  const lower = flat.toLowerCase();
  const at = Math.min(...words.map((w) => lower.indexOf(w)).filter((i) => i >= 0), flat.length);
  const start = at === flat.length ? 0 : Math.max(0, Math.min(at - lead, flat.length - chars));
  return `${start ? "..." : ""}${flat.slice(start, start + chars).trim()}${start + chars < flat.length ? "..." : ""}`;
}

function plain(text: string): string {
  return text
    .replace(/!?\[([^\]]*)\]\([^)\s]*\)/g, "$1")
    .replace(/^\s*(?:#{1,6}|>|[-*+](?: \[[ x]\])?|\|)\s+/gm, "")
    .replace(/^[\s|:-]+$/gm, "")
    .replace(/\*\*|__|`+/g, "")
    .replace(/\s*\|\s*/g, "  ")
    .replace(/\s+/g, " ")
    .trim();
}
