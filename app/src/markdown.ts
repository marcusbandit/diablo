/**
 * The Markdown Diablo writes, read into a flat list of blocks a screen draws natively. Covers
 * what his replies use: paragraphs, headings, lists and checklists, quotes, fenced code, tables,
 * rules, and inline bold, italic, strike, code and links. Pure, so the tests run it directly.
 */

export type Span = { text: string; bold?: boolean; italic?: boolean; strike?: boolean; code?: boolean; link?: string };

export type Md =
  | { type: "p"; spans: Span[]; quote: boolean }
  | { type: "h"; level: number; spans: Span[] }
  | { type: "li"; ordered: boolean; n: number; depth: number; checked: boolean | null; spans: Span[]; quote: boolean }
  | { type: "code"; lang: string; text: string }
  | { type: "table"; head: Span[][]; rows: Span[][][] }
  | { type: "hr" };

/** An opening fence: the marker and an info string, with no closing marker on the same line. */
const FENCE = /^\s*(`{3,}|~{3,})\s*([\w+#.-]*)[^`]*$/;
const HEADING = /^(#{1,6})\s+(.*?)\s*#*\s*$/;
const RULE = /^\s{0,3}([-*_])(\s*\1){2,}\s*$/;
const ITEM = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;
const CHECK = /^\[([ xX])\]\s+(.*)$/;
const TABLE_SEP = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;

function cells(row: string): string[] {
  const t = row.trim().replace(/^\|/, "").replace(/\|$/, "");
  const out = [""];
  for (let k = 0; k < t.length; k++) {
    if (t[k] === "\\" && t[k + 1] === "|") out[out.length - 1] += t[++k];
    else if (t[k] === "|") out.push("");
    else out[out.length - 1] += t[k];
  }
  return out.map((c) => c.trim());
}

export function parse(source: string): Md[] {
  const lines = String(source ?? "").replace(/\r\n?/g, "\n").split("\n");
  const out: Md[] = [];
  let para: string[] = [];
  let paraQuote = false;
  const flush = () => {
    if (para.length) out.push({ type: "p", spans: inline(para.join("\n")), quote: paraQuote });
    para = [];
  };

  for (let i = 0; i < lines.length; i++) {
    const raw = lines[i];
    const quote = /^\s{0,3}>/.test(raw);
    const line = quote ? raw.replace(/^\s{0,3}>\s?/, "") : raw;

    const fence = FENCE.exec(line);
    if (fence) {
      flush();
      // Inside a quote the fence's lines carry the quote marker too: strip it before reading them.
      const unquote = (raw: string) => (quote ? raw.replace(/^\s{0,3}>\s?/, "") : raw);
      const body: string[] = [];
      for (i++; i < lines.length && !unquote(lines[i]).trim().startsWith(fence[1]); i++) body.push(unquote(lines[i]));
      out.push({ type: "code", lang: fence[2] ?? "", text: body.join("\n") });
      continue;
    }
    if (!line.trim()) {
      flush();
      continue;
    }
    const h = HEADING.exec(line);
    if (h) {
      flush();
      out.push({ type: "h", level: h[1].length, spans: inline(h[2]) });
      continue;
    }
    if (RULE.test(line) && !(para.length && /^\s*-+\s*$/.test(line))) {
      flush();
      out.push({ type: "hr" });
      continue;
    }
    const next = lines[i + 1] ?? "";
    if (line.includes("|") && next.includes("|") && next.includes("-") && TABLE_SEP.test(next)) {
      flush();
      const head = cells(line).map(inline);
      const rows: Span[][][] = [];
      for (i += 2; i < lines.length && lines[i].includes("|") && lines[i].trim(); i++) rows.push(cells(lines[i]).map(inline));
      i--;
      out.push({ type: "table", head, rows });
      continue;
    }
    const item = ITEM.exec(line);
    if (item) {
      flush();
      const ordered = /^\d/.test(item[2]);
      const check = CHECK.exec(item[3]);
      out.push({
        type: "li",
        ordered,
        n: ordered ? Number.parseInt(item[2], 10) : 0,
        depth: Math.floor(item[1].replace(/\t/g, "  ").length / 2),
        checked: check ? check[1] !== " " : null,
        spans: inline(check ? check[2] : item[3]),
        quote,
      });
      continue;
    }
    const last = out[out.length - 1];
    if (!para.length && last?.type === "li" && /^\s+\S/.test(line)) {
      last.spans = [...last.spans, { text: " " }, ...inline(line.trim())];
      continue;
    }
    if (para.length && quote !== paraQuote) flush();
    if (!para.length) paraQuote = quote;
    para.push(line.trim());
  }
  flush();
  return out;
}

export type Grown = { cut: number; head: string; settled: Md[]; blocks: Md[] };

const NOTHING: Grown = { cut: 0, head: "", settled: [], blocks: [] };

function settledTo(text: string, from: number): number {
  let cut = from;
  let fence = "";
  for (let at = from; at < text.length; ) {
    const end = text.indexOf("\n", at);
    if (end < 0) break;
    const line = text.slice(at, end).replace(/^\s{0,3}>\s?/, "");
    if (fence) {
      if (line.trim().startsWith(fence)) fence = "";
    } else if (!line.trim()) {
      if (end + 1 < text.length && !/\s/.test(text[end + 1])) cut = end + 1;
    } else fence = FENCE.exec(line)?.[1] ?? "";
    at = end + 1;
  }
  return cut;
}

const alike = (a: Md | undefined, b: Md) => a?.type === b.type && JSON.stringify(a) === JSON.stringify(b);

export function grow(was: Grown | null, source: string): Grown {
  const text = String(source ?? "").replace(/\r\n?/g, "\n");
  const from = was && text.startsWith(was.head) ? was : NOTHING;
  const cut = settledTo(text, from.cut);
  const more = cut > from.cut ? parse(text.slice(from.cut, cut)) : [];
  const reuse = (list: Md[], at: number) => list.map((b, i) => (alike(was?.blocks[at + i], b) ? was!.blocks[at + i] : b));
  const settled = more.length ? [...from.settled, ...reuse(more, from.settled.length)] : from.settled;
  return { cut, head: cut === from.cut ? from.head : text.slice(0, cut), settled, blocks: [...settled, ...reuse(parse(text.slice(cut)), settled.length)] };
}

const TABLE_BEGUN = /(^|\n)\|[^\n]*(\n\|?[-:| ]*(\n[| ]*)?)?$/;

export function steady(source: string): string {
  const text = source.replace(TABLE_BEGUN, "");
  const from = settledTo(text, 0);
  const head = text.slice(0, from);
  let tail = text.slice(from);
  if (/^\s*(```|~~~)/m.test(tail)) return text;
  const start = tail.lastIndexOf("\n") + 1;
  const before = tail.slice(0, start);
  let line = tail.slice(start).replace(/!?\[([^\]\n]*)\]\([^)\n]*$/, "$1");
  if ((line.match(/`/g)?.length ?? 0) % 2) line = line.endsWith("`") ? line.slice(0, -1) : `${line}\``;
  else {
    const bold = line.replace(/`[^`]*`/g, "").match(/\*\*/g)?.length ?? 0;
    if (bold % 2) line = line.endsWith("**") ? line.slice(0, -2) : `${line.replace(/\s+$/, "").replace(/([^*])\*$/, "$1")}**`;
  }
  tail = before + line;
  return head + tail;
}

type Style = Omit<Span, "text">;

const LINK = /^\[([^\]]+)\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)/;
const IMAGE = /^!\[([^\]\n]*)\]\(\s*(?:<([^>\n]+)>|((?:[^()\n]|\([^()\n]*\))*?))(?:\s+"[^"\n]*")?\s*\)/;
const AUTO = /^https?:\/\/[^\s<>()]+[^\s<>().,;:!?'"]/;
const WORD = /[A-Za-z0-9À-￿]/;

/** Inline Markdown in a run of text, as spans with their style. */
export function inline(text: string): Span[] {
  const out: Span[] = [];
  walk(text, {}, out);
  const merged: Span[] = [];
  for (const s of out) {
    const last = merged[merged.length - 1];
    if (last && !!last.bold === !!s.bold && !!last.italic === !!s.italic && !!last.strike === !!s.strike && !!last.code === !!s.code && last.link === s.link) last.text += s.text;
    else if (s.text) merged.push({ ...s });
  }
  return merged;
}

function walk(text: string, style: Style, out: Span[]) {
  let buf = "";
  const emit = (span: Span) => {
    if (buf) out.push({ ...style, text: buf });
    buf = "";
    out.push(span);
  };
  let i = 0;
  while (i < text.length) {
    const c = text[i];
    const rest = text.slice(i);
    if (c === "\\" && i + 1 < text.length && /[\\`*_[\]()#+\-.!|~<>]/.test(text[i + 1])) {
      buf += text[i + 1];
      i += 2;
      continue;
    }
    if (c === "`") {
      let run = 1;
      while (text[i + run] === "`") run++;
      const marker = "`".repeat(run);
      const end = text.indexOf(marker, i + run);
      if (end > i) {
        emit({ ...style, text: text.slice(i + run, end).replace(/^ (.*) $/, "$1"), code: true });
        i = end + run;
        continue;
      }
      buf += marker;
      i += run;
      continue;
    }
    const pair = rest.startsWith("**") ? "**" : rest.startsWith("__") ? "__" : rest.startsWith("~~") ? "~~" : null;
    if (pair) {
      const end = text.indexOf(pair, i + 2);
      if (end > i + 2) {
        emit({ text: "" });
        walk(text.slice(i + 2, end), pair === "~~" ? { ...style, strike: true } : { ...style, bold: true }, out);
        i = end + 2;
        continue;
      }
    }
    if ((c === "*" || (c === "_" && !WORD.test(text[i - 1] ?? ""))) && text[i + 1] && text[i + 1] !== " " && text[i + 1] !== c) {
      let end = -1;
      for (let k = i + 1; k < text.length; k++) {
        if (text[k] === c && text[k - 1] !== " " && (c === "*" || !WORD.test(text[k + 1] ?? ""))) {
          end = k;
          break;
        }
      }
      if (end > i + 1) {
        emit({ text: "" });
        walk(text.slice(i + 1, end), { ...style, italic: true }, out);
        i = end + 1;
        continue;
      }
    }
    if (c === "!" && text[i + 1] === "[") {
      const m = IMAGE.exec(rest);
      if (m) {
        const src = m[2] ?? m[3];
        const shown = m[1].trim() || src.split(/[?#]/)[0].split("/").pop() || src;
        emit(/^https?:/i.test(src) ? { ...style, text: shown, link: src } : { ...style, text: shown });
        i += m[0].length;
        continue;
      }
    }
    if (c === "[") {
      const m = LINK.exec(rest);
      if (m) {
        emit({ text: "" });
        walk(m[1], { ...style, link: m[2] }, out);
        i += m[0].length;
        continue;
      }
    }
    if (c === "h" && !style.link && !WORD.test(text[i - 1] ?? "")) {
      const m = AUTO.exec(rest);
      if (m) {
        emit({ ...style, text: m[0], link: m[0] });
        i += m[0].length;
        continue;
      }
    }
    buf += c;
    i++;
  }
  if (buf) out.push({ ...style, text: buf });
}

/** The plain words of a run of Markdown, a line per block, for a short preview. */
export function plain(source: string): string {
  return parse(source)
    .map((b) => (b.type === "code" ? b.text : b.type === "table" ? b.head.map((c) => c.map((s) => s.text).join("")).join(" ") : b.type === "hr" ? "" : b.spans.map((s) => s.text).join("")))
    .map((line) => line.replace(/\s+/g, " ").trim())
    .filter(Boolean)
    .join("\n");
}
