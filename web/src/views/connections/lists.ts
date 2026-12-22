import type { Connection, ConnectionTool, Gate } from "@diablo/hub";

export const GATES: Gate[] = ["allow", "ask", "blocked"];

export function named(words: string, name: string): string {
  return words.replace("{name}", () => name);
}

/** The gate all of them share, or "" when they differ. */
export function shared(tools: ConnectionTool[]): Gate | "" {
  const first = tools[0]?.gate ?? "";
  return tools.every((t) => t.gate === first) ? first : "";
}

/** A command line in its parts, as a shell splits it: quotes hold words together, a backslash keeps the next sign. Null for an open quote. */
export function parted(line: string): string[] | null {
  const parts: string[] = [];
  let part: string | null = null;
  let quote = "";
  for (let i = 0; i < line.length; i++) {
    const c = line.charAt(i);
    if (quote) {
      if (c === quote) quote = "";
      else if (c === "\\" && quote === '"' && /["\\]/.test(line.charAt(i + 1))) part += line.charAt(++i);
      else part += c;
    } else if (c === "'" || c === '"') {
      quote = c;
      part ??= "";
    } else if (/\s/.test(c)) {
      if (part !== null) parts.push(part);
      part = null;
    } else part = (part ?? "") + (c === "\\" && i + 1 < line.length ? line.charAt(++i) : c);
  }
  if (quote) return null;
  if (part !== null) parts.push(part);
  return parts;
}

/** The parts as one line again. A part with a space or a quote stands in quotes. */
export function joined(parts: string[]): string {
  return parts.map((p) => (p && !/[\s'"\\]/.test(p) ? p : `'${p.replace(/'/g, `'"'"'`)}'`)).join(" ");
}

export const whereOf = (connection: Connection) => (connection.kind === "stdio" ? joined(connection.command ?? []) : (connection.url ?? ""));

/** The connection he signed in to since then: a new one, or the one he did it for once it works again. */
export function signedInSince(before: Connection[], now: Connection[], id?: string): Connection | undefined {
  const had = new Map(before.map((c) => [c.id, c]));
  return now.find((c) => {
    if (c.auth !== "oauth" || c.state !== "on" || (id && c.id !== id)) return false;
    const old = had.get(c.id);
    return id ? old?.auth !== "oauth" || old.signed_out || old.url !== c.url : !old;
  });
}
