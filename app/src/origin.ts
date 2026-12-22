/** Where a line he sent came from, as the hub stored it (docs/api.md, "Where a line came from"). */
export type Origin = {
  client: string;
  /** What the chat app is called he wrote in, or nothing. */
  app?: string;
  device: string;
  kind: string;
  input: string;
  title: string;
  rows: { label: string; value: string }[];
  attached: { kind: string; label: string; value: string }[];
};

const pairs = (v: unknown) =>
  Array.isArray(v) ? v.filter((x): x is { kind: string; label: string; value: string } => !!x && typeof x.label === "string" && typeof x.value === "string") : [];

/** The origin on a line's meta, or null for a line from before the hub kept one. */
export function originOf(meta: Record<string, unknown> | null | undefined): Origin | null {
  const o = meta?.origin as Record<string, unknown> | undefined;
  if (!o || typeof o !== "object" || typeof o.client !== "string" || typeof o.title !== "string") return null;
  const text = (k: string) => (typeof o[k] === "string" ? (o[k] as string) : "");
  return { client: o.client, app: text("app"), device: text("device"), kind: text("kind"), input: text("input"), title: o.title, rows: pairs(o.rows), attached: pairs(o.attached) };
}

export type Glyph = "phone" | "desktop" | "laptop" | "tablet" | "globe" | "mic" | "search" | "plane" | "dot";

/** One or two small marks: the device, then how it came (voice, the launcher). */
export function glyphs(o: Origin): Glyph[] {
  const out: Glyph[] = [];
  if (o.client === "telegram" || o.app) out.push("plane");
  else if (o.kind === "phone" || o.kind === "desktop" || o.kind === "laptop" || o.kind === "tablet") out.push(o.kind);
  else if (o.client === "web") out.push("globe");
  if (o.input === "voice" || o.input === "voice note") out.push("mic");
  else if (o.client === "launcher") out.push("search");
  return out.length ? out : ["dot"];
}
