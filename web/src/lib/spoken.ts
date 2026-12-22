/** A reply as the voice should say it: no code, no tables, no Markdown marks. */
export function spokenText(markdown: string): string {
  return markdown
    .replace(/```[\s\S]*?(```|$)/g, "\n")
    .replace(/^[ \t]*\|.*\|[ \t]*$/gm, "")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, "")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/^ {0,3}(#{1,6}|>)[ \t]+/gm, "")
    .replace(/^[ \t]*([-*+]|\d+[.)])[ \t]+(\[[ xX]\][ \t]+)?/gm, "")
    .replace(/(\*\*|__|~~|`)/g, "")
    .replace(/(^|[\s(])[*_]([^*_\s](?:[^*_\n]*[^*_\s])?)[*_](?=[\s).,;:!?]|$)/gm, "$1$2")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

/** The text in pieces of at most `limit` characters, cut at a paragraph or a sentence. The first is
 * short, so the voice starts soon. */
export function pieces(text: string, limit = 1200, first = 300): string[] {
  const out: string[] = [];
  let now = "";
  for (const part of text.split(/(?<=[.!?:])\s+|\n+/)) {
    let rest = part.trim();
    if (!rest) continue;
    const room = out.length ? limit : first;
    if (now && now.length + rest.length + 1 > room) {
      out.push(now);
      now = "";
    }
    while (rest.length > limit) {
      const cut = rest.lastIndexOf(" ", limit);
      const at = cut > 0 ? cut : limit;
      out.push(rest.slice(0, at));
      rest = rest.slice(at).trim();
    }
    now = now ? `${now} ${rest}` : rest;
  }
  if (now) out.push(now);
  return out;
}
