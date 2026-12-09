import type { Shown } from "./engine/engine";
import { NO_WORDS, type Attached, type ReplyLink } from "./engine/wire";
import { S } from "./strings";
import { speaker as stripes } from "./tokens";

/** As much of a line as a quote shows; the hub keeps the same length. */
export const EXCERPT = 160;

const flat = (text: string) => text.replace(/\s+/g, " ").trim();
const cut = (text: string) => (text.length <= EXCERPT ? text : `${text.slice(0, EXCERPT - 3).trimEnd()}...`);

/** What a quote shows of a line: its words, the files when it held only files, else that it was a card. */
export function excerptOf(l: Pick<Shown, "text" | "meta">): string {
  const files = Array.isArray(l.meta?.attachments) ? (l.meta.attachments as Attached[]) : [];
  if (files.length && (!l.text.trim() || l.text === NO_WORDS)) return cut(S.reply.files(files.map((f) => f.name).join(", ")));
  return cut(flat(l.text)) || S.reply.card;
}

/** The link a reply to this line keeps. Null for a line the hub has not stored yet: it has no id to point at. */
export function linkTo(l: Shown, who: string | null): ReplyLink | null {
  if (l.id == null || (l.role !== "user" && l.role !== "assistant")) return null;
  const speaker = l.role === "user" ? "marcus" : who === "milim" ? "milim" : "diablo";
  return { id: l.id, speaker, ts: l.ts, source: "", excerpt: excerptOf(l) };
}

/** The link a stored reply carries in `meta.reply_to`, or null when it has none or it is malformed. */
export function linkOf(meta: Record<string, unknown> | null | undefined): ReplyLink | null {
  const r = meta?.reply_to as Partial<ReplyLink> | undefined;
  if (!r || typeof r !== "object" || typeof r.id !== "number") return null;
  return {
    id: r.id,
    speaker: typeof r.speaker === "string" ? r.speaker : "diablo",
    ts: typeof r.ts === "number" ? r.ts : null,
    source: typeof r.source === "string" ? r.source : "",
    excerpt: typeof r.excerpt === "string" && r.excerpt.trim() ? r.excerpt : S.reply.card,
    ...(typeof r.section === "string" ? { section: r.section } : {}),
  };
}

/** Who a quote names, and the colour of its bar. */
export function quoteBy(link: ReplyLink, ink: string): { name: string; tint: string } {
  if (link.speaker === "milim") return { name: S.persona.name.milim, tint: stripes.milim };
  if (link.speaker === "diablo") return { name: S.persona.name.diablo, tint: stripes.diablo };
  return { name: S.reply.you, tint: ink };
}
